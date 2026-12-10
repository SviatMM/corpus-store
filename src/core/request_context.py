"""Контекст поточного HTTP-запиту (X-Request-ID, IP, SQL-метрики) через ContextVar."""

import re
import threading
import uuid
from contextvars import ContextVar, Token


class _SqlMetricsBox:
    """Потокобезпечний акумулятор SQL-запитів для поточного HTTP-запиту."""

    __slots__ = ("_lock", "count", "total_ms", "is_health")

    def __init__(self, *, is_health: bool = False) -> None:
        self._lock = threading.Lock()
        self.count = 0
        self.total_ms = 0.0
        self.is_health = is_health

    def record(self, elapsed_ms: float) -> tuple[int, float]:
        """Зафіксувати тривалість одного SQL-запиту та повернути поточний підсумок."""
        with self._lock:
            self.count += 1
            self.total_ms += elapsed_ms
            return self.count, self.total_ms

    def snapshot(self) -> tuple[int, float]:
        """Повернути (кількість запитів, сумарний час у мс) для поточного запиту."""
        with self._lock:
            return self.count, self.total_ms


_REQUEST_ID_VAR: ContextVar[str | None] = ContextVar("corpus_request_id", default=None)
_CLIENT_IP_VAR: ContextVar[str | None] = ContextVar("corpus_client_ip", default=None)
_SQL_METRICS_VAR: ContextVar[_SqlMetricsBox | None] = ContextVar(
    "corpus_sql_metrics", default=None
)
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
    *,
    is_health: bool = False,
) -> tuple[Token[str | None], Token[str | None], Token[_SqlMetricsBox | None]]:
    """Зберегти X-Request-ID, IP та SQL-метрики у контексті поточного запиту."""
    # 1. Нормалізуємо IP-адресу до ліміту 64 символи (CHECK у таблиці audit_logs)
    clean_ip = (client_ip or "").strip()[:64] or None
    req_token = _REQUEST_ID_VAR.set(request_id)
    ip_token = _CLIENT_IP_VAR.set(clean_ip)
    metrics_token = _SQL_METRICS_VAR.set(_SqlMetricsBox(is_health=is_health))
    return req_token, ip_token, metrics_token


def reset_request_context(
    tokens: tuple[Token[str | None], Token[str | None], Token[_SqlMetricsBox | None]],
) -> None:
    """Відновити попередній стан контексту після завершення обробки HTTP-запиту."""
    # 1. Скидаємо всі ContextVar-змінні у блоці finally middleware
    req_token, ip_token, metrics_token = tokens
    _REQUEST_ID_VAR.reset(req_token)
    _CLIENT_IP_VAR.reset(ip_token)
    _SQL_METRICS_VAR.reset(metrics_token)


def record_sql_metric(elapsed_ms: float) -> tuple[str, int, float, bool]:
    """Оновити SQL-метрики поточного запиту й повернути (req_id, count, ms, health)."""
    req_id = _REQUEST_ID_VAR.get() or "-"
    box = _SQL_METRICS_VAR.get()
    if box is None:
        return req_id, 0, 0.0, False
    count, total_ms = box.record(elapsed_ms)
    return req_id, count, total_ms, box.is_health


def get_sql_metrics() -> tuple[int, float]:
    """Отримати (sql_count, sql_total_ms) для поточного HTTP-запиту."""
    box = _SQL_METRICS_VAR.get()
    return box.snapshot() if box is not None else (0, 0.0)


def get_current_request_id() -> str | None:
    """Отримати X-Request-ID поточного HTTP-запиту або None поза HTTP-контекстом."""
    return _REQUEST_ID_VAR.get()


def get_current_client_ip() -> str | None:
    """Отримати IP-адресу клієнта поточного HTTP-запиту або None."""
    return _CLIENT_IP_VAR.get()
