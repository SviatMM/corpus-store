# Агент #2 (Лінза A + C + F): Архітектура FastAPI & Декомпозиція God-репозиторіїв

> **Зона аудиту:** `src/api.py`, `src/routers/` (11 файлів), `src/services/` (10 файлів), `src/repositories/` (9 файлів) — 7 487 рядків реального коду `CORPUS TERRAE`.
> **Джерела лінзи:** *FastAPI: Modern Python Web Development* (Bill Lubanovic), *Building Python Web APIs with FastAPI*, *FastAPI Docs & Full-Stack Template (tiangolo)*, *Fluent Python* (Luciano Ramalho), *Effective Python* (Brett Slatkin), *Refactoring.Guru* (GoF Patterns + Code Smells).

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **Тонкий Web-шар, товстий Service-шар, «тупий» Data-шар (*Lubanovic, Ch. 8–9*).** Роутер перекладає HTTP у DTO і викликає сервіс; сервіс тримає оркестрацію, RBAC, транзакційні межі й виклики зовнішніх клієнтів; репозиторій робить виключно параметризований SQL і мапінг рядків. Якщо репозиторій перевіряє `actor["role"]` або імпортує `schemas.*` — шари інвертовані.
2. **Контракт виходу через `response_model` обов'язковий (*FastAPI Docs, Full-Stack Template*).** Повертати голий `-> dict` означає порожній Swagger OpenAPI і ризик Data Leakage (випадковий витік `password_hash`, `manager_note` або внутрішніх полів при `SELECT *`). Типізований Pydantic v2 DTO на виході фільтрує зайве й документує API автоматично.
3. **Залежності з ресурсами — через `Depends` + `yield` (*FastAPI Dependencies with yield*).** Підключення до БД або об'єкт **Unit of Work (UoW)** має створюватися на межі запиту (`try: yield uow finally: ...`), а не відкриватися всередині кожної функції репозиторію окремим `with get_connection()`. Інакше сервіс не може об'єднати дві операції різних репозиторіїв в одну ACID-транзакцію.
4. **Структурна типізація через `typing.Protocol` замість жорсткого імпорту модулів (*Fluent Python, Ch. 13; Effective Python*).** Коли сервіс залежить від `Protocol` (а не від глобального модуля `order_repo`), тести підставляють легкі фейки через `app.dependency_overrides` без крихкого `monkeypatch` по рядкових шляхах.
5. **Декомпозиція God-модулів за Bounded Context і ритмом змін (*Refactoring.Guru: Large Class / Divergent Change*).** Файл на 1 700+ рядків ламається від будь-якої правки (вебхук банку зачіпає чекаут і історію). Розбивати треба не «по таблицях 1-в-1», а по вузьких відповідальностях: `OrderReadRepo`, `OrderCheckoutRepo`, `OrderPaymentRepo`, `ReservationRepo`.
6. **Command-Query Separation (CQS) на HTTP-межі (*Refactoring.Guru: Separate Query from Modifier*).** `GET`-запити не повинні виконувати приховані `UPDATE`/`DELETE` транзакції в БД. Звільнення прострочених резервів на кожному `GET /cart` або `GET /orders` створює зайві блокування під навантаженням — це робота фонового воркера або `checkout`/`pay`.
7. **Типізовані Value Objects і `Annotated` замість «словникової одержимості» (*Effective Python; Refactoring.Guru: Primitive Obsession*).** Передача `user: dict` крізь 4 шари й функція на 22 параметри — гарантований `KeyError` у продакшені. `@dataclass(frozen=True, slots=True)` для `AuthUser` і Command-об'єктів робить код самодокументованим і перевірюваним для `mypy`.
8. **Явна пагінація для всіх спискових ендпоінтів (*FastAPI Full-Stack Template*).** Будь-який `GET /products`, `GET /orders`, `GET /admin/users` без `limit`/`offset` (або cursor) і метаданих `{items, total, limit, offset}` перетворюється на бомбу пам'яті при зростанні каталогу чи клієнтської бази.

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

Головний архітектурний парадокс поточної кодової бази: **`src/services/` важить 1 620 рядків, тоді як `src/repositories/` — 5 176 рядків** (із них 3 God-модулі займають **3 719 рядків**). Це класичний антипатерн **Anemic Service Layer + Fat/God Repositories**.

| # | Дефект / Code Smell | Точне місце (`file:line`) | Суть проблеми та інженерний ризик |
|---|---|---|---|
| 1 | **God-модуль + Long Method + Long Parameter List** | `src/repositories/order_repo.py:373-824` (452 рядки, 22 параметри), `:893-1151` (259 р.), `:1422-1711` (290 р.), всього **1 751 рядок** | В одному файлі змішані чекаут, резерви, sandbox-оплата, вебхуки CORPUS BANK, скасування й історія. `checkout_order()` приймає 22 аргументи, робить 11 кроків бізнес-логіки й SQL в одній функції. |
| 2 | **Інверсія Dependency Rule: репо знає про HTTP DTO і RBAC** | `src/repositories/admin_repo.py:29, 534-540`; `src/repositories/studio_repo.py:9-16, 378-381, 769-772` | Репозиторії напряму імпортують Pydantic-схеми запитів (`PosOrderRequest`, `StudioProductCreate`) і перевіряють права `actor.get("role") == "admin" / "manager"`. Водночас `src/services/studio_service.py:72-145` — це 1-рядковий **Middle Man**. |
| 3 | **Inappropriate Intimacy між репозиторіями** | `src/repositories/admin_repo.py:22-27` | `admin_repo.py` імпортує приватні функції `_attach_order_relations` і `_resolve_source_location` з `order_repo.py`. Будь-який рефакторинг внутрішніх хелперів `order_repo` ламає адмінку. |
| 4 | **God-методи у бек-офісі та PIM** | `src/repositories/admin_repo.py:212-513` (302 р.), `:514-820` (307 р.); `src/repositories/studio_repo.py:500-638` (139 р.), `:761-908` (148 р.) | `create_pos_order` хешує паролі й створює юзерів всередині SQL-транзакції замовлення; `update_order_status` тримає стейт-машину переходів, RBAC, списання залишків, ТТН і ПРРО в одному методі. |
| 5 | **Нуль `response_model` і типізованих відповідей** | Усі роутери `src/routers/{auth,catalog,cart,orders,shipping,supply,admin,catalog_studio,webhooks}.py` | Жоден із ~40 ендпоінтів не оголошує `response_model` (усі повертають `-> dict`). Swagger `/docs` показує `{}` замість контрактів; відсутня автоматична фільтрація полів. |
| 6 | **Duplicate Code: 3× копіпаст Bank Refund + Outbox** | `src/services/admin_service.py:100-130`, `src/services/order_service.py:182-206`, `src/services/order_service.py:216-241` | Ідентичний 25-рядковий блок `try: bank_client.refund_bank_invoice(...) except StoreError: order_repo.record_refund_retry_outbox(...)` скопійовано тричі. Аналогічно продубльовано вставку `fiscal_receipts` у `order_repo.py:1049, 1620` та `admin_repo.py:451, 783`. |
| 7 | **Порушення чистоти шарів: `services/` імпортує `db/`** | `src/services/cart_service.py:6` (`db.connection.money_float`), `src/services/supply_service.py:6` (`db.seed.restock_demo_gear`) | Сервіси лізуть напряму в шар БД, обходячи репозиторії. `money_float` — це утиліта серіалізації, а не БД. |
| 8 | **Write-on-Read (порушення CQS у `GET`)** | `src/services/cart_service.py:21`, `src/repositories/order_repo.py:1715`, `src/repositories/admin_repo.py:92` | `GET /api/v1/cart`, `GET /api/v1/orders` і `GET /api/v1/admin/orders` запускають окрему write-транзакцію `release_expired_reservations()` перед читанням — зайве з'єднання й ризик lock contention. |
| 9 | **Відсутність Unit of Work та DI на рівні БД** | `src/routers/deps.py:12-35`; усі `src/repositories/*.py` | `deps.py` інжектить лише нетипізований `user: dict`. Кожна функція репо відкриває власний `get_connection()`, тому сервіси (`auth_service.py:72-76`, `order_service.py:128-140`) роблять 3–4 окремі транзакції на один HTTP-запит. |
| 10 | **Дрібні борги якості та контрактів** | `src/api.py:55-58` (sync `init_db()` в `async def lifespan`), `src/api.py:114-121` (глухий `except Exception: pass`), `src/services/bank_client.py:72` & `supply_service.py:19` (`Decimal \| float`), `src/routers/supply.py:39` (застарілий docstring «21 таблиця» при `ALL_26_TABLES` у `stats_repo.py:7`), `src/services/shipping_service.py:24-25` (process-local `_CACHE.clear()`). | Невідповідність правилам `src/AGENTS.md` (жодного `float` у грошах), втрата діагностики падіння БД у `/health`, небезпечний кеш при запуску >1 воркера Uvicorn. |

## 3. Бібліотека шаблонів і патернів (Python / FastAPI / SQL / Security)

### Патерн 1. Unit of Work (UoW) + FastAPI `Depends` із `yield`

- **Коли застосовувати:** коли один бізнес-сценарій змінює дані через 2+ репозиторії в межах однієї ACID-транзакції (усуває **God-Repository**, де все зливають в один файл лише «щоб був один `cur`»).
- **Коли НЕ застосовувати:** для простих read-only ендпоінтів (`GET /locations`, `GET /categories`) або тривіального CRUD на 1 таблицю — там достатньо легкого `get_conn()` без обгортки UoW.
- **Де живе / куди лягає в `CORPUS TERRAE`:** `src/db/uow.py` + `src/routers/deps.py` для `order_service.py`, `admin_service.py`, `studio_service.py` (дозволяє розбити `order_repo.py` на 4 вузькі репозиторії зі спільним курсором).

```python
from collections.abc import Generator
from typing import Annotated

import psycopg
from fastapi import Depends

from db.connection import get_connection


class PostgresUnitOfWork:
    """Керує єдиним з'єднанням і ACID-транзакцією для кількох репозиторіїв."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def __enter__(self) -> "PostgresUnitOfWork":
        self._tx = self._conn.transaction()
        self._tx.__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self._tx.__exit__(exc_type, exc_val, exc_tb)

    def cursor(self) -> psycopg.Cursor:
        return self._conn.cursor()


def get_uow() -> Generator[PostgresUnitOfWork, None, None]:
    """FastAPI-залежність: відкриває конект на запит і гарантовано закриває після відповіді."""
    with get_connection() as conn:
        yield PostgresUnitOfWork(conn)


UoWDep = Annotated[PostgresUnitOfWork, Depends(get_uow)]
```

### Патерн 2. Декомпозиція God-репозиторію + `Protocol` для Dependency Injection

- **Коли застосовувати:** коли репозиторій перевищив ~350–400 рядків, поєднує читання, чекаут і вебхуки (**Large Class / Divergent Change**), а тести змушені патчить модульні глобали через `monkeypatch`.
- **Коли НЕ застосовувати:** на ранньому прототипі з 2–3 запитами; створювати `Protocol` заради одного методу, який ніхто не мокає — це Java-style **Speculative Generality**.
- **Де живе / куди лягає в `CORPUS TERRAE`:** розбиття `src/repositories/order_repo.py` (1 751 р.) на пакет `src/repositories/orders/`: `read_repo.py`, `checkout_repo.py`, `payment_repo.py`, `reservation_repo.py` + `src/services/refund_coordinator.py`.

```python
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True, slots=True)
class RefundResult:
    """Імутабельний Value Object результату банківського повернення."""

    status: str  # "succeeded" | "failed_queued_for_retry"
    bank_payload: dict | None = None


class BankGateway(Protocol):
    """Контракт зовнішнього платіжного шлюзу (легко підмінити фейком у pytest)."""

    def refund_bank_invoice(self, *, invoice_id: str, reason: str) -> dict: ...


class OutboxWriter(Protocol):
    """Контракт запису задачі повторного рефанду у Transactional Outbox."""

    def record_refund_retry_outbox(
        self, *, order_id: int, invoice_id: str, reason: str, error: str
    ) -> str: ...
```

### Патерн 3. Facade / Domain Policy для усунення дублювання Refund + Outbox

- **Коли застосовувати:** коли один і той самий компенсаційний сценарій (`HTTP-виклик → except StoreError → Outbox retry`) повторюється у 2+ сервісах (**Duplicate Code / Shotgun Surgery**).
- **Коли НЕ застосовувати:** якщо сценарії лише візуально схожі, але мають різні правила ретраїв або різні доменні інваріанти (передчасна абстракція гірша за дублювання).
- **Де живе / куди лягає в `CORPUS TERRAE`:** єдина функція/клас `src/services/refund_service.py`, яка замінює 3 копіпасти в `admin_service.py:100-130`, `order_service.py:182-206` та `order_service.py:216-241`.

```python
import logging
from core.exceptions import StoreError

logger = logging.getLogger("corpus.refund_service")


def execute_bank_refund_with_outbox(
    *,
    order_id: int,
    invoice_id: str,
    reason: str,
    gateway: BankGateway,
    outbox: OutboxWriter,
) -> RefundResult:
    """Виконати рефанд у CORPUS BANK або гарантовано поставити задачу в Outbox."""
    # 1. Намагаємося провести повернення коштів синхронно через шлюз банку
    try:
        payload = gateway.refund_bank_invoice(invoice_id=invoice_id, reason=reason)
        return RefundResult(status="succeeded", bank_payload=payload)
    except StoreError as exc:
        # 2. При збої мережі/банку фіксуємо подію retry в Outbox без втрати транзакції
        logger.warning("Рефанд замовлення #%s відкладено в Outbox: %s", order_id, exc.message)
        outbox.record_refund_retry_outbox(
            order_id=order_id, invoice_id=invoice_id, reason=reason, error=exc.message
        )
        return RefundResult(status="failed_queued_for_retry")
```

### Патерн 4. Типізований `response_model`, `AuthUser` і уніфікована пагінація

- **Коли застосовувати:** на всіх публічних і бек-офісних ендпоінтах FastAPI — усуває **Primitive Obsession** (`-> dict`), захищає від випадкового витоку полів (OWASP API3: Excessive Data Exposure) і фіксує контракт OpenAPI.
- **Коли НЕ застосовувати:** для сирих binary-відповідей (`FileResponse`, `StreamingResponse`) або внутрішніх health-проб, де JSON-схема тривіальна.
- **Де живе / куди лягає в `CORPUS TERRAE`:** `src/schemas/common.py` (`Page[T]`, `AuthUser`) + усі `src/routers/*.py` (почати з `auth.py`, `orders.py`, `catalog.py`, `admin.py`).

```python
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class AuthUser(BaseModel):
    """Типізований контекст автентифікованого користувача для FastAPI Depends."""

    model_config = ConfigDict(frozen=True)
    id: int
    email: str
    role: Literal["customer", "manager", "merchandiser", "admin"]
    location_id: int | None = None
    is_active: bool = True


class OrderSummaryOut(BaseModel):
    """Публічний контракт замовлення: гарантує Decimal-точність і відсутність зайвих полів."""

    id: int
    status: str
    total: Decimal = Field(..., decimal_places=2)
    channel: str


class Page(BaseModel, Generic[T]):
    """Стандартна обгортка пагінації для спискових ендпоінтів."""

    items: list[T]
    total: int
    limit: int
    offset: int


PaginationParams = Annotated[tuple[int, int], Query()]  # або окремий Depends(get_pagination)
```

### Патерн 5. Parameter Object (Command DTO) проти Long Parameter List

- **Коли застосовувати:** коли функція приймає >5–6 параметрів, особливо однорідних полів адреси/отримувача (**Long Parameter List / Data Clumps** — як `checkout_order` з 22 параметрами в `order_repo.py:373`).
- **Коли НЕ застосовувати:** для функцій на 2–4 аргументи (`cancel_order(user_id, order_id)`), де зайва обгортка лише додає boilerplate.
- **Де живе / куди лягає в `CORPUS TERRAE`:** `src/logic/commands.py` (`CheckoutCommand`, `RecipientInfo`, `DeliveryDestination` як `@dataclass(frozen=True, slots=True)`), які мапляться в `order_service.py` з `CheckoutRequest` і передаються в `checkout_repo.py` без залежності репозиторію від `schemas/`.

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому в `CORPUS TERRAE` репозиторій `order_repo.py` виріс до 1 751 рядка і як ви його декомпозуєте без втрати ACID?**
   - *Еталон:* «Головна причина — відсутність **Unit of Work**. Кожна функція репозиторію сама відкривала `get_connection()`, тому щоб тримати чекаут, інвентар, доставку й Outbox в одній транзакції, усе звалили в один God-модуль. Я винесу керування з'єднанням і транзакцією в `PostgresUnitOfWork` через FastAPI `Depends` із `yield`, передам спільний `cur` у 4 вузькі репозиторії (`OrderCheckoutRepo`, `OrderPaymentRepo`, `OrderReadRepo`, `ReservationRepo`), а бізнес-оркестрацію та перевірки RBAC підніму назад у `order_service.py`.»

2. **Чому в FastAPI небезпечно повертати `-> dict` без `response_model`, навіть якщо фронтенд працює?**
   - *Еталон:* «По-перше, безпека: без `response_model` FastAPI серіалізує все, що повернув SQL-запит, і завтрашній `SELECT *` може віддати `password_hash` або внутрішній `manager_note` (OWASP Excessive Data Exposure). По-друге, контракт: OpenAPI/Swagger стає порожнім `{}`, ламається кодогенерація клієнтів і валідація типів (наприклад, гарантований формат `Decimal` для грошей). Pydantic v2 із `response_model` фільтрує відповідь на межі API практично без оверхеду.»

3. **У чому проблема імпортувати Pydantic-схеми (`PosOrderRequest`, `StudioProductCreate`) прямо в репозиторій?**
   - *Еталон:* «Це порушення **Dependency Rule** (Clean Architecture): шар даних стає прив'язаним до HTTP-транспорту. Якщо завтра POS-замовлення прийде не з REST API, а з черги Redis Streams або CLI-скрипта, мені доведеться підробляти HTTP-схему запиту. Сервіс має конвертувати HTTP DTO у чистий доменний `@dataclass(frozen=True, slots=True)` Command-об'єкт, а репозиторій прийматиме вже його.»

4. **Чому викликати `release_expired_reservations()` усередині `GET /api/v1/cart` — архітектурна помилка?**
   - *Еталон:* «Це порушення **CQS (Command-Query Separation)** та ідеології HTTP `GET` як безпечної read-only операції. На кожен рефреш сторінки кошика відкривається окрема write-транзакція з `FOR UPDATE SKIP LOCKED`, що створює зайве навантаження на пул з'єднань і блокування. Правильно винести очистку прострочених резервів у фоновий cron/worker кожні 30–60 секунд, а під час `checkout`/`pay` лише точково перевіряти `reserved_until < now()` для конкретного замовлення.»

5. **Як тестувати `order_service.py` юніт-тестами без реального PostgreSQL і без `monkeypatch` по рядкових іменах?**
   - *Еталон:* «Перевести сервіси з прямого імпорту модулів на **Dependency Injection** через `typing.Protocol`. Сервіс приймає `BankGateway`, `OrderRepoProtocol` і `OutboxWriter` як залежності (у FastAPI вони збираються через `Depends()`). У `pytest` я передаю легкі in-memory фейки або підміняю фабрику через `app.dependency_overrides` — тест виконується за мілісекунди, перевіряє реальний контракт і не ламається при перейменуванні внутрішніх модулів.»

## 5. Апгрейд AI-вчителя та AI-кодера (для `.agents/skills/`)

1. **`corpus-backend-architecture` (нове жорстке правило-гейт):** додати **«Ліміт розміру та чистоти репозиторію»**: заборонити імпорт `schemas.*` і перевірки `actor["role"]` у `src/repositories/`, а при перевищенні 350 рядків у будь-якому `*_repo.py` автоматично вимагати план декомпозиції з `UnitOfWork` перед додаванням нових фіч.
2. **`corpus-backend-architecture` (контракт FastAPI):** додати правило «Жодного нового роуту без `response_model` і `AuthUser`» + заборону на write-операції в `GET`-ендпоінтах (винести `release_expired_reservations` у background task / worker).
3. **`python-design-patterns-refactoring` (референс-каталог Code Smells на нашому коді):** зафіксувати реальні кейси `CORPUS TERRAE` як еталонні вправи: `order_repo.py:373` (Long Parameter List → Parameter Object), 3× копіпаст рефанду (`admin_service.py:100`, `order_service.py:182, 216` → Facade), `admin_repo.py:22` (Inappropriate Intimacy → спільний `OrderReadRepo`).
4. **`corpus-mentor-curriculum` (методика навчання Святослава):** додати практичний модуль **«Рефакторинг God-репозиторію вживу»** (Top-Down: спочатку намалювати діаграму `Router → Service(UoW) → 4 вузькі Repo`, потім винести 1 сценарій — наприклад `cancel_order` + `refund_coordinator` — і прогнати 28 тестів `pytest` як страхувальну сітку). Це дасть Святославу найсильніший реальний кейс для співбесіди на Junior+ / Middle.
