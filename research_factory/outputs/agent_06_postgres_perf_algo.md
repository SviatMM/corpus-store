# Агент #6 — PostgreSQL 18 Перформанс, Індекси, Міграції та Big-O в Python

> **Лінза:** `B + E + H` (*SQLNotesForProfessionals*, *AlgorithmsNotesForProfessionals*, *Learning/Programming Python* Lutz 80/20, PostgreSQL 18 Docs: Indexes & `EXPLAIN`, Alembic Docs).
> **Аудитована зона:** `src/db/schema.sql`, `bank_service/src/schema.sql`, `src/db/connection.py`, `src/repositories/catalog_repo.py`, `src/repositories/stats_repo.py`, `src/repositories/admin_repo.py`.
> **Перевірка безпеки зовнішніх джерел:** read-only інспекція без клонування; ознак Prompt Injection у переглянутих джерелах не виявлено.

---

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **SARGable-предикати (Search ARGument-able) — індекс не працює, якщо колонку загорнути у функцію** (*SQLNotesForProfessionals*, *PostgreSQL Docs Ch. 11*). Вирази на кшталт `LOWER(c.slug) = LOWER(%s)`, `COALESCE(a, b) = %s` або `(stock_qty - reserved_qty) <= 3` змушують планувальник робити `Seq Scan`, якщо немає точного **Expression Index** під цей самий вираз. Нормалізуй дані при записі й фільтруй «чисту» колонку.
2. **Правило лівого префікса (Leftmost Prefix) та B-Tree Skip Scan у PostgreSQL 18** (*PostgreSQL Docs 11.3, 14.1*). У складеному індексі `(A, B, C)` спершу ставлять колонки рівності (`=`), далі — діапазон (`>`, `BETWEEN`) або `ORDER BY`. У PostgreSQL 18 з'явився B-Tree Skip Scan (у `EXPLAIN ANALYZE` видно як `Index Searches: N`), але він ефективний лише коли провідна колонка `A` має низьку кардинальність (наприклад, 3–5 статусів), і не замінює правильний порядок колонок.
3. **Partial Index для «гарячої меншості» та GIN `pg_trgm` для `%substring%`** (*PostgreSQL Docs 11.2, 11.8*). Якщо 99% рядків `outbox_events` мають `status = 'published'`, індекс із `WHERE status = 'pending'` буде в десятки разів меншим і житиме в `shared_buffers`. А для `ILIKE '%term%'` (leading wildcard) звичайний B-Tree безсилий — потрібен `GIN (... gin_trgm_ops)`.
4. **Діагностуй тільки через `EXPLAIN (ANALYZE, BUFFERS)` — і пам'ятай про `ROLLBACK` для DML** (*PostgreSQL Docs 14.1*). У PostgreSQL 18 `EXPLAIN ANALYZE` автоматично вмикає `BUFFERS`. Дивись на три речі: (а) розходження `estimated rows` vs `actual rows` (сигнал до `ANALYZE` або `CREATE STATISTICS`), (б) `Buffers: shared read` (реальний диск I/O), (в) `Rows Removed by Filter` (зайве читання рядків, які відкинув фільтр).
5. **MVCC робить `SELECT COUNT(*)` дорогим — для моніторингу бери `pg_stat_user_tables`** (*SQLNotesForProfessionals*, *PostgreSQL Internals*). Через видимість транзакцій (MVCC) PostgreSQL не зберігає «точний лічильник рядків» у заголовку таблиці. `COUNT(*)` сканує таблицю або індекс цілком; на великих таблицях для дашбордів використовують оцінку `n_live_tup` із `pg_stat_user_tables` (`O(1)`).
6. **Пагінація `OFFSET` деградує як `O(offset + limit)` — для глибоких списків переходь на Keyset (Cursor) Pagination** (*SQLNotesForProfessionals*). При `OFFSET 50000 LIMIT 50` база вичитує й відкидає 50 000 рядків. Keyset-пагінація (`WHERE (created_at, id) < (%s, %s) ORDER BY created_at DESC, id DESC LIMIT %s`) працює за `O(log N + limit)` стабільно на будь-якій сторінці й не дублює рядки при вставках.
7. **Іменовані обмеження (Naming Conventions) — обов'язковий фундамент перед Alembic** (*Alembic Docs: The Importance of Naming Constraints*). Безіменні `CHECK`/`UNIQUE`/`FK` отримують автоімена від СУБД, через що `op.drop_constraint()` у міграціях ламається між середовищами. Перехід існуючої БД на Alembic робиться через baseline-ревізію + `alembic stamp head`, а додавання індексів на проді — тільки `CREATE INDEX CONCURRENTLY` поза транзакцією (`autocommit_block()`).
8. **Python Big-O на межі з БД: хеш-таблиці `dict`/`set`/`frozenset` замість вкладених циклів `O(N*M)`** (*AlgorithmsNotesForProfessionals*, *Lutz — Learning Python*). Пошук елемента в `list` — `O(N)`, у `dict`/`set`/`frozenset` — `O(1)` амортизовано; `list.pop(0)` — `O(N)`, `collections.deque.popleft()` — `O(1)`; Timsort (`sorted()`) — `O(N log N)`. У Python-репозиторіях групування зв'язків (`ANY(%s)` + `dict`) прибирає N+1 і в БД, і в CPU.

---

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### 2.1. Схеми БД: `src/db/schema.sql` та `bank_service/src/schema.sql`
- **Документаційний дрейф (`src/db/schema.sql:2`, `src/repositories/stats_repo.py:7-35`):** у шапці `schema.sql` вказано `25 сутностей + 26 індексів`, фактично в схемі **26 таблиць** і **28 індексів** (`src/db/schema.sql:469-504`); у `stats_repo.py:35` лишився legacy-аліас `ALL_25_TABLES = ALL_26_TABLES`.
- **Готовність до Alembic — безіменні `CHECK`-обмеження:** `src/db/schema.sql:16, 46-52, 139, 159, 228-230, 301-315, 409-424` та `bank_service/src/schema.sql:19, 23, 55, 58-59, 75, 81, 103-114` містять десятки безіменних `CHECK`. При першій же міграції статусів (`orders.status`, `payments.provider`, `invoices.status`) Alembic не зможе детерміновано дропнути старий constraint без `naming_convention` у SQLAlchemy `MetaData`.
- **Контрольована денормалізація 3NF:** `order_items` (`src/db/schema.sql:324-337`) коректно фіксує фінансовий снапшот (`sku_snapshot`, `unit_price`, `line_total`). Натомість `users.full_name` поруч із `last_name/first_name/middle_name` (`src/db/schema.sql:33-43`) та `shipments.city_and_branch` поруч із `delivery_city` (`src/db/schema.sql:357-368`) синхронізуються лише кодом Python — без `GENERATED ALWAYS AS ... STORED` є ризик розсинхронізації при ручних SQL-правках.
- **Пропущені індекси в `store_db` (`src/db/schema.sql:469-504`):**
  - Немає `pg_trgm` GIN-індексів під `ILIKE '%...%'` у каталозі (`catalog_repo.py:213-229`) і пошуку клієнтів (`admin_repo.py:553-563`).
  - Немає складеного індексу `payments (provider, created_at DESC, id DESC)` під звірку `get_store_bank_payments` (`admin_repo.py:667-686`) — зараз `Seq Scan` + `Sort`.
  - `idx_outbox_pending ON outbox_events (status, created_at)` (`src/db/schema.sql:504`) індексує всі `published` події замість **Partial Index** `WHERE status = 'pending'`, і водночас не прискорює `ORDER BY created_at DESC LIMIT 8` без фільтра `status` у `stats_repo.py:48-55`.
  - Немає індексу на `order_items (variant_id)` (FK без індексу — гальмує `top_products` у `admin_repo.py:890-905` та перевірки цілісності).
- **Пропущені індекси в `bank_db` (`bank_service/src/schema.sql:128-137`):** відсутні індекси на FK `ledger_entries (invoice_id)` (`:102`) та `invoices (payer_account_id)` (`:83`) — пошук проводок за інвойсом або історії платежів платника деградує в `Seq Scan`.
- **`NUMERIC` у БД vs `money_float()` у Python (`src/db/connection.py:57-59`):** схеми чесно тримають `NUMERIC(10, 2)` / `NUMERIC(14, 2)`, але `catalog_repo.py:92, 391-395, 549` і `admin_repo.py:390, 695-698, 811-817` одразу конвертують суми в `float`. Це допустимо лише на межі JSON-відповіді, але небезпечно, якщо словник репозиторію потрапить у подальші розрахунки.

### 2.2. `src/repositories/catalog_repo.py`
- **Що зроблено сильно:** `attach_product_relations` (`catalog_repo.py:67-166`) повністю усуває N+1 через пакетні `ANY(%s)` (5 запитів замість `1 + 4N`) і `dict`-мапи (`by_prod`, `by_var`) із `O(1)` збіркою — лінійна складність `O(P + V + L + I + C)`. Сортування захищене білим списком `_SORT_ORDER_SQL` (`:18-35`).
- **Дефект #1 — Non-SARGable `LOWER(slug)` (`catalog_repo.py:194-195, 206`):** `LOWER(c.slug) = LOWER(%s)` і `LOWER(col.slug) = LOWER(%s)` блокують B-Tree унікальні індекси `categories.slug` / `collections.slug`, хоча схема вже гарантує lowercase regex-чеком `^[a-z0-9][a-z0-9_-]*$` (`src/db/schema.sql:113, 180`). Достатньо `c.slug = LOWER(%s)`.
- **Дефект #2 — Корельовані підзапити в `ORDER BY` (`catalog_repo.py:18-33`):** `_SORT_ORDER_SQL` запускає `EXISTS (... JOIN inventory ...)` або `(SELECT MIN(pv.price) ...)` для кожного рядка `products` перед сортуванням. На 10k+ товарів це викличе важкий Nested Loop / SubPlan на кожній сторінці каталогу.
- **Дефект #3 — Подвійне виконання важкого `WHERE` + `OFFSET` (`catalog_repo.py:329-357`):** `search_products_page` двічі виконує всі `JOIN` і `EXISTS` (спершу `SELECT COUNT(*)`, потім сторінку з `LIMIT/OFFSET`). Глибокі сторінки (`page=200`) деградують лінійно `O(offset)`.
- **Дефект #4 — Некешований повний скан фасетів (`catalog_repo.py:360-405`):** `get_catalog_facets()` щоразу агрегує `ARRAY_AGG(DISTINCT ...)` по всіх `product_variants`.

### 2.3. `src/repositories/stats_repo.py`
- **Дефект #5 — 26 послідовних `SELECT COUNT(*)` у циклі (`stats_repo.py:40-46`):** хоч ідентифікатори безпечно екрановані через `psycopg.sql.Identifier`, це 26 мережевих round-trip і 26 повних MVCC-сканів таблиць. При зростанні `orders`/`outbox_events` ендпоінт стане вузьким місцем I/O.
- **Дефект #6 — Непокритий `ORDER BY created_at DESC LIMIT 8` (`stats_repo.py:48-55`):** `idx_outbox_pending (status, created_at)` не підтримує сортування без фіксації `status`.

### 2.4. `src/repositories/admin_repo.py` та `src/db/connection.py`
- **Що зроблено сильно:** `list_admin_orders` (`:85-134`) без N+1 (`_attach_order_relations` + `dict`); `_TERMINAL_ORDER_STATUSES` і `_ALLOWED_STATUS_TRANSITIONS` (`:29-35`) використовують `frozenset` (`O(1)` lookup); `create_pos_order` (`:203-209, 243-250`) агрегує дублікати `variant_id` у `dict` і сортує перед `FOR UPDATE` (deadlock-free).
- **Дефект #7 — N+1 DML-запитів у циклах транзакцій (`admin_repo.py:302-310, 329-346, 444-466, 513-525`):** поштучний `UPDATE inventory` та `INSERT INTO order_items` у `for`-циклах розтягує час утримання row-level locks (`FOR UPDATE`) і множить round-trips.
- **Дефект #8 — Write-побічний ефект у GET-запитах (`admin_repo.py:93, 768`):** `release_expired_reservations()` запускає окрему write-транзакцію на кожен виклик `list_admin_orders` і `get_sales_analytics`. Порушує CQS і створює зайве блокування та додаткове TCP-з'єднання.
- **Дефект #9 — Non-SARGable `COALESCE` і дублювання сканів в аналітиці (`admin_repo.py:772, 779-839, 855, 888, 911-931`):** `COALESCE(o.fulfillment_location_id, s.source_location_id) = %s` та `OR` у `list_admin_orders` (`:103-106`) ламають `idx_orders_location_status`; запити KPI й `by_channel` двічі сканують `orders LEFT JOIN shipments`; `low_stock_alerts` фільтрує `(stock_qty - reserved_qty) <= 3` без expression/partial індексу.
- **Дефект #10 — Unbounded query в `list_all_users` (`admin_repo.py:579-605`) і відсутність Connection Pool (`src/db/connection.py:34-41`):** `list_all_users` не має `LIMIT` (ризик OOM), а `get_connection()` відкриває нове TCP-з'єднання на кожен виклик репозиторію замість `psycopg_pool.ConnectionPool`.

---

## 3. Бібліотека шаблонів і патернів (SQL / PostgreSQL 18 / Alembic / Python Big-O)

### Шаблон 1 · Partial + Expression + GIN `pg_trgm` індекси для `store_db`
```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 1. Прискорення ILIKE '%term%' для каталогу й пошуку клієнтів
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_products_name_trgm
    ON products USING GIN (name gin_trgm_ops);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_users_search_trgm
    ON users USING GIN ((email || ' ' || full_name || ' ' || COALESCE(phone, '')) gin_trgm_ops);

-- 2. Partial Index для гарячих pending-подій Outbox (ігнорує 99% published)
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_outbox_pending_event_created
    ON outbox_events (event_type, created_at DESC)
    WHERE status = 'pending';

-- 3. Expression Partial Index для low-stock alerts (<= 3 шт.)
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_inventory_low_stock
    ON inventory ((stock_qty - reserved_qty), location_id, variant_id)
    WHERE (stock_qty - reserved_qty) <= 3;

-- 4. Покриваючий Composite Index для звірки платежів CORPUS BANK
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_payments_provider_created
    ON payments (provider, created_at DESC, id DESC);
```
- **Коли застосовувати:** коли `EXPLAIN (ANALYZE, BUFFERS)` показує `Seq Scan` або високий `Rows Removed by Filter` на фільтрах `%ILIKE%`, чергах `pending`, чи аналітичних алертах.
- **Коли НЕ застосовувати:** на таблицях до ~1 000 рядків або на колонках із дуже частими `UPDATE` (GIN має дорожчу підтримку запису — для високонавантаженого OLTP-запису оцінюй ціну оновлення).
- **Куди лягає:** майбутня міграція Alembic для `src/db/schema.sql` (прискорює `catalog_repo.py:213`, `admin_repo.py:553, 667, 706, 911`).

### Шаблон 2 · Batch `UPDATE` через `unnest` замість N+1 DML у циклі
```python
def deduct_inventory_batch(cur, location_id: int, items: list[dict]) -> None:
    """Атомарно списати залишки всіх позицій замовлення одним SQL-запитом."""
    # 1. Розкладаємо відсортовані позиції у два паралельні масиви O(M)
    ordered = sorted(items, key=lambda x: x["variant_id"])
    variant_ids = [item["variant_id"] for item in ordered]
    quantities = [item["quantity"] for item in ordered]

    # 2. Виконуємо один батч-UPDATE замість M окремих round-trips
    cur.execute(
        """
        UPDATE inventory AS inv
        SET stock_qty = inv.stock_qty - batch.qty
        FROM unnest(%s::bigint[], %s::integer[]) AS batch(variant_id, qty)
        WHERE inv.location_id = %s
          AND inv.variant_id = batch.variant_id
        """,
        (variant_ids, quantities, location_id),
    )
```
- **Коли застосовувати:** коли транзакція оновлює 2+ рядки під `FOR UPDATE` (оформлення замовлення, скасування, приймання поставки) і потрібно скоротити час утримання блокувань.
- **Коли НЕ застосовувати:** для гарантовано одиничного `UPDATE` одного рядка (зайва складність синтаксису `unnest`).
- **Куди лягає:** `src/repositories/admin_repo.py` (`create_pos_order:302`, `update_order_status:444, 513`) та `src/repositories/order_repo.py`.

### Шаблон 3 · Швидкий моніторинг таблиць через `pg_stat_user_tables` (`O(1)`)
```sql
SELECT relname AS table_name,
       n_live_tup AS approx_rows,
       n_dead_tup AS dead_rows
FROM pg_stat_user_tables
WHERE schemaname = 'public'
ORDER BY relname;
```
- **Коли застосовувати:** для адмін-дашбордів, health/metrics-ендпоінтів і контролю bloat (`n_dead_tup` підкаже, коли `autovacuum` не встигає).
- **Коли НЕ застосовувати:** для фінансової звірки, білінгу чи бізнес-інваріантів, де потрібна 100% транзакційна точність (там — точний `COUNT(*)` у транзакції або лічильник).
- **Куди лягає:** `src/repositories/stats_repo.py` (`get_database_stats:40-46`) — заміна 26 послідовних `SELECT COUNT(*)` на 1 запит.

### Шаблон 4 · Keyset (Cursor) Pagination замість `OFFSET`
```python
def list_users_keyset(cur, *, after_id: int | None = None, limit: int = 50) -> list[dict]:
    """Завантажити сторінку користувачів стабільно за O(log N + limit)."""
    # 1. Використовуємо первинний ключ як курсор без дорогого OFFSET
    if after_id is None:
        cur.execute(
            "SELECT id, email, full_name, role FROM users ORDER BY id DESC LIMIT %s",
            (limit,),
        )
    else:
        cur.execute(
            """
            SELECT id, email, full_name, role
            FROM users
            WHERE id < %s
            ORDER BY id DESC
            LIMIT %s
            """,
            (after_id, limit),
        )
    return cur.fetchall()
```
- **Коли застосовувати:** для нескінченної прокрутки, журналів (`ledger_entries`, `outbox_events`), списків замовлень і користувачів із тисячами записів.
- **Коли НЕ застосовувати:** коли UX вимагає стрибок на довільну сторінку «№ 17» (там лишається `OFFSET` із жорстким cap `max_page`, або пошуковий рушій).
- **Куди лягає:** `src/repositories/admin_repo.py` (`list_all_users:579`, `list_admin_orders:85`) та історія проводок `bank_service/`.

### Шаблон 5 · Alembic Naming Convention + Safe `CONCURRENTLY` міграція
```python
from alembic import op
from sqlalchemy import MetaData

# 1. Детерміновані імена обмежень — основа надійного autogenerate
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "chk_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
metadata = MetaData(naming_convention=NAMING_CONVENTION)

def upgrade() -> None:
    # 2. Будуємо індекс без блокування запису в таблицю (поза транзакцією)
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_payments_provider_created "
            "ON payments (provider, created_at DESC, id DESC)"
        )
```
- **Коли застосовувати:** при будь-якому переході на SQLAlchemy 2.0 + Alembic та додаванні індексів на живих прод-таблицях без downtime.
- **Коли НЕ застосовувати:** `CONCURRENTLY` не можна поєднувати з іншими DDL в одній транзакції — якщо індекс впаде посередині, він лишиться `INVALID` (перевіряти через `pg_index.indisvalid`).
- **Куди лягає:** цільова міграція `store_db` і `bank_db` на SQLAlchemy 2.0 + Alembic (спершу baseline + `alembic stamp head`, без знищення `store_db`).

### Шаблон 6 · Індексування у Python `O(N + M)` замість вкладеного пошуку `O(N * M)`
```python
from collections import defaultdict
from decimal import Decimal

def summarize_revenue_by_location(
    orders: list[dict], locations: list[dict]
) -> dict[str, Decimal]:
    """Звести виручку по кодах локацій за O(N + M) без float."""
    # 1. Будуємо O(1) словник id -> code локації
    code_by_id: dict[int, str] = {loc["id"]: loc["code"] for loc in locations}

    # 2. Один лінійний прохід по замовленнях із точною арифметикою Decimal
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for order in orders:
        loc_code = code_by_id.get(order["fulfillment_location_id"], "UNKNOWN")
        totals[loc_code] += Decimal(str(order["total"]))
    return dict(totals)
```
- **Коли застосовувати:** при будь-якому об'єднанні двох колекцій у Python (збагачення DTO, звірка `store_db` vs `bank_db`, групування варіантів).
- **Коли НЕ застосовувати:** коли агрегацію можна дешевше зробити одним `GROUP BY` прямо в PostgreSQL (не тягни 100k рядків у RAM Python заради `SUM`).
- **Куди лягає:** `src/services/admin_service.py` (звірка з `CORPUS BANK`) та `src/repositories/catalog_repo.py` (`attach_product_relations`).

---

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому в `catalog_repo.py` ви робите 5 окремих запитів із `ANY(%s)` замість одного великого `LEFT JOIN` на `products + variants + inventory + images + collections`?**
   - *Еталон (35 сек):* «Один `LEFT JOIN` кількох 1:N / M:N таблиць створює декартовий вибух (Cartesian explosion): якщо у моделі 6 варіантів × 5 локацій × 4 фото × 2 колекції, БД перешле 240 дубльованих рядків на один товар. Натомість 5 пакетних запитів із `ANY(%s)` дають константну кількість round-trips без N+1, мінімальний трафік і лінійну збірку `O(P + V + L + I + C)` через `dict` у Python.»
2. **Як ви помітите в `EXPLAIN (ANALYZE, BUFFERS)`, що ваш індекс насправді не допомагає запиту?**
   - *Еталон (35 сек):* «Дивлюся на чотири сигнали: `Seq Scan` замість `Index/Bitmap Scan` на великій таблиці; велике `Rows Removed by Filter` (індекс відфільтрував замало); `Buffers: shared read` у тисячах сторінок; і велику різницю між `estimated rows` та `actual rows` (застаріла статистика `ANALYZE`). Типова причина в нашому коді — non-SARGable предикат на кшталт `LOWER(c.slug)` або `COALESCE(a, b) = %s`.»
3. **Чому `SELECT COUNT(*)` по 26 таблицях у `stats_repo.py` небезпечний у продакшені і як це виправити?**
   - *Еталон (30 сек):* «У PostgreSQL через MVCC кожна транзакція бачить свій зріз даних, тому точного лічильника рядків у метаданих немає — `COUNT(*)` змушений сканувати кожну таблицю чи індекс. 26 послідовних `COUNT(*)` на великій БД створять шторм I/O. Для дашборду моніторингу я замінюю їх одним запитом до `pg_stat_user_tables` (`n_live_tup`), який працює за `O(1)`.»
4. **Як безпечно перевести існуючу базу `CORPUS TERRAE` (26 таблиць із живими даними) на Alembic і додати індекс без простою?**
   - *Еталон (40 сек):* «Спочатку фіксую `naming_convention` у SQLAlchemy `MetaData` й іменую існуючі безіменні `CHECK`-обмеження. Створюю baseline-міграцію, що відповідає поточній схемі, і на живій БД виконую `alembic stamp head`, не перестворюючи таблиці. Нові індекси на великих таблицях додаю через `CREATE INDEX CONCURRENTLY` всередині `op.get_context().autocommit_block()`, щоб не брати `SHARE`-лок на запис.»
5. **Яка складність `in` для `list` vs `set`/`frozenset` у Python, і чому в `admin_repo.py` для `_TERMINAL_ORDER_STATUSES` обрано `frozenset`?**
   - *Еталон (30 сек):* «У `list` перевірка `x in items` — це лінійний пошук `O(N)`, у `set`/`frozenset` — хеш-таблиця, тобто `O(1)` у середньому. Для 4 статусів різниця у швидкості мікроскопічна, але `frozenset` ще й гарантує імутабельність константи на рівні модуля та привчає до правильної звички: як тільки колекція росте до тисяч ID (наприклад, звірка інвойсів), `set`/`dict` рятує від квадратичної деградації `O(N*M)`.»

---

## 5. Апгрейд AI-вчителя та AI-кодера (для `.agents/skills/`)

1. **`corpus-database-omnichannel` — додати чекліст `EXPLAIN (ANALYZE, BUFFERS)` + SARGable-аудит:** перед додаванням будь-якого нового `WHERE`/`ORDER BY` у репозиторіях AI-кодер мусить перевіряти: (а) чи немає обгортки колонки функцією (`LOWER()`, `COALESCE()`, арифметики без expression index), (б) чи є індекс на кожному новому Foreign Key (`order_items.variant_id`, `ledger_entries.invoice_id`), (в) чи використано Partial Index для статусів-черг (`pending`).
2. **`corpus-database-omnichannel` — жорстке правило «Нуль безіменних `CHECK`» перед Alembic:** кожен новий `CHECK` у `schema.sql` і `bank_service/src/schema.sql` має мати явне `CONSTRAINT chk_<table_name>_<rule>`, а при міграції на SQLAlchemy 2.0 обов'язково підключати `MetaData(naming_convention=...)`.
3. **`corpus-backend-architecture` — правило CQS і батч-DML у репозиторіях:** заборонити write-побічні ефекти всередині GET-репозиторіїв (винести `release_expired_reservations()` у фоновий воркер із `SKIP LOCKED`), вимагати `unnest`/`executemany` для циклічних `UPDATE`/`INSERT` під `FOR UPDATE`, і заборонити unbounded `SELECT` без `LIMIT` (як `list_all_users`).
4. **`python-backend-cheatsheets` — додати секцію «PostgreSQL 18 + Big-O в Python»:** таблиця «Запит → Тип індексу (B-Tree / Composite / Partial / Expression / GIN `pg_trgm`)», шпаргалка читання `EXPLAIN (ANALYZE, BUFFERS)` (`Index Searches`, `Buffers: shared hit/read`, `Rows Removed by Filter`), і порівняльна таблиця Big-O для `list`/`deque`/`dict`/`set`.
5. **`corpus-mentor-curriculum` + `python-interview-drill` — практичний лаб-модуль для Святослава:** замість теорії індексів дати 20-хвилинний живий drill на локальному Docker `store_db` (`5433`): згенерувати 50k тестових рядків у `orders`/`outbox_events` (у тимчасовій тестовій БД!), зняти `EXPLAIN (ANALYZE, BUFFERS)` до/після Partial Index і `pg_trgm`, та порівняти `OFFSET 40000` vs Keyset Pagination в мілісекундах і `shared hit/read`.
