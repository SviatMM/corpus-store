---
name: python-idioms-and-internals
description: >-
  Idiomatic Python engineering standards, CPython internals, Data Model,
  standard library patterns, and memory/mutability safeguards distilled from
  Fluent Python (Ramalho), Effective Python (Slatkin), Learning & Programming
  Python (Lutz), Python Cookbook & Essential Reference (Beazley), and The
  Python Standard Library by Example (Hellmann). Activate whenever writing,
  refactoring, reviewing, or explaining Python code internals, types, money
  math, data structures, exceptions, or standard-library usage in CORPUS TERRAE
  or CORPUS BANK.
---

# Python Idioms, Internals & Standard Library Craft

> База знань для інженерії та навчання, зібрана з класичного канону бібліотеки
> `Rishabh-creator601/Books/python_books`: *Fluent Python*, *Effective Python*,
> *Programming Python 4th ed.* і *Learning Python* (Mark Lutz), *Python Cookbook*
> та *Python Essential Reference* (David Beazley), *The Python Standard Library
> by Example* (Doug Hellmann).

## 1. Правила ідіоматичного Python для CORPUS TERRAE та CORPUS BANK

1. **Гроші — виключно `Decimal` (Effective Python / Stdlib `decimal`):**
   - Ніколи не використовувати `float` для цін, знижок, балансів, комісій чи залишків ПРРО (`0.1 + 0.2 != 0.3`).
   - Створювати `Decimal` тільки з рядка (`Decimal("4000.00")`) або з драйвера `psycopg`, округляти явно через `.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
   - Живий приклад: `src/logic/delivery.py`, `src/logic/promo.py`, `bank_service/src/service.py`.

2. **Об'єктна модель, мутабельність і посилання (Lutz *Learning Python* / Ramalho *Fluent Python*):**
   - **Заборона мутабельних дефолтних аргументів:** ніколи `def f(items=[])` — тільки `items: list[str] | None = None` → `items = [] if items is None else items`.
   - **Імутабельність для конфігів і ціннісних об'єктів (Value Objects):** `@dataclass(frozen=True, slots=True)` зменшує витрату RAM і гарантує, що ніхто випадково не підмінить конфіг у рантаймі (`src/core/config.py`, `bank_service/src/config.py`).
   - **Не мутувати вхідні словники/списки побічним ефектом:** чисті функції в `src/logic/` повертають новий результат, не псуючи передані дані.

3. **Система модулів і простори імен — LEGB та Import Shadowing (Lutz *Programming Python*):**
   - Пошук імен іде за правилом **LEGB** (*Local → Enclosing → Global → Built-in*). Ніколи не перекривати вбудовані імена (`id`, `type`, `list`, `dict`, `format`, `hash`).
   - **Module Shadowing:** пакет (папка з `__init__.py` або namespace package) має пріоритет над модулем `.py` із тією ж назвою. Саме тому створення папки `src/api/` миттєво вб'є `uvicorn api:app` (`src/api.py`).

4. **Структури даних і складність (Fluent Python / Python Cookbook):**
   - Пошук за ключем / перевірка входження (`in`) у великій колекції — тільки `dict` або `set`/`frozenset` (**`O(1)`** у середньому), а не `list` (**`O(n)`**).
   - Для потокової обробки великих наборів (наприклад, експорт замовлень або батч-сидинг) використовувати генератори (`yield` / generator expressions) замість побудови проміжного `list` у пам'яті.
   - Замість довгих ланцюжків `if/elif` для вибору поведінки — мапа стратегій (`dict[str, Strategy]`) + `Protocol` / `ABC` (`src/logic/fulfillment.py`).

5. **Обробка помилок і ланцюжок винятків (Effective Python / Beazley):**
   - Ніколи не писати голий `except:` або глухий `except Exception: pass`. Ловити конкретний тип винятку.
   - У `services/` і `logic/` кидати доменні винятки з `src/core/exceptions.py`, зберігаючи першопричину через **`raise DomainError(...) from exc`** (Exception Chaining — не губиться traceback!).
   - Ресурси (з'єднання з БД, файли, транзакції) тримати виключно через контекстні менеджери `with` (`__enter__` / `__exit__` або `@contextmanager` у `src/db/connection.py`).

6. **Перлини стандартної бібліотеки (Hellmann *Stdlib by Example* / Lutz *Programming Python*):**
   - Крипто-порівняння токенів/підписів — тільки **`hmac.compare_digest()`** (захист від Timing Attack; див. `bank_service/src/crypto.py`, `src/routers/webhooks.py`), ніколи `==`.
   - Генерація секретів/кодів — тільки **`secrets`** (`secrets.token_urlsafe`), ніколи `random`.
   - Шляхи файлової системи — **`pathlib.Path`** із перевіркою `.resolve().is_relative_to(...)` проти Path Traversal.
   - Час — завжди timezone-aware **`datetime.now(timezone.utc)`**, ніколи наївний `datetime.utcnow()`.

## 2. Як застосовувати скіл у навчанні та код-рев'ю

1. При поясненні концепції відкрий [book-to-corpus-map.md](./references/book-to-corpus-map.md), щоб одразу прив'язати розділ книжки до реального файлу в `src/` або `bank_service/`.
2. При рев'ю коду перевір 6 пунктів вище: гроші (`Decimal`), мутабельність, складність пошуку, контекстні менеджери, ланцюжки винятків (`from exc`), безпека stdlib (`hmac.compare_digest`, `secrets`, UTC).
3. Під час уроку пояснюй за формулою: *проста аналогія в CORPUS TERRAE → точний англійський термін → клікабельне посилання на рядок коду → 1 коротка перевірка*.
