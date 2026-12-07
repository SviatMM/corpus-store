# Чеклист `asyncio` і міграції на Async для CORPUS TERRAE & CORPUS BANK

> Практична шпаргалка за книгою *Python Concurrency with asyncio* (Matthew Fowler) для поетапного росту проєкту від синхронного прототипу до високопродуктивного async-бекенду.

## 1. Аудит поточного стану (чесно про компроміси)

- **Зараз (`store_db` + `bank_db`):** синхронний `psycopg` (`src/db/connection.py`, `bank_service/src/db.py`) + синхронний `urllib` (`src/services/bank_client.py`, `src/services/shipping_service.py`).
- **Чому це нормально зараз:** роутери в `src/routers/` оголошені як звичайні `def` (а не `async def`), тому FastAPI виконує їх у threadpool і не заморожує Event Loop.
- **Де вузьке місце при рості трафіку:**
  1. Відкриття нового TCP-з'єднання до PostgreSQL на кожен запит (немає Connection Pool).
  2. Синхронна відправка webhook у `bank_service/src/service.py` (із retry-паузами) тримає потік під час оплати інвойсу.
  3. Немає окремого async-воркера для `outbox_events` (Transactional Outbox → Redis Streams → `notification_service`).

## 2. Безпечний порядок міграції на Async (без ламання проєкту)

1. **Крок 1 — Connection Pooling (`psycopg_pool` або SQLAlchemy 2.0 `create_async_engine`):**
   - Створювати пул у `lifespan` (`src/api.py`), передавати сесію через DI (`Depends(get_db)`), закривати пул у `finally`/після `yield`.
2. **Крок 2 — Асинхронний HTTP-клієнт (`httpx.AsyncClient`):**
   - Один перевикористовуваний клієнт у `app.state.http_client` з явним `httpx.Timeout(connect=2.0, read=5.0, write=5.0, pool=2.0)` і `limits=httpx.Limits(max_connections=50)`.
3. **Крок 3 — Паралельні незалежні запити (`asyncio.gather` / `TaskGroup`):**
   - Наприклад, при завантаженні головної сторінки (колекції + lookbook + категорії) або при батч-перевірці статусів посилок Нової Пошти, обмежуючи паралельність через `asyncio.Semaphore(5)`.
4. **Крок 4 — Фоновий Outbox Relay + `notification_service/`:**
   - Окремий процес-воркер читає `outbox_events WHERE published_at IS NULL ORDER BY id LIMIT 50 FOR UPDATE SKIP LOCKED`, публікує в **Redis Streams**, а `notification_service/` читає consumer group і надсилає листи в Mailpit.

## 3. Швидкі питання на співбесіду з цієї теми

1. *Що станеться, якщо в `async def create_order()` викликати `time.sleep(5)` або синхронний `psycopg`?*
   → Потік Event Loop заблокується на 5 секунд; усі інші запити (навіть `/api/v1/health`) стоятимуть у черзі.
2. *Навіщо `FOR UPDATE SKIP LOCKED` у воркері `outbox_events`?*
   → Щоб 2 паралельні інстанси воркера не хапали одні й ті самі події й не чекали один на одного, а миттєво брали наступні вільні рядки.
3. *Чи прискорить `asyncio` хешування паролів PBKDF2 / Argon2?*
   → Ні, це CPU-bound операція (впирається в GIL). Її треба запускати в `anyio.to_thread` (якщо реалізація на C відпускає GIL — `hashlib`/`argon2-cffi` відпускають!) або в `ProcessPoolExecutor`.
