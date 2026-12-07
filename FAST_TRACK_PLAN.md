# 4-тижневий Python Backend Fast-Track (метод вертикальних зрізів)

**Ціль:** за **~100–150 годин (4 тижні)** виростити поточний прототип у `src/` у повноцінний портфолійний бекенд інтернет-магазину з двома сервісами, реальною БД, кешем, Docker Compose і тестами — та підготуватися до реальних технічних співбесід.

**Цільовий стек:** Python 3.12 (`uv`) · FastAPI · Pydantic v2 · PostgreSQL 16 · SQLAlchemy 2.0 (async) · Alembic · JWT/Argon2 · Redis (Cache + Streams) · Mailpit · Docker Compose · `pytest` · `ruff` · GitHub Actions.

---

## Тиждень 1 (30 год): Від скрипта кошика до живого FastAPI + Ядро Python

- [ ] **W1.1 (6 год) — Старт середовища, `Decimal`, мутація даних і `Traceback`**
  - *Зріз у магазині:* `uv` + Python 3.12 + `pyproject.toml` + `ruff` + Git; переведення цін на `Decimal`; виправлення 2 реальних багів (`delivery.py`, `cart.py`) та прибирання прямої мутації глобального кошика; власні винятки в `src/core/exceptions.py`.
  - *Під капотом:* посилання в пам’яті (`mutable` vs `immutable`), точність грошей (`Decimal` vs `float`), читання `Traceback` знизу вгору.
  - *Активна перевірка:* мікро-правка правила кількості / порожнього кошика + прогноз результату.

- [ ] **W1.2 (6 год) — `dataclass`, словники $O(1)$ і перші `pytest`-тести**
  - *Зріз у магазині:* моделі `Product`, `CartItem`, `Order` через `@dataclass`; каталог зі залишками (`stock`); функція `checkout_cart()`; перший набір тестів у `tests/unit/`.
  - *Під капотом:* хеш-таблиці `dict`/`set` ($O(1)$) проти `list` ($O(n)$), область видимості (LEGB), композиція vs успадкування.
  - *Активна перевірка:* перевести пошук товару на `dict` + дописати граничний тест (`999.99` vs `1000.00` грн).

- [ ] **W1.3 (6 год) — Файли (JSON/CSV), винятки, логування та генератори**
  - *Зріз у магазині:* збереження замовлень у JSON між запусками, експорт звіту в CSV, структуровані логи (`logging`), потокове читання прайсу.
  - *Під капотом:* контекстні менеджери (`with`), ієрархія `Exception`, генератори та `yield` (робота без перевантаження RAM).
  - *Активна перевірка:* розділити 3 види файлових помилок + тест із `tmp_path`.

- [ ] **W1.4 (6 год) — Перший живий FastAPI Backend + Pydantic v2 + Декоратори**
  - *Зріз у магазині:* HTTP-маршрути `GET /health`, `GET /products`, `POST /orders`, `GET /orders/{id}`; контракти Pydantic v2; Swagger (`/docs`); чесні HTTP-статуси (`201`, `400`, `404`, `409`, `422`).
  - *Під капотом:* анатомія HTTP і шлях запиту (`Uvicorn → FastAPI → Pydantic → Service`), замикання та декоратори (`@app.post`).
  - *Активна перевірка:* додати валідацію `Field(gt=0)` і перевірити `422` vs `201` через `TestClient`.

- [ ] **W1.5 (6 год) — Шарова архітектура і Dependency Injection (`Depends`)**
  - *Зріз у магазині:* рознесення на `api/`, `schemas/`, `services/`, `repositories/`, `core/config.py` (`.env`); ін’єкція залежностей через `Depends()`; тести з підміною сховища.
  - *Під капотом:* поділ відповідальностей (Separation of Concerns), `Protocol` (інтерфейси для легкої заміни JSON → PostgreSQL).
  - *Активна перевірка:* підмінити сховище через `app.dependency_overrides` + бліц-інтерв’ю по Тижню 1.

---

## Тиждень 2 (32 год): PostgreSQL, SQLAlchemy 2.0, Міграції, Транзакції та Індекси

- [ ] **W2.1 (6 год) — PostgreSQL у Docker + Чистий SQL і зв’язки таблиць**
  - *Зріз у магазині:* перший `docker-compose.yml` (PostgreSQL 16); таблиці `users`, `categories`, `products`, `cart_items`, `orders`, `order_items`; практичні запити `JOIN` і `GROUP BY` у `psql`.
  - *Під капотом:* `PK`/`FK`/`CHECK`/`UNIQUE`, знімок ціни в `order_items`, параметризовані запити проти SQL Injection.
  - *Активна перевірка:* написати SQL-запит «топ-3 найприбутковіші товари за день».

- [ ] **W2.2 (7 год) — SQLAlchemy 2.0 (async) + Alembic міграції**
  - *Зріз у магазині:* ORM-моделі (`Mapped`/`mapped_column`), підміна JSON-сховища на реальний `PostgresRepository`, перші міграції Alembic (`upgrade`/`downgrade`).
  - *Під капотом:* Connection Pool, життєвий цикл `AsyncSession` (`flush` vs `commit`), чому не використовують `create_all()` у проді.
  - *Активна перевірка:* додати колонку в модель, згенерувати й перевірити Alembic-міграцію.

- [ ] **W2.3 (7 год) — Транзакції (ACID), `SELECT ... FOR UPDATE` та `Idempotency-Key`**
  - *Зріз у магазині:* атомарний checkout (перевірка складу → списання → створення замовлення → очистка кошика); захист від подвійного кліку через `Idempotency-Key`.
  - *Під капотом:* ACID, рівні ізоляції PostgreSQL, race condition (двоє купують останню каву), захист від deadlock (`ORDER BY id`).
  - *Активна перевірка:* тест із 2 конкурентними запитами на `stock = 1` (один `201`, інший `409`, у базі `0`).

- [ ] **W2.4 (6 год) — Індекси, `EXPLAIN ANALYZE`, проблема N+1 і пагінація**
  - *Зріз у магазині:* 50 000 тестових замовлень, пагінація й фільтри `GET /orders`, лікування N+1 через `selectinload`, складений B-tree індекс `(user_id, created_at DESC)`.
  - *Під капотом:* B-tree індекси ($O(\log n)$ vs ціна запису), читання `EXPLAIN ANALYZE` (`Seq Scan` vs `Index Scan`), Lazy vs Eager loading.
  - *Активна перевірка:* порівняти кількість запитів до/після `selectinload` і час у `EXPLAIN ANALYZE` до/після індексу.

- [ ] **W2.5 (6 год) — Інтеграційні тести з реальним Postgres + Bug-Hunt**
  - *Зріз у магазині:* `pytest-asyncio` + `httpx.AsyncClient` проти тестового Postgres + реальна задача на пошук і виправлення бага у звіті (`src/reports/summary.py`).
  - *Під капотом:* піраміда тестів, цикл виправлення бага (відтворення → червоний тест → мінімальний diff → зелений тест).
  - *Активна перевірка:* самостійний Bug-Hunt + регресійний тест + міні-інтерв’ю по Тижню 2.

---

## Тиждень 3 (34 год): Безпека (JWT), GIL/Asyncio, Зовнішній API, Redis і Логи

- [ ] **W3.1 (7 год) — Автентифікація (JWT Access/Refresh), Argon2 і ролі (RBAC)**
  - *Зріз у магазині:* `/auth/register`, `/login`, `/refresh`, `/logout`, `/me`; ролі `customer`/`admin`; захист від доступу до чужих замовлень (IDOR).
  - *Під капотом:* автентифікація (401) vs авторизація (403), будова JWT (підпис != шифрування), сіль і хешування Argon2.
  - *Активна перевірка:* тести на доступ User A до замовлення User B (`403`/`404`) та прострочений токен (`401`).

- [ ] **W3.2 (7 год) — GIL, Event Loop (`asyncio`) і конкурентність без міфів**
  - *Зріз у магазині:* паралельне оновлення цін/даних через `asyncio.TaskGroup`, `Semaphore` і таймаути.
  - *Під капотом:* що таке GIL, коли `asyncio` vs `threading` vs `multiprocessing`, чому `time.sleep()` у `async def` блокує весь FastAPI.
  - *Активна перевірка:* знайти й виправити блокуючий виклик у `async`-ендпоінті, довівши заміром.

- [ ] **W3.3 (6 год) — Надійний HTTP-клієнт зовнішнього сервісу (`httpx`)**
  - *Зріз у магазині:* клієнт оплати/доставки з таймаутами, обмеженим `retry` + backoff лише на тимчасові збої (`5xx`/timeout) і тестами через `MockTransport`.
  - *Під капотом:* підміна транспорту в тестах, ризик сліпого retry на списання грошей, концепція Circuit Breaker.
  - *Активна перевірка:* тест, де `503` повторюється до успіху, а `400` зупиняється одразу.

- [ ] **W3.4 (7 год) — Redis: кешування каталогу, інвалідація і Rate Limiting**
  - *Зріз у магазині:* контейнер Redis 7; кеш `GET /products` (TTL 60 с) з інвалідацією при зміні ціни адміном; ліміт спроб логіну (`429 Too Many Requests`).
  - *Під капотом:* Cache-Aside, інвалідація кешу, graceful degradation при падінні Redis.
  - *Активна перевірка:* перевірити по SQL-логах cache HIT/MISS і миттєве оновлення після зміни ціни.

- [ ] **W3.5 (7 год) — Observability: Request-ID Middleware, JSON-логи і Healthchecks**
  - *Зріз у магазині:* `X-Request-ID`, замір latency, чисті JSON-логи без секретів, `/health/live` і `/health/ready`.
  - *Під капотом:* Middleware vs `Depends`, liveness vs readiness probes.
  - *Активна перевірка:* зупинити Redis, перевірити `200` vs `503` на health-ендпоінтах + міні-інтерв’ю по Тижню 3.

---

## Тиждень 4 (32 год): 2-й Мікросервіс, Черга подій, Docker Compose, CI і Співбесіда

- [ ] **W4.1 (7 год) — Події замовлень і черга (Redis Streams) + ідея Outbox**
  - *Зріз у магазині:* `EventPublisher` після `COMMIT` публікує подію `order.created` у потік `orders:events` (Redis Streams); оформлення замовлення відповідає миттєво.
  - *Під капотом:* синхронний HTTP vs асинхронна черга, *at-least-once* + ідемпотентність, порівняння Redis Streams / RabbitMQ / Kafka, патерн Transactional Outbox.
  - *Активна перевірка:* оформити замовлення й проінспектувати живу подію в Redis Stream.

- [ ] **W4.2 (7 год) — 2-й мікросервіс `notification_service` + Mailpit**
  - *Зріз у магазині:* автономний воркер без доступу до PostgreSQL магазину читає `orders:events` через Consumer Group (`XREADGROUP` / `XACK`), відсікає дублі за `event_id` і надсилає справжні листи-чеки в **Mailpit** (`localhost:8025`).
  - *Під капотом:* правило **Database per Service**, `XACK`, retry, Dead Letter Queue (DLQ), graceful shutdown (`SIGTERM`).
  - *Активна перевірка:* зупинити воркер, створити 2 замовлення, підняти воркер — побачити обидва листи-чеки в Mailpit без дублів.

- [ ] **W4.3 (6 год) — Multi-stage Dockerfiles і єдиний `docker-compose.yml`**
  - *Зріз у магазині:* запуск усього магазину (`store-api`, `notification-service`, `postgres`, `redis`, `mailpit`) однією командою `docker compose up` із `healthcheck` та `volumes`.
  - *Під капотом:* Image vs Container, кешування шарів, Docker-мережі, збереження даних після `docker compose down`.
  - *Активна перевірка:* перезапустити стек і довести, що дані в БД збереглися без локального Python.

- [ ] **W4.4 (6 год) — GitHub Actions CI + Портфолійний `README.md`**
  - *Зріз у магазині:* `.github/workflows/ci.yml` (`ruff` + `pytest` із Postgres/Redis), фінальний `README.md` зі схемою архітектури та інструкцією запуску.
  - *Під капотом:* CI Quality Gates, командний Git-процес (гілка → PR → diff → merge).
  - *Активна перевірка:* зламати правило в гілці, побачити падіння перевірки, виправити й злити чистий коміт.

- [ ] **W4.5 (6 год) — Фінальна пробна співбесіда (60 хв)**
  - *Зріз у магазині:* повне наскрізне демо системи від `docker compose up` до листа-чека в Mailpit.
  - *Перевірка:* 20 хв захист проєкту (12 запитань із `INTERVIEW_BANK.md`) + 20 хв Live Debugging 2 багів + 20 хв Mini System Design.
