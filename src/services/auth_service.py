"""Сервіс автентифікації 2.0: lockout, ротація refresh, роздільне ПІБ і адреси."""

import math
from datetime import UTC, datetime

from core.config import settings
from core.exceptions import (
    ForbiddenError,
    StoreError,
    TooManyRequestsError,
    UnauthorizedError,
)
from core.security import (
    create_jwt_token,
    create_refresh_token,
    decode_jwt_token,
    hash_password,
    hash_refresh_token,
    is_jti_revoked,
    needs_rehash,
    revoke_jti,
    verify_password,
    verify_password_dummy,
)
from logic.auth import normalize_pib, validate_email_format
from repositories import user_repo
from schemas.auth import (
    AddressRequest,
    ChangePasswordRequest,
    RegisterRequest,
    UpdateProfileRequest,
)


def authenticate_token(authorization: str | None) -> dict:
    """Перевірити заголовок Authorization: Bearer та повернути активного юзера."""
    # 1. Перевіряємо наявність заголовка Authorization формату Bearer
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError("Увійдіть у профіль для виконання цієї дії")

    # 2. Перевіряємо підпис, структуру payload, термін дії та JTI-відкликання JWT
    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_jwt_token(token)
    except ValueError as err:
        raise UnauthorizedError(str(err)) from err

    if is_jti_revoked(payload.get("jti")):
        raise UnauthorizedError("Токен доступу відкликано — увійдіть повторно")

    # 3. Завантажуємо активного користувача разом із прив'язаною локацією
    user = user_repo.find_user_by_id(payload["sub"])
    if user is None:
        raise UnauthorizedError("Користувача не знайдено або акаунт деактивовано")

    return user


def login_user(email: str, password: str) -> dict:
    """Перевірити lockout/статус/пароль, видати JWT + Refresh і повернути профіль."""
    # 1. Завантажуємо користувача й вирівнюємо час перевірки для невідомого email
    user = user_repo.find_user_by_email(email)
    if user is None:
        verify_password_dummy(password)
        raise UnauthorizedError("Невірний email або пароль")

    # 2. Перевіряємо активність акаунта (403) і тимчасове блокування lockout (429)
    if not user["is_active"]:
        raise ForbiddenError("Акаунт деактивовано. Зверніться до адміністратора")

    locked_until = user.get("locked_until")
    now_utc = datetime.now(UTC)
    if locked_until is not None and locked_until > now_utc:
        remaining_mins = max(
            1, math.ceil((locked_until - now_utc).total_seconds() / 60)
        )
        raise TooManyRequestsError(
            "Акаунт тимчасово заблоковано через серію невдалих спроб входу. "
            f"Спробуйте через {remaining_mins} хв."
        )

    # 3. Перевіряємо пароль (PBKDF2) і фіксуємо невдалу спробу або скидаємо лічильник
    if not verify_password(password, user["password_hash"]):
        user_repo.record_failed_login(user["id"], max_attempts=5, lock_minutes=15)
        raise UnauthorizedError("Невірний email або пароль")

    user_repo.reset_login_failures(user["id"])

    # 3a. Прозоро оновлюємо legacy-хеш (100k) до PBKDF2 600k після успішного входу
    if needs_rehash(user["password_hash"]):
        upgraded_hash = hash_password(password, enforce_min_length=False)
        user_repo.update_user_password_hash(user["id"], upgraded_hash)

    # 4. Зберігаємо новий Refresh-токен у БД, формуємо JWT і повертаємо профіль
    access_token = create_jwt_token(user["id"], user["email"], user["role"])
    raw_refresh, refresh_hash = create_refresh_token()
    user_repo.save_refresh_token(user["id"], refresh_hash, settings.refresh_ttl_seconds)

    public_user = user_repo.format_public_user(user)
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "user": public_user,
        "addresses": user_repo.load_user_addresses(user["id"]),
    }


def register_user(
    email: str,
    password: str,
    full_name: str | None = None,
    phone: str | None = None,
    *,
    last_name: str | None = None,
    first_name: str | None = None,
    middle_name: str | None = None,
) -> dict:
    """Зареєструвати нового покупця з роздільним ПІБ і видати JWT + Refresh."""
    # 1. Перевіряємо формат email, пароль і нормалізуємо роздільне ПІБ
    try:
        clean_email = validate_email_format(email)
        pw_hash = hash_password(password)
    except ValueError as err:
        raise StoreError(str(err)) from err

    ln, fn, mn, canonical_full = normalize_pib(
        last_name=last_name,
        first_name=first_name,
        middle_name=middle_name,
        full_name=full_name,
        default_first_name="Покупець",
    )

    # 2. Зберігаємо покупця та його перший Refresh-токен у PostgreSQL
    user = user_repo.create_user(
        clean_email,
        pw_hash,
        canonical_full,
        phone,
        last_name=ln,
        first_name=fn,
        middle_name=mn,
    )
    access_token = create_jwt_token(user["id"], user["email"], user["role"])
    raw_refresh, refresh_hash = create_refresh_token()
    user_repo.save_refresh_token(user["id"], refresh_hash, settings.refresh_ttl_seconds)

    # 3. Повертаємо токени і створений профіль
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "user": user,
        "addresses": [],
    }


def register_from_dto(req: RegisterRequest) -> dict:
    """Зареєструвати покупця безпосередньо з Pydantic DTO RegisterRequest."""
    return register_user(
        email=req.email,
        password=req.password,
        full_name=req.full_name,
        phone=req.phone,
        last_name=req.last_name,
        first_name=req.first_name,
        middle_name=req.middle_name,
    )


def refresh_session(refresh_token: str) -> dict:
    """Виконати атомарну ротацію Refresh-токена й видати нову пару JWT + Refresh."""
    # 1. Генеруємо новий Refresh-токен і проводимо атомарну ротацію в БД
    new_raw_refresh, new_refresh_hash = create_refresh_token()
    user = user_repo.rotate_refresh_token(
        hash_refresh_token(refresh_token),
        new_refresh_hash,
        settings.refresh_ttl_seconds,
    )

    # 2. Формуємо свіжий короткоживучий access-токен і повертаємо клієнту
    access_token = create_jwt_token(user["id"], user["email"], user["role"])
    return {
        "access_token": access_token,
        "refresh_token": new_raw_refresh,
        "user": user,
    }


def get_current_profile(user: dict) -> dict:
    """Повернути актуальний профіль поточного користувача разом із його адресами."""
    return {
        "user": user,
        "addresses": user_repo.load_user_addresses(user["id"]),
    }


def update_profile(user: dict, req: UpdateProfileRequest) -> dict:
    """Оновити ПІБ та телефон поточного автентифікованого користувача."""
    # 1. Зливаємо лише передані поля (model_fields_set) із поточним профілем
    fields = req.model_fields_set
    next_first = (
        req.first_name
        if "first_name" in fields and req.first_name is not None
        else user.get("first_name") or ""
    )
    next_last = (
        req.last_name
        if "last_name" in fields and req.last_name is not None
        else user.get("last_name") or ""
    )
    next_middle = (
        req.middle_name if "middle_name" in fields else user.get("middle_name")
    )
    next_phone = req.phone if "phone" in fields else user.get("phone")

    # 2. Нормалізуємо ПІБ і перевіряємо сумісну межу довжини під CHECK БД (<= 200)
    ln, fn, mn, canonical_full = normalize_pib(
        last_name=next_last,
        first_name=next_first,
        middle_name=next_middle,
        full_name=user.get("full_name"),
        default_first_name="Покупець",
    )
    if len(canonical_full) > 200:
        raise StoreError("Повне ПІБ не може перевищувати 200 символів", 422)

    # 3. Оновлюємо профіль у PostgreSQL та повертаємо актуальні дані з адресами
    updated = user_repo.update_user_profile(
        user["id"],
        full_name=canonical_full,
        last_name=ln,
        first_name=fn,
        middle_name=mn,
        phone=next_phone,
    )
    return {
        "user": updated,
        "addresses": user_repo.load_user_addresses(user["id"]),
    }


def change_password(user: dict, req: ChangePasswordRequest) -> dict:
    """Перевірити поточний пароль, оновити PBKDF2-хеш і записати подію в аудит."""
    # 1. Завантажуємо поточний password_hash активного користувача з БД
    auth_row = user_repo.find_user_auth_by_id(user["id"])
    if auth_row is None:
        raise UnauthorizedError("Користувача не знайдено або акаунт деактивовано")

    # 2. Верифікуємо поточний пароль у constant-time через PBKDF2
    if not verify_password(req.current_password, auth_row["password_hash"]):
        raise UnauthorizedError("Невірний поточний пароль")

    # 3. Хешуємо новий пароль і атомарно зберігаємо в БД разом з аудит-записом
    try:
        new_hash = hash_password(req.new_password)
    except ValueError as err:
        raise StoreError(str(err), 422) from err

    user_repo.update_user_password_with_audit(
        user["id"],
        new_hash,
        actor_role=auth_row.get("role"),
    )
    return {"ok": True}


def logout_user(
    refresh_token: str | None,
    authorization: str | None = None,
) -> dict:
    """Відкликати Refresh-токен у БД і JTI поточного access JWT при виході."""
    # 1. Відкликаємо Refresh-токен у таблиці refresh_tokens (якщо передано)
    revoked = False
    if refresh_token:
        revoked = user_repo.revoke_refresh_token(hash_refresh_token(refresh_token))

    # 2. Якщо передано Bearer access JWT — негайно відкликаємо його JTI до exp
    access_revoked = False
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
        try:
            payload = decode_jwt_token(token)
            jti = payload.get("jti")
            exp = payload.get("exp")
            if (
                isinstance(jti, str)
                and jti
                and isinstance(exp, (int, float))
                and not isinstance(exp, bool)
            ):
                revoke_jti(jti, int(exp))
                access_revoked = True
        except ValueError:
            pass

    return {
        "status": "logged_out",
        "refresh_revoked": revoked,
        "access_revoked": access_revoked,
    }


def list_addresses(user_id: int) -> dict:
    """Повернути збережені відділення та адреси доставки користувача."""
    return {"addresses": user_repo.load_user_addresses(user_id)}


def create_address(
    user_id: int,
    req: AddressRequest,
    user: dict | None = None,
) -> dict:
    """Зберегти нову структуровану адресу доставки й повернути оновлений список."""
    # 1. Нормалізуємо роздільне ПІБ і телефон отримувача (з fallback на профіль)
    fallback_full = (user or {}).get("full_name") or "Отримувач"
    ln, fn, mn, canonical_name = normalize_pib(
        last_name=req.recipient_last_name or (user or {}).get("last_name"),
        first_name=req.recipient_first_name or (user or {}).get("first_name"),
        middle_name=req.recipient_middle_name or (user or {}).get("middle_name"),
        full_name=req.recipient_name or fallback_full,
        default_first_name="Отримувач",
    )
    if (
        req.recipient_name
        and not req.recipient_last_name
        and not req.recipient_first_name
    ):
        ln, fn, mn, canonical_name = normalize_pib(
            full_name=req.recipient_name,
            default_first_name="Отримувач",
        )
    phone = (req.recipient_phone or (user or {}).get("phone") or "").strip()

    # 2. Зберігаємо структуровану адресу в PostgreSQL
    address = user_repo.add_user_address(
        user_id,
        req.carrier,
        req.city,
        req.branch_or_street,
        canonical_name,
        city_ref=req.city_ref,
        warehouse_ref=req.warehouse_ref,
        street_ref=req.street_ref,
        building=req.building,
        apartment=req.apartment,
        recipient_last_name=ln,
        recipient_first_name=fn,
        recipient_middle_name=mn,
        recipient_phone=phone,
        is_default=req.is_default,
    )

    # 3. Повертаємо створену адресу та повний актуальний список
    return {
        "address": address,
        "addresses": user_repo.load_user_addresses(user_id),
    }


def delete_address(user_id: int, address_id: int) -> dict:
    """Видалити збережену адресу поточного покупця й повернути оновлений список."""
    # 1. Видаляємо адресу з перевіркою власника (IDOR)
    user_repo.delete_user_address(user_id, address_id)

    # 2. Повертаємо ID видаленого запису та актуальний перелік адрес
    return {
        "deleted_id": address_id,
        "addresses": user_repo.load_user_addresses(user_id),
    }


def mark_default_address(user_id: int, address_id: int) -> dict:
    """Призначити збережену адресу основною для поточного покупця."""
    # 1. Оновлюємо основну адресу з перевіркою IDOR
    address = user_repo.set_default_user_address(user_id, address_id)

    # 2. Повертаємо оновлену адресу й весь список адрес
    return {
        "address": address,
        "addresses": user_repo.load_user_addresses(user_id),
    }
