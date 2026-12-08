# CORPUS TERRAE × CORPUS BANK — Domain Mappings & Research Factory Provenance

> **Призначення:** Збережені доменні мапінги проєкту `CORPUS TERRAE` (`v0.6.0+`) та бібліографічна історія 10-лінзової `research_factory/`, винесені сюди під час очищення універсального `ai-operating-system` (`v0.5.1`).
> Для загальних інженерних правил дивись `ai-operating-system/skills/` та `ai-operating-system/rules/07-python-backend-invariants.md`.

---

## 1. Доменні мапінги модулів `CORPUS TERRAE` × `CORPUS BANK`

| Універсальний патерн (`ai-operating-system`) | Конкретний модуль / артефакт у `CORPUS TERRAE` |
|---|---|
| Value Objects (`LineItem`), валідація дат, стратегія доставки | `src/logic/cart.py`, `src/logic/promo.py`, `src/logic/fulfillment.py` (безкоштовна доставка зі складу `WH-KYIV-HUB` від **`4000.00` UAH**, інакше **`120.00` UAH**; самовивіз із фізичних точок `0.00` UAH) |
| Спільні Pydantic-схеми та `StrictDTO` | `src/schemas/common.py`, `src/schemas/{auth,cart,order,catalog_studio,admin}.py` |
| Unit of Work і декомпозиція God-репозиторіїв | `src/db/uow.py` + `src/routers/deps.py` для розрізання `src/repositories/order_repo.py` (~1 750 LOC) та `src/repositories/admin_repo.py` |
| RBAC ролі й PIM (Студія каталогу) | Ролі `customer | manager | merchandiser | admin`; `src/routers/catalog_studio.py`, `src/services/studio_service.py` (`merchandiser` готує чернетки, публікує та змінює live-ціни тільки `admin`) |
| Пули підключень PostgreSQL та ізольовані БД | `src/db/connection.py` (`store_db`, роль `corpus_app`), `bank_service/src/db.py` (`bank_db`, роль `bank_app`), воркер `release_expired_reservations()` з `LIMIT` |
| Параметризований `pg_trgm`, `unnest` batch, Keyset, статистика таблиць | `src/repositories/catalog_repo.py` (5 батч-запитів `ANY(%s)`, нормалізація `slug`), `src/repositories/supply_repo.py`, `src/repositories/admin_repo.py` (`list_all_users`, `LIMIT 50` vs `LIMIT 25` у `bank_service/src/service.py`), `src/repositories/stats_repo.py` (заміна 26× `SELECT COUNT(*)` на `pg_stat_user_tables`) |
| Transactional Outbox і крос-сервісна звірка | `store_db.outbox_events`, `bank_db.webhook_outbox`, щогодинна звірка в `src/services/admin_service.py` |
| HMAC-SHA256 Anti-Replay вебхуки | `bank_service/src/crypto.py` (підпис заголовка `X-Corpus-Bank-Timestamp` у форматі `f"{ts}.{raw_body}"`), `src/routers/webhooks.py`, `src/services/bank_client.py` |
| Мікросегментація Docker Compose | Розділення колишньої спільної мережі `corpus_net` у `docker-compose.yml` на `store_internal` (`internal: true`), `bank_internal` (`internal: true`) та `edge_mesh` (`bridge`) |
| Vanilla JS Storefront API контракти | `src/static/js/api.js` (Single-Flight Refresh Mutex), `catalog.js` / `admin.js` (`AbortController` + `reqSeq`), платіжний попап `CORPUS BANK` (3-рівнева перевірка `postMessage` + allowlist `return_url`) |
| Ізоляція тестів і тестування банку | `tests/integration/conftest.py`, `tests/bank/conftest.py`, `tests/bank/test_ledger_concurrency.py`, `tests/integration/test_inventory_race.py` |

---

## 2. Доменна дорожня карта (`v0.8.0+`)

- **Часткові повернення (RMA) та пропорційні знижки:** таблиці `returns`, `return_items`, `order_line_adjustments` (розділення `received_qty` придатного до рестоку vs `damaged_qty`).
- **Аудит-логінг back-office змін:** append-only таблиця `audit_logs` для змін цін, ролей і ручних рефандів.
- **Стандартизована еволюція схем:** перехід із сирого `src/db/schema.sql` на SQLAlchemy 2.0 + Alembic (`NAMING_CONVENTION` + `CREATE INDEX CONCURRENTLY`).
- **Примітка про архівні артефакти навчання:** історичні плани й конспекти проєкту знаходяться в `FAST_TRACK_PLAN.md`, `.agents/skills/`, `research_factory/` та `Python_Learning_Path_UA/`.

---

## 3. Бібліографічне походження синтезу (10-лінзова Research Factory)

Канонічні патерни, що використовуються в цьому проєкті та `ai-operating-system`, були синтезовані 10-агентною `research_factory/` (`agent_01..10.md`) із таких інженерних джерел:

1. **Python Data Model, Ідіоми та Внутрішня будова:** *Fluent Python* (Luciano Ramalho), *Effective Python* (Brett Slatkin), *Learning / Programming Python 80/20* (Mark Lutz), *Python 3.12 Official Docs*.
2. **Архітектура, Патерни та Рефакторинг:** *Architecture Patterns with Python* (Cosmic Python), *Refactoring.Guru* (GoF 80/20 & Code Smells), *Saleor / Medusa Bounded Contexts*.
3. **Web, Конкурентність та БД:** *FastAPI: Modern Python Web Development* (Bill Lubanovic), *FastAPI Full-Stack Template*, *Python Concurrency with asyncio* (Matthew Fowler), *PostgreSQL 18 Docs*, *SQLNotesForProfessionals*, *AlgorithmsNotesForProfessionals*, *Alembic Docs*, *Microservices Patterns* (Chris Richardson — Transactional Outbox / Saga), *Redis Streams Docs*.
4. **AppSec (Blue Team) та Frontend Contracts:** *Hacking APIs* (Corey Ball — виключно захисні патерни Blue Team), *Cybersecurity Architect's Handbook*, *OWASP API Security Top 10 (2023)*, *You Don't Know JS (YDKJS)*, *MDN Web Docs*.
5. **Тестування, Tooling та DevSecOps:** *Python Testing with pytest* (Brian Okken), *Hypermodern Python Tooling* (Claudio Jolowicz), *Ruff Docs*, *uv Docker Guide*, *Docker Security Best Practices*.
