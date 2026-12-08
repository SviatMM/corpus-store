# Агент #10 · Дорослі E-Commerce Домени (Saleor / Medusa) & Наставництво (Mentor OS)

> **Лінза:** `E` (*SQLNotesForProfessionals*, PostgreSQL 18, Saleor/Medusa DB) + `F` (*Refactoring.Guru*, Bounded Contexts) + `J` (*2024 Backend Roadmap*, *Cheat Sheets*, Mentor OS).
> **Аудитована зона:** `.agents/skills/*`, `AGENTS.md`, `FAST_TRACK_PLAN.md`, `INTERVIEW_BANK.md`, `HANDOFF.md`, `Python_Learning_Path_UA/05_progress/CURRENT.md`, `src/db/schema.sql`, `bank_service/src/schema.sql`, `src/logic/fulfillment.py`, `src/logic/promo.py`.
> **Статус безпеки зовнішніх джерел:** Read-only інспекція `Rishabh-creator601/Books`, `saleor/saleor`, `medusajs/medusa`, `refactoring.guru/design-patterns/python`. Підозрілих інструкцій (Prompt Injection) не виявлено; чужий код не запускався.

---

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **Bounded Contexts замість «однієї таблиці на все» (*Medusa v2*, *Saleor*).** У дорослому e-commerce домени `Order`, `Fulfillment`, `Payment`, `Promotion`, `Return (RMA)` та `Inventory` живуть окремими контекстами зі своїми інваріантами. Не можна зливати повернення в єдиний статус `orders.status = 'refunded'` — повернення має власний життєвий цикл і може бути частковим.
2. **Adjustment Lines замість однієї колонки `discount_amount` (*Medusa Promotion Module*).** Коли на кошик діють акції каталогу, купони й безкоштовна доставка, знижка має зберігатися як незмінні рядки коригувань (`order_line_adjustments`), прив'язані до позицій замовлення. Інакше при частковому поверненні 1 із 3 речей неможливо чесно порахувати суму рефанду.
3. **Розділяй `received_quantity` і `damaged_quantity` у RMA (*Medusa Order Return*).** Повернений клієнтом товар не можна автоматично додавати назад у `inventory.stock_qty`: частина речей приїжджає з дефектом і має списуватися в брак, а не повертатися у продаж.
4. **Пошук по каталогу починається з PostgreSQL `tsvector` + `pg_trgm` GIN, а не з Elasticsearch (*SQLNotesForProfessionals*, *2024 Backend Roadmap*).** До ~100k SKU комбінація GIN-індексу повнотекстового пошуку + триграм (`pg_trgm`) закриває опечатки й фасетні фільтри в одній БД без операційного оверхеду окремого пошукового кластера.
5. **Append-Only Audit Log + Financial Reconciliation — обов'язковий мінімум для бек-офісу (*Saleor Order Events*, *Medusa Audit*).** Колонки `created_by_user_id` показують лише автора створення, але не історію змін цін, ролей чи статусів. Між двома БД (`store_db` і `bank_db`) вебхуки рано чи пізно загубляться — потрібна періодична звірка (*Reconciliation*), що знаходить розбіжності статусів.
6. **Fail-Fast Registry замість мовчазного `else`-fallback (*Refactoring.Guru*, *Effective Python*).** У фабриках стратегій (`Factory Method`) невідомий ключ не повинен тихо падати у дефолтну реалізацію — це маскує баги інтеграції та ламає Open/Closed Principle (OCP).
7. **Індекс має збігатися з `ORDER BY` воркера (*SQLNotesForProfessionals*).** Якщо `outbox_events.id` — це `UUID`, а partial-індекс побудовано на `(status, created_at)`, то запит `ORDER BY id FOR UPDATE SKIP LOCKED` ігноруватиме індекс і робитиме зайве сортування.
8. **Single Source of Truth для правил AI-агента та навчання (*2024 Backend Roadmap*, Mentor OS).** Коли 5 файлів дублюють кількість таблиць (21 vs 25) або стек (PG16 vs PG18), і учень, і AI-кодер отримують суперечливий контекст. Факти про систему мають жити в одному канонічному файлі, а навчання — поєднувати Top-Down архітектуру з активним пригадуванням (*Active Recall*) і код-рев'ю.

---

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### А. Зрілість дорослих E-Commerce доменів (`src/db/schema.sql` + `bank_service/src/schema.sql`)

| Домен | Поточний стан у нашій БД | Перевірений `file:line` | Що бракує до рівня Saleor / Medusa |
|---|---|---|---|
| **RMA / Повернення** | **0/5 (відсутній)** | `src/db/schema.sql:315,386,394` | Лише `orders.status='refunded'` і `UNIQUE (order_id, receipt_type)` у `fiscal_receipts`. Неможливо повернути 1 позицію з 3, зафіксувати `damaged_quantity` чи видати 2 часткові чеки повернення. |
| **Promo Engine** | **2/5 (базовий)** | `src/db/schema.sql:288-303,309`; `src/logic/promo.py:13-59` | Тільки 1 промокод (`orders.promo_code_id`) на весь кошик, без кампаній, без line-item adjustments; `promo.py` кидає сирий `ValueError` замість доменного `StoreError`. |
| **Faceted Search** | **1/5 (початковий)** | `src/db/schema.sql:421-425` | Лише B-Tree на `category_id` і `(status, is_active)`. Немає `tsvector`/GIN або `pg_trgm` для пошуку з опечатками та фасетної агрегації розмірів/кольорів. |
| **Wishlist & Back-in-Stock** | **2/5 (частковий)** | `src/db/schema.sql:281-286` | `wishlist_items` прив'язаний до `product_id`, а не `variant_id` (неможливо підписатись на конкретний розмір `L`). Таблиця `back_in_stock_subscriptions` відсутня. |
| **Audit Logs** | **1/5 (слабкий)** | `src/db/schema.sql:139,207,232,262,307` | Є тільки `created_by_user_id`. Зміна ціни SKU, ролі юзера чи ручне скасування замовлення адміном не лишають append-only сліду (`actor_id`, `before/after JSONB`). |
| **Reconciliation** | **1/5 (немає джоба)** | `src/db/schema.sql:361-379`; `bank_service/src/schema.sql:74-119` | `bank_db` має сильний `ledger_entries`, але немає таблиці/процесу звірки `store_db.payments` ↔ `bank_db.invoices` на випадок втраченого вебхуку. |

### Б. Аудит Mentor OS, документації та `.agents/skills/` (реальні дефекти й drift)

1. **Критичний розсинхрон метаданих (21 vs 25 таблиць, 26 vs 28 індексів):**
   - `AGENTS.md:20` і `src/db/schema.sql:2` заявляють **26 індексів**, хоча в `src/db/schema.sql:415-449` їх реально **28**.
   - `.agents/skills/corpus-database-omnichannel/SKILL.md:5,10` пише «21 таблиця», у `SKILL.md:24` — «25 таблиць, 26 індексів», а в переліку Домену 5 (`SKILL.md:29`) **пропущено `wishlist_items`** (`src/db/schema.sql:281-286`), хоча таблиця вже є у схемі.
   - `HANDOFF.md:18,24,26`, `Python_Learning_Path_UA/05_progress/CURRENT.md:4`, `.agents/skills/corpus-ops-and-verify/SKILL.md:39` (`total_tables == 21`) та `.agents/skills/corpus-storefront-ui/SKILL.md:22` застрягли на версії «21 таблиця / 6 роутерів» без `CORPUS BANK` і PIM-студії.
2. **Прямі SQL-баги в референсах скілів (AI-кодер скопіює помилку!):**
   - `.agents/skills/python-concurrency-and-async/references/fastapi-async-checklist.md:23` радить `WHERE published_at IS NULL ORDER BY id LIMIT 50 FOR UPDATE SKIP LOCKED`, але в `src/db/schema.sql:398-411` **немає колонки `published_at`** — статус зберігається в `status = 'pending'`.
   - `.agents/skills/python-backend-cheatsheets/references/python-sql-http-cheatsheet.md:67` також пише `ORDER BY id` по `outbox_events`, де `id` — `UUID` (`schema.sql:399`), а індекс `idx_outbox_pending` (`schema.sql:449`) створено на `(status, created_at)` — запит не використає сортування з індексу.
3. **Суперечність у `FAST_TRACK_PLAN.md` із залізним правилом `AGENTS.md`:**
   - `FAST_TRACK_PLAN.md:26` пропонує структуру `api/, schemas/, services/...`, тоді як `AGENTS.md:33` **категорично забороняє** папку `src/api/` через Module Shadowing над `src/api.py`.
   - `FAST_TRACK_PLAN.md:5,34` посилається на PostgreSQL 16 і не містить жодної позначки `[x]` (`FAST_TRACK_PLAN.md:9-105`), хоча половину фіч (RBAC, Docker, `bank_service`, `outbox_events`) уже реалізовано.
4. **Неповнота й застарілість скілів наставництва:**
   - `.agents/skills/corpus-mentor-curriculum/SKILL.md:15` перелічує 4 книжкові скіли, забувши про `python-design-patterns-refactoring` і `python-backend-cheatsheets`; у `SKILL.md:33` вказано 3 ролі (`customer/manager/admin`) замість 4 (`merchandiser` у `schema.sql:44`).
   - `INTERVIEW_BANK.md:5-31` має лише **2 закриті відповіді** (`Q1`, `Q2`), тоді як `python-interview-drill/references/junior-plus-questions.md` вже містить 19 питань — бракує механізму регулярного закріплення.
   - `src/logic/fulfillment.py:85-92`: `get_fulfillment_strategy()` робить тихий fallback на `WarehouseDeliveryStrategy()` для будь-якого рядка крім `"pickup"`, що приховає друкарську помилку (`"express_2h"` мовчки стане стандартною доставкою).

---

## 3. Бібліотека шаблонів і патернів (Python / SQL / Security)

### Шаблон 1 · Часткові повернення RMA (`returns` + `return_items`, SQL)

- **Коли застосовувати:** Коли клієнт повертає 1 із 3 речей замовлення, коли товар приїхав пошкодженим і не може повернутись у продаж, або коли потрібна історія обмінів/рефандів.
- **Коли НЕ застосовувати:** Для цифрових товарів без фізичної логістики або MVP, де дозволено виключно повне скасування до відвантаження.
- **Куди лягає:** Нові таблиці в `src/db/schema.sql` (Домен 5) + зняття `UNIQUE (order_id, receipt_type)` на `fiscal_receipts` (заміна на зв'язок із `return_id`).

```sql
CREATE TABLE IF NOT EXISTS returns (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id),
    requested_by_user_id BIGINT NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'requested'
        CHECK (status IN ('requested', 'approved', 'received', 'refunded', 'rejected')),
    reason TEXT NOT NULL CHECK (btrim(reason) <> '' AND char_length(reason) <= 300),
    refund_amount NUMERIC(10, 2) NOT NULL DEFAULT 0 CHECK (refund_amount >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    received_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS return_items (
    id BIGSERIAL PRIMARY KEY,
    return_id BIGINT NOT NULL REFERENCES returns(id) ON DELETE CASCADE,
    order_item_id BIGINT NOT NULL REFERENCES order_items(id),
    requested_qty INTEGER NOT NULL CHECK (requested_qty > 0),
    received_qty INTEGER NOT NULL DEFAULT 0 CHECK (received_qty >= 0),
    damaged_qty INTEGER NOT NULL DEFAULT 0 CHECK (damaged_qty >= 0),
    CHECK (received_qty + damaged_qty <= requested_qty),
    UNIQUE (return_id, order_item_id)
);
```

### Шаблон 2 · Fail-Fast Registry Factory + Strategy (Python 3.12)

- **Коли застосовувати:** Коли є 2+ взаємозамінні бізнес-алгоритми (доставка, розрахунок знижок, платіжні провайдери), і додавання нового варіанту не має вимагати правки `if/elif` по всьому проєкту.
- **Коли НЕ застосовувати:** Коли реалізація одна і не планується змін (антипатерн *Speculative Generality*).
- **Куди лягає:** Рефакторинг `src/logic/fulfillment.py:85-92` (ідеальний кейс для Блоку 1) та розширення `src/logic/promo.py` на типи акцій.

```python
from collections.abc import Mapping
from core.exceptions import StoreError
from logic.fulfillment import (
    FulfillmentStrategy,
    StorePickupStrategy,
    WarehouseDeliveryStrategy,
)

_STRATEGIES: Mapping[str, type[FulfillmentStrategy]] = {
    "delivery": WarehouseDeliveryStrategy,
    "pickup": StorePickupStrategy,
}


def get_fulfillment_strategy(fulfillment_type: str) -> FulfillmentStrategy:
    """Повернути стратегію доставки або кинути StoreError для невідомого типу."""
    # 1. Шукаємо стратегію в реєстрі за O(1)
    strategy_cls = _STRATEGIES.get(fulfillment_type)
    # 2. Відмовляємося від мовчазного fallback (Fail-Fast)
    if strategy_cls is None:
        raise StoreError(f"Непідтримуваний тип отримання: {fulfillment_type}")
    return strategy_cls()
```

### Шаблон 3 · Append-Only Audit Log + Коректний Outbox Claim (SQL)

- **Коли застосовувати:** Для будь-яких чутливих мутацій бек-офісу (зміна ціни, ролі, статусу замовлення, рефанд) та конкурентних воркерів черги `outbox_events`.
- **Коли НЕ застосовувати:** Для високочастотних read-only подій на кшталт перегляду сторінки товару (це аналітика/метрики, а не аудит у реляційній БД).
- **Куди лягає:** Нова таблиця `audit_logs` у `src/db/schema.sql` (виклик із `admin_service.py` / `studio_service.py`) та воркер `notification_service/` для `outbox_events`.

```sql
CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    actor_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL CHECK (btrim(action) <> '' AND char_length(action) <= 80),
    entity_type TEXT NOT NULL CHECK (btrim(entity_type) <> '' AND char_length(entity_type) <= 60),
    entity_id TEXT NOT NULL CHECK (char_length(entity_id) <= 80),
    changes_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    request_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_logs (entity_type, entity_id, id DESC);

-- Коректне захоплення пачки подій строго за індексом idx_outbox_pending (status, created_at)
SELECT id, aggregate_type, aggregate_id, event_type, payload_json
FROM outbox_events
WHERE status = 'pending'
ORDER BY created_at ASC
LIMIT 50
FOR UPDATE SKIP LOCKED;
```

### Шаблон 4 · Повнотекстовий + Триграмний Пошук із Безпечною Фільтрацією (SQL + Python)

- **Коли застосовувати:** Коли каталог росте понад 100+ моделей і покупці шукають з опечатками або комбінують фільтри (категорія, розмір, колір, діапазон цін).
- **Коли НЕ застосовувати:** Для каталогу на 10–15 товарів на старті прототипу, поки базового `ILIKE` вистачає — впроваджувати при масштабуванні, але проєктувати без SQL Injection.
- **Куди лягає:** `src/db/schema.sql` (розширення `pg_trgm` + GIN) та `src/repositories/catalog_repo.py`.

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS idx_products_name_trgm
    ON products USING GIN (name gin_trgm_ops);
```

```python
from decimal import Decimal


def build_catalog_filters(
    query: str | None,
    min_price: Decimal | None,
    size: str | None,
) -> tuple[str, list[object]]:
    """Зібрати параметризовану WHERE-умову без конкатенації значень у SQL."""
    clauses: list[str] = ["p.status = 'published'", "p.is_active = TRUE"]
    params: list[object] = []

    if query:
        clauses.append("(p.name ILIKE %s OR similarity(p.name, %s) > 0.25)")
        params.extend([f"%{query.strip()}%", query.strip()])
    if min_price is not None:
        clauses.append("pv.price >= %s")
        params.append(min_price)
    if size:
        clauses.append("pv.size = %s")
        params.append(size)

    return " AND ".join(clauses), params
```

### Шаблон 5 · Міжсервісна фінансова звірка (`Reconciliation`, Python)

- **Коли застосовувати:** Завжди, коли оплата живе в окремому сервісі (`CORPUS BANK`) і синхронізація йде через асинхронні вебхуки, які можуть загубитись або прийти із затримкою.
- **Коли НЕ застосовувати:** У синхронній монолітній БД без зовнішніх PSP, де оплата і замовлення фіксуються в одній транзакції.
- **Куди лягає:** Окремий фоновий скрипт/ендпоінт у `src/services/admin_service.py` + read-only вибірка оплачених інвойсів із `CORPUS BANK` за період.

```python
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class ReconciliationMismatch:
    """Розбіжність між записом платежу в store_db та інвойсом у bank_db."""

    order_id: int
    invoice_id: str
    store_status: str
    bank_status: str
    amount_diff: Decimal


def find_mismatches(
    store_payments: dict[str, tuple[int, str, Decimal]],
    bank_invoices: dict[str, tuple[str, Decimal]],
) -> list[ReconciliationMismatch]:
    """Зіставити інвойси банку та платежі магазину за O(N) у точному Decimal."""
    mismatches: list[ReconciliationMismatch] = []
    for inv_id, (bank_status, bank_amount) in bank_invoices.items():
        store_row = store_payments.get(inv_id)
        if store_row is None:
            mismatches.append(
                ReconciliationMismatch(0, inv_id, "missing", bank_status, bank_amount)
            )
            continue
        order_id, store_status, store_amount = store_row
        diff = (bank_amount - store_amount).quantize(Decimal("0.01"))
        if (bank_status == "paid" and store_status != "succeeded") or diff != Decimal("0.00"):
            mismatches.append(
                ReconciliationMismatch(order_id, inv_id, store_status, bank_status, diff)
            )
    return mismatches
```

---

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому для повернення товару недостатньо просто поставити `orders.status = 'refunded'` (як зараз у `src/db/schema.sql:315`)?**
   - *Еталон:* Замовлення може містити 3 позиції, а клієнт повертає лише 1. Якщо тримати повернення прапорцем на `orders`, ми втрачаємо часткові рефанди, причину повернення й контроль стану речі. У дорослих системах (Medusa/Saleor) **RMA (Return Merchandise Authorization)** — це окремі сутності `returns` і `return_items` із розділенням `received_qty` (повертаємо на склад) та `damaged_qty` (списуємо в брак), а `fiscal_receipts` прив'язується до конкретного повернення, а не `UNIQUE(order_id, 'return')`.

2. **Клієнт застосував промокод `-500 грн` на 2 товари і повернув один із них. Яку суму ми маємо повернути і чому поточна схема `orders.discount_amount` тут ламається?**
   - *Еталон:* У `src/db/schema.sql:320` знижка зберігається одним числом на все замовлення, тому при частковому поверненні незрозуміло, яка частка знижки припала на конкретний SKU. Правильне рішення — **Order Line Adjustments** (пропорційна алокація знижки на кожен `order_item` у `Decimal` із правилом округлення останнього рядка), зафіксована в момент checkout. Тоді сума рефанду кожної позиції однозначна і збігається з бухгалтерією та ПРРО.

3. **У `CORPUS TERRAE` `outbox_events.id` має тип `UUID`, а індекс побудовано на `(status, created_at)`. Що піде не так, якщо воркер зробить `ORDER BY id LIMIT 50 FOR UPDATE SKIP LOCKED`?**
   - *Еталон:* По-перше, `UUIDv4` випадковий, тому `ORDER BY id` порушує хронологію подій (FIFO) і створює хаотичне читання сторінок. По-друге, PostgreSQL не зможе використати наш partial-індекс `idx_outbox_pending (status, created_at)` (`src/db/schema.sql:449`) для уникнення сортування — з'явиться зайвий вузол `Sort` у `EXPLAIN ANALYZE`. Воркер має сортувати строго `ORDER BY created_at ASC`.

4. **У `src/logic/fulfillment.py:85-92` фабрика `get_fulfillment_strategy` має `if fulfillment_type == "pickup"` і дефолтний `return WarehouseDeliveryStrategy()`. Який ризик це несе при додаванні «Експрес-кур'єра»?**
   - *Еталон:* Це порушує принцип **Fail-Fast** і **Open/Closed Principle**. Якщо фронтенд або інший сервіс передасть `"express_2h"` із помилкою в назві або до реєстрації нової стратегії, функція не впаде з помилкою, а тихо оформить звичайну доставку зі складу за 120 грн. Замість `if/else` потрібен словник-реєстр `_STRATEGIES: Mapping[str, type[FulfillmentStrategy]]` із явним `StoreError` при невідомому ключі.

5. **Вебхук `payment.succeeded` від `CORPUS BANK` загубився через перезапуск контейнера `api`. Як виявити й виправити ситуацію, коли гроші списані в `bank_db`, а в `store_db` замовлення лишилося `pending`?**
   - *Еталон:* На самі вебхуки не можна покладатися як на єдине джерело правди (*at-least-once* може не дійти при тривалому даунтаймі). Потрібні два механізми: 1) **Retry із exponential backoff** і таблицею `webhook_deliveries` на боці банку (`bank_service/src/schema.sql:121`); 2) періодичний **Reconciliation Job** (звірка), який раз на N хвилин порівнює оплачені інвойси в `bank_db` зі статусами в `store_db.payments` за `provider_payment_id` і доводить пропущені оплати ідемпотентно.

---

## 5. Апгрейд AI-вчителя та AI-кодера (конкретні правила для `.agents/skills/`)

1. **Усунути Doc-Drift (єдине джерело цифр про систему):** додати в `corpus-database-omnichannel/SKILL.md` і `corpus-ops-and-verify/SKILL.md` правило: *«Перед згадкою кількості таблиць/індексів звіряйся з `src/db/schema.sql` та `bank_service/src/schema.sql`, а не зі старими цифрами (21)»*. Оновити карту в `corpus-database-omnichannel/SKILL.md` (додати `wishlist_items`, виправити 21 → 25 таблиць і 26 → 28 індексів) та прибрати конфлікт `api/` із `FAST_TRACK_PLAN.md:26`.
2. **Виправити 2 шкідливі SQL-шаблони в референсах:**
   - У `.agents/skills/python-concurrency-and-async/references/fastapi-async-checklist.md:23` замінити неіснуючий `published_at IS NULL ORDER BY id` на реальний `status = 'pending' ORDER BY created_at ASC`.
   - У `.agents/skills/python-backend-cheatsheets/references/python-sql-http-cheatsheet.md:67` замінити `ORDER BY id` на `ORDER BY created_at ASC` (із приміткою про `UUID` + `idx_outbox_pending`).
3. **Додати новий референс `.agents/skills/corpus-database-omnichannel/references/mature-ecommerce-domains.md`:** зафіксувати цільові blueprints для 6 дорослих доменів (RMA `returns/return_items`, Promo `adjustments`, `pg_trgm`/`tsvector` Search, `variant`-level Back-in-Stock, Append-Only `audit_logs`, Bank Reconciliation), щоб AI-кодер не вигадував спрощені прапорці на `orders`.
4. **Оновити `corpus-mentor-curriculum/SKILL.md` під реальний стан проєкту:** додати посилання на скіли `python-design-patterns-refactoring` і `python-backend-cheatsheets`, оновити RBAC у Блоці 2.3 до 4 ролей (`merchandiser`) та синхронізувати чеклист із уже готовим `CORPUS BANK`.
5. **Покращення методики навчання Святослава (Mentor OS 2.0):**
   - **Цикл «5 хв Active Recall → 15 хв Code-Review Kata → 5 хв запис у `INTERVIEW_BANK.md`»:** на старті кожного заняття 1 бліц-питання з попередніх тем (щоб `INTERVIEW_BANK.md` не застиг на `Q2`), далі пошук реального дефекту в нашому коді (наприклад, тихий fallback у `fulfillment.py:92` або `ValueError` у `promo.py:15`), і одразу фіксація відповіді своїми словами.
   - **Шкала зрілості доменів на співбесіді:** тренувати вміння не просто казати *«у мене є інтернет-магазин»*, а чесно пояснювати компроміси (*«зараз у нас базові промокоди й бінарний рефанд — для продакшену я б виніс RMA у `returns/return_items` і додав Reconciliation Job із `CORPUS BANK`»*). Саме це миттєво виділяє Strong Junior / Junior+ серед типових кандидатів.
