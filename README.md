# CORPUS TERRAE — Storefront & Commerce Core (`corpus-store`)

> Part of the **CORPUS TERRAE** 4-repository microservices ecosystem (`Database-per-Service` · FastAPI · PostgreSQL 18 · Docker Compose).

**Live Deployment:** [corpus-store.vercel.app](https://corpus-store.vercel.app) · **Health Check:** [`/api/v1/health`](https://corpus-store.vercel.app/api/v1/health)

## Ecosystem Repositories

| Repository | Role | Live Deployment | DB Schema | Pytest Suite |
|---|---|---|---|---|
| **[`corpus-store`](https://github.com/SviatMM/corpus-store)** *(this repo)* | Omnichannel E-Commerce Modular Monolith + Outbox Relay | [corpus-store.vercel.app](https://corpus-store.vercel.app) | 41 tables · 58 indexes | 233 tests (148 unit · 85 integration) |
| **[`corpus-bank`](https://github.com/SviatMM/corpus-bank)** | Independent Virtual PSP & Double-Entry Ledger | [corpus-bank.vercel.app](https://corpus-bank.vercel.app) | 10 tables · 14 indexes | 58 tests (24 unit · 34 integration) |
| **[`corpus-crm`](https://github.com/SviatMM/corpus-crm)** | Customer 360, Deals Kanban, Tickets & Concierge | [corpus-crm-phi.vercel.app](https://corpus-crm-phi.vercel.app) | 27 tables · 43 indexes | 67 tests (38 unit · 29 integration) |
| **[`corpus-infra`](https://github.com/SviatMM/corpus-infra)** | Multi-Service Docker Compose Orchestration | — | **Total: 78 tables · 115 indexes** | **Total: 358 tests** |

## Architecture & Engineering Highlights

- **Strict 4-Layer Modular Monolith (`src/`):**
  - `src/routers/` (FastAPI HTTP transport) → `src/schemas/` (Pydantic v2 DTOs) → `src/services/` & `src/logic/` (pure Python business rules, zero FastAPI/SQL imports) → `src/repositories/` & `src/db/` (PostgreSQL 18 via `psycopg3` connection pooling).
- **Omnichannel Inventory & Concurrency:**
  - Supports 1 central warehouse (`WH-KYIV-HUB`) and 4 retail pickup locations (`ST-KYIV`, `ST-LVIV`, `ST-ODESA`, `ST-KHARKIV`).
  - Prevents overselling and deadlocks via deterministic row-level locking (`SELECT ... FROM inventory ... ORDER BY variant_id FOR UPDATE`).
- **Reliable Cross-Service Integration:**
  - **Transactional Outbox** (`outbox_events` + background relay worker) for guaranteed event delivery to `corpus-crm` and `corpus-bank`.
  - **Timestamp-bound HMAC-SHA256** signing (`hmac.compare_digest`) for webhook and service-to-service authentication.
- **Security & Financial Integrity:**
  - Strict `Decimal` money arithmetic (`NUMERIC` in PostgreSQL), parameterized SQL (`%s`), IDOR ownership checks, and an XSS-safe Vanilla JS storefront (`zero .innerHTML`).
- **Quality Tooling:** `pytest`, `mypy`, `ruff`, `alembic` migrations, Python 3.12 (`uv`).

## Quick Start (Local)

```bash
uv sync
uv run pytest tests/unit -q      # Run offline unit tests (148 passed)
uv run ruff check .              # Static linting
uv run mypy src                  # Type checking
uv run uvicorn api:app --app-dir src --reload --port 8000
```

For full multi-container local setup (3 PostgreSQL 18 instances + 3 APIs + 3 outbox relays + 3 init migrators), see [`corpus-infra`](https://github.com/SviatMM/corpus-infra).
