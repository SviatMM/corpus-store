"""Структуроване логування CORPUS TERRAE, фільтр /health і формат pretty|json."""

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

from core.request_context import get_current_request_id

SLOW_SQL_THRESHOLD_MS = 50.0


class HealthCheckAccessFilter(logging.Filter):
    """Придушити шумні 200-відповіді /api/v1/health у логері uvicorn.access."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Повернути False для успішних (200) перевірок /api/v1/health."""
        # 1. Перевіряємо структурований кортеж args uvicorn.access
        args = record.args
        if isinstance(args, tuple) and len(args) >= 5:
            path_part = str(args[2])
            try:
                status_code = int(str(args[4]))
            except (TypeError, ValueError):
                status_code = 0
            path_only = path_part.split("?", 1)[0]
            return not (path_only == "/api/v1/health" and status_code == 200)

        # 2. Fallback для текстового повідомлення LogRecord
        message = record.getMessage()
        is_ok_health = "/api/v1/health" in message and (
            '" 200' in message or "-> 200" in message or " 200 OK" in message
        )
        return not is_ok_health


class PrettyStoreFormatter(logging.Formatter):
    """Читабельний консольний форматер логів CORPUS TERRAE для локальної розробки."""

    def __init__(self) -> None:
        super().__init__(
            fmt="%(asctime)s %(levelname)s %(message)s",
            datefmt="%H:%M:%S",
        )


class JsonStoreFormatter(logging.Formatter):
    """JSON-форматер логів CORPUS TERRAE для продакшн-агрегаторів (Loki/ELK)."""

    def format(self, record: logging.LogRecord) -> str:
        """Серіалізувати запис логу в один валідний JSON-рядок без PII."""
        # 1. Формуємо базові поля трасування та ідентифікації сервісу
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "service": "corpus_store",
            "request_id": getattr(
                record, "request_id", get_current_request_id() or "-"
            ),
            "message": record.getMessage(),
        }

        # 2. Додаємо структуровані метрики HTTP/SQL, якщо вони передані в extra
        for key in (
            "method",
            "path",
            "status_code",
            "elapsed_ms",
            "sql_count",
            "sql_total_ms",
        ):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def install_health_check_filter() -> None:
    """Ідемпотентно підключити HealthCheckAccessFilter до uvicorn.access."""
    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HealthCheckAccessFilter) for f in access_logger.filters):
        access_logger.addFilter(HealthCheckAccessFilter())


def configure_store_logging(
    *,
    log_format: str | None = None,
    level: int = logging.INFO,
) -> None:
    """Налаштувати форматер (pretty|json) і фільтр /api/v1/health для CORPUS STORE."""
    # 1. Обираємо форматер за параметром або змінною LOG_FORMAT
    raw_fmt = (
        log_format if log_format is not None else os.getenv("LOG_FORMAT", "pretty")
    )
    fmt_mode = raw_fmt.strip().lower()
    formatter: logging.Formatter = (
        JsonStoreFormatter() if fmt_mode == "json" else PrettyStoreFormatter()
    )

    # 2. Конфігуруємо кореневий логер без дублювання StreamHandler
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        root.addHandler(handler)
    else:
        for existing in root.handlers:
            if type(existing) is logging.StreamHandler:
                existing.setFormatter(formatter)
    root.setLevel(level)

    # 3. Відключаємо шумні 200-логи healthcheck у uvicorn.access
    install_health_check_filter()
