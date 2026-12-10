"""Пул підключень PostgreSQL 18 (psycopg_pool + LifoQueue), гроші й outbox."""

import atexit
import json
import logging
import queue
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row

from core import config as app_config

try:
    from psycopg_pool import ConnectionPool as _PsycopgConnectionPool
except ImportError:  # pragma: no cover - fallback для неперезібраних контейнерів
    _PsycopgConnectionPool = None  # type: ignore[assignment,misc]

sql_logger = logging.getLogger("corpus.sql")

_DB_SESSION_OPTIONS = "-c lock_timeout=5000 -c statement_timeout=15000"
_POOL_MIN_SIZE = 2
_POOL_MAX_SIZE = 20
_POOL_TIMEOUT_SECONDS = 15.0

_POOL_LOCK = threading.Lock()
_POOL: Any = None
_POOL_KEY: tuple[str, bool] | None = None


class TracingCursor(psycopg.Cursor[Any]):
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


class _LifoConnectionPool:
    """Потокобезпечний резервний пул з'єднань на queue.LifoQueue без psycopg_pool."""

    def __init__(
        self,
        conninfo: str,
        *,
        kwargs: dict[str, Any],
        max_size: int = _POOL_MAX_SIZE,
        timeout: float = _POOL_TIMEOUT_SECONDS,
    ) -> None:
        """Ініціалізувати резервний пул з обмеженням max_size та таймаутом видачі."""
        self._conninfo = conninfo
        self._kwargs = dict(kwargs)
        self._max_size = max_size
        self._timeout = timeout
        self._idle: queue.LifoQueue[psycopg.Connection[Any]] = queue.LifoQueue(
            maxsize=max_size
        )
        self._slots = threading.BoundedSemaphore(max_size)
        self._closed = False

    def _open_connection(self) -> psycopg.Connection[Any]:
        """Створити нове з'єднання psycopg із таймаутами сесії та dict_row."""
        return psycopg.connect(self._conninfo, **self._kwargs)

    @staticmethod
    def _is_reusable(conn: psycopg.Connection[Any]) -> bool:
        """Перевірити, чи придатне з'єднання для повторного повернення в пул."""
        return (
            not conn.closed
            and not conn.broken
            and conn.info.transaction_status == TransactionStatus.IDLE
        )

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection[Any]]:
        """Видати живе з'єднання, зафіксувати або відкотити транзакцію й повернути."""
        # 1. Резервуємо слот пулу в межах max_size із захистом від виснаження
        if self._closed:
            raise RuntimeError("Пул підключень до PostgreSQL уже закрито")
        acquired = self._slots.acquire(timeout=self._timeout)
        if not acquired:
            raise TimeoutError("Перевищено час очікування з'єднання з пулу PostgreSQL")

        conn: psycopg.Connection[Any] | None = None
        try:
            # 2. Беремо здорове простоююче з'єднання з LifoQueue або відкриваємо нове
            while True:
                try:
                    candidate = self._idle.get_nowait()
                except queue.Empty:
                    conn = self._open_connection()
                    break
                if self._is_reusable(candidate):
                    conn = candidate
                    break
                if not candidate.closed:
                    candidate.close()

            # 3. Передаємо з'єднання викликачу та фіксуємо або відкочуємо TX
            try:
                yield conn
                if (
                    not conn.closed
                    and conn.info.transaction_status == TransactionStatus.INTRANS
                ):
                    conn.commit()
            except BaseException:
                if not conn.closed:
                    try:
                        conn.rollback()
                    except psycopg.Error:
                        conn.close()
                raise
        finally:
            # 4. Повертаємо здорове з'єднання в LifoQueue або закриваємо його
            if conn is not None:
                if not self._closed and self._is_reusable(conn):
                    try:
                        self._idle.put_nowait(conn)
                    except queue.Full:
                        conn.close()
                elif not conn.closed:
                    conn.close()
            self._slots.release()

    def close(self) -> None:
        """Закрити всі простоюючі з'єднання в резервному пулі."""
        self._closed = True
        while True:
            try:
                conn = self._idle.get_nowait()
            except queue.Empty:
                break
            if not conn.closed:
                conn.close()


def _build_conn_kwargs() -> dict[str, Any]:
    """Сформувати параметри з'єднання psycopg із lock_timeout і statement_timeout."""
    # 1. Завжди задаємо dict_row та жорсткі таймаути проти завислих блокувань
    kwargs: dict[str, Any] = {
        "row_factory": dict_row,
        "options": _DB_SESSION_OPTIONS,
    }
    if app_config.settings.log_sql:
        kwargs["cursor_factory"] = TracingCursor
    return kwargs


def _create_pool(conninfo: str, kwargs: dict[str, Any]) -> Any:
    """Створити psycopg_pool.ConnectionPool або резервний _LifoConnectionPool."""
    # 1. Використовуємо офіційний psycopg_pool, якщо він встановлений у середовищі
    if _PsycopgConnectionPool is not None:
        return _PsycopgConnectionPool(
            conninfo=conninfo,
            min_size=_POOL_MIN_SIZE,
            max_size=_POOL_MAX_SIZE,
            timeout=_POOL_TIMEOUT_SECONDS,
            kwargs=kwargs,
            open=True,
        )

    # 2. Fallback для локальних контейнерів, запущених через --no-build
    return _LifoConnectionPool(
        conninfo,
        kwargs=kwargs,
        max_size=_POOL_MAX_SIZE,
        timeout=_POOL_TIMEOUT_SECONDS,
    )


def _get_pool() -> Any:
    """Повернути singleton-пул підключень PostgreSQL із потокобезпечним створенням."""
    global _POOL, _POOL_KEY
    current_key = (app_config.settings.database_url, app_config.settings.log_sql)
    if _POOL is not None and current_key == _POOL_KEY:
        return _POOL

    with _POOL_LOCK:
        if _POOL is not None and current_key == _POOL_KEY:
            return _POOL
        if _POOL is not None:
            _POOL.close()
        _POOL = _create_pool(app_config.settings.database_url, _build_conn_kwargs())
        _POOL_KEY = current_key
        return _POOL


def close_db_pool() -> None:
    """Коректно закрити singleton-пул з'єднань PostgreSQL при зупинці застосунку."""
    global _POOL, _POOL_KEY
    with _POOL_LOCK:
        pool = _POOL
        _POOL = None
        _POOL_KEY = None
    if pool is not None:
        pool.close()


atexit.register(close_db_pool)


def get_connection() -> AbstractContextManager[Any]:
    """Отримати з'єднання з PostgreSQL із singleton-пулу (dict_row і таймаути)."""
    return _get_pool().connection()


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
