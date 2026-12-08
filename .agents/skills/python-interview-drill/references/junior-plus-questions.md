# Банк питань Strong Junior / Junior+ Python Backend (прив'язка до книг і CORPUS TERRAE)

> Кожне питання має реальний контекст у нашому репозиторії та книжкову першооснову. Не показуй учневі еталонну відповідь ДО його власної спроби!

## A. Python під капотом (*Fluent Python*, *Effective Python*, *Lutz*)

1. **Гроші:** Чому в `src/logic/delivery.py` та `bank_service/src/service.py` ми використовуємо `Decimal("4000.00")`, а не `float` і не `Decimal(4000.0)`?
2. **Мутабельні дефолти:** Що піде не так у `def add_tag(tag: str, tags: list[str] = []): tags.append(tag); return tags`, коли функцію викличуть 2 різні запити FastAPI?
3. **Контекстний менеджер:** Як працює `with get_connection() as conn:` у `src/db/connection.py`? Що станеться, якщо всередині блоку вилетить `ConflictError` після `UPDATE inventory`?
4. **Shadowing модулів:** Чому в `AGENTS.md` заборонено створювати папку `src/api/` поруч із `src/api.py`? Як Python шукає модулі?
5. **Hashability та `dict`:** Яка складність `x in my_list` проти `x in my_set`? Чому `dataclass(frozen=True)` можна покласти в `set`, а звичайний `dataclass` — ні?
6. **Декоратори:** Навіщо у власному декораторі писати `@functools.wraps(func)` і як це впливає на Swagger/OpenAPI у FastAPI?

## B. Алгоритми й структури даних у Python (*AlgorithmsNotesForProfessionals*)

7. **Пошук по SKU:** У тебе є 5 000 позицій залишків з БД і 20 позицій у кошику. Як зіставити їх за `O(N + M)` замість вкладеного циклу `O(N * M)`?
8. **Порядок і дедуплікація:** Як прибрати дублікати ID товарів у Lookbook, зберігши початковий порядок (`dict.fromkeys(ids)` — `O(N)`)?
9. **Черга vs список:** Чому `list.pop(0)` — це `O(N)`, а `collections.deque.popleft()` — `O(1)`?

## C. PostgreSQL, 3NF і транзакції (*SQLNotesForProfessionals*)

10. **Race Condition на останній товар:** Двоє клієнтів одночасно тиснули «Оплатити» на останній екземпляр `CT-JKT-01-L`. Як `SELECT ... FOR UPDATE ORDER BY variant_id` у `src/repositories/order_repo.py` рятує від від'ємного залишку і **чому там обов'язковий `ORDER BY`** (захист від Deadlock!)?
11. **M:N і 3NF:** Чому ми винесли колекції й образи в `collection_products` та `lookbook_products` замість колонки `collection_ids TEXT` через кому?
12. **N+1 проблема:** Якщо для 15 товарів на головній зробити 1 запит `SELECT * FROM products`, а потім у циклі для кожного окремий `SELECT * FROM product_variants WHERE product_id = %s` — скільки запитів піде в БД і як це вирішити (`JOIN` або `ANY(%s)`)?
13. **Defense in Depth:** Навіщо дублювати перевірку `quantity BETWEEN 1 AND 50` одночасно у Pydantic (`src/schemas/cart.py`) і в PostgreSQL `CHECK` (`src/db/schema.sql`)?

## D. FastAPI, Asyncio і Безпека (*Python Concurrency with asyncio*, *Hypermodern Tooling*)

14. **`def` vs `async def`:** У нас синхронний `psycopg`. Що станеться, якщо просто дописати `async` перед `def create_order()` у `src/routers/orders.py`?
15. **Auth & Security:** Чим відрізняється Authentication (401) від Authorization (403), навіщо Refresh Token rotation (`refresh_tokens`), і що таке IDOR?
16. **Timing Attack:** Чому в `src/routers/webhooks.py` ми перевіряємо підпис `X-Corpus-Signature` через `hmac.compare_digest()`, а не звичайним `==`?

## E. System Design (CORPUS TERRAE + CORPUS BANK)

17. **Database-per-Service:** Чому `bank_service/` має окрему БД `bank_db (:5434)` і не ходить напряму в `store_db (:5433)`? Як магазин дізнається, що клієнт оплатив інвойс?
18. **Double-Entry Ledger:** Як `ledger_entries` гарантує, що гроші в банку не «випаровуються» і не малюються з повітря (`SUM(signed_amount) = 0`)?
19. **Idempotency & Outbox:** Клієнт двічі клацнув «Оплатити» через поганий інтернет, або вебхук банку прийшов двічі. Як система гарантує, що гроші не спишуться двічі і замовлення не задвоїться?

---

## F. Поглиблений Python, Типи та Рефакторинг (Research Factory `#1, #2, #10`)

20. **Чому навіть якщо `logic/` рахує в `Decimal`, виведення `float` у `CartResponse` усе одно ламає точність?**
    - *Еталон (30 с):* Двійковий IEEE-754 `float` неточно зберігає `0.10` та `0.01`. Конвертація `Decimal → float` на межі DTO дає розбіжності копійок між UI кошика, `NUMERIC(10, 2)` у БД та фіскальним чеком, плюс JSON-артефакти на кшталт `1999.9900000000002`. Гроші мають іти як `Decimal` (або фіксований рядок `"1999.99"`) наскрізь.
21. **Чому в Python часто краще `typing.Protocol` (PEP 544), ніж `abc.ABC`?**
    - *Еталон (30 с):* `ABC` вимагає номінального наслідування (жорстке зв'язування класів). `Protocol` дає структурну типізацію (статичний duck typing): будь-який клас із потрібними методами задовольняє контракт без наслідування, що робить фейки в `pytest` і адаптери зовнішніх шлюзів тривіальними.
22. **Навіщо декоратору `Settings` або Value Objects ставити одночасно `frozen=True` і `slots=True`?**
    - *Еталон (30 с):* `frozen=True` блокує випадкову мутацію й дає hashability (`set`/`dict`). `slots=True` прибирає динамічний словник `__dict__` у кожного екземпляра — економить RAM, прискорює доступ до полів і не дозволяє тихо створити поле з опечаткою (`settings.jwt_secert = ...`).
23. **Поясни пастку import-time binding (`JWT_SECRET = settings.jwt_secret`). Чому ламається `monkeypatch` у тестах?**
    - *Еталон (35 с):* Модуль виконується один раз при імпорті й зв'язує глобальне ім'я зі старим об'єктом рядка (LEGB). Коли тест робить `monkeypatch.setattr(config, "settings", new_settings)`, код, що читає `settings.jwt_secret`, бачить нове значення, а скопійована константа `JWT_SECRET` лишається старою. Треба читати з контейнера `settings` або передавати через DI.
24. **Чим небезпечний тихий `else`-fallback у фабриці стратегій (`if mode == "pickup": ... else: return Delivery()`)?**
    - *Еталон (30 с):* Порушує Fail-Fast і Open/Closed Principle: опечатка на кшталт `"express_2h"` не кине помилку, а тихо порахує стандартну доставку зі складу за 120 UAH. Правильно — тримати реєстр `MappingProxyType` і кидати явну помилку для невідомого ключа.
25. **Чому `order_repo.py` розрісся до ~1 750 рядків і як розрізати God-репозиторій без втрати ACID?**
    - *Еталон (40 с):* Через відсутність **Unit of Work**: кожен метод відкривав свій `get_connection()`, тому чекаут, склад, доставка й outbox злиплися в один файл, щоб ділити курсор. Рішення: керувати з'єднанням і транзакцією в `PostgresUnitOfWork` через FastAPI `Depends` + `yield`, прокидати спільний курсор у 4 вузькі репозиторії (`Read`, `Checkout`, `Payment`, `Reservation`), а оркестрацію й RBAC повернути в `order_service.py`.
26. **Чому повертати сирий `-> dict` без `response_model` у FastAPI небезпечно, навіть якщо фронтенд працює?**
    - *Еталон (35 с):* Два ризики: (1) безпека — без `response_model` FastAPI серіалізує все з SQL, тож завтрашній `SELECT *` може злити `password_hash` чи службові нотатки (OWASP API3 Excessive Data Exposure); (2) контракт — OpenAPI `/docs` деградує до `{}` і зникає валідація вихідних типів (`Decimal`).
27. **Чому репозиторій не має права імпортувати Pydantic-схеми запитів (`PosOrderRequest`) або перевіряти `actor["role"]`?**
    - *Еталон (30 с):* Це інверсія Dependency Rule: шар БД стає залежним від HTTP-транспорту. Якщо завтра замовлення прийде з Redis Streams чи CLI, доведеться підробляти HTTP DTO. Сервіс має перевіряти RBAC і конвертувати HTTP DTO у чистий `@dataclass(frozen=True, slots=True)` Command-об'єкт.
28. **Чому виклик `release_expired_reservations()` усередині `GET /api/v1/cart` — це архітектурна помилка?**
    - *Еталон (35 с):* Порушення **CQS (Command-Query Separation)**: кожне оновлення сторінки відкриває окрему write-транзакцію з `FOR UPDATE SKIP LOCKED`, створюючи тиск на пул з'єднань і конкуренцію блокувань. Масове очищення має жити у фоновому воркері з `LIMIT`, а мутації (`checkout`/`pay`) перевіряють `reserved_until < now()` точково.
29. **Як юніт-тестувати `order_service.py` без PostgreSQL і без крихкого рядкового `monkeypatch`?**
    - *Еталон (35 с):* Замінити жорсткі імпорти модулів на Dependency Injection через `typing.Protocol` (`BankGateway`, `OrderRepoProtocol`, `OutboxWriter`) + FastAPI `Depends()`. У `pytest` передаємо легкі in-memory фейки або `app.dependency_overrides` — тести швидкі, типізовані й не ламаються від перейменування модулів.

## G. Конкурентність, PostgreSQL 18, Індекси та Big-O (Research Factory `#3, #5, #6`)

30. **Чому більшість ендпоінтів у FastAPI у нас `def`, але `webhooks.py` — `async def` із `run_in_threadpool`?**
    - *Еталон (35 с):* У нас синхронний `psycopg`: виклик синхронного SQL усередині `async def` блокує однопотоковий Event Loop для всіх клієнтів. Звичайні `def` FastAPI сам виносить у threadpool AnyIO. А `webhooks.py` мусить бути `async def`, щоб прочитати `await request.body()` для HMAC, тому синхронну роботу з БД він явно скидає в `await run_in_threadpool(...)`.
31. **Чому у фоновому очищенні резервів ми пишемо `FOR UPDATE OF o SKIP LOCKED`, а в `checkout_order()` — просто `FOR UPDATE`?**
    - *Еталон (35 с):* У фоновому cleanup `SKIP LOCKED` дозволяє пропустити замовлення #42, яке клієнт оплачує просто зараз, не чекаючи його (`OF o` не блокує `shipments`). Натомість у `checkout_order()` `SKIP LOCKED` був би критичним багом — пропуск заблокованого рядка `inventory` дав би хибний «немає в наявності» замість очікування 5 мс.
32. **Що станеться з `CORPUS BANK`, якщо магазин відповідатиме на вебхуки по 10 секунд, і як це лікувати?**
    - *Еталон (40 с):* Синхронна доставка вебхука в кінці `pay_invoice()` (3 спроби × 8 с + `sleep`) займає потік на ~25 с. За дефолтних 40 потоків threadpool AnyIO 40 паралельних оплат повністю покладуть сервіс (**Threadpool Starvation**), включно з `/health`. Лікування: коміт оплати + рядок у `webhook_outbox` в одній транзакції, миттєвий `200`, а доставку й ретраї робить окремий async-воркер через `FOR UPDATE SKIP LOCKED`.
33. **Чим Connection-per-Request гірший за `ConnectionPool` і як рахувати `max_size` при кількох воркерах Uvicorn?**
    - *Еталон (35 с):* Кожен `psycopg.connect()` робить TCP handshake і `fork()` процесу PostgreSQL (~5–15 мс). Пул перевикористовує теплі конекти за мікросекунди. Формула: `uvicorn_workers * pool_max_size <= pg_max_connections - margin`. При `max_connections=100` і 4 воркерах `max_size` ≤ 15–20 (або PgBouncer попереду).
34. **Чому `catalog_repo.py` робить 5 батч-запитів `ANY(%s)` замість одного гігантського `LEFT JOIN`?**
    - *Еталон (30 с):* Один `LEFT JOIN` по кількох зв'язках 1:N/M:N (варіанти × локації × фото × колекції) дає **декартовий вибух** (напр. 6×5×4×2 = 240 дублів на 1 товар). П'ять батч-запитів `ANY(%s)` дають сталу кількість round-trips (без N+1), мінімальний трафік і лінійну збірку `O(P+V+L+I+C)` через Python `dict`.
35. **Як в `EXPLAIN (ANALYZE, BUFFERS)` зрозуміти, що індекс не працює або запит деградує?**
    - *Еталон (35 с):* Дивимося на 4 сигнали: `Seq Scan` замість `Index/Bitmap Scan` на великих таблицях, великий `Rows Removed by Filter`, тисячі `Buffers: shared read` і розходження `estimated` vs `actual rows` (застаріла статистика `ANALYZE`). Часта причина — не-SARGable умови на кшталт `LOWER(c.slug)` або `COALESCE(a, b) = %s`.
36. **Чому 26 послідовних `SELECT COUNT(*)` у `stats_repo.py` небезпечні на проді і чим їх замінити?**
    - *Еталон (30 с):* Через MVCC у PostgreSQL немає глобального кешованого лічильника рядків — кожен `COUNT(*)` сканує таблицю чи індекс. На великій БД 26 таких запитів створять I/O-шторм. Для адмін-дашбордів і моніторингу достатньо 1 запиту `O(1)` до `pg_stat_user_tables` (`n_live_tup`).
37. **Як перевести живу БД на Alembic і додати індекс без простою (zero-downtime)?**
    - *Еталон (35 с):* Задати `MetaData(naming_convention=...)` та іменовані `CHECK`-обмеження, створити baseline-міграцію й виконати `alembic stamp head` (без перестворення таблиць). Нові індекси додавати через `CREATE INDEX CONCURRENTLY` всередині `op.get_context().autocommit_block()`, щоб не блокувати запис `SHARE`-локом.
38. **Чому `ORDER BY id LIMIT 50 FOR UPDATE SKIP LOCKED` ламається на `outbox_events` з `UUID` і частковим індексом `(status, created_at)`?**
    - *Еталон (30 с):* `UUIDv4` випадковий — `ORDER BY id` ламає хронологічний FIFO і не може використати індекс `idx_outbox_pending (status, created_at)`, додаючи зайвий `Sort` у план. Воркер мусить забирати події строго за `ORDER BY created_at ASC`.

## H. Розподілені Системи, Фінтех і Зрілі E-Commerce Домени (Research Factory `#5, #10`)

39. **У нас окремі `store_db` і `bank_db`. Що станеться, якщо магазин закомітив `refunded`, а під час виклику банку впав процес? Як це закрити?**
    - *Еталон (40 с):* Це класичний **Dual-Write** split-brain без 2PC: клієнт бачить «повернено», але гроші лишилися в мерчанта. Вирішення — **Transactional Outbox + Saga**: в одній транзакції `store_db` ставимо *Semantic Lock* (`refund_pending`) і пишемо `payment.refund_requested` в `outbox_events`. Relay-воркер забирає її через `SKIP LOCKED` і ретраїть ідемпотентний `POST /refund` до успіху, після чого переводить замовлення в `refunded`.
40. **Навіщо планувати Redis Streams для `notification_service` замість Redis Pub/Sub чи прямого HTTP?**
    - *Еталон (35 с):* Прямий HTTP зв'язує сервіси в часі (повільний SMTP кладе чекаут). Redis Pub/Sub — fire-and-forget: при рестарті воркера події губляться назавжди. **Redis Streams** дає персистентний лог, горизонтальне масштабування через Consumer Groups (`XREADGROUP`), явний `XACK` і відновлення завислих задач через `XAUTOCLAIM`.
41. **Вебхук `payment.succeeded` загубився під час рестарту `api` (`bank_db` = `paid`, `store_db` = `pending`). Як виявити й вилікувати?**
    - *Еталон (35 с):* Ніколи не покладатись на вебхуки як єдине джерело правди. Поєднуємо (1) ретраї вебхуків із експоненційним backoff на стороні банку та (2) періодичну **Reconciliation Job**, яка звіряє оплачені інвойси `bank_db` проти `store_db.payments` (повне вікно, НЕ обрізаний `LIMIT 25`!) й ідемпотентно доводить пропущені оплати.
42. **Чому `orders.status = 'refunded'` замало для повернень у зрілому e-commerce?**
    - *Еталон (35 с):* Клієнт часто повертає 1 із 3 речей, а не все замовлення, і товар може прийти пошкодженим. Зрілі системи (Medusa/Saleor) моделюють **RMA** через `returns` + `return_items` (`requested_qty`, `received_qty` на ресток, `damaged_qty` на списання), а `fiscal_receipts` прив'язують до `return_id`, а не `UNIQUE(order_id, receipt_type)`.
43. **Клієнт застосував промокод `-500 UAH` на 2 товари й повернув один. Скільки повертати грошей?**
    - *Еталон (30 с):* Одне поле `orders.discount_amount` не дає однозначної відповіді. Потрібен патерн **Order Line Adjustments**: під час чекауту знижка пропорційно розкидається по кожному `order_item` у `Decimal` (копійковий залишок округлення — на останній рядок), тоді частковий рефанд і фіскальний чек завжди точні до копійки.

## I. AppSec & OWASP API Top 10 (Research Factory `#4`)

44. **У чому різниця між BOLA (IDOR) і BFLA в OWASP API Top 10 (2023), і як закривати обидві?**
    - *Еталон (35 с):* **BOLA (`API1`)** — доступ до чужого об'єкта в дозволеній функції (юзер A скасовує замовлення юзера B): закриваємо в SQL `WHERE id = %s AND user_id = %s` і повертаємо однаковий `404`. **BFLA (`API5`)** — виклик привілейованої функції без ролі (мерчендайзер публікує дроп або змінює ціну live-товару): закриваємо `Depends(require_roles(...))` + перевіркою стану сутності.
45. **Навіщо при логіні потрібен `verify_password_dummy()`, якщо email не знайдений у БД?**
    - *Еталон (25 с):* Захист від **User Enumeration через Timing Attack**: якщо для неіснуючого email ми відповідаємо `401` за 2 мс, а для існуючого крутимо PBKDF2/Argon2 80 мс, зловмисник по часу відповіді перебере базу клієнтів. `verify_password_dummy()` спалює ідентичний час CPU.
46. **Як працює Refresh Token Rotation і чому самого лише поля `revoked_at` замало?**
    - *Еталон (35 с):* При `POST /auth/refresh` під `FOR UPDATE` старий токен позначається `revoked_at = now()` і видається новий. Але якщо зловмисник вкрав токен і встиг оновити його першим, справжній юзер просто отримає `401`, а крадена гілка лишиться живою. Повний захист — **Reuse Detection**: токени зв'язані `family_id`, і повторне подання відкликаного токена миттєво відкликає всю сім'ю (з обов'язковим `COMMIT` до `raise 401`!).
47. **Навіщо підписувати `timestamp` разом із `raw_body` у HMAC-вебхуках?**
    - *Еталон (30 с):* Підпис лише тіла захищає від підробки, але не від **Replay Attack** (перехоплений валідний запит можна повторити через годину). Підпис `HMAC(secret, f"{ts}.{raw_body}")` + вікно свіжості ±300 с блокує старі пакети й не дає підробити `timestamp` без секрету.
48. **Що на практиці означає PCI DSS SAQ-A у зв'язці Store + Bank?**
    - *Еталон (30 с):* Найлегший рівень відповідності: бекенд магазину ніколи не приймає, не логує й не зберігає сирі PAN/CVV. Він створює інвойс через `X-Merchant-Key`, відправляє покупця на хостед-сторінку банку й чекає підписаний HMAC-вебхук; навіть банк зберігає лише токенізовані метадані картки (`brand`, `last4`).

## J. Pytest Mastery, Tooling, Docker і CI/CD (Research Factory `#7, #8`)

49. **Чому `yield`-фікстура краща за `try...finally` у тесті і як обирати `scope`?**
    - *Еталон (35 с):* `yield` гарантує teardown навіть при падінні assert або залежної фікстури й прибирає дублювання. `scope="session"` даємо лише незмінним ресурсам (`TestClient`, схема БД), а `scope="function"` — для мутацій БД, кешів і `monkeypatch`, щоб тести не впливали один на одного.
50. **Чим `with TestClient(app) as client:` принципово кращий за сирий ASGI-виклик `app(scope, receive, send)`?**
    - *Еталон (30 с):* Сирий ASGI пропускає `lifespan` (`startup`/`shutdown`), тому пули й ініціалізатори не запускаються. Контекст-менеджер `TestClient` проганяє повний `lifespan`, дає повноцінний `httpx`-клієнт (cookies, редіректи) і дозволяє чисто підміняти залежності через `app.dependency_overrides`.
51. **Як у `pytest` протестувати реальну конкурентну гонку в PostgreSQL (`FOR UPDATE`)?**
    - *Еталон (35 с):* Одна транзакція з rollback не імітує двох паралельних письменників. Запускаємо 2 потоки через `ThreadPoolExecutor` (у кожного своє з'єднання з `test_db`), синхронізуємо старт через `threading.Barrier(2)` і перевіряємо інваріант: рівно один `200`, один `409` і `SUM(signed_amount) == Decimal("0.00")`.
52. **Чому `for bad in (...):` усередині тесту гірший за `@pytest.mark.parametrize`, і чому не можна ганяти інтеграційні тести по dev БД?**
    - *Еталон (35 с):* `for`-цикл падає на першому кейсі й приховує решту; `parametrize` створює окремі тестові вузли з чіткими ID. Dev БД при `SIGKILL` тесту лишається зіпсованою й ламає реальні дані — тести мусять працювати на ізольованій `*_test` БД із `ROLLBACK` або `TRUNCATE`.
53. **Навіщо в `Dockerfile` робити multi-stage build, `non-root` юзера та `exec`-форму `CMD ["uvicorn", ...]`?**
    - *Еталон (35 с):* Multi-stage викидає `uv`, компілятори й кеш із фінального образу (менший розмір і поверхня атаки). `non-root` обмежує наслідки RCE. `CMD [...]` запускає `uvicorn` як PID 1, щоб він напряму отримував `SIGTERM` для graceful shutdown замість `/bin/sh`.
54. **Який ризик несе одна спільна Docker-мережа (`corpus_net`) для Store і Bank, і чим `uv sync --frozen` відрізняється від `--locked`?**
    - *Еталон (40 с):* Спільна мережа ламає *Database-per-Service*: при SSRF/RCE в `api` атакуючий дотягнеться напряму до `bank-db:5432` в обхід HMAC і Ledger. Потрібні окремі `internal: true` мережі для кожної БД + спільний `edge_mesh` лише для HTTP. А `--frozen` просто ставить з `uv.lock`, тоді як `--locked` ще й падає в CI, якщо `uv.lock` відстав від `pyproject.toml`.

## K. Vanilla JS Storefront та Клієнт-Серверні Контракти (Research Factory `#9`)

55. **Чому `debounce` у живому пошуку не рятує від race conditions, і що станеться при 3 паралельних `401` із Refresh Token Rotation?**
    - *Еталон (40 с):* `debounce` лише затримує старт запиту, але ранній повільний запит `"Bas"` (800 мс) все одно може перезаписати свіжий `"Basalt"` (100 мс) — потрібні `AbortController` + монотонний `reqSeq`. А 3 паралельні `401` без **Single-Flight Refresh Mutex** надішлють один і той самий `refresh_token` тричі: 2-й і 3-й виклики спрацюють як Reuse Attack і вб'ють сесію юзера.
56. **Чому не можна довіряти `postMessage` лише по `event.origin` і чому `setInterval(async ...)` — антипатерн для полінгу оплати?**
    - *Еталон (35 с):* Для `postMessage` потрібні 3 перевірки (`origin` whitelist + `event.source === expectedWindow` + схема `data`), і це лише тригер оновлення UI — істину про оплату підтверджує виключно серверний HMAC-вебхук + `GET /orders`. А `setInterval` запускає новий `fetch` не чекаючи попереднього (request pile-up); правильний патерн — рекурсивний `setTimeout` у `finally` з `inFlight`-прапорцем і паузою на `document.visibilityState === "hidden"`.
