"""Криптографія магазину: PBKDF2-600k, JWT (HS256), JTI-відкликання та Refresh."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import threading
import time

from core import config as app_config

JWT_SECRET = app_config.settings.jwt_secret
JWT_TTL_SECONDS = app_config.settings.jwt_ttl_seconds
REFRESH_TTL_SECONDS = app_config.settings.refresh_ttl_seconds

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
_PBKDF2_SCHEME = "pbkdf2_sha256"
_PBKDF2_ITERATIONS = 600_000
_LEGACY_PBKDF2_ITERATIONS = 100_000
_MAX_ALLOWED_ITERATIONS = 2_000_000
_DUMMY_SALT = "00112233445566778899aabbccddeeff"
_DUMMY_HASH = (
    f"{_PBKDF2_SCHEME}${_PBKDF2_ITERATIONS}${_DUMMY_SALT}$"
    + hashlib.pbkdf2_hmac(
        "sha256",
        b"corpus-terrae-timing-guard-dummy",
        _DUMMY_SALT.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()
)

_JTI_REVOCATION_LOCK = threading.Lock()
_REVOKED_JTIS: dict[str, int] = {}
_MAX_REVOKED_JTIS = 50_000


def _b64url_encode(raw: bytes) -> str:
    """Закодувати байти у безпечний для URL формат Base64 (стандарт JWT)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    """Розкодувати Base64URL рядок назад у байти."""
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str, *, enforce_min_length: bool = True) -> str:
    """Створити безпечний хеш пароля формату pbkdf2_sha256$600000$salt$digest."""
    # 1. Перевіряємо мінімальну й максимальну довжину пароля (захист від PBKDF2 DoS)
    if enforce_min_length and len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Пароль має містити щонайменше {MIN_PASSWORD_LENGTH} символів"
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError("Пароль не може перевищувати 128 символів")

    # 2. Рахуємо криптографічний хеш з унікальною 16-байтною сіллю (600 000 ітерацій)
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()

    # 3. Повертаємо версіонований рядок формату pbkdf2_sha256$600000$salt$digest
    return f"{_PBKDF2_SCHEME}${_PBKDF2_ITERATIONS}${salt}${digest}"


def _parse_password_hash(stored_hash: str) -> tuple[int, str, str] | None:
    """Розібрати новий (600k) або legacy (100k) PBKDF2-хеш у (iterations, salt, hex)."""
    # 1. Розділяємо рядок хеша за '$' та визначаємо формат зберігання
    if "$" not in stored_hash:
        return None
    parts = stored_hash.split("$")
    if len(parts) == 4 and parts[0] == _PBKDF2_SCHEME:
        raw_iters, salt, expected_digest = parts[1], parts[2], parts[3]
        if not (raw_iters.isascii() and raw_iters.isdigit()):
            return None
        iterations = int(raw_iters)
        if iterations < 1 or iterations > _MAX_ALLOWED_ITERATIONS:
            return None
        if not salt or not expected_digest:
            return None
        return iterations, salt, expected_digest

    # 2. Зворотна сумісність із legacy-форматом "<salt>$<digest>" (100 000 ітерацій)
    if len(parts) == 2:
        salt, expected_digest = parts[0], parts[1]
        if not salt or not expected_digest:
            return None
        return _LEGACY_PBKDF2_ITERATIONS, salt, expected_digest

    return None


def needs_rehash(stored_hash: str) -> bool:
    """Перевірити, чи потребує збережений хеш прозорого оновлення до PBKDF2 600k."""
    # 1. Розбираємо хеш: legacy-формат або < 600 000 ітерацій потребують перехешування
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != _PBKDF2_SCHEME:
        return True
    if not (parts[1].isascii() and parts[1].isdigit()):
        return True
    return int(parts[1]) < _PBKDF2_ITERATIONS


def verify_password(password: str, stored_hash: str) -> bool:
    """Порівняти пароль із новим (600k) або legacy (100k) хешем без витоку часу."""
    # 1. Перевіряємо обмеження довжини пароля та формат збереженого хеша
    if len(password) > MAX_PASSWORD_LENGTH:
        return False
    parsed = _parse_password_hash(stored_hash)
    if parsed is None:
        return False
    iterations, salt, expected_digest = parsed

    # 2. Рахуємо хеш від введеного пароля з тією самою сіллю й кількістю ітерацій
    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()

    # 3. Повертаємо результат стійкого до Timing Attack порівняння
    return hmac.compare_digest(actual_digest, expected_digest)


def verify_password_dummy(password: str) -> bool:
    """Виконати фіктивну перевірку PBKDF2 для вирівнювання часу при невідомому email."""
    # 1. Рахуємо фіктивний PBKDF2-хеш у межах безпечної довжини пароля
    verify_password(password[:MAX_PASSWORD_LENGTH], _DUMMY_HASH)

    # 2. Завжди повертаємо False після витрати однакового часу CPU
    return False


def _prune_revoked_jtis_locked(now_ts: int) -> None:
    """Прибрати прострочені JTI і стримати розмір кешу відкликання у межах ліміту."""
    # 1. Видаляємо записи, чий exp уже в минулому
    expired_keys = [jti for jti, exp in _REVOKED_JTIS.items() if exp < now_ts]
    for jti in expired_keys:
        _REVOKED_JTIS.pop(jti, None)

    # 2. Якщо кеш усе одно досяг ліміту — витісняємо найближчі до закінчення записи
    if len(_REVOKED_JTIS) >= _MAX_REVOKED_JTIS:
        overflow = len(_REVOKED_JTIS) - _MAX_REVOKED_JTIS + 1
        oldest = sorted(_REVOKED_JTIS.items(), key=lambda pair: pair[1])[:overflow]
        for jti, _ in oldest:
            _REVOKED_JTIS.pop(jti, None)


def revoke_jti(jti: str, exp: int) -> None:
    """Записати JTI відкликаного access-токена у потокобезпечний кеш до exp."""
    # 1. Ігноруємо порожній jti або вже прострочений токен
    clean_jti = jti.strip()
    if not clean_jti:
        return
    now_ts = int(time.time())
    if exp < now_ts:
        return

    # 2. Очищуємо прострочені записи та зберігаємо новий відкликаний jti
    with _JTI_REVOCATION_LOCK:
        _prune_revoked_jtis_locked(now_ts)
        _REVOKED_JTIS[clean_jti] = int(exp)


def is_jti_revoked(jti: str | None) -> bool:
    """Перевірити, чи було відкликано JTI access-токена під час logout."""
    # 1. Відсутній jti не блокуємо (сумісність), активний перевіряємо під локом
    if not jti:
        return False
    now_ts = int(time.time())
    with _JTI_REVOCATION_LOCK:
        exp = _REVOKED_JTIS.get(jti)
        if exp is None:
            return False
        if exp < now_ts:
            _REVOKED_JTIS.pop(jti, None)
            return False
        return True


def clear_revoked_jtis() -> None:
    """Очистити внутрішній кеш відкликаних JTI (для ізольованих тестів)."""
    with _JTI_REVOCATION_LOCK:
        _REVOKED_JTIS.clear()


def create_jwt_token(
    user_id: int,
    email: str,
    role: str,
    ttl_seconds: int | None = None,
) -> str:
    """Створити підписаний JWT-токен (HS256) формату header.payload.signature."""
    # 1. Формуємо заголовок і корисне навантаження з type, iat, exp та jti
    ttl = app_config.settings.jwt_ttl_seconds if ttl_seconds is None else ttl_seconds
    now_ts = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "type": "access",
        "iat": now_ts,
        "exp": now_ts + ttl,
        "jti": secrets.token_hex(12),
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}"

    # 2. Рахуємо підпис HMAC-SHA256 секретним ключем сервера
    signature = hmac.new(
        app_config.settings.jwt_secret.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()

    # 3. Повертаємо готовий підписаний JWT-токен
    return f"{signing_input}.{_b64url_encode(signature)}"


def decode_jwt_token(token: str) -> dict:
    """Перевірити підпис, структуру payload і термін дії JWT-токена."""
    # 1. Перевіряємо структуру з 3 сегментів: header.payload.signature
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Невірний формат JWT-токена")

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}"

    # 2. Перевіряємо криптографічний підпис через compare_digest (захист від non-ASCII)
    try:
        signing_bytes = signing_input.encode("ascii")
        sig_bytes = sig_b64.encode("ascii")
    except UnicodeEncodeError as err:
        raise ValueError("Невалідний формат токена.") from err

    expected_sig = _b64url_encode(
        hmac.new(
            app_config.settings.jwt_secret.encode("utf-8"),
            signing_bytes,
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(sig_bytes, expected_sig.encode("ascii")):
        raise ValueError("Підпис JWT підроблений або недійсний")

    # 3. Перевіряємо заголовок і JSON-структуру payload (dict, sub, числовий exp)
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as err:
        raise ValueError("Невірний формат JWT-токена") from err

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise ValueError("Невірний алгоритм JWT-токена")
    if not isinstance(payload, dict) or "sub" not in payload:
        raise ValueError("Невірний формат JWT-токена")

    raw_sub = payload["sub"]
    if isinstance(raw_sub, bool):
        raise ValueError("Невірний формат JWT-токена")
    if isinstance(raw_sub, str):
        if not (raw_sub.isascii() and raw_sub.isdigit()):
            raise ValueError("Невірний формат JWT-токена")
        payload["sub"] = int(raw_sub)
    elif not isinstance(raw_sub, int):
        raise ValueError("Невірний формат JWT-токена")

    if payload.get("type", "access") != "access":
        raise ValueError("Недійсний тип JWT-токена")

    exp = payload.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        raise ValueError("Невірний формат JWT-токена")
    if exp < int(time.time()):
        raise ValueError("Термін дії токена вийшов — увійдіть повторно")

    # 4. Повертаємо перевірені поля користувача
    return payload


def create_refresh_token() -> tuple[str, str]:
    """Згенерувати випадковий Refresh-токен і його SHA-256 хеш для БД."""
    # 1. Генеруємо криптостійкий токен для передачі клієнту
    raw_token = secrets.token_urlsafe(32)

    # 2. Рахуємо SHA-256 хеш для безпечного збереження у refresh_tokens
    token_hash = hash_refresh_token(raw_token)

    # 3. Повертаємо пару (сирий токен, хеш для PostgreSQL)
    return raw_token, token_hash


def hash_refresh_token(raw_token: str) -> str:
    """Порахувати SHA-256 хеш Refresh-токена для пошуку в refresh_tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
