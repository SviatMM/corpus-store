---
name: python-design-patterns-refactoring
description: >-
  GoF Design Patterns, Code Smells, and Refactoring techniques distilled from
  Refactoring.Guru (22 patterns + 20+ code smells) adapted 80/20 to idiomatic
  Python 3.12+ and FastAPI Modular Monolith / Microservices (CORPUS TERRAE &
  CORPUS BANK). Activate whenever designing architecture, choosing or teaching
  design patterns, refactoring fat modules/God repositories, or reviewing code
  smells.
---

# Design Patterns & Refactoring in Python (Refactoring.Guru 80/20)

> Джерело: **Refactoring.Guru** (*Design Patterns* + *Refactoring / Code Smells*)
> у зв'язці з *Fluent Python* (Ramalho) та *Effective Python* (Slatkin).

## 0. Головний принцип 80/20 і критичного мислення (ОБОВ'ЯЗКОВО)

> **Патерни й шаблони — це допоміжні інструменти, а НЕ релігія.**
> Ніколи не впроваджуй патерн «бо він є в книжці»! У Python багато класичних
> Java/C++ GoF-патернів (наприклад, громіздкі фабрики чи Strategy-ієрархії з 1
> методом) часто замінюються простою функцією першого класу, `dict`-мапою або
> `Protocol`.
>
> **Перед вибором патерна завжди став 3 критичні питання:**
> 1. Який конкретний *Code Smell* або бізнес-зміну цей патерн реально знімає?
> 2. Чи стане код **простішим для читання і тестування** через 6 місяців?
> 3. Якщо потрібна тема не покрита в `references/` — не зупиняйся і не
>    натягуй чужий шаблон силою: спроєктуй мінімальне чисте рішення з перших
>    принципів (KISS + YAGNI + Dependency Rule).

## 1. 80/20 патернів Refactoring.Guru, які реально потрібні Python Backend-розробнику

| Група | Топ-патерни (20%, що закривають 90% задач) | Pythonic-реалізація | Живий приклад / точка росту в CORPUS TERRAE |
|---|---|---|---|
| **Creational (Породжувальні)** | **Factory Method**, **Singleton**, **Builder** (через Pydantic/dataclass) | Функція-фабрика + `dict` реєстр; модуль або `@dataclass(frozen=True, slots=True)` | `get_fulfillment_strategy()` (`src/logic/fulfillment.py`), `settings` (`src/core/config.py`) |
| **Structural (Структурні)** | **Adapter**, **Facade**, **Decorator**, **Proxy** | Обгортка над зовнішнім API (`Adapter`), Service Layer (`Facade`), `@functools.wraps` (`Decorator`) | `bank_client.py` і `shipping_service.py` (**Adapter** над HTTP API), `order_service.py` (**Facade**), `@router.post` (**Decorator**) |
| **Behavioral (Поведінкові)** | **Strategy**, **State**, **Observer / Pub-Sub**, **Chain of Responsibility**, **Template Method** | `Protocol` / функції; таблиця дозволених переходів статусів; Outbox + Redis Streams; FastAPI Middleware | `FulfillmentStrategy` (**Strategy**), переходи статусів замовлень (**State**), `outbox_events` (**Observer/Outbox**), `api.py` middleware (**Chain of Responsibility**) |

## 2. Топ Code Smells із Refactoring.Guru, за якими робити аудит нашого коду

1. **Large Class / God Module (Товстий модуль):** файл на 900–1500 рядків змішує SQL, RBAC, бізнес-правила і форматування JSON (наприклад, `order_repo.py`, `admin_repo.py`, `studio_repo.py`).
   - *Рефакторинг:* **Extract Class / Move Method** — винести бізнес-правила і RBAC у `services/` + чисті функції в `logic/`, залишити в `repositories/` тільки доступ до даних.
2. **Switch / `if-elif` Statements (Спагеті-розгалуження):** ланцюжки `if status == ...` або `if provider == ...` розкидані по 4 файлах.
   - *Рефакторинг:* **Replace Conditional with Polymorphism (Strategy)** або **State Transition Table** (`ALLOWED_TRANSITIONS: dict[str, frozenset[str]]`).
3. **Long Parameter List / Primitive Obsession:** передача 8 сирих `str`/`float` замість `Decimal` і типізованого DTO/`dataclass`.
   - *Рефакторинг:* **Introduce Parameter Object** (`@dataclass(frozen=True, slots=True)` або Pydantic DTO).
4. **Duplicate Code (Дублювання):** однакова формула доставки або рефанду в 2 сервісах і ще раз у JS.
   - *Рефакторинг:* **Single Source of Truth** — одна чиста функція в `src/logic/` або один ендпоінт.
5. **Speculative Generality (Переінжиніринг):** абстрактна фабрика для 1 класу, який ніколи не зміниться.
   - *Рефакторинг:* **Collapse Hierarchy** — видалити зайву обгортку.

## 3. Повний довідник патернів і рефакторингу

При підготовці уроку, код-рев'ю або виборі архітектурного рішення відкрий [refactoring-guru-catalog.md](./references/refactoring-guru-catalog.md).
