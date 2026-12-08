# Агент #3 — Конкурентність, `asyncio`, Пули БД і Deadlock-free Блокування

> **Лінза:** `B + D + E` (*Python Concurrency with asyncio* Fowler, *Learning/Programming Python* Lutz 80/20, *Python Network Programming*, *SQLNotesForProfessionals*, PostgreSQL 18 Docs, psycopg3 Pool Docs, Python 3.12 `asyncio` & FastAPI Docs).
> **Зона аудиту:** `src/db/`, `src/api.py`, `src/routers/webhooks.py`, `src/repositories/order_repo.py`, `src/repositories/supply_repo.py`, `src/services/bank_client.py`, `src/services/order_service.py`, `bank_service/src/db.py`, `bank_service/src/service.py`, `bank_service/src/bank_api.py`.

---

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **Кооперативна багатозадачність і правило `def` vs `async def` у FastAPI** (*Fowler, Ch. 1–2; FastAPI Concurrency Docs*): `asyncio` працює в одному потоці (single-threaded Event Loop) і перемикає задачі тільки на `await`. Якщо в `async def`-роуті або `lifespan` викликати синхронний драйвер БД (`psycopg.connect`), `urllib.request` чи `time.sleep()`, Event Loop **замерзає для всіх клієнтів**. Поки I/O синхронний — роут мусить бути звичайним `def` (FastAPI/AnyIO винесе його в threadpool), або блокуючий виклик треба явно виносити через `await run_in_threadpool(...)` / `await asyncio.to_thread(...)`.
2. **Threadpool не гумовий — блокування потоків створює Threadpool Starvation** (*Fowler, Ch. 7; FastAPI/AnyIO*): Дефолтний пул потоків AnyIO у FastAPI — **40 потоків**. Якщо синхронний роут робить зовнішній HTTP-запит із ретраями та `time.sleep()` на 25 секунд, 40 одночасних клієнтів повністю «покладуть» сервіс, включно з `/api/v1/health`. Повільний мережевий I/O (вебхуки, листи) не має жити в критичному шляху HTTP-відповіді.
3. **Structured Concurrency у Python 3.12 (`TaskGroup`, `asyncio.timeout`, `Semaphore`)** (*Python 3.12 `asyncio` Docs; Fowler*): Замість `asyncio.gather()`, який залишає «сирітські» фонові задачі при падінні однієї з них, використовуй `asyncio.TaskGroup` — він гарантує скасування всіх дочірніх задач при помилці. Для обмеження паралелізму (backpressure) до зовнішніх API (Нова Пошта, банк) завжди став `asyncio.Semaphore(N)` і явний `asyncio.timeout(...)`.
4. **Connection Pooling замість Connection-per-Request** (*psycopg3 Pool Docs; SQLNotesForProfessionals*): Відкриття нового з'єднання PostgreSQL (`psycopg.connect()`) на кожен запит — це TCP handshake + автентифікація + `fork()` нового backend-процесу в Postgres (~5–15 мс на запит і швидке вичерпання `max_connections`). У продакшені потрібен пул (`psycopg_pool.ConnectionPool` або `AsyncConnectionPool`), відкритий і коректно закритий у `lifespan` FastAPI, із явними `min_size`, `max_size` і `timeout`.
5. **Детермінований порядок блокувань (`ORDER BY ... FOR UPDATE`) — головна зброя проти Deadlock** (*PostgreSQL 18 Docs, 13.3 Explicit Locking; SQLNotes*): Deadlock (`SQLSTATE 40P01`) виникає, коли транзакція A тримає рядок 1 і чекає рядок 2, а транзакція B тримає рядок 2 і чекає рядок 1. Єдиний надійний захист у БД — завжди блокувати множину рядків одним запитом у строго канонічному порядку (`ORDER BY id` або `ORDER BY location_id, variant_id`).
6. **`SKIP LOCKED` для черг і фонових воркерів, `FOR NO KEY UPDATE` для зменшення конкуренції** (*PostgreSQL 18 Docs, 13.3*): `FOR UPDATE SKIP LOCKED` дозволяє кільком воркерам розбирати `outbox_events` або прострочені резерви паралельно без взаємного очікування (обов'язково з `LIMIT`!). А коли оновлюються лише неключові колонки (`status`, `balance`), `FOR NO KEY UPDATE` не блокує `FOR KEY SHARE`-перевірки зовнішніх ключів у дочірніх таблицях.
7. **Ніколи не тримай відкриту транзакцію БД під час мережевого I/O та обмежуй таймаути на обох рівнях** (*PostgreSQL 18 Docs; Python Network Programming*): Блокування рядка живе до `COMMIT`/`ROLLBACK`. Будь-який HTTP-виклик (створення інвойсу, рефанд, вебхук) виконуй **поза** транзакцією. Обов'язково задавай `lock_timeout`, `statement_timeout`, `idle_in_transaction_session_timeout` у PostgreSQL і роздільні `connect`/`read` таймаути + keep-alive у HTTP-клієнті (`httpx`).
8. **GIL, процеси та пам'ять у Python 3.12 (80/20 з Lutz)** (*Learning/Programming Python, Lutz*): GIL (Global Interpreter Lock) серіалізує виконання Python-байткоду в одному процесі, але звільняється під час C-level I/O (сокети, `psycopg`, `zlib`, `hashlib`). Для I/O-bound веб-сервісу вистачає `asyncio` або потоків; для CPU-bound (генерація PDF/зображень, хешування Argon2) — `ProcessPoolExecutor` або кілька воркерів `uvicorn --workers N` (пам'ятаючи, що пул БД множиться на `N` воркерів!).

---

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### Що вже зроблено на рівні сильного інженера (не ламати)
- **Коректна ізоляція Event Loop у вебхуках:** `src/routers/webhooks.py:12-24` — єдиний `async def` роут у `src/routers/`. Він читає сирі байти (`await request.body()`) і коректно виносить синхронну перевірку HMAC + PostgreSQL у `await run_in_threadpool(...)`. Усі інші роути (`src/api.py:106,125`, `bank_service/src/bank_api.py:146-247`) — синхронні `def`.
- **Deadlock-free блокування залишків і подвійної бухгалтерії:** `src/repositories/order_repo.py:451-459` (`checkout_order`), `1010-1018` (`pay_order_sandbox`), `1222-1230` (`cancel_order`), `1576-1584` (`settle_order_from_bank_webhook`) блокують `inventory` в `ORDER BY variant_id FOR UPDATE`; `src/repositories/supply_repo.py:237-245` блокує `ORDER BY location_id, variant_id FOR UPDATE`; `bank_service/src/service.py:45-55` (`_post_double_entry`) сортує `locked_ids = sorted([from_account_id, to_account_id])` і блокує `ORDER BY id FOR UPDATE`.
- **Мережеві виклики винесені поза транзакції БД:** `bank_service/src/service.py:572-573` надсилає HMAC-вебхук **після** закриття контексту транзакції `with get_bank_connection()`; `src/services/order_service.py:124-137`, `182-207`, `219-248` також не тримають відкритих DB-локів під час викликів `bank_client`.

### Реальні дефекти, вузькі місця та технічний борг

1. **[HIGH] Відсутній Connection Pool у обох сервісах (`Connection-per-Request`):**
   - `src/db/connection.py:34-42` (`get_connection()`) та `bank_service/src/db.py:35-43` (`get_bank_connection()`) викликають `psycopg.connect(...)` при кожному зверненні. У `pyproject.toml:7-11` немає `psycopg[pool]`.
   - **Наслідок:** один виклик `POST /api/v1/orders` відкриває щонайменше **3 окремі TCP-з'єднання** до PostgreSQL: `release_expired_reservations()` (`order_repo.py:42`), транзакція `checkout_order()` (`order_repo.py:412`) і `get_cart_snapshot()` (`order_service.py:72`). Під навантаженням 50 RPS це ~150 `fork()`/сек у Postgres.
2. **[HIGH] Синхронна доставка вебхуків із `time.sleep` блокує worker-потік банку (Threadpool Starvation):**
   - `bank_service/src/service.py:147-180` (`_deliver_signed_webhook`) виконується синхронно всередині `pay_invoice()` (`service.py:573`) під час `POST /api/v1/invoices/{id}/pay` (`bank_api.py:194-197`).
   - **Наслідок:** 3 спроби по `timeout=8` с + `time.sleep(0.4 * attempt)` = до **25.2 сек** на один запит. Якщо `store_api` зависне, 40 паралельних оплат повністю заблокують усі потоки AnyIO в `CORPUS BANK`, зупинивши навіть `/api/v1/health`.
3. **[HIGH] Необмежений `release_expired_reservations()` на гарячому шляху читання (`GET /orders`):**
   - `src/repositories/order_repo.py:44-57` виконує `SELECT o.id, s.source_location_id ... FOR UPDATE OF o SKIP LOCKED` **без `LIMIT`**, і викликається синхронно в `checkout_order()` (`order_repo.py:409`), `pay_order_sandbox()` (`1138`), `get_order_for_bank_session()` (`1322`) і навіть у read-only `load_user_orders()` (`1665`).
   - **Наслідок:** кожен `GET /orders` відкриває write-транзакцію. Якщо після простою накопичиться 5 000 прострочених замовлень, один запит заблокує тисячі рядків `orders` та `inventory` на секунди.
4. **[MEDIUM] Синхронний блокуючий I/O всередині `async def lifespan` без shutdown-cleanup:**
   - `src/api.py:55-59` викликає синхронний `init_db()` напряму в `async def lifespan`, а `bank_service/src/bank_api.py:80-83` викликає `init_bank_db()`, який містить блокуючий `time.sleep(1)` до 12 разів (`bank_service/src/db.py:165-177`). Після `yield` немає закриття пулів чи HTTP-клієнтів (Graceful Shutdown).
5. **[MEDIUM] Відсутні DB-таймаути (`lock_timeout`, `statement_timeout`, `idle_in_transaction_session_timeout`):**
   - Ні `src/db/connection.py:34-42`, ні `src/db/roles.sql:7-32`, ні `bank_service/src/db.py:35-43` не встановлюють таймаутів на очікування блокувань чи завислі транзакції. За документацією PostgreSQL, транзакція, що чекає на lock без deadlock, чекатиме **нескінченно**, накопичуючи чергу запитів.
6. **[MEDIUM] Немає HTTP Keep-Alive, роздільних таймаутів і ретраїв для ідемпотентних запитів у `bank_client.py`:**
   - `src/services/bank_client.py:34-67` (`_call_bank_api`) використовує `urllib.request.build_opener(...)` з одним `timeout=8` на кожен запит (новий TCP-сокет щоразу, немає окремого `connect_timeout` vs `read_timeout`). Створення інвойсу вже має `idempotency_key` (`bank_client.py:83`), але при короткому мережевому збої (502/503/timeout) немає безпечного retry із backoff.
7. **[LOW/DEBT] Неявні транзакції в `bank_service` та майбутня гонка на `promo_codes.used_count`:**
   - `bank_service/src/service.py:283,390,590,651` покладаються на неявний commit `with get_bank_connection() as conn:` замість явного `with conn.transaction():` (як у `order_repo.py`). При переході на `ConnectionPool` це критично для чітких меж транзакції.
   - У `src/db/schema.sql:361-370` уже є `max_uses` і `used_count`, але `order_repo.py:471-482` читає `promo_codes` без `FOR UPDATE` і не інкрементує `used_count`. Коли ліміти промокодів увімкнуть, звичайний `SELECT` без блокування призведе до **Lost Update**.

---

## 3. Бібліотека шаблонів і патернів (Python / SQL / HTTP)

### Шаблон 1. `psycopg_pool.ConnectionPool` із `lifespan` і DB-таймаутами (Python + SQL)

```python
"""Пул з'єднань PostgreSQL із захисними таймаутами та graceful shutdown."""

from contextlib import asynccontextmanager, contextmanager

from fastapi import FastAPI
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from starlette.concurrency import run_in_threadpool

_pool: ConnectionPool | None = None


def init_pool(dsn: str) -> ConnectionPool:
    """Створити та відкрити пул із жорсткими лімітами на lock/statement timeout."""
    # 1. Задаємо PostgreSQL session-таймаути через options, щоб жоден запит не висів вічно
    global _pool
    _pool = ConnectionPool(
        conninfo=dsn,
        min_size=2,
        max_size=10,
        timeout=5.0,
        kwargs={
            "row_factory": dict_row,
            "connect_timeout": 5,
            "options": (
                "-c lock_timeout=5000 "
                "-c statement_timeout=15000 "
                "-c idle_in_transaction_session_timeout=30000"
            ),
        },
        open=False,
    )
    _pool.open(wait=True, timeout=10.0)
    return _pool


@contextmanager
def get_pooled_connection():
    """Видати з'єднання з пулу й гарантовано повернути його після виходу з блоку."""
    if _pool is None:
        raise RuntimeError("Пул з'єднань не ініціалізовано")
    with _pool.connection() as conn:
        yield conn


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ініціалізувати пул на старті (у threadpool) і закрити на зупинці."""
    await run_in_threadpool(init_pool, "dbname=store_db")
    try:
        yield
    finally:
        if _pool is not None:
            await run_in_threadpool(_pool.close)
```

- **Коли застосовувати:** коли бекенд обробляє >10 одночасних запитів або робить кілька транзакцій на один HTTP-запит (вирішує *Connection-per-Request overhead*, вичерпання `max_connections` і вічне очікування блокувань).
- **Коли НЕ застосовувати:** у коротких одноразових CLI-скриптах міграцій чи seed (`src/db/seed.py`) — там простіше одне пряме `psycopg.connect()`. Також не став `max_size=100` при 4 воркерах Uvicorn (`4 * 100 = 400` перевищить дефолт Postgres `100`).
- **Де живе / куди лягає:** заміна `get_connection()` у `src/db/connection.py:34-42` і `get_bank_connection()` у `bank_service/src/db.py:35-43` + інтеграція в `lifespan` у `src/api.py:55-59` та `bank_service/src/bank_api.py:80-83`.

---

### Шаблон 2. Обмежений батч-воркер із `FOR UPDATE SKIP LOCKED` (SQL + Python)

```sql
-- Атомарно забираємо до 50 прострочених замовлень без блокування сусідніх воркерів
SELECT o.id, s.source_location_id
FROM orders o
JOIN shipments s ON s.order_id = o.id
WHERE o.status = 'pending'
  AND o.reserved_until IS NOT NULL
  AND o.reserved_until < now()
ORDER BY o.id
LIMIT 50
FOR UPDATE OF o SKIP LOCKED;
```

```sql
-- Аналогічно для майбутнього Outbox Relay воркера (outbox_events)
SELECT id, aggregate_type, aggregate_id, event_type, payload_json
FROM outbox_events
WHERE status = 'pending'
ORDER BY created_at, id
LIMIT 25
FOR UPDATE SKIP LOCKED;
```

- **Коли застосовувати:** коли кілька фонових воркерів або конкурентних запитів розбирають чергу задач (`outbox_events`, `webhook_deliveries`, зняття прострочених резервів). Вирішує *Lock Contention* і *Unbounded Batch Lock*.
- **Коли НЕ застосовувати:** у фінансових списаннях чи перевірці залишків конкретного замовлення! Якщо `checkout_order` пропустить заблокований рядок `inventory` через `SKIP LOCKED`, він хибно подумає, що товару немає. Там потрібен чесний `ORDER BY ... FOR UPDATE`.
- **Де живе / куди лягає:** додати `LIMIT 50` у `src/repositories/order_repo.py:44-57` (і прибрати виклик із `load_user_orders` у `order_repo.py:1665`, перенісши в періодичну фонову задачу); використати для майбутнього Outbox Relay по `outbox_events` (`src/db/schema.sql:490-503`).

---

### Шаблон 3. Deadlock-free канонічне блокування та атомарний лічильник (SQL)

```sql
-- 1. Канонічне блокування кількох рядків (accounts або inventory) — порядок завжди однаковий
SELECT id, balance, account_type, is_active
FROM accounts
WHERE id = ANY(%s)
ORDER BY id
FOR NO KEY UPDATE;

-- 2. Атомарне списання ліміту промокоду без окремого SELECT ... FOR UPDATE (захист від Lost Update)
UPDATE promo_codes
SET used_count = used_count + 1
WHERE id = %s
  AND is_active = TRUE
  AND valid_until > now()
  AND (max_uses IS NULL OR used_count < max_uses)
RETURNING id, used_count;
```

- **Коли застосовувати:** коли транзакція модифікує 2+ рядки однієї таблиці (переказ між рахунками, трансфер між складами, чекаут кошика з кількома SKU) або інкрементує обмежений лічильник (`promo_codes.used_count`). Вирішує *Deadlock (40P01)* і *TOCTOU / Lost Update*.
- **Коли НЕ застосовувати:** якщо запит змінює рівно 1 рядок без залежних обчислень у Python — достатньо одного атомарного `UPDATE ... WHERE ... RETURNING`. Не використовуй `SERIALIZABLE` скрізь «про всяк випадок» — він дає зайві `SerializationFailure (40001)` і вимагає retry-циклу на всі транзакції.
- **Де живе / куди лягає:** `bank_service/src/service.py:45-55` (уже працює, можна послабити до `FOR NO KEY UPDATE`), `src/repositories/order_repo.py:451-459` (вже є), і додати атомарний `UPDATE promo_codes` у `order_repo.py:471-482`.

---

### Шаблон 4. Стійкий HTTP-клієнт із роздільними таймаутами, Keep-Alive і Backoff для ідемпотентних запитів (Python / HTTP)

```python
"""Стійкий HTTP-клієнт із Keep-Alive, роздільними таймаутами й безпечним retry."""

import random
import time

import httpx


def call_bank_idempotent(
    client: httpx.Client,
    method: str,
    path: str,
    *,
    payload: dict,
    headers: dict[str, str],
    max_attempts: int = 3,
) -> dict:
    """Виконати ідемпотентний HTTP-запит із exponential backoff + jitter."""
    # 1. Повторюємо ТІЛЬКИ мережеві збої або 502/503/504 (ніколи 4xx!)
    for attempt in range(1, max_attempts + 1):
        try:
            resp = client.request(method, path, json=payload, headers=headers)
            if resp.status_code in (502, 503, 504) and attempt < max_attempts:
                delay = (0.3 * (2 ** (attempt - 1))) + random.uniform(0, 0.15)
                time.sleep(delay)
                continue
            resp.raise_for_status()
            return resp.json()
        except (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError):
            if attempt == max_attempts:
                raise
            delay = (0.3 * (2 ** (attempt - 1))) + random.uniform(0, 0.15)
            time.sleep(delay)
    raise RuntimeError("Недосяжна гілка retry-циклу")


# Ініціалізація одного клієнта на процес (у lifespan) з роздільними таймаутами:
# bank_http = httpx.Client(
#     base_url=settings.bank_api_url,
#     timeout=httpx.Timeout(connect=2.0, read=5.0, write=5.0, pool=2.0),
#     limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
#     trust_env=False,  # ігнорує системний проксі (правило №8 AGENTS.md)
# )
```

- **Коли застосовувати:** для всіх міжсервісних викликів (`CORPUS TERRAE → CORPUS BANK`, Нова Пошта API), де є `Idempotency-Key` або операція є безпечним `GET`. Вирішує *TCP socket churn*, *Thundering Herd* (завдяки jitter) та зависання на повільному з'єднанні.
- **Коли НЕ застосовувати:** **КАТЕГОРИЧНО НЕ повторюй** неідемпотентні `POST`-запити на списання грошей без `Idempotency-Key` (ризик подвійного списання при `ReadTimeout`, коли банк уже провів оплату, але відповідь загубилась). Для `async def` сервісів використовуй `httpx.AsyncClient` + `await asyncio.sleep(delay)` замість `time.sleep()`.
- **Де живе / куди лягає:** заміна `urllib.request` у `src/services/bank_client.py:34-67` (де `create_bank_invoice` вже має `idempotency_key`), а також винесення `_deliver_signed_webhook` із `bank_service/src/service.py:147-180` у `BackgroundTasks` або окрему чергу `webhook_deliveries` із воркером.

---

### Шаблон 5. Обмежений паралелізм `TaskGroup` + `Semaphore` + `asyncio.timeout` (Python 3.12 `asyncio`)

```python
"""Паралельне опитування зовнішніх сервісів із backpressure і жорстким дедлайном."""

import asyncio
import httpx


async def deliver_webhook_batch(
    client: httpx.AsyncClient,
    jobs: list[dict],
    *,
    max_concurrency: int = 5,
    batch_timeout_s: float = 15.0,
) -> list[dict]:
    """Надіслати пачку вебхуків конкурентно без перевантаження отримувача."""
    sem = asyncio.Semaphore(max_concurrency)
    results: list[dict] = []

    async def _send_one(job: dict) -> None:
        async with sem:
            resp = await client.post(
                job["target_url"],
                content=job["raw_body"],
                headers=job["headers"],
            )
            results.append({"id": job["id"], "status": resp.status_code})

    # 1. Обмежуємо час усієї пачки і гарантуємо скасування задач при фатальному збої
    async with asyncio.timeout(batch_timeout_s), asyncio.TaskGroup() as tg:
        for job in jobs:
            tg.create_task(_send_one(job))
    return results
```

- **Коли застосовувати:** у майбутньому `notification_service/` або Outbox/Webhook Relay воркері, коли треба паралельно відправляти десятки HTTP-вебхуків чи листів без DDoS самого себе чи мерчанта. Вирішує *Sequential I/O bottleneck* та *Unbounded concurrency*.
- **Коли НЕ застосовувати:** для 1–2 послідовних залежних запитів або всередині синхронного `psycopg`-коду (змішування `asyncio` з блокуючим I/O без `to_thread` тільки ускладнює код і вішає loop).
- **Де живе / куди лягає:** майбутній асинхронний воркер доставки `webhook_deliveries` у `bank_service/` та `outbox_events` Relay у `notification_service/`.

---

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому в `CORPUS TERRAE` майже всі ендпоїнти оголошені як звичайний `def`, а `webhooks.py` — як `async def` із `run_in_threadpool`?**
   - *Еталонна відповідь:* У нас зараз синхронний драйвер `psycopg` і синхронний `urllib`. Якщо написати `async def` і викликати всередині синхронний SQL, це заблокує єдиний Event Loop Uvicorn для всіх користувачів. Коли роут — звичайний `def`, FastAPI автоматично виконує його в пулі потоків AnyIO, не зупиняючи Event Loop. У `src/routers/webhooks.py:12` нам довелося зробити `async def`, бо `await request.body()` (сирі байти для HMAC-SHA256) асинхронний, тому синхронний `process_bank_webhook` ми явно винесли в `await run_in_threadpool(...)`.

2. **Як у `CORPUS TERRAE` і `CORPUS BANK` гарантовано відсутність Deadlock при одночасному чекауті та переказах між рахунками?**
   - *Еталонна відповідь:* Deadlock (`40P01`) виникає через різний порядок захоплення блокувань: транзакція A блокує SKU #1 → чекає #2, а B блокує #2 → чекає #1. Ми усунули це канонічним сортуванням: у `order_repo.py:451` ми блокуємо всі варіанти товарів одним запитом `WHERE variant_id = ANY(%s) ORDER BY variant_id FOR UPDATE`, у `supply_repo.py:237` — `ORDER BY location_id, variant_id FOR UPDATE`, а в `bank_service/src/service.py:45` сортуємо обидва ID рахунків (`sorted([from_id, to_id])`) і блокуємо `ORDER BY id FOR UPDATE`. Плюс транзакції не тримаються відкритими під час HTTP-викликів.

3. **Чому для `release_expired_reservations()` використали `FOR UPDATE OF o SKIP LOCKED`, а в `checkout_order()` — просто `FOR UPDATE`?**
   - *Еталонна відповідь:* `release_expired_reservations()` — це фонове прибирання прострочених резервів. Якщо клієнт саме зараз оплачує замовлення #42 (воно заблоковане транзакцією оплати), `SKIP LOCKED` дозволяє прибиральнику не чекати, а пропустити #42 і звільнити інші прострочені замовлення. А `OF o` блокує тільки рядок `orders`, не чіпаючи `shipments`. Натомість у `checkout_order()` `SKIP LOCKED` був би критичним багом: якби ми пропустили заблокований рядок `inventory`, система хибно показала б 0 шт. на складі замість того, щоб дочекатися сусідньої транзакції на 5 мс.

4. **Що станеться з `CORPUS BANK`, якщо `CORPUS TERRAE` почне відповідати на вебхук по 10 секунд, і як це виправити?**
   - *Еталонна відповідь:* Зараз `_deliver_signed_webhook()` (`bank_service/src/service.py:147`) викликається синхронно наприкінці `pay_invoice()` і робить до 3 спроб із `timeout=8` с + `time.sleep()`. Це займає до 25 секунд на кожен запит оплати. Оскільки дефолтний threadpool FastAPI/AnyIO має 40 потоків, 40 паралельних оплат повністю вичерпають пул потоків (Threadpool Starvation), і весь `CORPUS BANK` перестане відповідати. Правильне рішення: комітити оплату + запис у `webhook_deliveries` зі статусом `pending`, миттєво віддавати клієнту 200 OK, а доставку й ретраї робити фоновим воркером через `FOR UPDATE SKIP LOCKED`.

5. **Яка різниця між `Connection-per-Request` і `ConnectionPool`, і як розрахувати `max_size` пулу для FastAPI з кількома воркерами?**
   - *Еталонна відповідь:* Без пулу (як зараз у `src/db/connection.py:34`) кожен виклик `psycopg.connect()` робить новий TCP handshake і змушує PostgreSQL форкати новий процес ОС. `psycopg_pool.ConnectionPool` тримає прогріті з'єднання і перевикористовує їх за мікросекунди. Головна пастка при масштабуванні: `total_conns = uvicorn_workers * pool_max_size`. Якщо `max_connections` у Postgres = 100 (мінус ~15 для DBA/реплікації) і ми запускаємо 4 воркери Uvicorn, то `max_size` на воркер має бути не більше `~15–20`, інакше при піковому навантаженні впаде `too many clients already` (або треба ставити PgBouncer).

---

## 5. Апгрейд AI-вчителя та AI-кодера (`.agents/skills/`)

1. **Оновити `.agents/skills/python-concurrency-and-async/` (правило для AI-кодера):**
   - Додати жорсткий чекліст перед рев'ю будь-якого нового ендпоїнту чи клієнта: *(a)* чи немає `time.sleep()` / `urllib` / `psycopg.connect()` всередині `async def` (включно з `lifespan`!); *(b)* чи немає зовнішнього HTTP-виклику всередині `with conn.transaction():`; *(c)* чи задано `timeout` (окремо `connect`/`read`) і чи винесено retry/backoff за межі критичного шляху HTTP-відповіді.
   - Додати правило `ruff` для наступного апгрейду `pyproject.toml`: увімкнути групу **`ASYNC`** (flake8-async), яка автоматично ловить блокуючі виклики (`time.sleep`, `open`, `subprocess`) всередині `async def`.
2. **Оновити `.agents/skills/corpus-database-omnichannel/` (правило для БД і пулів):**
   - Зафіксувати стандарт міграції з `psycopg.connect()` на `psycopg_pool.ConnectionPool` (а потім `SQLAlchemy 2.0 AsyncEngine`), обов'язкові session-таймаути (`lock_timeout`, `statement_timeout`, `idle_in_transaction_session_timeout`) на рівні ролі `corpus_app` (`src/db/roles.sql`) і обов'язковий `LIMIT` у кожному `SKIP LOCKED`-запиті.
   - Заборонити викликати write-прибирання (`release_expired_reservations()`) всередині `GET`-ендпоїнтів (`load_user_orders`).
3. **Оновити `.agents/skills/python-interview-drill/` (методика навчання Святослава):**
   - Додати практичний режим **«Concurrency Stress-Lab»** прямо на `CORPUS TERRAE`: замість теорії про GIL і Deadlock запустити через `pytest` + `ThreadPoolExecutor(max_workers=10)` два реальні експерименти: *(1)* 10 одночасних `checkout_order()` на останню одиницю SKU (перевірити, що пройде рівно 1, а 9 отримають 409 без Deadlock); *(2)* штучно затримати вебхук на 5 секунд і наочно побачити Threadpool Starvation у `CORPUS BANK`. Це дає миттєве інженерне чуття Top-Down.
