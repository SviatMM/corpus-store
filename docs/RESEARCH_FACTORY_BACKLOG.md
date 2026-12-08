# Research Factory Backlog — CORPUS TERRAE × CORPUS BANK

**Походження (Provenance):** Витягнуто з `ai-operating-system/docs/reports/2026-12-07-v0.5.0-python-research-factory-synthesis.md` (Розділ 4) під час очищення універсального `ai-operating-system` (`v0.5.1`).  
**Джерело синтезу:** 10 незалежних звітів Research Factory (`research_factory/outputs/agent_01..10.md`: 2 385 рядків, 388 перевірених `file:line` посилань).

---

## Збережений Пріоритетний Беклог Реальних Знахідок (`CORPUS TERRAE` × `CORPUS BANK`)

> Щоб жодна з 388 реальних `file:line` знахідок не загубилась при перенесенні синтезу в `ai-operating-system/`, фіксуємо головні реальні задачі в беклог `CORPUS TERRAE` × `CORPUS BANK`:

### P0 — Критичні (Фінтех, Конкурентність, Безпека)
1. **Синхронний вебхук у платіжному шляху банку + crash-вікно:** `bank_service/src/service.py:126-211, 684-685` — `_deliver_signed_webhook()` робить до 3 спроб × 8 с + `sleep` у threadpool (ризик Threadpool Starvation при 40 оплатах) і не має `webhook_outbox`; `refund_invoice()` (`:693-771`) не шле `invoice.refunded`.
2. **Dual-Write у рефандах + дублікат у `outbox_events`:** `src/services/order_service.py:170-233`, `src/services/admin_service.py:93-134`, `src/repositories/order_repo.py:1431-1452, 1561-1580` — статус `refunded` комітиться до виклику банку, Outbox пишеться лише в `except`; при простроченому вебхуку успішний авто-рефанд не позначає `payment.late_webhook_refund_needed` як `published`, а помилка створює другий дублікат.
3. **Неавтентифіковані клієнтські/адмінські ендпоінти банку:** `bank_service/src/bank_api.py:148-218`, `bank_service/src/service.py:372-390` — відкриті `/dashboard`, `/topup`, `/freeze`, `/events/recent`; `GET /invoices/{id}` повертає всі картки/баланси; `POST /pay` без перевірки власника `card_id`.
4. **Нуль HTTP Rate Limiting & непідписаний `X-Corpus-Bank-Timestamp`:** `src/routers/auth.py:17-48`, `src/routers/catalog_studio.py:93-99`, `bank_service/src/crypto.py:9-17`, `src/routers/webhooks.py:11-26`.
5. **Спільна Docker-мережа `corpus_net` + суперюзер `bank_admin` + відсутній `APP_ENV` у банку:** `docker-compose.yml:149-166` — мікросегментувати на `store_internal` / `bank_internal` / `edge_mesh` + `NOSUPERUSER` роль `bank_app`.

### P1 — Високі (Продуктивність, Архітектура, Гроші)
6. **Відсутній Connection Pool & DB session timeouts:** `src/db/connection.py:34-42`, `bank_service/src/db.py:35-43` — перейти на `psycopg_pool.ConnectionPool` + `lock_timeout`/`statement_timeout` і прибрати sync `init_db()` з `async def lifespan`.
7. **Хибна фінансова звірка (`LIMIT 50` vs `LIMIT 25`):** `src/repositories/admin_repo.py:1011` vs `bank_service/src/service.py:888` — замовлення #26–#50 дають хибні `missing_in_bank`.
8. **Витік `float` у грошах:** `src/schemas/cart.py:21-35`, `src/logic/catalog.py:10-20`, `bank_service/src/db.py:53-55` (`money_float`) — перевести на `Decimal` / фіксовані рядки.
9. **CQS-порушення (Write-on-Read у `GET`) + необмежений `release_expired_reservations()`:** `src/repositories/order_repo.py:43-58, 1748`, `src/repositories/admin_repo.py:93, 768` — винести у воркер із `LIMIT`.
10. **Refresh Token Reuse Detection + PBKDF2 100k → Argon2id / 600k + Merchandiser live-price BFLA:** `src/repositories/user_repo.py:199-215`, `src/core/security.py:17-19`, `src/routers/catalog_studio.py:102-108`.
11. **God-репозиторії та `response_model`:** декомпозувати `order_repo.py` (~1 750 LOC) та `admin_repo.py` через Unit of Work, прибрати `schemas.*`/`actor["role"]` з репозиторіїв, додати `response_model` і `StrictDTO(extra="forbid")`.

### P2 — Середні (Тести, Індекси, Фронтенд, Доменна Зрілість)
12. **Ізольована `test_db` + `conftest.py` + `TestClient(app)` + тести банку/гонок:** зараз тести використовують сирий ASGI-харнес без `lifespan` і працюють проти dev БД; `bank_service/` потребує тестів Ledger/гонок.
13. **Індекси PG18, `stats_repo` та `unnest`:** додати `GIN pg_trgm`, partial `outbox_events`, `payments(provider, created_at DESC)`, замінити 26× `COUNT(*)` на `pg_stat_user_tables`, прибрати `LIMIT`-less `list_all_users` та N+1 DML у циклах.
14. **Vanilla JS контракти:** додати Single-Flight refresh mutex у `js/api.js`, `AbortController` + `reqSeq` у пошук/таби, allowlist `return_url` на банку, прибрати дубльовані тарифи/промо в гостьовому кошику, замінити `setInterval` на `createSafePoller`.
15. **Доменна еволюція (`v0.8.0+`):** `returns`/`return_items` (RMA), `order_line_adjustments`, `audit_logs`, `NAMING_CONVENTION` + Alembic, GitHub Actions CI + `mypy` + розширений `ruff`.
