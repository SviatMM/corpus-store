"""Контекст поточного HTTP-запиту (X-Request-ID та IP-адреса) через ContextVar."""

import re
import uuid
from contextvars import ContextVar, Token

_REQUEST_ID_VAR: ContextVar[str | None] = ContextVar("corpus_request_id", default=None)
_CLIENT_IP_VAR: ContextVar[str | None] = ContextVar("corpus_client_ip", default=None)
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def sanitize_request_id(raw_value: str | None) -> str:
    """Валідувати вхідний X-Request-ID або згенерувати новий 16-символьний hex ID."""
    # 1. Очищуємо переданий заголовок і приймаємо лише безпечні ASCII-символи (1..64)
    if raw_value:
        clean = raw_value.strip()
        if _SAFE_REQUEST_ID_RE.match(clean):
            return clean

    # 2. Якщо заголовок відсутній або містить підозрілі символи — генеруємо новий ID
    return uuid.uuid4().hex[:16]


def set_request_context(
    request_id: str,
    client_ip: str | None = None,
) -> tuple[Token[str | None], Token[str | None]]:
    """Зберегти X-Request-ID та IP-адресу клієнта у контексті поточного запиту."""
    # 1. Нормалізуємо IP-адресу до ліміту 64 символи (CHECK у таблиці audit_logs)
    clean_ip = (client_ip or "").strip()[:64] or None
    req_token = _REQUEST_ID_VAR.set(request_id)
    ip_token = _CLIENT_IP_VAR.set(clean_ip)
    return req_token, ip_token


def reset_request_context(tokens: tuple[Token[str | None], Token[str | None]]) -> None:
    """Відновити попередній стан контексту після завершення обробки HTTP-запиту."""
    # 1. Скидаємо обидві ContextVar-змінні у блоці finally middleware
    req_token, ip_token = tokens
    _REQUEST_ID_VAR.reset(req_token)
    _CLIENT_IP_VAR.reset(ip_token)


def get_current_request_id() -> str | None:
    """Отримати X-Request-ID поточного HTTP-запиту або None поза HTTP-контекстом."""
    return _REQUEST_ID_VAR.get()


def get_current_client_ip() -> str | None:
    """Отримати IP-адресу клієнта поточного HTTP-запиту або None."""
    return _CLIENT_IP_VAR.get()
