# CORPUS TERRAE — Root Instructions (`AGENTS.md`)

> Цей файл автоматично завантажується в кожному новому чаті цього репозиторію.
> Детальні інструкції по темах винесені у спеціалізовані скіли в `.agents/skills/` (Antigravity підвантажує їх автоматично під запит користувача).

---

## 1. Профіль користувача і стиль роботи (ОБОВ'ЯЗКОВО)

- **Хто користувач:** Святослав, ціль — рівень **Strong Junior / Junior+ Python Backend Developer** і впевнене проходження технічних співбесід.
- **Мислення Top-Down (80/20, згори донизу):** спочатку загальна архітектурна картина (системи → шари → патерни → рух даних), і тільки потім деталі коду. Ніяких іграшкових прикладів і ручного набору `print()` — усе на реальному інтернет-магазині **CORPUS TERRAE**.
- **Мова і тон:** жива, проста, пряма **українська мова**, без води, без підлабузництва і без академічного снобізму. Кожен термін спочатку простими словами на прикладі CORPUS TERRAE, а потім — точна англійська назва для співбесіди.
- **Радикальна чесність:** прямо називати слабкі місця прототипів та архітектурні компроміси, не захищати застарілий код.
- **VS Code тема:** ніколи не вигадувати кольори синтаксису (посилатися на реальні ролі коду).

---

## 2. Поточна система (`CORPUS TERRAE` · Lot 004 / SUTURA)

Омніканальний інтернет-магазин лімітованого одягу, взуття та аксесуарів — **Модульний Моноліт**:

- **Стек зараз (`v0.6.0`):** Python 3.12 (`uv`), FastAPI (58 маршрутів), Pydantic v2, PostgreSQL 18 (`store_db` 26 таблиць + `bank_db` 6 таблиць, `psycopg[binary]`, least-privilege роль `corpus_app`), 4-контейнерний Docker Compose (`127.0.0.1` порти `:5433`, `:8000`, `:5434`, `:8001` із `LOG_SQL=1`), незалежний фінтех-сервіс `CORPUS BANK` (`bank_service/`, Double-Entry Ledger, HMAC-SHA256 Webhooks, реальні баланси/рефанди/квитанції, macOS push-сповіщення), `pytest` (147 тестів), `ruff`, Нова Пошта API v2 + Укрпошта/Meest (OSM), 4-рольовий RBAC (`customer`/`manager`/`merchandiser`/`admin`) + Refresh Token rotation, фасетний каталог + пагінація + Wishlist, Promo Engine з атомарними лімітами, Bank Reconciliation + Sales Analytics, повна Студія PIM + Lookbook CRUD, модульний editorial-фронтенд (`src/static/`, 0 `.innerHTML`).
- **Цільовий стек росту:** GitHub Actions CI + `mypy` (`v0.7.0`) → SQLAlchemy 2.0 (async) + Alembic + Argon2id (`v0.8.0`) → Redis (кеш + Rate Limiting + Redis Streams) + `notification_service/` + Mailpit (`v0.9.0`) → `v1.0.0`.
- **Бізнес-топологія (26 таблиць `store_db` + 6 таблиць `bank_db`, 28 індексів):**
  - **1 Центральний склад:** `WH-KYIV-HUB` (уся онлайн-доставка Новою Поштою / Укрпоштою / Meest йде зі складу; безкоштовно від 4 000 UAH, інакше 120 UAH).
  - **4 фізичні простори:** `ST-KYIV` (`CORPUS TERRAE Київ`), `ST-LVIV` (`CORPUS TERRAE Львів`), `ST-ODESA` (`CORPUS TERRAE Одеса`), `ST-KHARKIV` (`CORPUS TERRAE Харків`) — самовивіз 0 UAH із перевіркою реальних залишків локації; за кожним закріплений свій `manager` (`kyiv/lviv/odesa/kharkiv.manager@corpusterrae.ua`).
  - **Колекції (M:N), Lookbook і Студія каталогу (PIM):** `collections`, `collection_products`, `lookbooks`, `lookbook_products`; `merchandiser` (`studio.merchandiser@corpusterrae.ua`) готує чернетки (`draft`/`in_review`), SKU й фото, а публікує дроп (`published`) тільки `admin`.
  - **2 постачальники:** Китай (`Shenzhen Technical Loom Atelier Ltd`) і Бангладеш (`Dhaka Raw Wool & Denim Mill`) → закупівлі (`purchase_orders`) на склад → переміщення (`stock_transfers`) у простори.
  - **15 опублікованих моделей + 2 чернетки `LOT 005`**, 5 категорій, 3 колекції (`LOT-004`, `CAPSULE-ESS`, draft `LOT-005`), 6 живих Lookbook-сцен у БД, 15 студійних PNG (`ct-*.png`), відео-гейт (`ascent-night.mp4`) і знак `SUTURA`.
- **Запуск:** Docker Compose (`make docker-up`, БД на `127.0.0.1:5433`, API на `http://127.0.0.1:8000`, демо-наповнення: `make docker-seed-demo`) або локально (`make dev`, БД на Unix-сокеті `/tmp`, Swagger: `/docs`).

---

## 3. Залізні технічні правила (НЕ ПОРУШУВАТИ)

1. **Без тіньового модуля `src/api/`:** точка входу — файл `src/api.py` (`uvicorn api:app`). Роутери лежать у `src/routers/`. Ніколи не створювати папку `src/api/`.
2. **Чисті шари (Dependency Rule):** `src/routers/` (FastAPI) → `src/schemas/` (Pydantic DTO) → `src/services/` + `src/logic/` (чистий Python, НУЛЬ імпортів `fastapi` і сирого SQL) → `src/repositories/` + `src/db/` (PostgreSQL).
3. **Не знищувати дані користувача в `store_db`:** міграції тільки неруйнівні (`ALTER TABLE` / `IF NOT EXISTS`). Завжди зберігати реальні акаунти користувача (`hmarasvatoslav@gmail.com`) і замовлення.
4. **PostgreSQL `FOR UPDATE`:** ніколи не застосовувати `FOR UPDATE` до nullable-сторони `LEFT JOIN` — блокувати `inventory` окремим `SELECT ... FROM inventory WHERE location_id = %s AND variant_id = ANY(%s) ORDER BY variant_id FOR UPDATE`.
5. **Безпека:** параметризований SQL `%s`, жодних реальних номерів карток/CVV на бекенді (PCI DSS SAQ-A; тестовий Bogus Bank передає тільки `outcome: approve|decline`), IDOR-перевірка власника замовлень/кошика/адрес, **нуль `.innerHTML`** у фронтенді.
6. **Стиль Python-коду:** 1-рядковий docstring українською в кожному модулі й функції, пронумеровані `# 1.`, `# 2.` бізнес-кроки (`Перевіряємо...`, `Завантажуємо...`, `Рахуємо...`, `Зберігаємо...`, `Оновлюємо...`, `Публікуємо...`, `Повертаємо...`), обов'язково зелені `uv run ruff check` і `uv run ruff format --check`.
7. **Навчальна міна:** не виправляти баг у `src/reports/summary.py` (`total_sales = total_sales + 1`) без прямого запиту — він лишений для уроку Bug-Hunt.
8. **Локальний проксі:** для HTTP-перевірок `127.0.0.1:8000` завжди обходити системний проксі (`curl --noproxy '*'` або `urllib.request.ProxyHandler({})`).
9. **Git і версіонування (SemVer 2.0.0 + Conventional Commits):** коміти атомарні у форматі `feat(scope):`, `fix(scope):`, `refactor(scope):`, `test(scope):`, `docs(scope):`, `chore(scope):`; релізи фіксувати в `CHANGELOG.md`, синхронізувати версію у `pyproject.toml`, `src/api.py`, `bank_service/src/bank_api.py` та ставити анотований тег `vX.Y.Z`.

---

## 4. Карта авто-скілів, правил і файлів контексту

Під кожну задачу в новому чаті підвантажуй відповідний скіл із `.agents/skills/`:

| Тема нового чату | Який скіл підвантажити | Ключові файли / джерела |
|---|---|---|
| Навчання, архітектура, патерни, прогрес | `corpus-mentor-curriculum` | `INTERVIEW_BANK.md`, `Python_Learning_Path_UA/05_progress/CURRENT.md`, `FAST_TRACK_PLAN.md` |
| Python-бекенд, FastAPI, шари, патерни, рефакторинг | `corpus-backend-architecture` | `src/api.py`, `src/core/`, `src/routers/`, `src/schemas/`, `src/services/`, `src/repositories/`, `src/logic/` |
| PostgreSQL (25 табл. `store_db` + 6 табл. `bank_db`), FigJam ERD | `corpus-database-omnichannel` | `src/db/schema.sql`, `src/db/seed.py`, `bank_service/src/schema.sql` |
| Вітрина сайту, HTML/CSS/JS, lookbook, checkout | `corpus-storefront-ui` | `src/static/AGENTS.md`, `src/static/index.html`, `src/static/js/api.js` |
| Сервер, `ruff`, `pytest`, E2E-перевірки, CI/Docker | `corpus-ops-and-verify` | `tests/unit/test_logic.py`, `pyproject.toml`, `HANDOFF.md` |
| Ідіоматичний Python, Data Model, stdlib, пам'ять і типи | `python-idioms-and-internals` | *Fluent Python*, *Effective Python*, *Programming/Learning Python (Lutz)*, *Python Cookbook* |
| Конкурентність, GIL, `asyncio`, FastAPI `def` vs `async def`, воркери | `python-concurrency-and-async` | *Python Concurrency with asyncio (Fowler)*, `src/api.py`, `src/services/bank_client.py` |
| Інструменти `uv`/`ruff`/`pytest`, типізація, Git, GitHub Actions CI | `python-hypermodern-tooling` | *Hypermodern Python Tooling (Jolowicz)*, `pyproject.toml`, `tests/` |
| Тренажер співбесід Strong Junior / Junior+ (5 режимів + оцінка) | `python-interview-drill` | *AlgorithmsNotes* + *SQLNotes* + *Fluent/Effective Python* → `INTERVIEW_BANK.md` |
| Патерни проєктування (GoF 80/20), Code Smells і рефакторинг | `python-design-patterns-refactoring` | *Refactoring.Guru*, *Fluent/Effective Python* + правило критичного мислення |
| Шпаргалки й шаблони (Python, PostgreSQL 18, HTTP/REST, Security) | `python-backend-cheatsheets` | *Cheat Sheets*, *SQLNotes*, *PythonNotes* (80/20 підказки, не догма) |

### Мультиагентна фабрика досліджень (для запуску на іншому ноуті)
- `research_factory/` — готовий Map-Reduce пакет на 10 перекривних лінз (`MATRIX.md`, `SECURITY_AND_INJECTION_GUARD.md`, `AGENT_PROMPT_TEMPLATE.md`, `SYNTHESIZER_PROMPT.md`) для автономного збору знань у `.agents/skills/*/references/`.

### Локальні правила по директоріях (підвантажуються автоматично)
- `src/AGENTS.md` — правила чистого Python-бекенду, `Decimal`, `def` vs `async def`, Dependency Rule і `CHECK`-синхронізації.
- `bank_service/AGENTS.md` — правила автономності мікросервісу `CORPUS BANK`, Double-Entry Ledger, `FOR UPDATE ORDER BY`, HMAC-SHA256 та PCI DSS.
- `tests/AGENTS.md` — правила `pytest` (AAA, `@pytest.mark.parametrize`, негативні інваріанти, недоторканність реальних даних).
- `src/static/AGENTS.md` — правила фронтенду без `.innerHTML` та з живим контрактом REST API.
