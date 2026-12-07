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
