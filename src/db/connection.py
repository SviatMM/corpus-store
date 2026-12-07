"""Підключення до PostgreSQL 18, перевірка здоров'я, гроші й outbox_events."""

import json
import logging
import time
import uuid
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row

from core.config import settings

sql_logger = logging.getLogger("corpus.sql")


class TracingCursor(psycopg.Cursor):
    """Курсор psycopg із безпечним логуванням SQL і тривалості (без PII-параметрів)."""

    def execute(self, query, params=None, *, prepare=None, binary=False):
        """Виконати SQL-запит і записати в лог шаблон запиту та час у мс."""
        # 1. Заміряємо час виконання запиту в PostgreSQL
        started = time.perf_counter()
        result = super().execute(query, params, prepare=prepare, binary=binary)
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        # 2. Стискаємо SQL в один рядок без переданих значень параметрів (безпечно)
        sql_text = " ".join(str(query).split())
        if len(sql_text) > 180:
            sql_text = f"{sql_text[:177]}..."
        sql_logger.info("[SQL] %.1fms | %s", elapsed_ms, sql_text)
        return result


def get_connection():
    """Відкрити з'єднання з PostgreSQL, яке повертає рядки як словники dict."""
    if settings.log_sql:
        return psycopg.connect(
            settings.database_url,
            row_factory=dict_row,
            cursor_factory=TracingCursor,
        )
    return psycopg.connect(settings.database_url, row_factory=dict_row)


def check_db_connection() -> bool:
    """Перевірити живий зв'язок із PostgreSQL через легкий запит SELECT 1."""
    # 1. Відкриваємо коротке з'єднання й виконуємо SELECT 1
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        row = cur.fetchone()

    # 2. Повертаємо підтвердження доступності бази даних
    return bool(row and row.get("ok") == 1)


def escape_ilike(term: str) -> str:
    """Екранувати спецсимволи LIKE (\\, %, _) для безпечного пошуку ILIKE."""
    # 1. Послідовно екрануємо зворотний слеш, відсоток і підкреслення
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def money_float(val: Decimal | int | float) -> float:
    """Перевести Decimal у число з 2 знаками після коми для чистої відповіді JSON."""
    return float(Decimal(str(val)).quantize(Decimal("0.01")))


def write_outbox(
    cur,
    aggregate_type: str,
    aggregate_id: int,
    event_type: str,
    payload: dict,
) -> str:
    """Записати доменну подію в outbox_events у межах поточної ACID-транзакції."""
    # 1. Генеруємо унікальний UUID події для патерну Transactional Outbox
    event_id = str(uuid.uuid4())

    # 2. Зберігаємо подію зі статусом pending у тій самій транзакції
    cur.execute(
        """
        INSERT INTO outbox_events (
            id, aggregate_type, aggregate_id, event_type, payload_json, status
        )
        VALUES (%s, %s, %s, %s, %s::jsonb, 'pending')
        """,
        (
            event_id,
            aggregate_type,
            aggregate_id,
            event_type,
            json.dumps(payload, ensure_ascii=False),
        ),
    )

    # 3. Повертаємо ідентифікатор створеної події
    return event_id
