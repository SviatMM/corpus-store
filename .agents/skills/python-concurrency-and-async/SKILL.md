---
name: python-concurrency-and-async
description: >-
  Python concurrency, GIL, asyncio event loop, FastAPI sync vs async route
  rules, non-blocking I/O, connection pooling, timeouts, backpressure, and
  async migration patterns distilled from Python Concurrency with asyncio
  (Matthew Fowler), Fluent Python (Ch. 19-21), and Programming Python (Lutz).
  Activate whenever working with FastAPI async/def endpoints, HTTP clients,
  background workers, Redis Streams, SQLAlchemy async migration, or teaching
  concurrency and parallelism.
---

# Python Concurrency, `asyncio` & FastAPI Event Loop

> Джерела: *Python Concurrency with asyncio* (Matthew Fowler), *Fluent Python*
> (розділи про concurrency/asyncio), *Programming Python 4th ed.* (Mark Lutz —
> потоки, процеси, черги).

## 1. Три моделі конкурентності в Python (база для співбесіди)

| Задача | Що гальмує? | Правильний інструмент у Python | Приклад у CORPUS TERRAE |
|---|---|---|---|
| **Багато мережі / БД / HTTP** (*I/O-bound*) | Очікування відповіді сокета | **`asyncio`** (1 потік, event loop) або threadpool | Запити до PostgreSQL, Нова Пошта API, `CORPUS BANK` webhook, Redis Streams |
| **Важка математика / стиснення / парсинг зображень** (*CPU-bound*) | Процесор (впирається в **GIL**) | **`multiprocessing` / `ProcessPoolExecutor`** (окремі процеси) або C/Rust-бібліотека | Обробка великих фото каталогу в PIM, генерація важких PDF-звітів |
| **Синхронні драйвери БД / старі SDK** (*blocking I/O*) | Блокує event loop, якщо викликати в `async def` | Звичайний **`def` у FastAPI** (FastAPI сам виносить у threadpool `anyio`) або `asyncio.to_thread()` | Поточні роути з синхронним `psycopg` і `urllib` |

## 2. Залізне правило FastAPI: `def` vs `async def` (пастка №1!)

- **НІКОЛИ не роби `async def` для ендпоінта, всередині якого працює синхронний `psycopg`, `time.sleep()` або синхронний `urllib`!**
  - У `async def` синхронний виклик **заморожує весь Event Loop** — жоден інший користувач сайту не отримає відповідь, доки не завершиться один SQL-запит.
  - У звичайному `def` FastAPI автоматично виконує хендлер у пулі потоків (threadpool), тому інші запити обробляються паралельно.
- **Переходь на `async def` тільки тоді, коли ВЕСЬ ланцюжок I/O всередині асинхронний:**
  - `httpx.AsyncClient` замість `urllib`
  - `psycopg.AsyncConnection` / `SQLAlchemy 2.0 AsyncSession` замість синхронного `psycopg.connect`
  - `redis.asyncio` замість синхронного клієнта
  - `await asyncio.sleep(...)` замість `time.sleep(...)`

## 3. Продакшен-правила для `asyncio` (Matthew Fowler)

1. **Таймаути обов'язкові для кожного зовнішнього I/O:** ніколи не чекати HTTP-запит вічно — обгортати у `asyncio.wait_for(..., timeout=5.0)` або передавати `timeout=` у `httpx.AsyncClient` / `urllib.request.urlopen`.
2. **Обмеження паралельності (*Backpressure*):** при масовій розсилці вебхуків або запитах до API Нової Пошти обмежуй кількість одночасних задач через **`asyncio.Semaphore(N)`**, інакше завалиш сторонній сервер або вичерпаєш сокети.
3. **Structured Concurrency (Python 3.11+):** для групи залежних задач використовуй **`async with asyncio.TaskGroup() as tg:`** — при падінні однієї корутини решта коректно скасовуються без «завислих» задач.
4. **Не створювати новий HTTP/DB-клієнт на кожен запит:** тримати пул з'єднань (`psycopg_pool.AsyncConnectionPool`, `httpx.AsyncClient`) у FastAPI **`lifespan`** (`src/api.py`), і чисто закривати його при зупинці сервера (*Graceful Shutdown*).
5. **Блокування БД vs блокування в пам'яті:** `asyncio.Lock` захищає тільки 1 процес Python! Якщо запущено 2+ воркери `uvicorn`, гроші й залишки товарів захищає **виключно PostgreSQL (`SELECT ... FOR UPDATE ORDER BY id` + `UNIQUE` idempotency)**, а не `Lock` у пам'яті.

## 4. Дорожня карта асинхронності для CORPUS TERRAE

Перед переписуванням ендпоінтів або запуском воркера сповіщень прочитай чеклист [fastapi-async-checklist.md](./references/fastapi-async-checklist.md).
