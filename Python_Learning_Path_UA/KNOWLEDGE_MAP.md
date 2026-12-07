# Карта знань і зв’язків

Це карта, не черга уроків. Для черги відкрий [ROUTE](ROUTE.md), для поточної дії [CURRENT](05_progress/CURRENT.md). Кожна тема має «Спочатку», «Наступне застосування», «Пізніше», власну вправу й пояснені зв’язки.

## Основа виконання

Як програма працює з одним значенням і керує наступною дією.

- [K01: Запуск і порядок виконання](02_knowledge/basics/K01_RUN.md) · перше застосування [G01-01](01_goals/G01_READ_CODE.md#g01-01).
- [K02: Значення, змінні й типи](02_knowledge/basics/K02_VALUES.md) · перше застосування [G01-02](01_goals/G01_READ_CODE.md#g01-02).
- [K03: Умови та логічні вирази](02_knowledge/basics/K03_CONDITIONS.md) · перше застосування [G01-03](01_goals/G01_READ_CODE.md#g01-03).
- [K04: Повторення дій: цикли](02_knowledge/basics/K04_LOOPS.md) · перше застосування [G01-04](01_goals/G01_READ_CODE.md#g01-04).
- [K05: Функції: одне правило для кількох викликів](02_knowledge/basics/K05_FUNCTIONS.md) · перше застосування [G01-05](01_goals/G01_READ_CODE.md#g01-05).
- [K06: Область видимості та зміна спільних даних](02_knowledge/basics/K06_SCOPE_MUTABILITY.md) · перше застосування [G02-03](01_goals/G02_DESIGN_SMALL.md#g02-03).

## Дані й моделі

Як описати один запис, багато записів і правила їхнього перетворення.

- [K07: Список, словник, множина й кортеж](02_knowledge/data/K07_COLLECTIONS.md) · перше застосування [G02-01](01_goals/G02_DESIGN_SMALL.md#g02-01).
- [K08: Текст, перетворення та форматування](02_knowledge/data/K08_TEXT.md) · перше застосування [G02-02](01_goals/G02_DESIGN_SMALL.md#g02-02).
- [K09: Відбір, групування, сортування та дублікати](02_knowledge/data/K09_TRANSFORMATIONS.md) · перше застосування [G02-04](01_goals/G02_DESIGN_SMALL.md#g02-04).
- [K10: Модель даних, контракт і підказки типів](02_knowledge/data/K10_MODELLING_TYPES.md) · перше застосування [G02-05](01_goals/G02_DESIGN_SMALL.md#g02-05).
- [K35: Класи та dataclass без зайвої складності](02_knowledge/data/K35_CLASSES.md) · перше застосування [G06-02](01_goals/G06_DATABASE.md#g06-02).

## Правильність, пояснюваність і безпека

Як дізнатися, що код робить потрібне, та побачити причину збою.

- [K11: Пошук причини помилки](02_knowledge/quality/K11_DEBUGGING.md) · перше застосування [G01-06](01_goals/G01_READ_CODE.md#g01-06).
- [K12: Помилки, які програма має передбачити](02_knowledge/quality/K12_EXCEPTIONS.md) · перше застосування [G03-03](01_goals/G03_FILES_DATA.md#g03-03).
- [K13: Перевірки та автоматизовані тести](02_knowledge/quality/K13_TESTS.md) · перше застосування [G02-06](01_goals/G02_DESIGN_SMALL.md#g02-06).
- [K14: Поділ відповідальностей і межі програми](02_knowledge/quality/K14_DESIGN.md) · перше застосування [G04-01](01_goals/G04_MAINTAINABLE_TOOL.md#g04-01).
- [K15: Журнал подій і діагностика](02_knowledge/quality/K15_LOGGING.md) · перше застосування [G04-04](01_goals/G04_MAINTAINABLE_TOOL.md#g04-04).
- [K16: Безпечні межі роботи скрипта](02_knowledge/quality/K16_SECURITY.md) · перше застосування [G03-04](01_goals/G03_FILES_DATA.md#g03-04).

## Файли й інструменти

Як підключити логіку до диска, параметрів і середовища.

- [K17: Шляхи, читання та запис файлів](02_knowledge/scripts/K17_PATHS_FILES.md) · перше застосування [G03-01](01_goals/G03_FILES_DATA.md#g03-01).
- [K18: JSON і CSV: дані між програмами](02_knowledge/scripts/K18_JSON_CSV.md) · перше застосування [G03-02](01_goals/G03_FILES_DATA.md#g03-02).
- [K19: Модулі, import і точка запуску](02_knowledge/scripts/K19_MODULES.md) · перше застосування [G04-01](01_goals/G04_MAINTAINABLE_TOOL.md#g04-01).
- [K20: Інтерпретатор, середовище та залежності](02_knowledge/scripts/K20_ENVIRONMENTS.md) · перше застосування [G04-02](01_goals/G04_MAINTAINABLE_TOOL.md#g04-02).
- [K21: Аргументи запуску та налаштування](02_knowledge/scripts/K21_CLI_CONFIG.md) · перше застосування [G04-03](01_goals/G04_MAINTAINABLE_TOOL.md#g04-03).
- [K22: Запуск інших програм і автоматизація](02_knowledge/scripts/K22_SYSTEM_AUTOMATION.md) · перше застосування [G04-06](01_goals/G04_MAINTAINABLE_TOOL.md#g04-06).

## Зовнішні сервіси та стійкий стан

Як працювати з HTTP і базою, не змішуючи різні види помилок.

- [K23: HTTP: запит, відповідь і статус](02_knowledge/integration/K23_HTTP.md) · перше застосування [G05-01](01_goals/G05_API.md#g05-01).
- [K24: Надійний клієнт API](02_knowledge/integration/K24_API_CLIENT.md) · перше застосування [G05-02](01_goals/G05_API.md#g05-02).
- [K25: Таблиці, зв’язки та SQL](02_knowledge/integration/K25_SQL.md) · перше застосування [G06-01](01_goals/G06_DATABASE.md#g06-01).
- [K26: Транзакції, повторний запуск і цілісність](02_knowledge/integration/K26_TRANSACTIONS.md) · перше застосування [G06-03](01_goals/G06_DATABASE.md#g06-03).

## Обсяг роботи та виконання

Як обґрунтовано змінити витрати часу, пам’яті або кількість активних робіт.

- [K27: Вимірювання та складність алгоритмів](02_knowledge/scaling/K27_COMPLEXITY.md) · перше застосування [G07-01](01_goals/G07_EXECUTION.md#g07-01).
- [K28: Обробка даних частинами та генератори](02_knowledge/scaling/K28_ITERATORS.md) · перше застосування [G07-02](01_goals/G07_EXECUTION.md#g07-02).
- [K29: Асинхронність, очікування та задачі](02_knowledge/scaling/K29_ASYNC.md) · перше застосування [G07-03](01_goals/G07_EXECUTION.md#g07-03).
- [K30: Конкурентність, обмеження та спільний стан](02_knowledge/scaling/K30_CONCURRENCY.md) · перше застосування [G07-04](01_goals/G07_EXECUTION.md#g07-04).

## Інженерний робочий процес

Як перевіряти зміни, працювати з AI, передавати результат і читати чужий код.

- [K31: Git: зміни, коміти й гілки](02_knowledge/collaboration/K31_GIT.md) · перше застосування [G04-05](01_goals/G04_MAINTAINABLE_TOOL.md#g04-05).
- [K32: Задача для AI та перевірка його коду](02_knowledge/collaboration/K32_AI_REVIEW.md) · перше застосування [G02-05](01_goals/G02_DESIGN_SMALL.md#g02-05).
- [K33: Відтворюваний запуск і передача результату](02_knowledge/collaboration/K33_RELEASE.md) · перше застосування [G08-03](01_goals/G08_FINISH_PROJECT.md#g08-03).
- [K34: Орієнтування в чужому коді](02_knowledge/collaboration/K34_READING_CODE.md) · перше застосування [G09-01](01_goals/G09_EXISTING_CODE.md#g09-01).


## Поперечні зв’язки: чому гілки зустрічаються

| Початок | Зв’язок | Наступна тема | Тип |
|---|---|---|---|
| [Значення](02_knowledge/basics/K02_VALUES.md) | Порівняння потребує розуміння, що саме порівнюється | [Умова](02_knowledge/basics/K03_CONDITIONS.md) | Передумова першої вправи |
| [Умова](02_knowledge/basics/K03_CONDITIONS.md) | Правило записується один раз і викликається з різними даними | [Функція](02_knowledge/basics/K05_FUNCTIONS.md) | Передумова прикладу доставки |
| [Функція](02_knowledge/basics/K05_FUNCTIONS.md) | Результат можна перевірити на відомому вході | [Тести](02_knowledge/quality/K13_TESTS.md) | Поступове застосування |
| [Колекції](02_knowledge/data/K07_COLLECTIONS.md) | JSON після розбору дає знайомі структури | [JSON](02_knowledge/scripts/K18_JSON_CSV.md) | Передумова обробки записів |
| [JSON](02_knowledge/scripts/K18_JSON_CSV.md) | Правильний формат ще не доводить допустимість полів | [Контракт](02_knowledge/data/K10_MODELLING_TYPES.md) | Повернення до раніше вивченої основи |
| [Винятки](02_knowledge/quality/K12_EXCEPTIONS.md) | Різні відмови потребують різних дій, не всім потрібен retry | [API-клієнт](02_knowledge/integration/K24_API_CLIENT.md) | Передумова надійного імпорту |
| [API-клієнт](02_knowledge/integration/K24_API_CLIENT.md) | Повторний імпорт потребує правила дублікатів | [Стійкий стан](02_knowledge/integration/K26_TRANSACTIONS.md) | Умовне об’єднання, SQL не обов’язковий для GET |
| [Мутація](02_knowledge/basics/K06_SCOPE_MUTABILITY.md) | Дві задачі можуть змінювати той самий стан | [Конкурентність](02_knowledge/scaling/K30_CONCURRENCY.md) | Пізніше поглиблення |
| [Тести](02_knowledge/quality/K13_TESTS.md) | Перед зміною чужого коду потрібне відтворення | [Читання чужого коду](02_knowledge/collaboration/K34_READING_CODE.md) | Передумова G09 |
| [Git](02_knowledge/collaboration/K31_GIT.md) | Diff показує фактичну роботу AI | [AI-рев’ю](02_knowledge/collaboration/K32_AI_REVIEW.md) | Наскрізний зв’язок |

Не всі рядки цієї таблиці є жорсткими блокуваннями. Точні обов’язкові та умовні залежності наведені в планах кроків. [Валідатор](08_tools/validate_pack.py) перевіряє, що посилання й жорсткі залежності не зламані; він не оцінює твоє знання автоматично.

## Що означає «глибше»

Приклад [функцій](02_knowledge/basics/K05_FUNCTIONS.md): спочатку виклик → потім вхід/результат → потім область видимості → потім межі модулів → потім підміна зовнішньої залежності в тесті. Не потрібно закривати весь останній рівень перед наступним корисним скриптом.

Нові гілки: [EXTENDING_THE_MAP](00_method/EXTENDING_THE_MAP.md). Точні короткі значення слів: [GLOSSARY](GLOSSARY.md).
