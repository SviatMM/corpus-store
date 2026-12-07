# Карта «Книги з Python → Живий код CORPUS TERRAE & CORPUS BANK»

> Використовуй цей довідник під час занять і код-рев'ю, щоб не вигадувати абстрактні приклади — кожна концепція з книжок *Lutz, Ramalho, Slatkin, Beazley, Hellmann* уже живе у проєкті.

| Концепція (укр. → eng.) | Книжкове джерело | Де живе в цьому репо | Типова пастка на співбесіді |
|---|---|---|---|
| **Грошова арифметика (`Decimal` vs `float`)** | *Effective Python*, *Stdlib by Example (`decimal`)* | `src/logic/delivery.py`, `src/logic/promo.py`, `bank_service/src/service.py` | `0.1 + 0.2 == 0.3` дає `False`; `Decimal(0.1)` тягне двійковий шум — треба `Decimal("0.1")`. |
| **Імутабельні об'єкти (`frozen=True`, `slots=True`)** | *Fluent Python* (Ch. 5 Data Class Builders) | `src/core/config.py`, `bank_service/src/config.py` | Чому `dataclass(frozen=True)` можна хешувати і використовувати як ключ `dict`, а звичайний — ні. |
| **Поліморфізм через `Protocol` / `ABC` (Strategy + Factory)** | *Fluent Python* (Ch. 13 Interfaces, Protocols & ABCs) | `src/logic/fulfillment.py` | Різниця між номінальною типізацією (`ABC` + успадкування) і структурною (`typing.Protocol` — duck typing). |
| **Контекстні менеджери (`with`, `@contextmanager`, `commit/rollback`)** | *Fluent Python* (Ch. 18), *Python Cookbook* (Ch. 9) | `src/db/connection.py`, `bank_service/src/db.py` | Що відбудеться з транзакцією БД, якщо в блоці `with` вилетить виняток: `__exit__` отримує `(exc_type, exc_val, tb)` і робить `rollback()`. |
| **Ієрархія доменних винятків + `raise ... from exc`** | *Effective Python* (Exceptions), *Programming Python* (Lutz) | `src/core/exceptions.py`, `src/api.py` (exception handlers) | Чому `services/` не мають кидати `HTTPException` (порушення Dependency Rule) і навіщо зберігати `__cause__`. |
| **Простори імен LEGB, `sys.path` і затінення модулів (Shadowing)** | *Learning Python* & *Programming Python* (Lutz) | `src/api.py` (заборона папки `src/api/`) | Що робить Python, коли бачить і файл `api.py`, і папку `api/`. |
| **Криптографія stdlib (`hmac.compare_digest`, `hashlib.pbkdf2_hmac`, `secrets`)** | *The Python Standard Library by Example* (Hellmann) | `src/core/security.py`, `bank_service/src/crypto.py`, `src/routers/webhooks.py` | Чому порівняння HMAC через `==` вразливе до Timing Attack (ранній вихід на першому різному байті). |
| **Мутабельні дефолти та посилання на об'єкти** | *Learning Python* (Lutz), *Fluent Python* (Ch. 6) | `src/logic/cart.py`, `src/schemas/` | `def add(x, buf=[]):` — список створюється ОДИН раз при `def`, а не при кожному виклику функції! |
| **Хеш-таблиці `dict` / `set` (`O(1)`) і порядок вставки** | *Fluent Python* (Ch. 3 Dictionaries & Sets), *Essential Reference* | `src/repositories/`, індексація варіантів SKU по `variant_id` | Чому з Python 3.7+ `dict` гарантовано зберігає порядок вставки і чому `list` як ключ кидає `TypeError: unhashable type`. |
| **Декоратори, замикання (Closures) і `functools.wraps`** | *Fluent Python* (Ch. 9), *Python Cookbook* (Ch. 9) | `src/routers/*.py` (`@router.post`), `src/api.py` (`@app.middleware`) | Навіщо `@functools.wraps(fn)` у власному декораторі (зберігає `__name__`, `__doc__` і сигнатуру для FastAPI/OpenAPI!). |
| **Ітератори, генератори (`yield`) і ліниві обчислення** | *Fluent Python* (Ch. 17), *Python Cookbook* (Ch. 4) | `src/db/connection.py` (`get_db()` generator), потенційний streaming CSV-експорт | Різниця між `return [...]` (увесь список у RAM) і `yield` (по одному елементу, `O(1)` пам'яті). |
| **Системне програмування, процеси, env, HTTP-клієнти** | *Programming Python, 4th ed.* (Lutz — System & Network Tools) | `src/services/bank_client.py`, `scripts/mac_bank_notifier.py` | Обробка таймаутів мережі (`timeout=5`), `os.environ`, вихідні коди процесів (`sys.exit`). |

## Короткі практичні правила для рефакторингу (Effective Python Checklist)

- **Один вираз — одна відповідальність:** якщо comprehension перетворюється на 3 вкладені цикли — розгорни в явну допоміжну функцію з читабельною назвою.
- **Явний контракт повернення:** для повернення 3+ полів замість неіменованого `tuple` використовуй `@dataclass(frozen=True, slots=True)`, `NamedTuple` або Pydantic-схему (`src/schemas/`).
- **Guard Clauses (ранній вихід):** перевіряй помилкові умови на початку функції та виходь/кидай виняток одразу, замість «ялинки» з 4 рівнів `if/else`.
- **Точні ключі при читанні БД:** звертайся до колонок словника явно (`row["balance"]`), а при опціональних полях використовуй `.get("promo_code")`.
