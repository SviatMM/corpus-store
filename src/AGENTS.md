# Python Backend Craft Rules (`src/AGENTS.md`)

> Ці правила автоматично діють для всього коду бекенду **CORPUS TERRAE** (`src/`). Базуються на *Fluent Python*, *Effective Python*, *Programming Python (Lutz)*, *Python Concurrency with asyncio* та *Hypermodern Python Tooling*.

## 1. Чистота шарів і залежностей (Dependency Rule)
- Напрямок імпортів суворо один: `routers/` → `schemas/` → `services/` + `logic/` → `repositories/` → `db/`.
- `src/services/` і `src/logic/` **ніколи** не імпортують `fastapi` і не кидають `HTTPException` — тільки доменні винятки з `src/core/exceptions.py`, зі збереженням причини (`raise DomainError(...) from exc`).
- **Ніколи** не створювати папку `src/api/` (затінення `src/api.py` / Module Shadowing).
- Не чіпати навмисну навчальну міну в `src/reports/summary.py` без прямого запиту.

## 2. Ідіоматичний Python (Effective & Fluent Python)
- **Гроші:** виключно `Decimal` із рядка (`Decimal("120.00")`) або драйвера БД; жодних `float` у цінах, знижках, доставці чи чеках.
- **Імутабельність і відсутність пасток:** жодних мутабельних дефолтних аргументів (`def f(x=[])`); конфіги та Value Objects — `@dataclass(frozen=True, slots=True)`.
- **Складність і структури даних:** пошук по ID/SKU — через `dict` або `set` (`O(1)`), а не лінійний прохід `list` у вкладеному циклі (`O(N*M)`).
- **Типізація:** явні type hints Python 3.12+ (`str | None`, `list[dict]`, `Literal`, `Annotated`, `Protocol`) у всіх публічних функціях; уникати зайвого `Any`.
- **Безпека stdlib:** підписи й секрети порівнювати тільки через `hmac.compare_digest()`, токени генерувати тільки через `secrets`, час — тільки `datetime.now(timezone.utc)`, шляхи завантажень — перевіряти через `Path.resolve().is_relative_to(...)`.

## 3. FastAPI, `asyncio` та PostgreSQL
- Поки драйвер `psycopg` і HTTP-клієнти синхронні — роути в `src/routers/` оголошувати як звичайний **`def`** (FastAPI виносить у threadpool), **НЕ** `async def` (щоб не блокувати Event Loop).
- Усі SQL-запити — виключно в `src/repositories/` і `src/db/`, тільки параметризовані (`%s`), жодного f-string SQL.
- Блокування залишків — окремим `SELECT ... FROM inventory WHERE location_id = %s AND variant_id = ANY(%s) ORDER BY variant_id FOR UPDATE` (ніколи `FOR UPDATE` на nullable-стороні `LEFT JOIN`, завжди `ORDER BY` проти Deadlock).
- Будь-яке обмеження в Pydantic DTO (`src/schemas/`) має мати синхронний `CONSTRAINT chk_*` у `src/db/schema.sql` (Defense in Depth).

## 4. Стиль коду й обов'язковий Quality Gate
- 1-рядковий docstring українською в кожному модулі й функції + пронумеровані `# 1.`, `# 2.` бізнес-кроки.
- Після змін у `src/` обов'язково перевірити: `uv run ruff format --check`, `uv run ruff check`, `PYTHONPATH=src uv run pytest -v`.
