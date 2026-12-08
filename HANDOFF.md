# HANDOFF: актуальний стан проєкту CORPUS TERRAE × CORPUS BANK (`v0.6.0`)

> У новому чаті Antigravity автоматично підвантажує [`AGENTS.md`](AGENTS.md), локальні правила (`src/AGENTS.md`, `bank_service/AGENTS.md`, `tests/AGENTS.md`, `src/static/AGENTS.md`) і скіли з `.agents/skills/` (плюс глобальну **AI OS 0.5.0**).
> Цей файл дає точний зріз стану на **07.12.2026 (`v0.6.0`)**, щоб одразу продовжити без втрати контексту.

---

## 1. Поточний стан системи (`main` · тег `v0.6.0`)

- **Git & SemVer:** чиста історія **Conventional Commits** на `main`, анотовані теги `v0.5.0` → **`v0.6.0`**, повний [CHANGELOG.md](CHANGELOG.md), посилений `.gitignore`.
- **Модульний Моноліт (`src/`, порт `127.0.0.1:8000`):**
  - **26 таблиць PostgreSQL 18 (`store_db :5433`, 28 індексів, 38+ `CHECK`)**, **58 маршрутів FastAPI**, least-privilege роль `corpus_app`.
  - **4-рольовий RBAC** (`customer` / `manager` / `merchandiser` / `admin`) + JWT + Refresh Token Rotation + Lockout + `CSP`.
  - **Каталог і PIM:** 15 опублікованих моделей + 2 чернетки `LOT 005`, 5 категорій, 3 колекції (M:N), 6 живих Lookbook-сцен (M:N), фасетні фільтри (`size`, `color`, `min_price`, `max_price`, `in_stock`, `location_id`, `sort`, `page`, `limit`), пагінація, `Wishlist` (`wishlist_items`), Студія PIM (`draft → in_review → published → archived`, завантаження медіа, редагування SKU, Lookbook CRUD).
  - **Омніканальність і замовлення:** склад `WH-KYIV-HUB` + 4 бутики + 2 постачальники, жива Нова Пошта API v2 + Укрпошта/Meest (OSM), **Promo Engine** з атомарними `max_uses`/`used_count`/`per_user_limit` + адмін CRUD + публічна валідація без хардкоду в JS, 3-кроковий чекаут, сувора State Machine, ПРРО, `Repeat Order`, **Аналітика продажів + Low-Stock Alerts**, **Звірка з банком (`Reconciliation`) + ручний retry рефандів**.
  - **Вітрина (`src/static/`):** модульний editorial-фронтенд, **0 `.innerHTML` / XSS**, мульти-фото PDP, сердечка Wishlist, таймер 15-хв резерву, 5-етапний stepper статусів.
- **Незалежний фінтех-мікросервіс `CORPUS BANK` (`bank_service/`, порт `127.0.0.1:8001`):**
  - Окрема БД **`bank_db :5434`** (6 таблиць, 10 `CHECK`), Double-Entry Ledger (`SUM(signed_amount) = 0`), `FOR UPDATE ORDER BY id`, `hmac.compare_digest`, HMAC-SHA256 Webhooks (`X-Corpus-Bank-Signature` + `X-Corpus-Bank-Timestamp`), реальні рефанди, квитанції `CB-*`, macOS push-сповіщення ([scripts/mac_bank_notifier.py](scripts/mac_bank_notifier.py)).
- **Docker Compose:** 4 контейнери (`db`, `api`, `bank-db`, `bank`) працюють `healthy`, усі порти прив'язані лише до `127.0.0.1`.
- **Якість і дані:** **`147/147 pytest`** (локальна і Docker БД), `ruff` чистий, 12/12 JS чисті, реальний акаунт `hmarasvatoslav@gmail.com` (`id=7, admin`) збережено.
- **FigJam ER-дошка:** `https://www.figma.com/board/S39cEO4LStL0wJVVW077fY` (31 сутність: «пікмі» Концептуальний рівень + 25-табличний Логічний `store_db` + 6-табличний `bank_db`; при наступному оновленні додати 26-ту таблицю `wishlist_items` і нові поля `promo_codes`).

---

## 2. Навчання (Top-Down + Двомовний трек UA & Tech English)

- **Закрито:** Блок 0.1 (`Q1` UA+EN) і Блок 0.2 (`Q2` UA+EN) у [INTERVIEW_BANK.md](INTERVIEW_BANK.md).
- **Новий формат:** кожна тема фіксується в [INTERVIEW_BANK.md](INTERVIEW_BANK.md) двома мовами (**UA + 30–45 сек EN Spoken Pitch + Tech Vocab**), із живою практикою говоріння/письма 2–4 речень англійською!
- **База досліджень:** 10 звітів `research_factory/outputs/agent_01..10.md` заархівовані в репо та інтегровані у нову **AI OS 0.5.0**.

---

## 3. Що робити в новому чаті під AI OS 0.5.0 (порядок дій)

1. **Повторний аудит системи `v0.6.0` під AI OS 0.5.0:** перевірити новий код `v0.6.0` (фасети, промо, реконсиляція, аналітика, PIM, банк) оновленими скілами AI OS 0.5.0 та зафіксувати, що закрито, а що йде у `v0.7.0`.
2. **Навчання — Блок 1 (7 патернів, UA + Tech English):** розібрати кейс «Експрес-кур'єр за 2 год» по `src/logic/fulfillment.py` + реальні кейси з `v0.5.0`/`v0.6.0`, зафіксувати `Q3+` у [INTERVIEW_BANK.md](INTERVIEW_BANK.md) і перейти до Блоку 2.1 (Python під капотом + Bug-Hunt `src/reports/summary.py:17`).
3. **Наступний реліз — `v0.7.0` (Спринт B):** GitHub Actions CI + `mypy` + розширений `ruff` + автентифікація UI `CORPUS BANK` + ізоляція Docker-мереж (`store_net` / `bank_net`).
