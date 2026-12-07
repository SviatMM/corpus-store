# План проєкту «Інтернет-магазин» + 4-тижневий Python Backend Fast-Track

> **Головна мета:** за **4 тижні (~128 год + буфер до 145 год)** перетворити твій поточний прототип у [src/main.py](file:///Users/mac/Library/Mobile%20Documents/com~apple~CloudDocs/database/base/python/src/main.py) на повноцінний бекенд-проєкт для портфоліо, розібратися в архітектурі й процесах «під капотом» та підготуватися до реальних співбесід на Junior / Strong Junior Python Backend.

---

## 1. Аудит твого Mac: що вже є і що треба налаштувати

| Інструмент | Поточний стан на твоєму Mac | Що робимо на старті |
|---|---|---|
| **Python** | Системний `3.9.6` (застарілий) + Homebrew `3.14` (занадто новий для частини async/DB-пакетів) | Ставимо **`uv`** і фіксуємо стабільний **Python 3.12** у `.venv` |
| **Git** | Встановлено (`2.50.1`), але репозиторій ще не створений | Робимо `git init` + `.gitignore` на Дені 1 (`W1.1`) |
| **VS Code** | Встановлено (`1.145.0`), зараз у **Restricted Mode** | Натискаємо **Trust Folder** (увімкне дебагер, підказки типів, запуск тестів) |
| **PostgreSQL CLI** | `psql 18.6` уже є через Homebrew | Зручно використовувати для перевірки запитів у Тижні 2 |
| **Docker** | Не встановлено | Ставимо **Docker Desktop** або легший **OrbStack** (для macOS ідеально) перед Тижнем 2 |
| **`ruff` / `pytest`** | Не встановлено | Поставляться автоматично через `uv` у межах `.venv` |
| **Папка проєкту** | Зараз усередині **iCloud Drive** | ⚠️ iCloud погано дружить із `.venv` і `.git` (тисячі дрібних файлів). Рекомендація: тримати активний код у локальній папці (напр., `~/projects/store-backend`) або суворо винести `.venv` і Docker-томи поза iCloud |

---

## 2. Яким буде наш магазин у фінальній версії (кінець 4-го тижня)

Уся система запускається однією командою `docker compose up` і складається з **2 незалежних сервісів** та **3 інфраструктурних вузлів**:

```mermaid
flowchart LR
    Client["Покупець / Swagger UI"] -->|"HTTP JSON + JWT"| API["store-api (FastAPI)"]
    API -->|"Cache-Aside (каталог)"| Redis[("Redis 7")]
    API -->|"Транзакції + FOR UPDATE"| PG[("PostgreSQL 16")]
    API -->|"Подія order.created"| Queue["Черга подій (Redis Streams / RabbitMQ)"]
    Queue -->|"Consumer + XACK / ACK"| Notif["notification-service (2-й мікросервіс)"]
    Notif -->|"Лист-чек (SMTP)"| Mail["Mailpit (веб-пошта localhost:8025)"]
```

### Як летить запит «Оформити замовлення» (від кнопки до чека)
1. **FastAPI Router** приймає запит `POST /api/v1/orders` із токеном **JWT** і заголовком **`Idempotency-Key`** (захист від подвійного кліку).
2. **Pydantic v2** перевіряє формат адреси й вхідних даних (якщо криві — одразу `422`).
3. **OrderService** відкриває **одну атомарну транзакцію в PostgreSQL**:
   - читає кошик користувача;
   - блокує потрібні товари (`SELECT ... FOR UPDATE ORDER BY id`) — щоб двоє покупців не купили останню пачку кави одночасно;
   - викликає твої чисті правила з `src/logic/` (підсумок + доставка в точних грошах `Decimal`);
   - списує залишки зі складу, створює запис у `orders` і `order_items` (зі знімком ціни на момент покупки) та очищує кошик.
4. Після `COMMIT` (уже поза базою):
   - скидає застарілий кеш товарів у **Redis**;
   - кидає подію `order.created` у чергу і **миттєво** віддає покупцю `201 Created`.
5. Окремий мікросервіс **`notification-service`** (у нього немає доступу до БД магазину!) підхоплює подію з черги, перевіряє `event_id` проти дублів і надсилає лист-чек у локальний **Mailpit** (`localhost:8025` — ти бачиш справжній лист у браузері).

### Схема бази даних (PostgreSQL, 7 таблиць)
- `users` — покупці й адміни (`email` унікальний, пароль тільки як хеш Argon2, `role`: `customer` / `admin`).
- `refresh_tokens` — активні сесії для безпечного оновлення JWT і виходу (`logout`).
- `categories` і `products` — каталог, ціна `NUMERIC(10, 2)`, залишок `stock_qty` з обмеженням `CHECK (stock_qty >= 0)` та індексами для швидкого пошуку.
- `cart_items` — кошик конкретного користувача (`UNIQUE (user_id, product_id)`, `CHECK (quantity > 0)`).
- `orders` — замовлення (`subtotal`, `delivery_cost`, `total`, `status`, унікальний `(user_id, idempotency_key)`).
- `order_items` — позиції замовлення зі **знімком назви й ціни** на момент покупки (щоб завтрашня зміна ціни не зламала старі чеки).

### Основні API-ендпоінти (`/api/v1`)
- **Health:** `GET /health/live`, `GET /health/ready` (перевіряє Postgres і Redis).
- **Auth:** `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`.
- **Catalog (кеш у Redis):** `GET /categories`, `GET /products` (фільтри, пошук, сортування, пагінація), `GET /products/{id}`.
- **Cart (авторизований):** `GET /cart`, `POST /cart/items`, `PATCH /cart/items/{product_id}`, `DELETE /cart/items/{product_id}`.
- **Orders (лише власник):** `POST /orders`, `GET /orders`, `GET /orders/{id}`, `POST /orders/{id}/cancel`.
- **Admin (лише роль `admin`):** `POST/PATCH /admin/products`, `PATCH /admin/orders/{id}/status`, `GET /admin/reports/daily` (еволюція твого поточного [src/reports/summary.py](file:///Users/mac/Library/Mobile%20Documents/com~apple~CloudDocs/database/base/python/src/reports/summary.py)).

### Еволюція структури папок (нічого не викидаємо — усе росте з поточного `src/`)
```text
python/ (або ~/projects/store-backend/)
├── pyproject.toml              # Залежності (uv), конфіг ruff і pytest
├── docker-compose.yml          # postgres, redis, mailpit, store-api, notification-service
├── Dockerfile
├── migrations/                 # Міграції БД (Alembic)
├── src/
│   ├── main.py                 # [Є] Точка запуску -> FastAPI app
│   ├── logic/                  # [Є] Чисті бізнес-правила (cart.py, delivery.py) — без БД і HTTP
│   ├── reports/                # [Є] Денний звіт магазину (summary.py)
│   ├── core/                   # Конфіг (.env), JWT/Argon2, доменні помилки, JSON-логи
│   ├── db/                     # Підключення до PostgreSQL (AsyncSession)
│   ├── models/                 # Таблиці SQLAlchemy 2.0
│   ├── schemas/                # Контракти Pydantic v2 (запити/відповіді)
│   ├── repositories/           # Ізольовані SQL-запити
│   ├── services/               # Сценарії (транзакції + logic + Redis + події)
│   ├── infrastructure/         # Redis-кеш + публікація подій
│   └── api/                    # FastAPI роутери, Depends, обробка помилок
├── notification_service/       # 2-й незалежний мікросервіс (consumer + чеки)
└── tests/                      # unit/ (чиста логіка) + integration/ (API + реальний Postgres)
```

---

## 3. Наш фіксований `#`-блок стандарт коду (читається як блок-схема)

Щоб код завжди виглядав однаково, читався очима як кроки процесу і водночас був 100% професійним (проходив `ruff` / PEP 8):
- У кожної функції — 1 рядок опису `"""Що відбувається в магазині."""`.
- Усередині функції — **2–5 пронумерованих `#`-блоків**, розділених порожнім рядком.
- Коментар описує **крок бізнес-процесу** (не синтаксис) із фіксованими дієсловами: `Перевіряємо...`, `Завантажуємо...`, `Рахуємо...`, `Зберігаємо...`, `Публікуємо...`.

```python
async def create_order(
    self, user: User, shipping_address: str, idempotency_key: str | None = None
) -> Order:
    """Оформити замовлення: списати склад, зберегти чек і надіслати подію."""
    # 1. Перевіряємо захист від повторного натискання кнопки «Оформити»
    if idempotency_key is not None:
        existing = await self.orders.get_by_idempotency_key(user.id, idempotency_key)
        if existing is not None:
            return existing

    # 2. Завантажуємо кошик і блокуємо залишки товарів в одній транзакції
    async with self.session.begin():
        cart_items = await self.cart.list_for_user(user.id)
        if not cart_items:
            raise EmptyCartError("Кошик порожній")

        products = await self.products.lock_for_update(
            [i.product_id for i in cart_items]
        )
        order_lines = build_order_lines(cart_items, products)

        # 3. Рахуємо підсумок і доставку чистими бізнес-правилами магазину
        subtotal = calculate_subtotal(order_lines)
        delivery_cost = calculate_delivery_cost(subtotal)
        total = subtotal + delivery_cost

        # 4. Зберігаємо замовлення, списуємо склад і чистимо кошик
        await self.products.decrease_stock(order_lines)
        order = await self.orders.create(
            user.id, subtotal, delivery_cost, total, shipping_address, order_lines
        )
        await self.cart.clear_for_user(user.id)

    # 5. Оновлюємо кеш і кидаємо подію для notification-service (поза БД)
    await self.cache.invalidate_products([i.product_id for i in cart_items])
    await self.events.publish_order_created(order, user_email=user.email)
    return order
```

---

## 4. Коригування старого курсу + 4-тижневий вертикальний план (128 год)

**Що робимо зі старим [Python_Learning_Path_UA](file:///Users/mac/Library/Mobile%20Documents/com~apple~CloudDocs/database/base/python/Python_Learning_Path_UA/ROUTE.md):**
- **ЗАЛИШАЄМО як довідник** (`02_knowledge/`): Traceback, мутація, колекції, винятки, тести, HTTP, SQL, транзакції, генератори, async, Git.
- **ПРОПУСКАЄМО (економимо тижні):** окремі CLI-утиліти (`doc_inventory`, `argparse`), `subprocess`, SQLite таск-трекер, TypeScript-розширення, формальні паперові чекпоінти C01–C09.
- **ДОДАЄМО (критично для співбесіди):** FastAPI, Pydantic v2, PostgreSQL, SQLAlchemy 2.0 (async), Alembic, JWT/Argon2, Redis, Python Internals (пам’ять, декоратори, GIL, Event Loop), черга подій + 2-й мікросервіс, Docker Compose, GitHub Actions CI.

### Тиждень 1 (30 год): Від скрипта кошика до живого FastAPI + Ядро Python
- **W1.1 (6 год) — Старт, Traceback, `Decimal` і мутація:** ставимо `uv` + Python 3.12 + Git + `ruff`; фіксимо реальні баги в `src/logic/cart.py` і `delivery.py`; розбираємо `mutable` vs `immutable` і читання `Traceback` знизу вгору.
- **W1.2 (6 год) — `dataclass`, словники $O(1)$ і `pytest`:** моделі `Product`/`CartItem`/`Order`, каталог із залишками, пошук товару за $O(1)$ у `dict`, перші автотести в `pytest`.
- **W1.3 (6 год) — Файли/JSON, Винятки, Логи і Генератори:** тимчасове збереження замовлень у JSON, контекстний менеджер `with`, правильна обробка помилок (`try/except`), генератори `yield` на потоковому читанні CSV.
- **W1.4 (6 год) — Живий FastAPI + Pydantic v2 + Декоратори:** перші ендпоінти магазину (`/health`, `/products`, `/orders`), Swagger (`/docs`), чесні HTTP-статуси, як працюють замикання й декоратори (`@app.post`).
- **W1.5 (6 год) — Шарова архітектура і Dependency Injection:** розносимо `api/`, `schemas/`, `services/`, `repositories/`, `core/config.py` (`.env`), ін’єкція через `Depends()` + тести з підміною сховища.

### Тиждень 2 (32 год): PostgreSQL, SQLAlchemy 2.0, Міграції, Транзакції та Індекси
- **W2.1 (6 год) — PostgreSQL у Docker + Чистий SQL:** перший `docker-compose.yml` із Postgres 16, 4 базові таблиці, практика `JOIN`, `GROUP BY` у `psql`, захист від SQL-ін’єкцій.
- **W2.2 (7 год) — SQLAlchemy 2.0 (async) + Alembic:** ORM-моделі, підміна JSON-сховища на Postgres-репозиторій, Connection Pool, міграції `alembic upgrade/downgrade`.
- **W2.3 (7 год) — Транзакції (ACID), `FOR UPDATE` та `Idempotency-Key`:** атомарний checkout; тест із 2 одночасними покупцями на останній товар (захист від `stock = -1`); захист від подвійної оплати.
- **W2.4 (6 год) — Індекси, `EXPLAIN ANALYZE`, N+1 і Пагінація:** 50 000 тестових замовлень, відтворюємо й лікуємо проблему **N+1** (`selectinload`), додаємо складений B-tree індекс і дивимося реальне прискорення в `EXPLAIN ANALYZE`.
- **W2.5 (6 год) — Інтеграційні тести в Postgres + Реальний Bug-Hunt (`G09`):** `pytest-asyncio` + `httpx.AsyncClient` проти реальної тестової БД + самостійний пошук і фікс реального бага в модулі звітів.

### Тиждень 3 (34 год): Безпека (JWT), GIL/Asyncio, Зовнішній API, Redis і Логи
- **W3.1 (7 год) — JWT (Access/Refresh), Argon2 і Ролі (RBAC):** реєстрація, логін, захист від IDOR (покупець не бачить чужих замовлень), адмінські маршрути.
- **W3.2 (7 год) — GIL, Event Loop і Конкурентність:** `asyncio` vs `threading` vs `multiprocessing`; чому `time.sleep()` усередині `async def` вішає весь FastAPI; `TaskGroup`, `Semaphore`, таймаути.
- **W3.3 (6 год) — Надійний HTTP-клієнт зовнішнього API (`httpx`):** симуляція платіжного/доставкового сервісу з таймаутами, `retry` (тільки на `5xx`/timeout, не на `400`) і тестами без інтернету.
- **W3.4 (7 год) — Redis (кеш + Rate Limiting):** контейнер Redis, кешування каталогу (`Cache-Aside` + TTL + інвалідація при зміні ціни), обмеження спроб логіну (`429 Too Many Requests`), graceful degradation.
- **W3.5 (7 год) — Observability (Middleware, JSON-логи, Healthchecks):** наскрізний `X-Request-ID`, замір latency, секрети не потрапляють у логи, `/health/live` vs `/health/ready`.

### Тиждень 4 (32 год): 2-й Мікросервіс, Черга, Docker Compose, CI і Пробна співбесіда
- **W4.1 (7 год) — Черга подій (Event-Driven) і Outbox:** виносимо побічні ефекти з `POST /orders` — публікуємо `order.created` після коміту; гарантії *at-least-once* + ідемпотентність + ідея Transactional Outbox.
- **W4.2 (7 год) — 2-й мікросервіс `notification-service` + Mailpit:** автономний воркер без доступу до БД магазину, захист від дублів за `event_id`, підтвердження обробки (`XACK`/`ACK`), retry, Dead Letter Queue (DLQ), `graceful shutdown`, живі листи-чеки в `localhost:8025`.
- **W4.3 (6 год) — Multi-stage Dockerfiles + Єдиний `docker-compose.yml`:** увесь магазин із 2 сервісами, БД, Redis і Mailpit піднімається однією командою; мережі, `volumes`, `healthcheck`.
- **W4.4 (6 год) — CI на GitHub Actions + Реліз:** автопрогін `ruff` + `pytest` на кожен push/PR, портфолійний `README.md` зі схемою архітектури й чесним описом системи.
- **W4.5 (6 год) — Фінальна пробна співбесіда (60 хв):** захист свого проєкту (12 запитань), 20 хв Live Debugging 2 багів, 20 хв Mini System Design («як масштабувати магазин у 1000 разів»).

### Формат кожного заняття (5 кроків, ~45–60 хв)
1. **Бізнес-задача (2 хв):** навіщо це магазину.
2. **Рух даних + механіка «під капотом» (5–8 хв):** без академічної води.
3. **AI Driver пише чистий код `#`-блоками (15–20 хв):** одразу запускаємо робочу версію.
4. **Твоя практика — Micro-edit або Bug-hunt (10–15 хв):** передбачаєш результат → сам правиш 3–10 рядків або ловиш баг через дебагер/`pytest`.
5. **2 питання зі співбесіди (5 хв):** відповідаєш своїми словами → фіксуємо у твоєму `INTERVIEW_BANK.md` (за 4 тижні збереться 40+ власних відточених відповідей!).

---

## 5. Як насправді перевіряють код і баги на співбесідах (+ чекліст)

### 4 реальні формати перевірки в IT-компаніях
1. **Live-coding із мисленням вголос (15–30 хв):** не олімпіадна математика, а практичні задачі рівня:
   - групування/підрахунок через `dict` за один прохід $O(n)$;
   - видалення дублікатів зі збереженням порядку через `seen = set()`;
   - SQL-запит із `JOIN` / `LEFT JOIN ... IS NULL` / `GROUP BY`;
   - пошук і фікс 2–3 багів у готовій функції на 20 рядків.
2. **Code Review / Bug-hunting (15–20 хв):** показують 30 рядків коду й питають: *«Що тут зламається в проді?»*.
3. **Тестове (Take-home) + захист коду:** перевіряють не факт наявності коду, а чи ти справді розумієш кожне рішення й можеш внести маленьку правку наживо.
4. **Діалог по теорії та сценаріях:** *«Сторінка каталогу стала відкриватися 4 секунди — з чого почнеш шукати причину?»*.

> **Що реально цінують інтерв’юери:** уточнювальні питання перед кодом (*«а якщо список порожній? а якщо ціна від’ємна?»*), спокійне пояснення ходу думок, уміння прочитати `Traceback` знизу вгору й чесність, а не зубріння синтаксису напам’ять.

### Інструменти, якими розробники щодня аналізують код і ловлять баги
- **VS Code Debugger** (червона крапка breakpoint → програма стає на паузу, бачиш усі змінні й стек викликів у реальному часі — у 10 разів краще за `print`).
- **`pytest`** (автоматична перевірка крайніх випадків і захист від повернення багів).
- **`ruff`** (підсвічує типові баги й кривий стиль ще до запуску коду).
- **Pylance / `mypy`** (ловить плутанину типів `"1000"` vs `1000` прямо в редакторі).
- **Swagger UI (`/docs`)** + **JSON-логи** + **`EXPLAIN ANALYZE`** у PostgreSQL.

### Живий приклад: 2 реальні баги + 1 архітектурна міна ВЖЕ в твоєму `src/`
1. **Баг у [src/logic/delivery.py](file:///Users/mac/Library/Mobile%20Documents/com~apple~CloudDocs/database/base/python/src/logic/delivery.py):** якщо кошик порожній (`subtotal == 0`), умова `0 >= 1000` дає `False`, і магазин виставляє рахунок **100 грн за доставку порожнього кошика**.
2. **Баг у [src/logic/cart.py](file:///Users/mac/Library/Mobile%20Documents/com~apple~CloudDocs/database/base/python/src/logic/cart.py):** `change_quantity` спокійно приймає `-2` (магазин стає «винен» гроші покупцю) і **мовчки** нічого не робить, якщо товар не знайдено (тихий провал замість помилки).
3. **Архітектурна міна у [src/main.py](file:///Users/mac/Library/Mobile%20Documents/com~apple~CloudDocs/database/base/python/src/main.py):** функція напряму змінює глобальний список `cart_items` із `src/data/cart.py`. На веб-сервері з двома покупцями одночасно це миттєво перемішає їхні кошики — саме з виправлення цих трьох речей ми й почнемо День 1 (`W1.1`)!
