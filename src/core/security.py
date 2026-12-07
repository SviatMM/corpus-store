"""Криптографія магазину: хешування паролів (PBKDF2), JWT (HS256) і Refresh."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time

from core.config import settings

JWT_SECRET = settings.jwt_secret
JWT_TTL_SECONDS = settings.jwt_ttl_seconds
REFRESH_TTL_SECONDS = settings.refresh_ttl_seconds

MIN_PASSWORD_LENGTH = 6
MAX_PASSWORD_LENGTH = 128
_PBKDF2_ITERATIONS = 100_000
_DUMMY_SALT = "00112233445566778899aabbccddeeff"
_DUMMY_HASH = (
    f"{_DUMMY_SALT}$"
    + hashlib.pbkdf2_hmac(
        "sha256",
        b"corpus-terrae-timing-guard-dummy",
        _DUMMY_SALT.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()
)


def _b64url_encode(raw: bytes) -> str:
    """Закодувати байти у безпечний для URL формат Base64 (стандарт JWT)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    """Розкодувати Base64URL рядок назад у байти."""
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str) -> str:
    """Створити безпечний хеш пароля з випадковою сіллю (PBKDF2-HMAC-SHA256)."""
    # 1. Перевіряємо мінімальну й максимальну довжину пароля (захист від PBKDF2 DoS)
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError("Пароль має містити щонайменше 6 символів")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError("Пароль не може перевищувати 128 символів")

    # 2. Рахуємо криптографічний хеш з унікальною 16-байтною сіллю
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()

    # 3. Повертаємо рядок формату "сіль$хеш" для збереження в PostgreSQL
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Порівняти введений пароль із хешем із PostgreSQL без витоку часу."""
    # 1. Перевіряємо обмеження довжини пароля та формат збереженого хеша
    if len(password) > MAX_PASSWORD_LENGTH or "$" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split("$", 1)

    # 2. Рахуємо хеш від введеного пароля з тією самою сіллю
    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()

    # 3. Повертаємо результат стійкого до Timing Attack порівняння
    return hmac.compare_digest(actual_digest, expected_digest)


def verify_password_dummy(password: str) -> bool:
    """Виконати фіктивну перевірку PBKDF2 для вирівнювання часу при невідомому email."""
    # 1. Рахуємо фіктивний PBKDF2-хеш у межах безпечної довжини пароля
    verify_password(password[:MAX_PASSWORD_LENGTH], _DUMMY_HASH)

    # 2. Завжди повертаємо False після витрати однакового часу CPU
    return False


def create_jwt_token(
    user_id: int,
    email: str,
    role: str,
    ttl_seconds: int | None = None,
) -> str:
    """Створити підписаний JWT-токен (HS256) формату header.payload.signature."""
    # 1. Формуємо заголовок і корисне навантаження з type, iat, exp та jti
    ttl = settings.jwt_ttl_seconds if ttl_seconds is None else ttl_seconds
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
        settings.jwt_secret.encode("utf-8"),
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
            settings.jwt_secret.encode("utf-8"),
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
