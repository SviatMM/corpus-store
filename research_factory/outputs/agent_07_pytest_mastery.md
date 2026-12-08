# Агент #7 — Pytest Mastery (Brian Okken) & Тестова Архітектура (`A + C + H`)

> **Лінза:** *Python Testing with pytest* (Brian Okken), *Hypermodern Python Tooling* (Claudio Jolowicz), *FastAPI: Modern Python Web Development* (Bill Lubanovic), *Effective Python* (Brett Slatkin), офіційна документація `pytest` і FastAPI Testing.  
> **Зона аудиту (read-only):** `tests/`, `pyproject.toml`, `Makefile`, `src/services/shipping_service.py`, `src/services/bank_client.py`, `bank_service/`.

---

## 1. Концентрат із моєї лінзи (6–10 інженерних правил Strong Junior → Middle)

1. **Фікстури — це Dependency Injection для тестів, а не просто `setUp/tearDown`** (*Python Testing with pytest*, Okken). Замість ручного `try ... finally` у кожному тесті ресурс створюється у фікстурі з `yield` (Setup → `yield` → Teardown). Teardown гарантовано виконується навіть після падіння `assert`, а спільні залежності (`client`, `auth_headers`, `db_conn`) живуть у ієрархії `conftest.py` (`tests/conftest.py` → `tests/integration/conftest.py`).
2. **Scope фікстур має відповідати вартості ресурсу та ізоляції стану** (*pytest docs* + Okken). `session` — лише для імутабельного або дешевого спільного каркаса (схема БД, `TestClient` без стану); `function` (дефолт) — для будь-яких мутацій у БД, кешах чи середовищі (`monkeypatch`). Помилковий `session`-scope на мутабельному стані породжує **Test Interdependence (flaky tests)**, коли порядок запуску визначає результат.
3. **Тестуй межові значення через `@pytest.mark.parametrize` + `pytest.param(..., id=...)`, а не через `for`-цикл усередині тесту** (*Python Testing with pytest*, Okken). Цикл `for bad in (...)` падає на першій ітерації і ховає статус решти кейсів; `parametrize` створює незалежний test node на кожен випадок із читабельним ID у звіті CI.
4. **Мокай на межі системи (System Boundary), а не приватні деталі реалізації** (*Effective Python*, Slatkin; *FastAPI: Modern Python Web Development*, Lubanovic). Якщо код приймає інтерфейс (`Protocol` або `httpx.BaseTransport` / `Depends()`), у тестах підставляється легкий **Fake** або **Stub** (або `app.dependency_overrides`), а не `monkeypatch` внутрішніх функцій. Це знижує крихкість тестів при рефакторингу (**Overspecified Mock anti-pattern**).
5. **Інтеграційні тести БД ніколи не мають ділити дані з dev/prod-базою** (*Hypermodern Python Tooling*, Jolowicz; *FastAPI Testing*). Еталон для PostgreSQL: окрема тестова БД (`store_test_db` / `bank_test_db`) або транзакційна ізоляція (`BEGIN` → `SAVEPOINT` → `ROLLBACK` у teardown) плюс перевірка `lifespan` через `with TestClient(app) as client:`.
6. **Тестова піраміда для фінтех-сервісів = швидкі Unit + контрактні HTTP + реальні Concurrency-тести** (*FastAPI*, Lubanovic; *Hypermodern Python Tooling*, Jolowicz). Unit-тести (`-m unit`) мають проходити за < 1 с без мережі та БД. Критичні інваріанти (Double-Entry `SUM(signed_amount) == 0`, `FOR UPDATE ORDER BY`, ідемпотентність) перевіряються реальним PostgreSQL під багатопотоковим навантаженням (`ThreadPoolExecutor` + `threading.Barrier`).
7. **Сувора конфігурація `pytest` та `ruff` PT-правил як Quality Gate** (*Hypermodern Python Tooling*, Jolowicz). У `pyproject.toml` обов'язково фіксуються `--strict-markers`, `--strict-config`, явний реєстр `markers`, `filterwarnings`, а в `ruff` вмикається група **`PT` (`flake8-pytest-style`)**, щоб автоматично ловити антипатерни в самих тестах.
8. **Детермінізм часу та мережі (Zero Live Internet Calls in CI)** (*Python Testing with pytest*, Okken). Жоден автоматичний тест не має ходити в живий інтернет (Нова Пошта API, OSM Nominatim) чи спати реальним `time.sleep(...)` — мережа ізолюється транспортним фейком, а backoff-затримки ін'єктуються або патчаться.

---

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### 2.1. Відсутність `conftest.py` і дубльований самописний ASGI-клієнт
- **Немає жодного `conftest.py`** у `tests/` або `tests/integration/`. Через це самописний ASGI-харнес `_asgi_request(...)` (через сирий `asyncio.run(app(scope, receive, send))`) скопійовано двічі: `tests/integration/test_api_rbac.py:16-75` та `tests/integration/test_p0_flows.py:27-91`. Так само дублюються `_login(...)` (`test_api_rbac.py:78-86`, `test_p0_flows.py:94-102`) і ручний cleanup (`test_api_rbac.py:89-102`, `test_p0_flows.py:105-128`).
- **Чому це небезпечно:** сирий `app(scope, receive, send)` **не запускає FastAPI `lifespan`** (ініціалізацію пулів/стартап-хуків), не підтримує cookies/redirects і вимагає ручного кодування заголовків. У `pyproject.toml:12-16` відсутній `httpx`, тому офіційний `fastapi.testclient.TestClient` досі не використовується.

### 2.2. Інтеграційні тести б'ють напряму в живу dev-базу `store_db` і ходять у реальний інтернет
- `tests/integration/test_api_rbac.py:13` і `tests/integration/test_p0_flows.py:13` використовують `get_connection()` із `src/db/connection.py:39-47`, підключаючись до основної dev-БД (`settings.database_url`). Очищення тримається на крихких `try ... finally` з ручними `DELETE` і навіть ручним відкатом залишків: `UPDATE inventory SET stock_qty = stock_qty + 1` (`tests/integration/test_p0_flows.py:445-451`). При `SIGKILL` або падінні посеред тесту база лишається забрудненою.
- **Крихка прив'язка до схеми:** `tests/integration/test_api_rbac.py:309` перевіряє `assert stats_data["total_tables"] == 26` (тоді як `AGENTS.md` описує 25 таблиць) — будь-яка нова міграція ламає RBAC-тест.
- **Живий зовнішній HTTP-запит у тесті:** `tests/integration/test_api_rbac.py:574-580` викликає `GET /api/v1/shipping/streets?...`, що звертається до реального API Нової Пошти без моку. Офлайн або при таймауті тест мовчки провалюється у fallback.

### 2.3. Критичний пробіл: `bank_service/` практично без тестів (0 інтеграційних, 0 Ledger/Concurrency)
- Весь мікросервіс `CORPUS BANK` (`bank_service/src/service.py`, 864 рядки) покритий **лише 2 юніт-тестами** у `tests/unit/test_p0_security_and_bank.py:53-77` (`verify_secret_equal` і `load_bank_settings`), та й ті підвантажують модулі крихким хаком через `importlib.util.spec_from_file_location` (`test_p0_security_and_bank.py:27-36`).
- **Неперевірені фінансові інваріанти в `bank_service/src/service.py`:**
  - `_post_double_entry` (`service.py:30-118`): нуль тестів на баланс `SUM(signed_amount) == Decimal("0.00")`, захист від самопереказу, `402` при нестачі коштів і детермінований порядок блокувань `ORDER BY id FOR UPDATE` проти Deadlock.
  - `create_invoice` (`service.py:272-345`): нуль тестів на колізію `idempotency_key` з іншою сумою (`409`) та на перехоплення конкурентного `UniqueViolation` (`service.py:306-331`).
  - `pay_invoice` (`service.py:464-653`): не тестуються заморожена картка (`is_frozen`), прострочена картка (`exp_year/exp_month`), подвійна паралельна оплата одного інвойсу (`FOR UPDATE OF i`) та гонка з `toggle_card_freeze`.
  - `refund_invoice` (`service.py:693-759`): не тестуються ідемпотентний повтор (`already_refunded: True`), нестача коштів на рахунку мерчанта (`409`) і зворотна проводка Double-Entry.
  - `_deliver_signed_webhook` (`service.py:126-204`): `urllib.request.build_opener` створюється всередині функції, а backoff викликає реальний `time.sleep(0.4 * attempt)` (`service.py:176`) — без DI це уповільнює тести і ускладнює перевірку 4xx vs 5xx retry-логіки.
- **Контрактний ризик грошей:** `bank_service/src/db.py:55-57` конвертує `Decimal` у `float` через `money_float`, і цей `float` потрапляє у JSON вебхуків (`service.py:610`), хоча контракт магазину очікує точний рядок Decimal (`test_p0_flows.py:241`).

### 2.4. Слабка тестованість зовнішніх HTTP-клієнтів (`shipping_service.py`, `bank_client.py`)
- **`src/services/shipping_service.py`**:
  - Глобальний мутабельний кеш `_CACHE` (`shipping_service.py:22-23`) не має функції скидання — дані з одного тесту протікають в інший.
  - Глобальний `_DIRECT_OPENER = _build_direct_opener()` (`shipping_service.py:38`) жорстко прошитий у `_post_nova_poshta` (`shipping_service.py:107-136`) і `_search_osm_offices` (`shipping_service.py:185-238`). Для `search_cities` (`139`), `search_warehouses` (`241`) і `search_streets` (`311`) **0 юніт-тестів** (ні фільтрації `Postomat`, ні TTL, ні fallback при помилці мережі).
- **`src/services/bank_client.py`**:
  - `_call_bank_api` (`bank_client.py:35-76`) щоразу створює новий `urllib.request.build_opener(...)` усередині функції без ін'єкції транспорту. Через це в `tests/integration/test_p0_flows.py:369` доводиться monkeypatch-ити високорівневу функцію `services.bank_client.refund_bank_invoice`, залишаючи сам клієнт і його мапінг помилок (`5xx → 502`, `4xx → passthrough`, network error → `503`) повністю неперевіреними.
  - `create_bank_invoice` (`bank_client.py:86-92`) має слабку сигнатуру `amount: Decimal | float` (дозволяє `float` у грошах на рівні type hints), а `verify_bank_webhook_signature` (`bank_client.py:17-32`) жорстко читає глобальний `settings.bank_webhook_secret`, що ускладнює тестування ротації секретів.

### 2.5. Конфігурація `pyproject.toml`, `Makefile` та дрібні smells у `test_logic.py`
- `pyproject.toml:25-27`: відсутні `addopts = "--strict-markers --strict-config -ra"`, зареєстровані `markers` (`unit`, `integration`, `bank`, `concurrency`), `httpx` і `pytest-cov` у `dev`-залежностях (`pyproject.toml:12-16`).
- `pyproject.toml:23`: у `ruff.lint.select` немає **`"PT"` (`flake8-pytest-style`)**.
- `Makefile:37-38`: єдина команда `make test` дублює `PYTHONPATH=src` (вже є в `pyproject.toml:26`) і не дає роздільно ганяти швидкі `make test-unit` vs `make test-integration` чи знімати покриття.
- `tests/unit/test_logic.py:243, 350, 380, 434`: 4 цикли `for bad_* in (...)` замість `@pytest.mark.parametrize`; у `tests/integration/test_api_rbac.py:996-997` локальний `import psycopg` і `import pytest` всередині тіла тесту.

---

## 3. Бібліотека шаблонів і патернів (Pytest / FastAPI / PostgreSQL / Security)

### Шаблон 1. `tests/conftest.py` + `TestClient` із `lifespan` та фабрикою авторизації
```python
from collections.abc import Iterator
import pytest
from fastapi.testclient import TestClient
from api import app

@pytest.fixture(scope="session")
def api_client() -> Iterator[TestClient]:
    """Створити FastAPI TestClient із повним виконанням lifespan."""
    with TestClient(app) as client:
        yield client

@pytest.fixture
def auth_headers(api_client: TestClient):
    """Фабрика заголовків Authorization для будь-якої ролі RBAC."""
    def _make(email: str, password: str) -> dict[str, str]:
        resp = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert resp.status_code == 200, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}
    return _make
```
1. **Коли застосовувати:** коли в інтеграційних тестах дублюються HTTP-обгортки (`_asgi_request`, `_login`) і потрібно реально проганяти FastAPI `lifespan`, middleware, cookies та security-заголовки.
2. **Коли НЕ застосовувати:** у чистих unit-тестах (`tests/unit/`), де немає FastAPI і достатньо викликати функцію напряму за 0.1 мс.
3. **Куди лягає:** замінює дубльований `_asgi_request` / `_login` у `tests/integration/test_api_rbac.py` та `tests/integration/test_p0_flows.py` через новий `tests/integration/conftest.py` (після додавання `httpx` у `[dependency-groups].dev`).

### Шаблон 2. Ізоляція Test DB через `SAVEPOINT` + `ROLLBACK` (нуль сміття в `store_db`)
```python
from collections.abc import Iterator
import os
import psycopg
from psycopg.rows import dict_row
import pytest

@pytest.fixture
def db_tx() -> Iterator[psycopg.Connection]:
    """Відкрити транзакцію в окремій test_db та гарантовано відкотити після тесту."""
    test_dsn = os.environ["TEST_DATABASE_URL"]
    assert "test" in test_dsn, "Заборонено запускати ізольовані тести на не-test БД!"
    with psycopg.connect(test_dsn, row_factory=dict_row, autocommit=False) as conn:
        try:
            yield conn
        finally:
            conn.rollback()
```
1. **Коли застосовувати:** для репозиторних, constraint (`CHECK`) і сервісних тестів, які змінюють `orders`, `inventory`, `accounts`, `ledger_entries` і мають залишати БД ідеально чистою без ручного `DELETE`.
2. **Коли НЕ застосовувати:** у багатопотокових Concurrency-тестах (`FOR UPDATE`, `UniqueViolation`), де кожен потік мусить відкривати **власне** з'єднання і робити реальний `COMMIT` — там краще окрема `test_db` із `TRUNCATE ... CASCADE` у teardown.
3. **Куди лягає:** `tests/integration/conftest.py` для `store_test_db` та `tests/bank/conftest.py` для `bank_test_db` (прибирає ручний відкат `stock_qty = stock_qty + 1` у `test_p0_flows.py:447`).

### Шаблон 3. Ін'єкція HTTP-транспорту (`Protocol` + `FakeTransport`) замість крихкого monkeypatch
```python
from decimal import Decimal
from typing import Protocol
import pytest

class BankTransport(Protocol):
    def request(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]: ...

class FakeBankTransport:
    def __init__(self, responses: list[tuple[int, dict]]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str, dict | None]] = []

    def request(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        self.calls.append((method, path, payload))
        return self._responses.pop(0)
```
1. **Коли застосовувати:** для будь-якої інтеграції із зовнішнім HTTP API (Нова Пошта, OSM, `CORPUS BANK`, доставка вебхуків), щоб детерміновано тестувати `200`, `409`, `502`, таймаути та retry без інтернету.
2. **Коли НЕ застосовувати:** для внутрішніх pure-функцій (`src/logic/`), де немає I/O — там створення `Protocol` і `Fake` буде зайвим over-engineering.
3. **Куди лягає:** у `src/services/bank_client.py` (замість створення `urllib.request.build_opener` усередині `_call_bank_api`), `src/services/shipping_service.py` (замість глобального `_DIRECT_OPENER`) та `bank_service/src/service.py` (`_deliver_signed_webhook`).

### Шаблон 4. Тест конкурентної гонки (`Barrier` + `ThreadPoolExecutor`) для Double-Entry Ledger
```python
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
import pytest

@pytest.mark.concurrency
def test_double_pay_race_charges_once_and_preserves_zero_sum_ledger(
    bank_test_db, pending_invoice_id: str, customer_card_id: int, pay_fn
) -> None:
    """Дві одночасні оплати одного інвойсу: рівно 1 успіх, 1x 409 і SUM(signed_amount)==0."""
    barrier = threading.Barrier(2)
    def _attempt() -> tuple[str, int]:
        barrier.wait(timeout=5)
        try:
            pay_fn(pending_invoice_id, customer_card_id)
            return ("ok", 200)
        except Exception as exc:
            return ("err", getattr(exc, "status_code", 500))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _attempt(), range(2)))

    assert sorted(results) == [("err", 409), ("ok", 200)]
    with bank_test_db.cursor() as cur:
        cur.execute("SELECT COALESCE(SUM(signed_amount), 0) AS s FROM ledger_entries")
        assert Decimal(str(cur.fetchone()["s"])) == Decimal("0.00")
```
1. **Коли застосовувати:** для перевірки критичних race conditions — подвійна оплата інвойсу, паралельний `create_invoice` з однаковим `idempotency_key`, одночасне заморожування картки й оплата, або паралельні замовлення на останній залишок товару (`FOR UPDATE ORDER BY`).
2. **Коли НЕ застосовувати:** для звичайної валідації полів чи бізнес-формул — потоки повільніші та складніші в дебазі, тому їх позначають маркером `@pytest.mark.concurrency`.
3. **Куди лягає:** у новий набір `tests/bank/test_bank_ledger_and_concurrency.py` для `bank_service/src/service.py:30-118, 272-345, 464-759` і `tests/integration/test_inventory_race.py`.

### Шаблон 5. Сувора конфігурація `pyproject.toml` (`pytest` + `ruff PT`)
```toml
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM", "PT"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
addopts = "--strict-markers --strict-config -ra"
markers = [
    "unit: швидкі ізольовані тести без БД і мережі",
    "integration: тести FastAPI + PostgreSQL",
    "bank: тести мікросервісу CORPUS BANK (bank_db)",
    "concurrency: багатопотокові тести FOR UPDATE та ідемпотентності",
]
```
1. **Коли застосовувати:** у кожному Python-проєкті від моменту появи 2+ категорій тестів, щоб CI міг швидко ганяти `-m unit` на кожен коміт і повний прогін на PR.
2. **Коли НЕ застосовувати:** якщо маркерів понад 10 і вони дублюють структуру папок без реальної потреби фільтрації.
3. **Куди лягає:** напряму в `pyproject.toml:22-27` і в нові таргети `Makefile` (`test-unit`, `test-integration`, `test-bank`, `test-cov`).

---

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому в `pytest` фікстура з `yield` надійніша за `try ... finally` усередині тесту, і як обрати правильний `scope`?**  
   *Еталон (35 сек):* «Фікстура з `yield` гарантує виконання teardown навіть якщо `assert` впаде або тест завершиться винятком на етапі налаштування залежної фікстури, і при цьому прибирає дублювання cleanup-коду (як у наших `test_api_rbac.py` і `test_p0_flows.py`). `scope` вибираємо за балансом вартості й мутабельності: `session` — лише для імутабельного каркаса (схема тестової БД, `TestClient`), `function` — для всього, що змінює стан (транзакція БД, `monkeypatch`, кеш `_CACHE` у `shipping_service.py`). Інакше отримаємо test interdependence і flaky-падіння».

2. **Чим `FastAPI TestClient` із контекст-менеджером `with TestClient(app) as client:` принципово відрізняється від прямого виклику ASGI `app(scope, receive, send)`?**  
   *Еталон (30 сек):* «Прямий виклик ASGI (як зараз у `_asgi_request` в `test_api_rbac.py:16`) пропускає події `lifespan` — тобто `startup` і `shutdown` (ініціалізація пулів БД, `init_bank_db()`) просто не запускаються. `with TestClient(app)` піднімає повний життєвий цикл FastAPI, дає зручний `httpx`-інтерфейс із cookies, multipart і потоками, а також дозволяє чисто підміняти залежності через `app.dependency_overrides`».

3. **Як правильно тестувати зовнішні HTTP-інтеграції (Нова Пошта, `CORPUS BANK`) без крихких моків і реальних запитів в інтернет?**  
   *Еталон (40 сек):* «Потрібно мокати на межі системи, а не приватні функції. Замість створення `urllib.request.build_opener()` усередині `_call_bank_api` чи глобального `_DIRECT_OPENER` у `shipping_service.py`, ми передаємо транспорт через `Protocol` або `httpx.MockTransport` (а в FastAPI — через `Depends()` + `dependency_overrides`). Тоді юніт-тест підставляє `FakeTransport`, перевіряє мапінг `5xx → 502`, таймаути, retry і fallback без інтернету, а на `autouse`-фікстурі скидає in-memory кеш `_CACHE`, щоб тести не протікали один в одного».

4. **Як у `pytest` протестувати реальну конкурентну гонку в PostgreSQL (наприклад, подвійну оплату інвойсу чи `FOR UPDATE ORDER BY` у `CORPUS BANK`)?**  
   *Еталон (40 сек):* «Транзакційна фікстура з одним з'єднанням тут не підходить — гонку треба відтворювати на реальних окремих з'єднаннях PostgreSQL. Я запускаю 2+ потоки через `ThreadPoolExecutor` і синхронізую старт через `threading.Barrier(2)`, щоб обидва запити зайшли в `pay_invoice` одночасно. Далі перевіряю інваріанти: рівно один виклик повернув `200`, другий отримав `409`, у `ledger_entries` рівно 2 проводки на цей інвойс, а глобальний `SUM(signed_amount)` дорівнює `Decimal('0.00')`».

5. **Чому цикл `for bad_case in (...)` всередині одного тесту гірший за `@pytest.mark.parametrize`, і що ламається при запуску тестів на dev-БД?**  
   *Еталон (35 сек):* «Цикл `for` (як у `test_logic.py:243, 350`) зупиняється на першому провалі й маскує решту кейсів, а `parametrize` запускає кожен кейс як окремий test node із власним статусом і ID. А запуск інтеграційних тестів на dev-БД (`store_db`) ризикує пошкодити реальні дані при `SIGKILL`, змушує писати ручні відкати `stock_qty + 1` і ламається від будь-якої зміни даних (як `total_tables == 26`). Еталон — ізольована `test_db` із `SAVEPOINT`/rollback або `TRUNCATE`».

---

## 5. Апгрейд AI-вчителя та AI-кодера (`.agents/skills/` + методика)

1. **`.agents/skills/corpus-ops-and-verify/` — додати правило `pytest` Test Architecture Gate:**
   - Заборонити нові інтеграційні тести без `conftest.py` та `TestClient`; додати чекліст: *немає живих HTTP-викликів у тестах*, *немає ручного `UPDATE inventory` у `finally`*, *кожен новий сервіс із зовнішнім API має ін'єктований транспорт*.
   - Розвести команди перевірки на швидкий контур (`uv run pytest -m unit`) і повний (`uv run pytest -m "integration or bank"`).
2. **`.agents/skills/python-hypermodern-tooling/` — оновити референс `pyproject.toml` та `ruff`:**
   - Додати в стандартний пресет `ruff` правило **`PT` (`flake8-pytest-style`)** і пояснити, що воно автоматично ловить `pytest.raises` без `match`, некоректні фікстури та цикли замість `parametrize`.
   - Зафіксувати `--strict-markers --strict-config` та мінімальний набір dev-пакетів для FastAPI-тестування (`pytest`, `httpx`, `pytest-cov`).
3. **`.agents/skills/python-interview-drill/` — додати режим «Test Design & Race-Condition Audit»:**
   - Давати Святославу реальну функцію з `bank_service/src/service.py` (наприклад, `pay_invoice` або `refund_invoice`) і просити за 2 хвилини назвати 5 тест-кейсів (Happy Path, 2 негативних, 1 ідемпотентний, 1 concurrency race) — це одразу готує до системного мислення на співбесіді Junior+.
4. **`.agents/skills/corpus-mentor-curriculum/` — апгрейд методики навчання Святослава (Top-Down 80/20):**
   - Запровадити практику **«Red → Green на реальному багу»**: перед фіксом будь-якої проблеми (як `money_float` у вебхуку банку або відсутність тестів `shipping_service.py`) спочатку просити Святослава сформулювати **інваріант** українською одним реченням, і лише потім перекладати його на `parametrize` або `Barrier`-тест. Це закріплює мислення від бізнес-ризику до тестової архітектури, а не від синтаксису `pytest`.
