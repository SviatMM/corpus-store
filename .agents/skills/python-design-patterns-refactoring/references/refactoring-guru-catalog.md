# Каталог патернів Refactoring.Guru → Python Backend (CORPUS TERRAE)

> Пам'ятка критичного мислення: це **карта варіантів**, а не список обов'язкових фіч. Обирай патерн лише коли він реально спрощує код або прибирає конкретний Code Smell.

## 1. Породжувальні патерни (Creational)

| Патерн | Суть простими словами | Коли використовувати в Python | Коли НЕ використовувати |
|---|---|---|---|
| **Factory Method** | Функція приймає тип (`"delivery"`, `"pickup"`) і повертає потрібний об'єкт/стратегію | Коли є 2+ реалізації одного контракту (`src/logic/fulfillment.py`) | Коли реалізація одна — просто створи клас напряму |
| **Abstract Factory** | Створює узгоджене сімейство об'єктів (наприклад, платіжний клієнт + верифікатор вебхуку для провайдера) | Коли з'явиться 2+ реальні PSP (`CORPUS BANK`, `Monobank`, `LiqPay`) | Поки провайдер один — зайва абстракція |
| **Singleton** | Один екземпляр на процес (конфіг, пул БД) | В Python це просто змінна модуля (`settings = Settings()`, `pool`) — **не пиши `__new__` магію**! | Для mutable стану, що ламає ізоляцію тестів |
| **Builder** | Покрокова збірка складного об'єкта | У Python майже завжди замінюється Pydantic `BaseModel` або `dataclass` з дефолтами; корисний хіба для динамічного SQL-конструктора фільтрів | Для простих об'єктів на 3–5 полів |

## 2. Структурні патерни (Structural)

| Патерн | Суть простими словами | Приклад у CORPUS TERRAE |
|---|---|---|
| **Adapter** | Перекладає чужий незручний API у наш чистий внутрішній інтерфейс | `src/services/bank_client.py` (перетворює HTTP `CORPUS BANK` у прості Python-методи), `src/services/shipping_service.py` (уніфікує Нову Пошту й OSM під один контракт) |
| **Facade** | Один простий метод ховає 5 складних підсистем (кошик + склад + промокод + ПРРО + Outbox) | `src/services/order_service.py` — роутер викликає 1 метод `checkout()`, не знаючи про 6 таблиць |
| **Decorator** | Обгортає функцію новою поведінкою без зміни її коду (логінг, кеш, retry, auth) | `@functools.wraps`, FastAPI `@router.post`, `Depends(require_roles(...))` |
| **Proxy** | Контролює доступ до об'єкта (кешування, lazy-load, трасування SQL) | `TracingCursor` у `src/db/connection.py` (перехоплює `execute()` для `LOG_SQL=1`) |

## 3. Поведінкові патерни (Behavioral)

| Патерн | Суть простими словами | Приклад у CORPUS TERRAE |
|---|---|---|
| **Strategy** | Взаємозамінні алгоритми під одним `Protocol`/`ABC` | `FulfillmentStrategy` (`src/logic/fulfillment.py`), розрахунок знижки (`percent` vs `fixed` у `promo.py`) |
| **State** | Явна таблиця дозволених переходів стану замість хаосу `if`-ів | Життєвий цикл замовлення (`pending → paid → packing → shipped → delivered`) і PIM (`draft → in_review → published → archived`) |
| **Observer / Pub-Sub** | Джерело публікує подію і не знає, хто її слухає (email, Telegram, аналітика) | `outbox_events` → Redis Streams → `notification_service/` |
| **Chain of Responsibility** | Запит іде конвеєром обробників (Request ID → Security Headers → Auth → Rate Limit → Handler) | Middleware в `src/api.py` + ланцюжок `Depends()` у `src/routers/deps.py` |
| **Command / Unit of Work** | Групує зміни в кількох репозиторіях в одну атомарну транзакцію з `commit/rollback` | Контекстний менеджер `with get_connection() as conn:` (`src/db/connection.py`) → далі `AsyncSession` UoW |

## 4. Швидка таблиця «Запах коду → Який рефакторинг робити»

- **Функція > 60 рядків із 4 рівнями `if`:** → *Guard Clauses* (ранній вихід) + *Extract Function*.
- **Репозиторій знає про ролі `admin`/`merchandiser`:** → *Move Method* у `services/` (повернути Dependency Rule).
- **Однаковий SQL-блок у `order_repo` і `admin_repo`:** → *Extract Shared Helper* (єдина функція повернення залишків і ПРРО).
- **Повернення `dict` із 12 нетипізованими ключами:** → *Replace Data Value with Object* (Pydantic `response_model` або `dataclass`).
- **Магічні числа (`4000`, `120`, `50`, `15`):** → *Replace Magic Number with Symbolic Constant* у `src/core/config.py` або `src/logic/`.
