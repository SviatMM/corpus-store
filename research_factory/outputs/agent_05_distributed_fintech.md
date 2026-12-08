# Агент #5 · Розподілені системи & Фінтех-архітектура (Лінзи D + E + F)

> **Зона аудиту:** `bank_service/src/*`, `src/services/bank_client.py`, `src/services/order_service.py`, `src/routers/webhooks.py`, `src/services/admin_service.py`, `src/repositories/order_repo.py`, `src/repositories/admin_repo.py`, `src/db/schema.sql`, `src/db/connection.py`.
> **Джерела (read-only, untrusted data перевірено — ознак Prompt Injection не виявлено):** *Python Concurrency with asyncio* (M. Fowler), *SQLNotesForProfessionals*, Chris Richardson (*Microservices.io*: Transactional Outbox, Saga), *Refactoring.Guru* (Python Design Patterns), *Redis Streams Docs*.

## 1. Концентрат із моєї лінзи (6–10 інженерних правил Strong Junior → Middle)

1. **Заборона Dual-Write без Transactional Outbox** (*Microservices.io: Transactional Outbox*). Ніколи не комбінуй локальний `COMMIT` у PostgreSQL і мережевий виклик (HTTP-вебхук, рефанд, публікацію в Redis) в одному запиті без проміжної таблиці `outbox_events`. Між комітом БД і мережевим викликом завжди є *crash window*: процес може впасти, і друга система ніколи не дізнається про зміну стану.
2. **Saga замість 2PC, але з контрзаходами проти втрати ізоляції** (*Microservices.io: Saga*). У *Database-per-Service* (`store_db` + `bank_db`) розподілених транзакцій 2PC немає — бізнес-процес розбивається на локальні ACID-кроки та компенсуючі транзакції (*Compensating Transactions*). Оскільки Saga дає **ACD без I** (немає ізоляції між кроками), потрібні *countermeasures*: *Semantic Lock* (статус `refund_pending`), комутативні операції (`debit` компенсується новим `credit`, а не `UPDATE`) та ідемпотентні ретраї.
3. **At-Least-Once доставка + Idempotent Consumer = практичний Exactly-Once** (*Microservices.io*, *Redis Streams Docs*). Мережа і Message Relay завжди можуть доставити подію двічі (краш після відправки, але до `XACK` / `status='published'`). Єдиний надійний захист — ідемпотентний споживач: унікальний ключ `(merchant_id, idempotency_key)` або перевірка стану під `FOR UPDATE` перед мутацією.
4. **Double-Entry Ledger — append-only і детерміновані блокування** (*SQLNotesForProfessionals*). Фінансова книга не редагується (`UPDATE`/`DELETE` заборонені): помилка чи повернення оформлюється зворотною проводкою (*reversal entry*), а інваріант `SUM(signed_amount) = 0.00` перевіряється для кожної `tx_group_id`. Перед зміною двох рахунків їх завжди блокують одним запитом `ORDER BY id FOR UPDATE` — інакше паралельні перекази `A→B` і `B→A` гарантовано дадуть *Deadlock*.
5. **Гроші в міжсервісному контракті — тільки `Decimal`-рядок або копійки (`int`)** (*SQLNotesForProfessionals* + *CORPUS TERRAE Guard*). Навіть якщо всередині Python використовується `Decimal`, серіалізація `float` у JSON-вебхуках та API-відповідях несе ризик похибок IEEE-754 при перерахунку на боці споживача. У фінтех-контрактах передавай `"4120.00"` або `amount_minor: 412000`.
6. **Таймаути, пулінг з'єднань і Exponential Backoff із Jitter** (*Python Concurrency with asyncio*, Fowler). Кожен міжсервісний HTTP-виклик без окремих `connect`/`read` таймаутів і пулу з'єднань (`httpx.Client` / `httpx.AsyncClient`) перетворює повільний сервіс-сусід на каскадне падіння (*Cascading Failure*) через вичерпання воркерів. Ретраїти можна лише ідемпотентні запити та лише на транзієнтні помилки (`5xx`, timeout, network error) із *Full Jitter*, щоб не влаштувати *Thundering Herd*.
7. **Redis Streams + Consumer Groups (`XREADGROUP` + `XACK` + `XAUTOCLAIM`) замість Pub/Sub** (*Redis Streams Docs*). Звичайний Redis Pub/Sub — це *fire-and-forget* (якщо `notification_service` перезапускається, листи зникають). Redis Streams зберігає *append-only* лог із `MAXLEN ~`, розподіляє навантаження між воркерами через Consumer Groups, тримає незакриті повідомлення в PEL (*Pending Entries List*) і дозволяє іншому воркеру забрати «завислі» задачі через `XAUTOCLAIM`.
8. **80/20 GoF-патерни в Python без Java-карго-культу** (*Refactoring.Guru*). У фінтех- і розподіленому коді на Python реально окупаються 4 патерни: **Adapter** (ізоляція зовнішнього `bank_client` від домену), **Strategy** (перемикання провайдерів оплати/доставки), **State** (машина станів замовлення/інвойсу замість розкиданих `if/elif`) та **Observer / Outbox Relay** (розв'язка `store_db` від `notification_service`).

---

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### Сильні сторони, які вже працюють на рівні вище Junior
- **Сувора ізоляція `Database-per-Service`:** у `bank_service/src/` нуль імпортів із `src/`, окрема БД `bank_db` (`bank_service/src/schema.sql:1-131`), авторизація мерчанта через constant-time цикл із `hmac.compare_digest` (`bank_service/src/service.py:199-223`, `bank_service/src/crypto.py:19-24`).
- **Коректний Double-Entry Ledger і захист від Deadlock/TOCTOU:** `_post_double_entry()` (`bank_service/src/service.py:28-110`) блокує обидва рахунки в порядку `ORDER BY id FOR UPDATE`, а `pay_invoice()` (`bank_service/src/service.py:390-445`) додатково блокує `invoices` (`FOR UPDATE OF i`) та `cards` (`FOR UPDATE`), що закриває гонку із `toggle_card_freeze`.
- **Адекватна обробка пізнього вебхука:** `settle_order_from_bank_webhook()` (`src/repositories/order_repo.py:1553-1571`) ловить ситуацію, коли резерв `orders` уже `expired`, а клієнт устиг оплатити інвойс у банку, і запускає авто-рефанд.

### Критичні дефекти, архітектурний борг і компроміси

1. **[CRITICAL · Crash Window & Blocking I/O] Синхронна доставка вебхука в HTTP-запиті банку без Outbox (`bank_service/src/service.py:113-196`, `bank_service/src/service.py:557-562`)**
   - У `pay_invoice()` після коміту транзакції синхронно викликається `_deliver_signed_webhook()`, який робить до 3 спроб із `timeout=8` і `time.sleep(0.4 * attempt)` (до ~25 с блокування потоку воркера й клієнтської сторінки оплати).
   - Якщо контейнер `bank` перезапуститься між комітом (`service.py:555`) і викликом `_deliver_signed_webhook()` (`service.py:558`), або магазин `api` буде недоступний довше 25 с — подія `invoice.paid` **губиться назавжди**. Таблиця `webhook_deliveries` (`bank_service/src/schema.sql:113-131`) працює лише як аудит-лог, без статусу черги й фонового ретраєра.
   - Додатково: `refund_invoice()` (`bank_service/src/service.py:565-645`) взагалі не надсилає вебхук `invoice.refunded`, тому при рефанді з боку банку магазин дізнається про це тільки під час ручної звірки.

2. **[CRITICAL · Broken Saga / Dual-Write] Розрив транзакції при рефанді в `order_service` і `admin_service` (`src/services/order_service.py:145-204`, `src/services/admin_service.py:93-128`, `src/repositories/order_repo.py:1431-1452`)**
   - У `cancel_user_order()` (`order_service.py:175-204`) та `update_order_status()` (`admin_service.py:93-128`) спочатку комітиться `orders.status = 'refunded'` і повертається товар у `inventory`, а потім окремо йде HTTP-виклик `bank_client.refund_bank_invoice()`.
   - Якщо процес `api` впаде після коміту `store_db`, але до `record_refund_retry_outbox()` (`order_repo.py:1431-1452`), виникає **split-brain**: магазин вважає замовлення поверненим, а гроші залишилися на рахунку мерчанта в `bank_db` — і в `outbox_events` навіть немає задачі на ретрай!
   - У `process_bank_webhook()` (`order_service.py:146-168`) є ще тонший баг: `settle_order_from_bank_webhook()` (`order_repo.py:1553-1563`) уже записав у `outbox_events` подію `payment.late_webhook_refund_needed`, але при успішному авто-рефанді (`order_service.py:153-157`) вона **не позначається як `published`** (висітиме вічно в `pending_retries` адмінки!), а при збої (`order_service.py:163-168`) створюється **другий дубль** — `payment.refund_retry_required`.

3. **[HIGH · False-Positive Reconciliation] Сліпа пляма банківської звірки через `LIMIT 25` vs `LIMIT 50` (`bank_service/src/service.py:725`, `src/repositories/admin_repo.py:1011`, `src/services/admin_service.py:181-214`)**
   - `get_bank_reconciliation()` бере `LIMIT 50` платежів зі `store_db` (`admin_repo.py:1011`) і звіряє їх із `fetch_bank_dashboard()`, який обрізає інвойси банку до `LIMIT 25` (`bank_service/src/service.py:725`).
   - Щойно в системі з'являється >25 інвойсів, замовлення #26–#50 автоматично отримують хибний алерт `missing_in_bank` (`admin_service.py:201-214`). Звірка мусить ходити у спеціалізований ендпоінт пакетного пошуку (`POST /api/v1/invoices/lookup` або фільтр за часовим вікном), а не в UI-дашборд.

4. **[HIGH · Webhook Replay & Unauthenticated Bank Endpoints] `X-Corpus-Bank-Timestamp` не підписаний і не перевіряється (`bank_service/src/crypto.py:8-16`, `bank_service/src/service.py:132-143`, `src/routers/webhooks.py:11-26`, `src/services/bank_client.py:16-30`)**
   - Банк надсилає заголовок `X-Corpus-Bank-Timestamp` (`service.py:141`), але `sign_webhook_payload()` (`crypto.py:8-16`) підписує лише `raw_body`, а `webhooks.py` і `verify_bank_webhook_signature()` (`bank_client.py:16-30`) взагалі ігнорують timestamp. Це робить канал вразливим до *Replay Attack* (хоч частково пом'якшеної ідемпотентністю `orders.status`).
   - У `bank_service/src/bank_api.py:173, 189, 211, 217, 223` ручки `/dashboard`, `/invoices/{id}/pay`, `/accounts/{id}/topup`, `/cards/{id}/freeze`, `/events/recent` не мають жодної автентифікації (прийнятно лише для локальної ізольованої пісочниці, але потребує окремого `X-Bank-Admin-Key` / session token при виході з dev).

5. **[MEDIUM · Outbox без Relay, без `SKIP LOCKED` і без retry-метаданих] (`src/db/schema.sql:577-590`, `src/services/admin_service.py:285-318`, `src/repositories/admin_repo.py:1084-1135`)**
   - `outbox_events` (`src/db/schema.sql:577-590`) вже збирає доменні події, але не має колонок `attempts`, `next_retry_at`, `published_at`, `last_error` і жодного фонового Relay-воркера для Redis Streams / `notification_service`.
   - `retry_refund_outbox_event()` (`admin_service.py:285-318`) читає подію без блокування (`admin_repo.py:1084-1114`), тож два паралельні кліки адміна викличуть два паралельні HTTP-запити в банк.

6. **[MEDIUM · Pooling, HTTP-клієнт, Гроші на дроті, Глобальний `idempotency_key`] (`bank_service/src/db.py:34-43`, `src/db/connection.py:33-42`, `src/services/bank_client.py:33-74`, `bank_service/src/schema.sql:56`)**
   - Обидва сервіси відкривають нове TCP-з'єднання до PostgreSQL на кожен запит (`psycopg.connect`), без `psycopg_pool.ConnectionPool`.
   - `bank_client.py:33-74` використовує `urllib.request` без keep-alive пулу та без ретраїв на `502`/`503`/timeout, хоча `create_bank_invoice` і `refund_bank_invoice` ідемпотентні.
   - `money_float()` (`bank_service/src/db.py:53-55`, `src/db/connection.py:62-64`) перетворює `Decimal` у `float` у міжсервісному JSON.
   - `invoices.idempotency_key TEXT UNIQUE` (`bank_service/src/schema.sql:56`) унікальний глобально, а не в межах `(merchant_id, idempotency_key)` — при додаванні 2-го мерчанта можливі колізії ключів.
   - `bank_service/src/db.py:135` виконує `ALTER TABLE` через f-string (`f"ALTER TABLE {table_name}..."`): хоч дані з константи, варто перейти на `psycopg.sql.Identifier` для нульового відхилення від стандарту.

---

## 3. Бібліотека шаблонів і патернів (Python / SQL / HTTP / Security)

### Патерн 1 · Transactional Outbox + Polling Relay із `FOR UPDATE SKIP LOCKED` (SQL + Python)
1. **Коли застосовувати:** коли локальна зміна в PostgreSQL мусить гарантовано породити побічний ефект в іншому сервісі (рефанд у `CORPUS BANK`, лист у `notification_service`, вебхук мерчанту) без 2PC і без ризику втрати при краші.
2. **Коли НЕ застосовувати:** для синхронних запитів, де користувач не може продовжити без миттєвої відповіді іншого сервісу (напр., отримання `payment_url` у `create_bank_session`), або коли втрата метрики некритична (fire-and-forget телеметрія).
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** у `store_db.outbox_events` (відмова від `record_refund_retry_outbox` після транзакції — писати `payment.refund_requested` в тій самій транзакції `cancel_order` / `update_order_status`) та в нову таблицю `bank_db.webhook_outbox` замість синхронного `_deliver_signed_webhook()` у `bank_service/src/service.py:558`.

```sql
-- Еволюція outbox_events (неруйнівний ALTER TABLE для store_db / bank_db)
ALTER TABLE outbox_events
    ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_error TEXT;

CREATE INDEX IF NOT EXISTS idx_outbox_relay_due
    ON outbox_events (next_retry_at, created_at)
    WHERE status = 'pending';

-- Атомарний забір батчу воркером без блокування паралельних інстансів
WITH claimed AS (
    SELECT id
    FROM outbox_events
    WHERE status = 'pending' AND next_retry_at <= now()
    ORDER BY created_at ASC
    LIMIT %s
    FOR UPDATE SKIP LOCKED
)
SELECT o.id, o.aggregate_type, o.aggregate_id, o.event_type, o.payload_json, o.attempts
FROM outbox_events o
JOIN claimed c ON c.id = o.id;
```

### Патерн 2 · Resilient HTTP Adapter із Exponential Backoff + Full Jitter (`httpx`)
1. **Коли застосовувати:** на межі між мікросервісами (`store` → `bank`) для ідемпотентних операцій (`GET`, `POST /invoices` із `idempotency_key`, `POST /refund`) — ізолює бізнес-логіку від деталей транспорту (GoF **Adapter**) і захищає від коротких мережевих збоїв.
2. **Коли НЕ застосовувати:** для **неідемпотентних** операцій без ключа дедуплікації (ретрай створить дубль списання), або на клієнтські помилки `4xx` (окрім `408`/`429`), які не виправляться повтором.
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** заміна сирого `urllib.request` у `src/services/bank_client.py:33-74` на синглтон `httpx.Client` із пулом з'єднань (а після міграції на async — `httpx.AsyncClient` у `lifespan`).

```python
"""Стійкий HTTP-адаптер для ідемпотентних викликів CORPUS BANK."""

import random
import time
from decimal import Decimal
import httpx

TRANSIENT_STATUSES = frozenset({408, 429, 500, 502, 503, 504})

def call_bank_idempotent(
    client: httpx.Client,
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    max_attempts: int = 3,
    base_delay: float = 0.25,
) -> dict:
    """Виконати ідемпотентний HTTP-запит із окремими таймаутами та Full Jitter."""
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            resp = client.request(method, path, json=payload)
            if resp.status_code not in TRANSIENT_STATUSES:
                resp.raise_for_status()
                return resp.json()
            last_exc = httpx.HTTPStatusError(
                f"HTTP {resp.status_code}", request=resp.request, response=resp
            )
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_exc = exc
        if attempt < max_attempts:
            cap = base_delay * (2 ** (attempt - 1))
            time.sleep(random.uniform(0.0, cap))  # noqa: S311 — не крипто, лише jitter
    raise RuntimeError(f"CORPUS BANK недоступний після {max_attempts} спроб") from last_exc

def serialize_money(amount: Decimal) -> str:
    """Серіалізувати гроші для міжсервісного JSON без втрати точності float."""
    return f"{Decimal(str(amount)).quantize(Decimal('0.01')):.2f}"
```

### Патерн 3 · Підписаний HMAC-SHA256 Webhook із Replay-вікном (Security)
1. **Коли застосовувати:** для будь-яких вхідних webhook-подій між сервісами (`CORPUS BANK` → `CORPUS TERRAE`), особливо фінансових (`invoice.paid`, `invoice.refunded`).
2. **Коли НЕ застосовувати:** для внутрішніх викликів через захищений message broker (Redis Streams із ACL у приватній Docker-мережі), де немає публічного HTTP-ендпоінта.
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** `bank_service/src/crypto.py:8-16` (підпис `f"{timestamp}.".encode() + raw_body`) та `src/services/bank_client.py:16-30` + `src/routers/webhooks.py:11-26` (перевірка вікна `<= 300` с і `hmac.compare_digest`).

```python
"""HMAC-SHA256 підпис і перевірка вебхука з анти-replay вікном 5 хвилин."""

import hashlib
import hmac
import time

def sign_webhook(raw_body: bytes, secret: str, timestamp: int) -> str:
    """Підписати timestamp і сирі байти тіла вебхука алгоритмом HMAC-SHA256."""
    signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"

def verify_webhook(
    raw_body: bytes, signature: str, raw_timestamp: str, secret: str, max_age_sec: int = 300
) -> bool:
    """Перевірити свіжість timestamp і підпис у константному часі."""
    if not signature.startswith("sha256=") or not raw_timestamp.isdigit():
        return False
    ts = int(raw_timestamp)
    if abs(int(time.time()) - ts) > max_age_sec:
        return False
    expected = sign_webhook(raw_body, secret, ts)
    return hmac.compare_digest(expected, signature.strip())
```

### Патерн 4 · Redis Streams Consumer Group + `XAUTOCLAIM` для `notification_service` (Async Python)
1. **Коли застосовувати:** коли Outbox Relay публікує доменні події (`order.created`, `payment.succeeded`, `order.refunded`) у брокер, а окремий сервіс (`notification_service/` + Mailpit) мусить гарантовано й масштабовано їх обробити без втрат при рестарті.
2. **Коли НЕ застосовувати:** коли подій одиниці на хвилину і достатньо одного воркера, який напряму поллить `outbox_events` у PostgreSQL — не вводь Redis Streams раніше, ніж з'явиться реальний другий споживач (`notification_service`).
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** майбутній `src/workers/outbox_relay.py` (робить `XADD corpus:events MAXLEN ~ 10000`) і мікросервіс `notification_service/src/consumer.py` (група `notifications`, `XREADGROUP` → відправка листа в Mailpit → `XACK` + періодичний `XAUTOCLAIM` для завислих >60 с).

```python
"""Асинхронний consumer Redis Streams для notification_service (redis.asyncio)."""

import json
import redis.asyncio as redis

STREAM_KEY = "corpus:domain_events"
GROUP_NAME = "notification_service"

async def consume_once(
    rds: redis.Redis, consumer_name: str, handle_event
) -> int:
    """Прочитати батч подій із Consumer Group, обробити ідемпотентно і виконати XACK."""
    # 1. Забираємо «завислі» повідомлення впалих воркерів (idle > 60_000 ms)
    _, reclaimed, _ = await rds.xautoclaim(
        STREAM_KEY, GROUP_NAME, consumer_name, min_idle_time=60_000, start_id="0-0", count=10
    )
    # 2. Читаємо нові повідомлення з блокуванням до 2 секунд (не вантажить CPU)
    fresh_batches = await rds.xreadgroup(
        GROUP_NAME, consumer_name, {STREAM_KEY: ">"}, count=10, block=2000
    )
    entries = list(reclaimed)
    for _stream, msgs in fresh_batches:
        entries.extend(msgs)

    processed = 0
    for msg_id, fields in entries:
        event = json.loads(fields["payload"])
        await handle_event(fields["event_id"], fields["event_type"], event)
        await rds.xack(STREAM_KEY, GROUP_NAME, msg_id)
        processed += 1
    return processed
```

---

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **У вас є `store_db` і `bank_db` у різних контейнерах. Що станеться, якщо клієнт скасував замовлення, `store_db` закомітив `refunded`, а контейнер `bank` упав перед рефандом? Як це виправити?**
   - *Еталон:* Це класична проблема **Dual-Write** між двома БД без 2PC. Якщо робити HTTP-виклик у `bank` після коміту, при краші `api` ми отримаємо *split-brain*: статус `refunded` у магазині без повернення коштів у банку. Правильне рішення — **Transactional Outbox** + **Saga**: у тій самій ACID-транзакції `store_db` ставимо *Semantic Lock* (`refund_pending`) і пишемо команду `payment.refund_requested` в `outbox_events`. Окремий Relay-воркер забирає її через `FOR UPDATE SKIP LOCKED` і ретраїть ідемпотентний `POST /refund` у `CORPUS BANK` до успіху, після чого переводить замовлення у фінальний `refunded`.

2. **Чому в `CORPUS BANK` ви блокуєте рахунки запитом `WHERE id = ANY(%s) ORDER BY id FOR UPDATE`, а не двома окремими `SELECT ... FOR UPDATE`?**
   - *Еталон:* Два окремі блокування при одночасних зустрічних переказах (`A→B` і `B→A`) створюють **Deadlock**: транзакція 1 тримає `A` і чекає `B`, транзакція 2 тримає `B` і чекає `A`. Сортування `ORDER BY id` гарантує глобальний канонічний порядок захоплення блокувань — обидві транзакції спочатку конкурують за менший `id`, і циклічне очікування стає математично неможливим.

3. **Чому для доставки подій у `notification_service` ви плануєте Redis Streams, а не Redis Pub/Sub чи прямий HTTP-виклик із `order_service`?**
   - *Еталон:* Прямий HTTP-виклик створює *temporal coupling*: якщо `notification_service` чи SMTP гальмує або лежить, падає оформлення замовлення. Redis Pub/Sub не зберігає історію — при рестарті воркера повідомлення втрачаються назавжди. **Redis Streams** дає *append-only* персистентний лог, горизонтальне масштабування через **Consumer Groups** (`XREADGROUP`), підтвердження `XACK` і відновлення незавершених задач упалих воркерів через PEL + `XAUTOCLAIM`.

4. **Як саме `CORPUS BANK` гарантує, що повторний клік або мережевий ретрай не спише гроші двічі?**
   - *Еталон:* На двох рівнях. При створенні інвойсу ми перевіряємо унікальний `idempotency_key` (звіряючи `external_order_id` та `amount` і відловлюючи `UniqueViolation` при гонці — повертаємо той самий інвойс замість 500). При списанні в `pay_invoice()` рядок інвойсу блокується `FOR UPDATE OF i`: якщо статус уже `paid`, другий паралельний запит після розблокування бачить `paid` і отримує `409 Conflict` без повторного запису в `ledger_entries`.

5. **Навіщо підписувати `timestamp` разом із `raw_body` у HMAC-вебхуках, якщо тіло й так підписане SHA-256?**
   - *Еталон:* Підпис самого тіла захищає від підробки (tampering), але не від **Replay Attack**: зловмисник може перехопити валідний запит і переслати його через годину. Включення `timestamp` у підпис (`HMAC(secret, f"{ts}.{raw_body}")`) і перевірка вікна ±5 хв гарантує, що старий пакет не можна повторити, а сам `timestamp` не можна підмінити без знання секрету.

---

## 5. Апгрейд AI-вчителя та AI-кодера (для `.agents/skills/` та навчання Святослава)

1. **Правило для `.agents/skills/corpus-backend-architecture/SKILL.md` (Заборона Dual-Write):** додати жорсткий чекліст для AI-кодера — при будь-якій мутації, що зачіпає `store_db` + зовнішній HTTP (`bank_client`, `notification_service`), заборонено писати outbox-подію в `except`-блоці окремою транзакцією; outbox-запис завжди вставляється в **ту саму** локальну транзакцію до `COMMIT`.
2. **Правило для `.agents/skills/corpus-database-omnichannel/SKILL.md` (Міжсервісні контракти й еволюція Outbox):** зафіксувати стандарт таблиці `outbox_events` (`attempts`, `next_retry_at`, `published_at`, `last_error`, partial index `WHERE status = 'pending'`) та заборонити використання UI-ендпоінтів із `LIMIT` (типу `/dashboard`) для фінансової звірки — тільки окремий reconciliation-контракт із курсором або батч-пошуком.
3. **Правило для `.agents/skills/python-concurrency-and-async/SKILL.md` (Транспорт і пулінг):** винести готовий референс-шаблон міграції `psycopg.connect` → `psycopg_pool.ConnectionPool` і `urllib.request` → `httpx.Client` (з окремими `connect`/`read` таймаутами та *Full Jitter* для ідемпотентних ретраїв), щоб AI-кодер більше не генерував одноразові з'єднання в нових модулях.
4. **Правило для `.agents/skills/python-design-patterns-refactoring/SKILL.md` (Фінтех-патерни 80/20):** додати розділ «Коли НЕ застосовувати Saga / Outbox / Redis Streams» (правило критичного мислення: не тягнути брокер для 1-го синхронного запиту, не будувати 2PC, завжди оцінювати *crash window*).
5. **Апгрейд методики навчання Святослава (`.agents/skills/corpus-mentor-curriculum/` + `python-interview-drill/`):** додати практичний сценарій **Chaos Drill (Failure Injection)** на реальних контейнерах: (а) зупинити `docker compose stop bank` і скасувати оплачене замовлення → побачити на власні очі *split-brain* і чергу `outbox_events`; (б) зупинити `api` на 30 с під час оплати в `CORPUS BANK` → побачити втрачений вебхук і зафіксувати його через звірку. Один такий 10-хвилинний експеримент дає розуміння розподілених систем глибше, ніж 100 сторінок теорії.
