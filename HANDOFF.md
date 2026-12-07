# HANDOFF: актуальний стан проєкту CORPUS TERRAE

> У будь-якому новому чаті Antigravity автоматично підвантажує [`AGENTS.md`](AGENTS.md) і тематичні скіли з `.agents/skills/corpus-*`.
> Цей файл дає швидкий зріз стану на **06.12.2026**, щоб не читати старі історії чатів.

---

## 1. Що вже побудовано і працює наживо
- **Бренд і каталог (`CORPUS TERRAE` · Lot 004 / SUTURA):**
  - Усе старе (`PEAK Outdoor`, `archive/`, 14 старих outdoor-картинок, старі товари/категорії/юзери/промокоди) повністю видалено.
  - **15 моделей / 38 SKU / 190 рядків `inventory`** у 5 категоріях (`Верхній одяг`, `Штани`, `Трикотаж і Топи`, `Взуття`, `Аксесуари`).
  - 1 склад (`WH-KYIV-HUB` — `Центральний склад Київ-Хаб`) + 4 фізичні простори (`CORPUS TERRAE Київ / Львів / Одеса / Харків`).
  - 2 постачальники: Китай (`Shenzhen Technical Loom Atelier Ltd`) і Бангладеш (`Dhaka Raw Wool & Denim Mill`).
  - Промокоди: `CORPUS10` (-10% від 2 000), `SUTURA500` (-500 від 4 000), `LOT004` (-15% від 10 000), `TERRAE1000` (-1 000 від 15 000).
  - Збережено реальний акаунт користувача (`hmarasvatoslav@gmail.com`) + тестовий акаунт (`client@corpusterrae.ua` / `corpus2026`).
- **Модульний Моноліт (`src/`):**
  - `src/api.py` (45 рядків) — FastAPI (`lifespan → init_db()`, `/static`, `StoreError → JSONResponse`, 6 роутерів: `auth`, `catalog`, `cart`, `orders`, `shipping`, `supply`).
  - `src/services/shipping_service.py` + `src/routers/shipping.py` — живий пошук міст/відділень Нової Пошти API v2 + Укрпошта/Meest (OSM).
  - `src/logic/delivery.py` — узгоджено з вітриною (`120 UAH`, безкоштовно від `4 000 UAH`; самовивіз `0 UAH`).
  - `src/repositories/cart_repo.py` — узгоджено з фронтендом (`product_name`, `unit_price`, `line_total`, `available_qty`, `primary_image`).
  - `src/repositories/order_repo.py` — Bogus Bank (`approve`/`decline` `402`), післяплата COD (`packing`), ПРРО, ТТН/код самовивозу, ACID `FOR UPDATE`, `idempotency_key`, `outbox_events`.
  - FigJam ER-діаграма (21 таблиця): `https://www.figma.com/board/S39cEO4LStL0wJVVW077fY`.
- **Вітрина (`src/static/`):**
  - Відео-гейт (`ascent-night.mp4`), editorial lookbook (6 сцен), каталог (сітка 4/6, 15 `ct-*.png`), guest-first кошик (`ct_*` localStorage), 3-кроковий чекаут із живим пошуком відділень і Bogus Bank, кабінет + службова панель 21/21 таблиць.
  - Працює на `http://127.0.0.1:8000` (`PYTHONPATH=src uv run uvicorn api:app --host 127.0.0.1 --port 8000 --reload`).

---

## 2. Поточна точка навчання (Top-Down)
- **Закрито:** Блок 0.1 (`Q1`) і Блок 0.2 (`Q2`) в [`INTERVIEW_BANK.md`](INTERVIEW_BANK.md).
- **Активний крок:** Блок 1 (7 патернів) — відкрите питання про 3-й спосіб доставки «Експрес-кур'єр за 2 год» по `src/logic/fulfillment.py` (Strategy + Factory + OCP).
- **Далі:** Python під капотом + Bug-Hunt (`src/reports/summary.py:17`) → SQLAlchemy 2.0 + Alembic → Argon2 + RBAC → Redis + `notification_service/` → Docker Compose + CI.
