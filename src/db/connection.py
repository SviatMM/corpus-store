"""Пул підключень PostgreSQL 18 (psycopg_pool + LifoQueue), гроші й outbox."""

import atexit
import json
import logging
import os
import queue
import re
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from decimal import Decimal
from typing import Any

import psycopg
from psycopg import sql as psycopg_sql
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row

from core import config as app_config
from core.logging_setup import SLOW_SQL_THRESHOLD_MS
from core.request_context import record_sql_metric

try:
    from psycopg_pool import ConnectionPool as _PsycopgConnectionPool
except ImportError:  # pragma: no cover - fallback для неперезібраних контейнерів
    _PsycopgConnectionPool = None  # type: ignore[assignment,misc]

sql_logger = logging.getLogger("corpus.sql")

_DB_SESSION_OPTIONS = "-c lock_timeout=5000 -c statement_timeout=15000"
_POOL_MIN_SIZE = 2
_POOL_MAX_SIZE = 20
_VERCEL_POOL_MIN_SIZE = 0
_VERCEL_POOL_MAX_SIZE = 4
_POOL_TIMEOUT_SECONDS = 15.0

_POOL_LOCK = threading.Lock()
_POOL: Any = None
_POOL_KEY: tuple[str, bool, bool, str | None, int, int] | None = None

_DB_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_SQL_LITERAL_RE = re.compile(r"Literal\([^)]*\)")
_SQL_PASSWORD_RE = re.compile(r"(?i)(\bPASSWORD\s+)'(?:''|[^'])*'")


def _redact_composed(node: Any) -> Any:
    """Замінити вузли psycopg.sql.Literal на безпечний маркер [REDACTED]."""
    if isinstance(node, psycopg_sql.Literal):
        return psycopg_sql.SQL("[REDACTED]")
    if isinstance(node, psycopg_sql.Composed):
        return psycopg_sql.Composed([_redact_composed(part) for part in node])
    return node


def _sanitize_sql_for_log(query: Any) -> str:
    """Нормалізувати SQL і замаскувати Literal/PASSWORD перед записом у лог."""
    if isinstance(query, bytes):
        raw_str = query.decode("utf-8", errors="replace")
    else:
        raw_str = str(_redact_composed(query))
    compact = " ".join(raw_str.split())
    redacted = _SQL_LITERAL_RE.sub("Literal([REDACTED])", compact)
    redacted = _SQL_PASSWORD_RE.sub(r"\1'[REDACTED]'", redacted)
    if len(redacted) > 180:
        return f"{redacted[:177]}..."
    return redacted


class TracingCursor(psycopg.Cursor[Any]):
    """Курсор psycopg із SQL-метриками запиту, slow-SQL алертами й безпечним логом."""

    def execute(self, query, params=None, *, prepare=None, binary=False):
        """Виконати SQL-запит, оновити метрики й залогувати повільний або dev-запит."""
        # 1. Заміряємо час виконання запиту в PostgreSQL і оновлюємо ContextVar
        started = time.perf_counter()
        result = super().execute(query, params, prepare=prepare, binary=binary)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        req_id, _, _, is_health = record_sql_metric(elapsed_ms)

        # 2. Логуємо повільні запити (> 50ms) завжди, а звичайні — при LOG_SQL=1
        is_slow = elapsed_ms >= SLOW_SQL_THRESHOLD_MS
        if is_slow or (app_config.settings.log_sql and not is_health):
            sql_text = _sanitize_sql_for_log(query)
            if is_slow:
                sql_logger.warning(
                    "[SLOW SQL] [req=%s] %.1fms | %s",
                    req_id,
                    elapsed_ms,
                    sql_text,
                    extra={"request_id": req_id, "elapsed_ms": round(elapsed_ms, 2)},
                )
            else:
                sql_logger.info(
                    "[SQL] [req=%s] %.1fms | %s",
                    req_id,
                    elapsed_ms,
                    sql_text,
                    extra={"request_id": req_id, "elapsed_ms": round(elapsed_ms, 2)},
                )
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


def is_transaction_pooler(conninfo: str) -> bool:
    """Визначити, чи підключення йде через Supavisor / PgBouncer Transaction Mode."""
    # 1. Явний прапорець середовища має найвищий пріоритет
    if os.getenv("DB_TRANSACTION_POOLER", "").strip() == "1":
        return True

    # 2. Розпізнаємо порт Supavisor :6543 або домен pooler.supabase.com у DSN
    lowered = conninfo.lower()
    return ":6543" in lowered or "pooler.supabase.com" in lowered


def _resolve_db_schema() -> str | None:
    """Зчитати й провалідувати опційну схему PostgreSQL із DB_SCHEMA."""
    raw = os.getenv("DB_SCHEMA", "").strip()
    if not raw:
        return None
    if not _DB_SCHEMA_RE.fullmatch(raw):
        raise ValueError(
            "Некоректне значення DB_SCHEMA: дозволено лише [a-z_][a-z0-9_]*"
        )
    return raw


def _resolve_pool_sizes() -> tuple[int, int]:
    """Визначити (min_size, max_size) пулу з урахуванням Vercel та env-перевизначень."""
    # 1. На Vercel обираємо ощадні дефолти (0..4), локально у Docker — 2..20
    is_vercel = os.getenv("VERCEL", "").strip() == "1"
    default_min = _VERCEL_POOL_MIN_SIZE if is_vercel else _POOL_MIN_SIZE
    default_max = _VERCEL_POOL_MAX_SIZE if is_vercel else _POOL_MAX_SIZE

    # 2. Дозволяємо точкове перевизначення через DB_POOL_MIN_SIZE / DB_POOL_MAX_SIZE
    raw_min = os.getenv("DB_POOL_MIN_SIZE", "").strip()
    raw_max = os.getenv("DB_POOL_MAX_SIZE", "").strip()
    min_size = max(0, int(raw_min)) if raw_min else default_min
    max_size = max(1, int(raw_max)) if raw_max else default_max
    if min_size > max_size:
        min_size = max_size
    return min_size, max_size


def _build_conn_kwargs(conninfo: str | None = None) -> dict[str, Any]:
    """Сформувати параметри з'єднання psycopg (таймаути, TracingCursor, Supavisor)."""
    # 1. Визначаємо цільовий рядок підключення та базові параметри курсора
    target_dsn = app_config.settings.database_url if conninfo is None else conninfo
    kwargs: dict[str, Any] = {
        "row_factory": dict_row,
        "cursor_factory": TracingCursor,
    }

    # 2. У режимі Supavisor вимикаємо prepared statements і прибираємо startup options
    if is_transaction_pooler(target_dsn):
        kwargs["prepare_threshold"] = None
        return kwargs

    # 3. Для прямого PostgreSQL / Docker зберігаємо startup-таймаути та опційну схему
    options = _DB_SESSION_OPTIONS
    schema = _resolve_db_schema()
    if schema is not None:
        options = f"{options} -c search_path={schema},public"
    kwargs["options"] = options
    return kwargs


def _create_pool(conninfo: str, kwargs: dict[str, Any]) -> Any:
    """Створити psycopg_pool.ConnectionPool або резервний _LifoConnectionPool."""
    min_size, max_size = _resolve_pool_sizes()

    # 1. Використовуємо офіційний psycopg_pool, якщо він встановлений у середовищі
    if _PsycopgConnectionPool is not None:
        return _PsycopgConnectionPool(
            conninfo=conninfo,
            min_size=min_size,
            max_size=max_size,
            timeout=_POOL_TIMEOUT_SECONDS,
            kwargs=kwargs,
            open=True,
        )

    # 2. Fallback для локальних контейнерів, запущених через --no-build
    return _LifoConnectionPool(
        conninfo,
        kwargs=kwargs,
        max_size=max_size,
        timeout=_POOL_TIMEOUT_SECONDS,
    )


def _get_pool() -> Any:
    """Повернути singleton-пул підключень PostgreSQL із потокобезпечним створенням."""
    global _POOL, _POOL_KEY
    dsn = app_config.settings.database_url
    pooled = is_transaction_pooler(dsn)
    schema = _resolve_db_schema()
    min_size, max_size = _resolve_pool_sizes()
    current_key = (dsn, app_config.settings.log_sql, pooled, schema, min_size, max_size)
    if _POOL is not None and current_key == _POOL_KEY:
        return _POOL

    with _POOL_LOCK:
        if _POOL is not None and current_key == _POOL_KEY:
            return _POOL
        if _POOL is not None:
            _POOL.close()
        _POOL = _create_pool(dsn, _build_conn_kwargs(dsn))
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


@contextmanager
def _connection_with_schema(
    pool_cm: AbstractContextManager[Any],
    schema: str,
) -> Iterator[Any]:
    """Виставити безпечний search_path для Supavisor Transaction Mode."""
    # 1. Будуємо параметризований ідентифікатор схеми без інтерполяції рядків
    stmt = psycopg_sql.SQL("SET search_path TO {}, public").format(
        psycopg_sql.Identifier(schema)
    )
    with pool_cm as conn:
        conn.execute(stmt)
        yield conn


def get_connection() -> AbstractContextManager[Any]:
    """Отримати з'єднання з PostgreSQL із singleton-пулу (dict_row і таймаути)."""
    # 1. За замовчуванням повертаємо контекстний менеджер пулу напряму (0 overhead)
    pool_cm = _get_pool().connection()
    schema = _resolve_db_schema()
    if schema is not None and is_transaction_pooler(app_config.settings.database_url):
        return _connection_with_schema(pool_cm, schema)
    return pool_cm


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
