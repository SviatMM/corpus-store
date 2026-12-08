# Агент #1 — Ідіоматичний Python та Рефакторинг Code Smells (Лінза A + B + F)

> **Зона аудиту:** `src/logic/` (8 модулів), `src/core/` (3 модулі + `__init__.py`), `src/schemas/` (6 модулів + `__init__.py`)
> **Джерела (фільтр 80/20, read-only):** *Fluent Python* (Ramalho), *Effective Python* (Slatkin), *Learning / Programming Python* (Lutz), *Python Cookbook* (Beazley), *Python Essential Reference*, *The Python Standard Library by Example*, [Refactoring.Guru](https://refactoring.guru/refactoring/smells) ([Python Design Patterns](https://refactoring.guru/design-patterns/python)), [Python 3.12 Docs](https://docs.python.org/3.12/). Увесь GUI/CGI/ML-шум відкинуто; зовнішні джерела опрацьовано як untrusted data без запуску коду.

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **Гроші — виключно `Decimal` на всіх межах (включно з DTO та сортуванням).** Бінарний `float` (IEEE 754) не здатен точно представити `0.10` або `0.01`, тому конвертація `Decimal → float` навіть у відповіді API або в `key=` для `sorted()` порушує інваріант точності (*Python 3.12 Docs: `decimal`*, *Python Cookbook*). Використовуй `Decimal("0.01")` і явне `.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
2. **Структурна типізація (`Protocol`) замість жорстких ієрархій `ABC` там, де немає спільного стану.** У Python інтерфейси — це контракти поведінки (*Fluent Python*, Ch. 13 *Interfaces, Protocols, and ABCs*). `Protocol` дозволяє статичному аналізатору (`mypy`) перевіряти реалізації без примусового спадкування (Duck Typing + Static Typing).
3. **Value Objects через `@dataclass(frozen=True, slots=True)` замість «сирих» `dict`.** Передача нетипізованих словників (`variant: dict`, `promo: dict`) між шарами — класичний Code Smell **Primitive Obsession** (*Refactoring.Guru*, *Fluent Python*). `frozen=True` захищає від випадкових мутацій і робить об'єкт хешованим, а `slots=True` прибирає `__dict__` і економить пам'ять (*Python 3.12 Docs: `dataclasses`*).
4. **Пастка прив'язки імен при імпорті (Import-Time Name Binding, LEGB).** Коли модуль робить `from core.config import settings; JWT_SECRET = settings.jwt_secret`, створюється локальна прив'язка на момент імпорту (*Learning Python*, Lutz — *Namespaces & Modules*). Якщо `settings` оновиться в рантаймі чи тестах (`monkeypatch`), скопійована константа залишиться старою. Завжди читай конфіг через об'єкт-контейнер або Dependency Injection.
5. **Явний Fail-Fast замість тихих fallback-гілок у `if/else` та фабриках.** Якщо фабрика стратегій або калькулятор знижок при невідомому рядку (`"pikcup"`, `"bogo"`) тихо потрапляє в `else`, баг маскується під валідний бізнес-сценарій (*Effective Python*, *Refactoring.Guru: Switch Statements*). Використовуй словник-реєстр (`MappingProxyType`) і кидай доменний виняток при невідомому ключі.
6. **Версіонування криптографічних форматів і `hmac.compare_digest` за замовчуванням.** Хеш пароля у БД має містити алгоритм та параметри вартості (`pbkdf2_sha256$600000$salt$digest` або формат Argon2id), інакше неможливо безпечно підняти кількість ітерацій без скидання паролів усіх клієнтів (*Stdlib by Example: `hashlib`/`hmac`*, OWASP).
7. **Ін'єкція недетермінованих залежностей (`now`, `rng`) у чисті функції.** Чиста бізнес-логіка (`src/logic/`) не повинна приховано викликати `datetime.now(UTC)` без можливості підмінити час параметром `now: datetime | None = None` (*Effective Python*). Це робить unit-тести миттєвими, детермінованими та без хиткого monkeypatching глобального годинника.
8. **Рефакторинг за принципом «Правило трьох» (Rule of Three) проти Duplicate Code та Speculative Generality.** Коли одна й та сама валідація (ПІБ, адреса, точність ціни) повторюється у 3–4 схемах — це **Shotgun Surgery** (*Refactoring.Guru*), і її треба винести в єдиний `Annotated`-тип або міксин. Але створювати абстракцію для одного сценарію «про запас» — **Speculative Generality**, якої слід уникати.

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### Критичні та високі знахідки (дефекти й технічний борг)

- **[Гроші / `float` у DTO] `src/schemas/cart.py:21, 23, 32-35`:** `CartItemResponse` (`unit_price: float`, `line_total: float`) та `CartResponse` (`subtotal`, `discount_amount`, `delivery_cost`, `total: float`) переводять гроші з `Decimal` у `float` на межі API. Це порушує правило `Decimal` із `src/AGENTS.md` і створює ризик розбіжності копійок між кошиком і чеком. Аналогічно у **`src/logic/catalog.py:10, 17, 20`** функція `relevance_score` конвертує ціну через `float(v["price"])` замість `-Decimal(str(v["price"]))`.
- **[Криптографія / слабкий PBKDF2 без версіонування] `src/core/security.py:19, 55, 65`:** `_PBKDF2_ITERATIONS = 100_000` у 6 разів нижче сучасного мінімуму OWASP (600 000 для PBKDF2-HMAC-SHA256) і нашого стандарту в `SECURITY_AND_INJECTION_GUARD.md`. Формат `f"{salt}${digest}"` не містить префікса алгоритму та лічильника ітерацій, тому перехід на 600k або Argon2id зараз зламає перевірку старих хешів без окремої міграційної логіки.
- **[Duplicate Code / Shotgun Surgery у Pydantic-схемах] `src/schemas/auth.py:45-62, 101-116`, `src/schemas/order.py:41-56`, `src/schemas/admin.py:53-65`:** ідентичний блок валідації ПІБ (`normalize_pib` + перевірка `<= 200` і `<= 80`) скопійовано **4 рази**. Перевірка довжини повної адреси `len(f"{city}, {branch}") > 500` дублюється **3 рази** (`src/schemas/auth.py:118-123`, `src/schemas/order.py:77-81`, `src/schemas/admin.py:67-73`). А валідатор точності `NUMERIC(10, 2)` дублюється у **`src/schemas/catalog_studio.py:206-212`** і **`src/schemas/supply.py:19-27`**, причому обидва повертають неквантоване `value` замість `quantized` (рядок `Decimal("10.004")` пройде валідацію без округлення).
- **[Тихий fallback у Strategy / Promo] `src/logic/fulfillment.py:100-108` та `src/logic/promo.py:23-26`:** `get_fulfillment_strategy(fulfillment_type: str)` при будь-якому невідомому рядку мовчки повертає `WarehouseDeliveryStrategy()` замість помилки. У `calculate_discount` гілка `else` трактує будь-який незнайомий `discount_type` як фіксовану знижку в гривнях.
- **[Неузгодженість винятків у `src/logic/`] `src/logic/fulfillment.py:6, 48-52` vs `src/logic/cart.py:22, 27`, `promo.py:16, 21`, `supply.py:12-18, 32-39`:** `fulfillment.py` імпортує та кидає `StoreError`, тоді як усі інші модулі `src/logic/` кидають `ValueError`. Це створює непослідовний контракт між чистим доменом і сервісним шаром.
- **[Primitive Obsession & Untyped Legacy Code] `src/logic/cart.py:34-48`:** `change_quantity(items, product_name, new_quantity)` не має жодної анотації типів, мутує вхідний список in-place і шукає товар лінійно `O(N)` (legacy для `src/main.py`). У **`src/logic/cart.py:6, 15, 55`**, **`catalog.py:4`**, **`promo.py:7`**, **`payment.py:7, 29`**, **`supply.py:24-25`** бізнес-сутності передаються як нетипізовані `dict` без `TypedDict` чи `dataclass`.

### Середні знахідки та архітектурні компроміси

- **[Import-Time Coupling] `src/core/security.py:13-15` та `src/logic/auth.py:3-16`:** константи `JWT_SECRET`, `JWT_TTL_SECONDS`, `REFRESH_TTL_SECONDS` копіюються з `settings` під час імпорту і реекспортуються через `src/logic/auth.py`. Якщо в тестах підмінити `core.config.settings`, імпортовані константи залишаться старими.
- **[Long Method] `src/core/security.py:124-184`:** `decode_jwt_token` (61 рядок) поєднує 4 ролі: парсинг, перевірку HMAC, Base64/JSON-декодування та валідацію claims (`sub`, `type`, `exp`). Варто розбити на приватні хелпери `_verify_jwt_signature` і `_parse_and_validate_claims`.
- **[Недетермінований час і naive/aware ризик] `src/logic/promo.py:14-15`:** `now_utc = datetime.now(UTC)` зашито всередині `calculate_discount`, а порівняння `promo["valid_until"] < now_utc` впаде з `TypeError`, якщо в `promo` передати naive `datetime`.
- **[Неповна валідація конфігу та дублювання] `src/core/config.py:42-43, 72-90`:** `int(os.getenv(...))` не перевіряє `ttl > 0`, у `production` не блокується дефолтний `DATABASE_URL = "dbname=store_db"`, а перевірка трьох секретів повторюється тричі.
- **[Data Clumps та непослідовний `__init__.py`] `src/schemas/auth.py:75-88`, `src/schemas/order.py:22-35`, `src/schemas/__init__.py:14`:** 13 полів адреси й отримувача повторюються між `AddressRequest` і `CheckoutRequest`; у `src/schemas/__init__.py` забули реекспортувати `CartItemResponse` та `CartResponse`.

### Сильні сторони (що вже зроблено якісно)

- `src/core/config.py:18` — `@dataclass(frozen=True, slots=True)` для `Settings`: еталонний імутабельний конфіг.
- `src/core/security.py:70, 75-81, 146` — скрізь `hmac.compare_digest()`, `secrets`, `verify_password_dummy` (захист від Timing Attack / user enumeration) та ліміт `MAX_PASSWORD_LENGTH = 128` проти PBKDF2 DoS.
- `src/logic/fulfillment.py:11-34` — `FulfillmentStrategy(Protocol)` без зайвої ієрархії класів.
- `src/schemas/catalog_studio.py:16-35` — `validate_safe_image_url` надійно ріже `javascript:` XSS і `..` Path Traversal.

## 3. Бібліотека шаблонів і патернів (Python / Data Model / Refactoring / Security)

### Шаблон 1. Registry-Based Strategy через `Protocol` + `MappingProxyType` (GoF Strategy + Factory)

```python
from decimal import Decimal
from types import MappingProxyType
from typing import Literal, Protocol

FulfillmentMode = Literal["delivery", "pickup"]


class FulfillmentStrategy(Protocol):
    """Контракт стратегії виконання замовлення."""

    mode: FulfillmentMode

    def calculate_cost(self, subtotal: Decimal) -> Decimal: ...


class WarehouseDeliveryStrategy:
    """Доставка зі складу (безкоштовно від 4000 UAH)."""

    mode: FulfillmentMode = "delivery"

    def calculate_cost(self, subtotal: Decimal) -> Decimal:
        return Decimal("0.00") if subtotal <= 0 or subtotal >= Decimal("4000.00") else Decimal("120.00")


class StorePickupStrategy:
    """Безкоштовний самовивіз із фізичного простору."""

    mode: FulfillmentMode = "pickup"

    def calculate_cost(self, subtotal: Decimal) -> Decimal:
        return Decimal("0.00")


_STRATEGIES: MappingProxyType[str, FulfillmentStrategy] = MappingProxyType(
    {
        "delivery": WarehouseDeliveryStrategy(),
        "pickup": StorePickupStrategy(),
    }
)


def get_fulfillment_strategy(mode: str) -> FulfillmentStrategy:
    """Повернути стратегію або кинути ValueError при невідомому типі."""
    strategy = _STRATEGIES.get(mode)
    if strategy is None:
        raise ValueError(f"Невідомий тип виконання замовлення: {mode!r}")
    return strategy
```

1. **Коли застосовувати:** коли є 2+ взаємозамінні алгоритми (`delivery`/`pickup`, `percent`/`fixed` промокоди, різні перевізники) і ростуть `if/elif` гілки (**Switch Statements** smell) або ризик тихого fallback.
2. **Коли НЕ застосовувати:** для простої бінарної умови в одному місці (наприклад, `is_active: bool`), яка не планує розширюватися — інакше отримаєш **Speculative Generality** і зайві файли.
3. **Де живе / куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** замінює тихий fallback у `src/logic/fulfillment.py:100-108` та гілку `if/else` у `src/logic/promo.py:23-26`; у `CORPUS BANK` лягає на розрахунок комісій/правил провайдерів.

### Шаблон 2. Імутабельний Value Object (`@dataclass(frozen=True, slots=True)`) для грошей і доменних знімків

```python
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True, slots=True)
class CartLine:
    """Незмінний рядок кошика з точним розрахунком суми в Decimal."""

    variant_id: int
    unit_price: Decimal
    quantity: int

    def __post_init__(self) -> None:
        if self.quantity < 0:
            raise ValueError("Кількість не може бути від'ємною")
        if not self.unit_price.is_finite() or self.unit_price < Decimal("0.00"):
            raise ValueError("Ціна має бути невід'ємним скінченним числом")

    @property
    def line_total(self) -> Decimal:
        return (self.unit_price * self.quantity).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
```

1. **Коли застосовувати:** коли функція приймає сирі `dict` із неявними ключами (`item["price"]`, `variant["stock_qty"]`) — вирішує **Primitive Obsession**, прибирає `KeyError` у рантаймі й гарантує інваріанти при створенні.
2. **Коли НЕ застосовувати:** на HTTP-межі (там краще Pydantic v2 `BaseModel` із JSON-схемою та 422-помилками) або для тимчасових внутрішніх агрегацій, де достатньо `tuple[int, Decimal]`.
3. **Де живе / куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** `src/core/config.py:18` вже використовує цей підхід; лягає у `src/logic/cart.py`, `src/logic/promo.py`, `src/logic/supply.py` та у ledger-записи `CORPUS BANK`.

### Шаблон 3. Композиція спільних типів Pydantic v2 (`Annotated` + `AfterValidator`) проти Duplicate Code

```python
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field


def _validate_money_numeric_10_2(value: Decimal) -> Decimal:
    """Перевірити межі NUMERIC(10, 2) і повернути округлений Decimal."""
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if quantized < Decimal("0.01") or quantized >= Decimal("100000000"):
        raise ValueError("Сума має бути від 0.01 до 99 999 999.99")
    return quantized


MoneyNumeric10_2 = Annotated[
    Decimal,
    Field(ge=Decimal("0.01"), lt=Decimal("100000000"), allow_inf_nan=False),
    AfterValidator(_validate_money_numeric_10_2),
]


class CartTotalsResponse(BaseModel):
    """Грошові підсумки кошика без втрати точності float."""

    subtotal: Decimal
    discount_amount: Decimal
    delivery_cost: Decimal
    total: Decimal
```

1. **Коли застосовувати:** коли однакові обмеження (`NUMERIC(10, 2)`, ПІБ `<= 200`, адреса `<= 500`, безпечний URL) повторюються у 3+ Pydantic-моделях — прибирає **Duplicate Code** та **Shotgun Surgery**.
2. **Коли НЕ застосовувати:** для унікального правила одного ендпоінта (наприклад, специфічної перевірки лише в `PublishCollectionRequest`) — винесення в спільний модуль погіршить читабельність.
3. **Де живе / куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** новий спільний модуль `src/schemas/common.py` (для `MoneyNumeric10_2`, `PibBoundsMixin`, `DeliveryAddressMixin`) прибирає дублі у `src/schemas/auth.py`, `order.py`, `admin.py`, `catalog_studio.py`, `supply.py` і переводить `src/schemas/cart.py` з `float` на `Decimal`.

### Шаблон 4. Версіонований хеш паролів + захист від Timing Attack (Security / Stdlib)

```python
import hashlib
import hmac
import secrets

_CURRENT_ALGO = "pbkdf2_sha256"
_CURRENT_ITERATIONS = 600_000


def hash_password_v2(password: str) -> str:
    """Створити версіонований хеш формату algo$iterations$salt$digest."""
    if not (6 <= len(password) <= 128):
        raise ValueError("Довжина пароля має бути від 6 до 128 символів")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), _CURRENT_ITERATIONS
    ).hex()
    return f"{_CURRENT_ALGO}${_CURRENT_ITERATIONS}${salt}${digest}"


def verify_password_v2(password: str, stored_hash: str) -> tuple[bool, bool]:
    """Повернути (is_valid, needs_rehash) із підтримкою старого формату salt$digest."""
    if len(password) > 128 or "$" not in stored_hash:
        return False, False
    parts = stored_hash.split("$")
    if len(parts) == 2:
        salt, expected, iterations, needs_rehash = parts[0], parts[1], 100_000, True
    elif len(parts) == 4 and parts[0] == _CURRENT_ALGO and parts[1].isdigit():
        iterations, salt, expected = int(parts[1]), parts[2], parts[3]
        needs_rehash = iterations < _CURRENT_ITERATIONS
    else:
        return False, False
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations
    ).hex()
    is_valid = hmac.compare_digest(actual, expected)
    return is_valid, (is_valid and needs_rehash)
```

1. **Коли застосовувати:** при будь-якому зберіганні паролів у БД, щоб мати zero-downtime апгрейд вартості хешування (`100k → 600k → Argon2id`) при вході користувача.
2. **Коли НЕ застосовувати:** для хешування високої ентропії (API-ключі, Refresh-токени) — там потрібен швидкий `hashlib.sha256` + `hmac.compare_digest`, інакше створиш зайве навантаження на CPU.
3. **Де живе / куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** пряме оновлення `src/core/security.py:19-70` (зберігає сумісність із наявними акаунтами у `store_db`, включно з `hmarasvatoslav@gmail.com`).

### Шаблон 5. Чиста ін'єкція часу (`now: datetime | None = None`) у бізнес-правила

```python
from datetime import UTC, datetime


def is_promo_expired(valid_until: datetime, *, now: datetime | None = None) -> bool:
    """Перевірити термін дії промокоду з безпечним порівнянням UTC-дат."""
    current = datetime.now(UTC) if now is None else now
    if valid_until.tzinfo is None or current.tzinfo is None:
        raise ValueError("Обидві дати мають бути timezone-aware (UTC)")
    return valid_until < current
```

1. **Коли застосовувати:** у кожній функції, що залежить від поточного часу (промокоди, TTL токенів, резерви кошика) — робить unit-тести 100% детермінованими без `freezegun`/monkeypatch.
2. **Коли НЕ застосовувати:** у логуванні або метриках, де час є лише діагностичним штампом і не впливає на бізнес-рішення.
3. **Де живе / куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** `src/logic/promo.py:7-16` та перевірка `exp` у `src/core/security.py:178-181`.

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому в `CORPUS TERRAE` заборонено `float` для грошей, і що зламається, якщо `src/logic/cart.py` рахує в `Decimal`, а `CartResponse` у `src/schemas/cart.py` віддає `float`?**
   - *Еталон:* Бінарний `float` не точно представляє десяткові дроби (`0.1 + 0.2 != 0.3`), бо зберігає мантису у степенях двійки. Якщо бізнес-логіка рахує `Decimal`, але DTO конвертує його у `float`, ми отримуємо розбіжність копійок між вітриною, БД (`NUMERIC(10, 2)`) і фіскальним чеком ПРРО, а також ризик артефактів типу `1999.9900000000002` у JSON. Правильно тримати `Decimal` наскрізно до серіалізації в рядок або фіксований формат.

2. **Чим `typing.Protocol` у `src/logic/fulfillment.py` кращий за класичний `abc.ABC` у Python?**
   - *Еталон:* `ABC` реалізує номінальну типізацію — кожен клас зобов'язаний явно успадкуватися від базового класу, що посилює зв'язаність. `Protocol` (PEP 544) дає структурну типізацію (статичний duck typing): будь-який клас із потрібними методами (`calculate_cost`, `build_shipment_meta`, `issue_dispatch`) автоматично відповідає контракту без спадкування. Це спрощує тестування (легко підставити fake-об'єкт) і дозволяє адаптувати сторонні класи, які ми не контролюємо.

3. **Навіщо в `src/core/config.py` для `Settings` прописано `@dataclass(frozen=True, slots=True)`?**
   - *Еталон:* `frozen=True` робить конфігурацію імутабельною — ніхто випадково не перепише `settings.jwt_secret` у рантаймі, і об'єкт стає хешованим. `slots=True` замінює динамічний словник атрибутів `__dict__` на фіксований масив посилань у пам'яті: об'єкт займає менше RAM, доступ до атрибутів трохи швидший і забороняється випадкове створення нових полів через одруківку (`settings.jwt_secert = ...`).

4. **Поясни пастку import-time binding у `src/core/security.py` (`JWT_SECRET = settings.jwt_secret`). Чому тести з `monkeypatch` можуть зламатися?**
   - *Еталон:* У Python імпорт виконує код модуля один раз і прив'язує імена до об'єктів у його просторі імен (LEGB). Коли `security.py` копіює `JWT_SECRET = settings.jwt_secret`, створюється незалежне посилання на старий рядок. Якщо тест через `monkeypatch.setattr(config, "settings", new_settings)` підмінить об'єкт налаштувань, код, що читає `settings.jwt_secret`, побачить нове значення, а код, що імпортував `JWT_SECRET` — старе. Надійніше завжди читати атрибут із `settings` або передавати конфіг через DI.

5. **Чому в `src/core/security.py` є `verify_password_dummy` і чому для підписів використовується `hmac.compare_digest` замість `==`?**
   - *Еталон:* Оператор `==` зупиняється на першому невідповідному байті, тому за мікросекундами відповіді атакуючий може побайтово підібрати HMAC-підпис (**Timing Attack**). `hmac.compare_digest` виконує порівняння за сталий час. А `verify_password_dummy` захищає від **User Enumeration**: якщо email не знайдено в БД, сервер усе одно витрачає ~100 мс на фіктивний PBKDF2, щоб час відповіді для існуючого і неіснуючого акаунта був однаковим.

## 5. Апгрейд AI-вчителя та AI-кодера (`.agents/skills/` + методика навчання)

1. **`python-idioms-and-internals/SKILL.md` (додати чекліст «Гроші + Час + Імпорти»):**
   - Заборонити `float` не лише в `src/logic/`, а й у `src/schemas/` (response/request DTO) та в ключах сортування `sorted(..., key=...)`.
   - Заборонити module-level копіювання полів `settings` (`X = settings.x`) і вимагати параметр `now: datetime | None = None` у чистих функціях, що працюють із датами.
2. **`python-design-patterns-refactoring/SKILL.md` (додати правило «Zero Silent Fallback & Rule of Three»):**
   - При генерації `Strategy`/`Factory` завжди використовувати `MappingProxyType` + явний `ValueError`/`StoreError` на невідомому ключі (жодного тихого `else` на бізнес-типах).
   - Якщо валідатор або набір полів (Data Clump) повторюється в 3+ Pydantic-схемах — автоматично виносити в `src/schemas/common.py` (`Annotated` + `AfterValidator`).
3. **`corpus-backend-architecture/SKILL.md` (уніфікувати контракт помилок `src/logic/`):**
   - Зафіксувати чітке правило: `src/logic/` кидає або виключно `ValueError` (чистий Python без залежності від `core.exceptions`), або доменні винятки — але однаково у всіх 8 модулях, без змішування як зараз у `fulfillment.py`.
4. **`python-hypermodern-tooling/SKILL.md` (посилити `ruff` і `mypy`):**
   - Увімкнути `DTZ` (заборона naive `datetime`), `ANN` (перевірка type hints, яка миттєво спіймала б `src/logic/cart.py:34`) та додати `mypy --strict` для `src/logic/` і `src/core/`.
5. **Методика навчання Святослава (`corpus-mentor-curriculum` + `python-interview-drill`):**
   - Додати практичний формат **«Code Smell Spot-Check (5 хв)»** перед кожним новим фіче-спринтом: показувати реальний фрагмент із нашого репо (наприклад, 4 копії `normalize_pib` у `src/schemas/` або `float` у `CartResponse`), просити назвати точний термін із *Refactoring.Guru* і вирішити — рефакторити зараз чи лишити свідомим компромісом. Це закріплює критичне мислення на рівні Strong Junior → Middle краще за абстрактні визначення патернів.
