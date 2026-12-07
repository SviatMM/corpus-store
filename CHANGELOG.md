# Changelog

Усі суттєві зміни проєкту **CORPUS TERRAE × CORPUS BANK** фіксуються в цьому файлі.

Формат базується на [Keep a Changelog](https://keepachangelog.com/uk/1.1.0/), а нумерація версій — на **Semantic Versioning 2.0.0** (`MAJOR.MINOR.PATCH`):
- `0.MINOR.PATCH` — активна розробка до першого production-релізу `1.0.0`.
- `MINOR` (`0.5.0 → 0.6.0`) — новий продуктовий функціонал або великий архітектурний модуль.
- `PATCH` (`0.5.0 → 0.5.1`) — виправлення багів, безпеки або тестів без зміни контракту.
- Коміти ведуться у форматі **Conventional Commits** (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`).

---

## [Unreleased] — Цільова версія `v0.6.0` (Спринт C: Продуктовий прорив)

### Заплановано у `v0.6.0`
- **Фасетний каталог і пагінація:** фільтрація `GET /api/v1/products` за `size`, `color`, `min_price`, `max_price`, `in_stock`, `location_id`, `sort`, `page`, `limit` + живі категорії з `GET /api/v1/categories` + мульти-фото галерея й індикатори 0-залишку в картці товару.
- **Рушій промокодів (Promo Engine):** `max_uses`, `used_count`, `per_user_limit`, `is_active` у `promo_codes`, атомарне списання лімітів, адмін CRUD `/api/v1/admin/promos`, публічний `POST /api/v1/promos/validate` (без хардкоду в JS).
- **Кабінет клієнта і Звірка з банком (`Reconciliation`):** таймер 15-хв резерву, шкала етапів замовлення, кнопка «Повторити замовлення», адмін-екран звірки `store_db.payments ↔ bank_db.invoices` і ручний retry рефандів з `outbox_events`.
- **Повний PIM + Вибране (`Wishlist`) + Аналітика продажів:** редагування товарів/колекцій/SKU у Студії, таблиця `wishlist_items`, адмін-аналітика (GMV, середній чек, канали, Low-Stock Alerts).

### Наступні віхи до `v1.0.0`
- **`v0.7.0` (Спринт B — CI/CD & Quality):** GitHub Actions CI, `mypy`, розширені правила `ruff` (`S,ASYNC,PT,DTZ,BLE`), ізольована `store_test_db`.
- **`v0.8.0` (Спринт D.1 — Async Core):** `SQLAlchemy 2.0 (async)` + `Alembic` міграції + `Argon2id` + `HttpOnly` refresh-cookie.
- **`v0.9.0` (Спринт D.2 — Event-Driven):** `Redis` (Cache + Rate Limiting + Streams) + Outbox Relay Worker + мікросервіс `notification_service/` + Mailpit.
- **`v1.0.0`:** Production-ready реліз.

---

## [0.5.0] — 2026-12-07 · P0 Hardening, 60 Tests, Knowledge Base & Git Init

### Виправлено (Security, Concurrency, Financial & UI P0)
- **Фінанси й State Machine:** закрито обхід `CORPUS BANK` через `/pay` (`409`); виправлено повернення коштів у банку при скасуванні оплачених замовлень адміном та клієнтом у статусі `packing`; додано надійний `payment.refund_retry_required` в `outbox_events` при збої банку; впроваджено сувору State Machine (`delivered`/`cancelled`/`refunded`/`expired` — термінальні); чекаут перевіряє `p.status = 'published'`.
- **Конкурентність і Event Loop:** винесено синхронну обробку вебхуків у `run_in_threadpool` (`src/routers/webhooks.py`); усунуто ризики deadlock у `release_expired_reservations` і `publish_collection`; додано `FOR UPDATE` на `cards` і перевірку `exp_month/exp_year` у `CORPUS BANK`; додано `UniqueViolation`-безпечну ідемпотентність інвойсів.
- **Безпека та `Pydantic ↔ CHECK`:** додано `Content-Security-Policy` на `:8000` і `:8001`; усі 4 порти Docker прив'язано лише до `127.0.0.1`; `hmac.compare_digest` для ключів мерчантів у банку; синхронізовано 8 межових перевірок `Pydantic ↔ PostgreSQL CHECK`; замінено f-string SQL у `stats_repo.py` на `psycopg.sql.Identifier`; виправлено AppleScript injection та історичний флуд у `scripts/mac_bank_notifier.py`.
- **Вітрина (`src/static/`):** усунуто живі `422` в адмінці (COD + кнопка `У пакування` + `expired`) і Студії PIM (`None → ""`, ліміт 5 МБ); зупинено витік `bankPollTimer`, додано перевірку `event.origin` у `postMessage`, прямі посилання на квитанцію банку та обробку `?paid_order=`.

### Додано
- **60 автотестів (`pytest`):** додано параметризовані юніт- та інтеграційні тести `tests/unit/test_p0_security_and_bank.py` і `tests/integration/test_p0_flows.py`.
- **AI-скіли, правила та Research Factory:** 6 нових книжкових скілів (Python idioms, Asyncio, Hypermodern Tooling, Interview Drill, Refactoring.Guru, Cheat Sheets), локальні правила `src/AGENTS.md`, `bank_service/AGENTS.md`, `tests/AGENTS.md`, і 10-лінзова фабрика `research_factory/` із `SECURITY_AND_INJECTION_GUARD.md`.
- **Git + SemVer:** структурована історія комітів, `.gitignore`, `CHANGELOG.md` і тег `v0.5.0`.

---

## [0.4.0] — 2026-12-07 · Незалежний мікросервіс `CORPUS BANK` та 34+10 `CHECK`

### Додано
- Незалежний фінтех-сервіс `bank_service/` (`bank_db :5434`, 6 таблиць, Double-Entry Ledger `SUM(signed_amount) = 0`, HMAC-SHA256 Webhooks, Hosted Checkout `/pay/{id}`, квитанції `CB-*`, реальні рефанди, `scripts/mac_bank_notifier.py`).
- 34 іменованих `chk_*` обмеження в `store_db` + 10 `chk_bank_*` у `bank_db` (Defense in Depth).
- Оновлена ER-дошка в FigJam (31 сутність: «пікмі» Концептуальний рівень + 25-табличний Логічний рівень `store_db` + 6-табличний `bank_db`).

---

## [0.3.0] — 2026-12-07 · Колекції (M:N), Lookbook та Студія каталогу (PIM)

### Додано
- Розширення `store_db` з 21 до **25 таблиць**: `collections`, `collection_products` (M:N), `lookbooks`, `lookbook_products` (M:N).
- 4-та роль RBAC `merchandiser`, життєвий цикл товару PIM (`draft → in_review → published → archived`), Студія каталогу (`/api/v1/studio/*`) і завантаження медіа з перевіркою magic bytes.
- Ідемпотентний генератор демо-даних (`src/db/seed_demo_data.py`).

---

## [0.2.0] — 2026-12-06 · Омніканальний Модульний Моноліт (21 таблиця) + Вітрина + Docker

### Додано
- Шарова архітектура FastAPI (`routers → schemas → services/logic → repositories → db`), 21 таблиця PostgreSQL 18, 1 склад `WH-KYIV-HUB` + 4 бутики + 2 постачальники, least-privilege роль `corpus_app`.
- Auth 2.0 (JWT + Refresh Token Rotation + Lockout + 3-рольовий RBAC + IDOR-захист), жива доставка (Нова Пошта API v2 + Укрпошта/Meest OSM), 3-кроковий Checkout 2.0, ПРРО, Transactional Outbox.
- Модульний editorial-фронтенд (`src/static/`, 0 `.innerHTML`), Docker Compose стек.

---

## [0.1.0] — 2026-11-28 · Фундамент і чиста бізнес-логіка

### Додано
- Базова структура Python 3.12 (`uv`, `ruff`, `pytest`), чисті доменні модулі `src/logic/` (`Decimal`, стратегії доставки й промокодів) та навчальний план `Python_Learning_Path_UA/`.
