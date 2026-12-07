---
name: corpus-backend-architecture
description: >-
  Reference and engineering rules for the CORPUS TERRAE Python Modular Monolith
  backend (`src/api.py`, `src/core/`, `src/schemas/`, `src/routers/`,
  `src/services/`, `src/repositories/`, `src/logic/`, `tests/`). Activate
  whenever writing, refactoring, debugging, extending, or reviewing Python
  backend code, FastAPI endpoints, Pydantic DTOs, shipping integrations, or
  unit tests.
---

# CORPUS TERRAE — Архітектура Python-бекенду (Модульний Моноліт)

## 1. Структура шарів і суворі межі залежностей

```text
src/
├── api.py              # Точка входу FastAPI (lifespan, SKIP_STARTUP_DDL, security headers, LOG_SQL, /api/v1/health)
├── core/               # Конфіг (Settings), доменні винятки (StoreError..TooManyRequestsError), крипто/JWT (security.py)
├── schemas/            # Pydantic v2 DTO: auth, cart, order, supply, admin (Literal, Field constraints, split ПІБ)
├── routers/            # FastAPI APIRouter + DI (deps.py: CurrentUser, StaffUser, AdminUser): auth, catalog, cart, orders, shipping, supply, admin
├── services/           # Оркестрація бізнес-сценаріїв + інтеграції (shipping_service.py, admin_service.py). НУЛЬ `fastapi` і сирого SQL
├── logic/              # Чисті функції та Strategy (auth, cart, catalog, delivery, fulfillment, payment, promo, supply)
├── repositories/       # Єдиний шар із SQL-запитами до PostgreSQL (`psycopg`: user, catalog, cart, order, supply, stats, admin)
├── db/                 # Підключення + TracingCursor (connection.py), DDL (schema.sql), least-privilege ролі (roles.sql), сідінг (seed.py)
├── reports/            # Навчальний модуль (НЕ чіпати навмисний баг у summary.py:17 без запиту!)
└── main.py             # CLI-демо чистої бізнес-логіки
```

### Критичні інваріанти
1. **НІКОЛИ не створювати папку `src/api/`** — це затінить модуль `src/api.py` і зламає `PYTHONPATH=src uv run uvicorn api:app`.
2. **Dependency Rule:** `routers → schemas → services/logic → repositories → db`.
   - `services/` і `logic/` ніколи не імпортують `fastapi` і не кидають `HTTPException` — тільки доменні винятки з `src/core/exceptions.py`: `StoreError(400/402)`, `UnauthorizedError(401)`, `ForbiddenError(403)`, `NotFoundError(404)`, `ConflictError(409)`.
3. **Тарифи доставки (узгоджені з фронтендом):** `FREE_DELIVERY_THRESHOLD = Decimal("4000.00")`, `STANDARD_DELIVERY_COST = Decimal("120.00")`; самовивіз — `0.00`.
4. **Контракт кошика (`cart_repo.py`):** кожен елемент `GET /api/v1/cart` обов'язково повертає `product_name`, `unit_price`, `line_total`, `available_qty`, `primary_image` (поруч із `name` і `price`).
5. **Оплата (PCI DSS SAQ-A):** Bogus Bank Sandbox (`POST /api/v1/orders/{id}/pay` приймає тільки `outcome: "approve" | "decline"`; `decline` повертає `402`) + післяплата `payment_method: "cod"` (одразу списує залишок, ставить `status: "packing"` і видає ТТН/код самовивозу).

## 2. 7 живих патернів у кодовій базі
1. **DTO:** `src/schemas/{auth,cart,order,supply}.py` (`CheckoutRequest`, `PayOrderRequest`).
2. **Repository:** `src/repositories/{user,catalog,cart,order,supply,stats}_repo.py`.
3. **Service Layer:** `src/services/{auth,catalog,cart,order,shipping,supply}_service.py`.
4. **Dependency Injection:** `src/routers/deps.py` (`CurrentUser = Annotated[dict, Depends(get_current_user)]`).
5. **Strategy + Factory:** `src/logic/fulfillment.py` (`FulfillmentStrategy`, `WarehouseDeliveryStrategy`, `StorePickupStrategy`, `get_fulfillment_strategy`).
6. **Singleton Config:** `src/core/config.py` (`frozen=True` `Settings` → `settings`).
7. **Idempotency + Transactional Outbox:** `orders.idempotency_key` + `write_outbox()` в `src/db/connection.py`.

## 3. Стандарт коду та обов'язкова перевірка після змін
- 1-рядковий docstring українською у кожному файлі та функції + пронумеровані `# 1.`, `# 2.` бізнес-кроки.
- Після змін обов'язково запускати `ruff format --check`, `ruff check`, `PYTHONPATH=src uv run pytest -v`.
