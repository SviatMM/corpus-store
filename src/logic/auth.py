"""Чисті функції профілю (роздільне ПІБ, email) і реекспорт криптографії."""

from core.security import (
    JWT_SECRET,
    JWT_TTL_SECONDS,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    REFRESH_TTL_SECONDS,
    create_jwt_token,
    create_refresh_token,
    decode_jwt_token,
    hash_password,
    hash_refresh_token,
    verify_password,
    verify_password_dummy,
)


def validate_email_format(email: str) -> str:
    """Перевірити базовий синтаксис email (@ і крапка в домені) та нормалізувати."""
    # 1. Нормалізуємо пробіли й регістр електронної пошти
    clean = (email or "").strip().lower()
    if not clean or any(ch.isspace() for ch in clean) or clean.count("@") != 1:
        raise ValueError("Некоректний формат електронної пошти")

    # 2. Перевіряємо непорожню локальну частину та домен із крапкою
    local, domain = clean.split("@", 1)
    if (
        not local
        or not domain
        or "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
        or ".." in domain
    ):
        raise ValueError("Некоректний формат електронної пошти")

    # 3. Повертаємо нормалізований email
    return clean


def normalize_pib(
    last_name: str | None = None,
    first_name: str | None = None,
    middle_name: str | None = None,
    full_name: str | None = None,
    default_first_name: str = "Покупець",
) -> tuple[str, str, str | None, str]:
    """Нормалізувати роздільне ПІБ (прізвище, ім'я, по батькові) і повне ім'я."""
    # 1. Очищуємо передані компоненти ПІБ від зайвих пробілів
    ln = (last_name or "").strip()
    fn = (first_name or "").strip()
    mn = (middle_name or "").strip() or None
    raw_full = (full_name or "").strip()

    # 2. Якщо передано лише full_name — розкладаємо його на Прізвище / Ім'я / По бат.
    if not ln and not fn and raw_full:
        parts = raw_full.split()
        if len(parts) == 1:
            fn = parts[0]
        elif len(parts) == 2:
            ln, fn = parts[0], parts[1]
        else:
            ln, fn = parts[0], parts[1]
            mn = " ".join(parts[2:])

    # 3. Підставляємо безпечне ім'я за замовчуванням, якщо всі поля порожні
    if not ln and not fn:
        fn = default_first_name

    # 4. Формуємо єдине повне ім'я для сумісності зі старими полями
    canonical_full = " ".join(part for part in (ln, fn, mn) if part)
    return ln, fn, mn, canonical_full


__all__ = [
    "JWT_SECRET",
    "JWT_TTL_SECONDS",
    "MAX_PASSWORD_LENGTH",
    "MIN_PASSWORD_LENGTH",
    "REFRESH_TTL_SECONDS",
    "create_jwt_token",
    "create_refresh_token",
    "decode_jwt_token",
    "hash_password",
    "hash_refresh_token",
    "normalize_pib",
    "validate_email_format",
    "verify_password",
    "verify_password_dummy",
]
