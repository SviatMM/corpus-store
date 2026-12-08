# Банк відповідей до технічної співбесіди (Python Backend · UA + Tech English)

Тут після кожного модуля фіксуються **твої власні короткі, сильні відповіді** на реальні запитання зі співбесіди, прив'язані до живого коду **CORPUS TERRAE × CORPUS BANK** (`v0.6.0`, 26 + 6 таблиць, 58 маршрутів, 147 тестів).

**Формат кожної картки (UA + EN — два зайці одним пострілом):**
- **UA:** суть своїми словами + 2–3 сильні аргументи + посилання на файл у репо.
- **EN Spoken Pitch (30–45 сек):** жива природна англійська, якою реально говорять бекенд-розробники на техспівбесідах (без канцеляризмів).
- **Tech Vocab:** 4–6 професійних термінів і словосполучень (*collocations*), які піднімають твій рівень в очах інтерв'юера.

---

## 1. Python під капотом (пам’ять, колекції, помилки, декоратори, GIL, async)

*(Поповнюється починаючи з Блоку 2.1)*

---

## 2. Веб-бекенд, FastAPI, архітектура й безпека (HTTP, DI, JWT, RBAC)

### Q1. Команда з 3 бекенд-розробників запускає інтернет-магазин (CORPUS TERRAE). Чому на старті краще Модульний Моноліт, а не 12 мікросервісів?
- **UA — Суть (своїми словами):** На старті немає високого навантаження, щоб виправдати розпил на мікросервіси — вистачає одного застосунку з чіткими незалежними модулями.
- **UA — Професійні аргументи для співбесіди:**
  1. **Операційний оверхед (Operational Overhead):** 12 сервісів = 12 деплоїв, баз, логів і алертів; команда з 3 людей загрузне в інфраструктурі замість продукту.
  2. **Транзакції та мережа (ACID vs Distributed Transactions):** У модульному моноліті списання складу + створення замовлення — це одна локальна ACID-транзакція в PostgreSQL. У мікросервісах це мережеві виклики між різними БД (latency, збої мережі, потреба в Outbox/Saga).
  3. **Легкий шлях до росту:** Завдяки чистим межам модулів пізніше можна безболісно винести один окремий домен у мікросервіс — саме так ми винесли зовнішній фінтех-шлюз **`CORPUS BANK`** (`bank_service/`, окрема `bank_db :5434` + HMAC Webhooks).
- **EN — Spoken Pitch (30–45s):**
  > "With a small team of three engineers, starting with a **modular monolith** beats twelve microservices because it avoids heavy **operational overhead** — separate deployments, observability, and network failures. Inside one PostgreSQL database, creating an order and deducting inventory stays a single local **ACID transaction**, whereas microservices force **distributed transactions**, **eventual consistency**, and patterns like **Transactional Outbox**. Keeping strict module boundaries still lets us extract high-isolation domains later — just like we extracted our standalone payment gateway `bank_service` with its own database and HMAC webhooks."
- **Tech Vocab:**
  - `operational overhead` — витрати на підтримку інфраструктури/деплоїв
  - `strict module boundaries` — чіткі межі між модулями
  - `local ACID transaction` — атомарна транзакція всередині однієї БД
  - `eventual consistency` — узгодженість даних із затримкою (у розподілених системах)
  - `extract a domain` — винести окремий бізнес-домен у мікросервіс

### Q2. Де живе FastAPI в шаровій архітектурі, і що треба дописати, якщо поруч із сайтом додаємо Telegram-бота?
- **UA — Суть (своїми словами):** FastAPI — це лише вхідний транспортний шар (`src/api.py`, `src/routers/` + Pydantic-валідація `src/schemas/`). Якщо додаємо Telegram-бота, дописуємо тільки новий вхідний шар (обробник Telegram-команд поруч із роутерами), а `services/`, `logic/` і `repositories/` перевикористовуємо без змін (хіба додамо поле каналу замовлення `telegram` у БД для аналітики).
- **UA — Професійні аргументи для співбесіди:**
  1. **Фреймворк = деталь транспорту (Delivery Mechanism):** `services/` і `repositories/` не імпортують `fastapi` і не знають про HTTP.
  2. **Правило залежностей (Dependency Rule):** `Router / Bot Handler → Schemas (DTO) → Services / Logic → Repositories → DB`. Завдяки цьому бізнес-логіку можна викликати з кількох каналів і тестувати за мілісекунди без підняття HTTP-сервера.
- **EN — Spoken Pitch (30–45s):**
  > "In our architecture, FastAPI lives strictly at the outer **transport layer** — just `src/api.py`, `src/routers/`, and Pydantic **DTOs** in `src/schemas/`. We enforce the **Dependency Rule**: our `services/` and `logic/` layers have zero FastAPI imports and raise domain exceptions instead of `HTTPException`. So if we add a Telegram bot tomorrow, we only write a thin bot handler adapter that calls the exact same `services/` and `repositories/`, without duplicating any business logic."
- **Tech Vocab:**
  - `transport layer` / `delivery mechanism` — зовнішній шар доставки (HTTP/Telegram/CLI)
  - `enforce the Dependency Rule` — жорстко дотримуватись напрямку залежностей
  - `domain exceptions` — доменні (бізнесові) винятки, незалежні від HTTP
  - `thin adapter` — тонка обгортка-перехідник без бізнес-логіки
  - `duplicate business logic` — дублювати бізнес-логіку

---

## 3. Бази даних (PostgreSQL, SQL, SQLAlchemy, транзакції, індекси, N+1)

*(Поповнюється починаючи з Блоку 2.2)*

---

## 4. Кеш, черги, мікросервіси та інфраструктура (Redis, Streams/Queues, Docker, CI)

*(Поповнюється починаючи з Блоку 2.4)*

---

## 5. Словник професійної англійської (Tech English Collocations із проєкту)

| Англійський вираз | Значення простою мовою | Приклад у реченні на співбесіді |
|---|---|---|
| `enforce invariants` | гарантувати незмінні бізнес-правила | *"We **enforce invariants** at both the Pydantic and PostgreSQL CHECK layers."* |
| `single source of truth` | єдине джерело правди | *"Moving promo validation to the backend keeps PostgreSQL as our **single source of truth**."* |
| `race condition` | гонка паралельних запитів | *"Two concurrent checkouts can cause a **race condition** on the last item in stock."* |
| `pessimistic row-level lock` | блокування рядка БД через `FOR UPDATE` | *"We prevent overselling with a **pessimistic row-level lock** ordered by `variant_id`."* |
| `idempotent endpoint` | безпечний при повторному виклику | *"Our webhook handler is **idempotent**, so duplicate deliveries never deduct stock twice."* |
| `defense in depth` | багаторівневий захист | *"We apply **defense in depth**: DTO validation, DB `CHECK` constraints, and least-privilege roles."* |
| `reconciliation` | звірка розбіжностей між двома БД | *"Admins can run payment **reconciliation** between `store_db` and `bank_db` and retry failed refunds."* |
| `event-loop blocking` | заморозка async-циклу синхронним I/O | *"Calling sync `psycopg` inside `async def` causes **event-loop blocking**, so we use `def` or `run_in_threadpool`."* |
