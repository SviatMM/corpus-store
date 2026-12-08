# Агент #8 · Hypermodern Tooling, Docker Hardening, Git, Bash & CI/CD (Лінза G + H + J)

> **Зона аудиту:** `pyproject.toml`, `.gitignore`, `.dockerignore`, `.env.example`, `Dockerfile`, `bank_service/Dockerfile`, `docker-compose.yml`, `Makefile`, `scripts/mac_bank_notifier.py`.
> **Джерела (Blue Team, Read-Only):** *Hypermodern Python Tooling* (C. Jolowicz), *Cybersecurity Architect's Handbook*, *GitNotesForProfessionals*, *BashNotesForProfessionals*, *Backend Roadmap* (`roadmap.sh/backend`), офіційна документація *Astral Ruff* (`docs.astral.sh/ruff/rules/`), *Astral uv Docker* (`docs.astral.sh/uv/guides/integration/docker/`) та *Docker Build Best Practices*.

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **Єдиний lockfile та ізоляція dev-залежностей (*Hypermodern Python Tooling*, *uv Docker Docs*):** Усі інструменти проєкту запускаються через `uv run` із зафіксованим `uv.lock`, а продакшен-образ збирається виключно з `uv sync --frozen --no-dev --no-install-project` і BuildKit cache mount (`--mount=type=cache`), щоб `pytest`/`ruff`/`mypy` ніколи не потрапляли в runtime-контейнер.
2. **Defense-in-Depth у статичному аналізі (`ruff` + `mypy`):** Базових правил `E, F, I, UP, B, SIM` замало для фінтех- та e-commerce-бекенду. У `pyproject.toml` додають `S` (*flake8-bandit* — безпека: `shell=True`, `S310` `urlopen`, `S608` SQL), `ASYNC` (блокуючі виклики в `async def`), `DTZ` (заборона naive `datetime`), `BLE` (сліпий `except Exception`), `PT` (дисципліна `pytest`), `FAST` (FastAPI `Annotated`) та `RUF` (зокрема `RUF032` — `Decimal` із `float`, `RUF006` — dangling `asyncio` task). Поверх цього — `mypy` у strict-режимі для `src/logic/` і `src/services/`.
3. **Supply-Chain Pinning у Docker (*Docker Best Practices*, *uv Docker Docs*):** Теги `:latest` і навіть `python:3.12-slim` є мутабельними (*mutable tags*). Для відтворюваних збірок і захисту від supply-chain підміни фіксують дистрибутив і точну версію інструменту (`ghcr.io/astral-sh/uv:0.x.y`), а для production — `@sha256:<digest>` у парі з Dependabot/Renovate для автоматичних security-оновлень.
4. **Мікросегментація мереж та Least Privilege контейнерів (*Cybersecurity Architect's Handbook*, *Docker Best Practices*):** Одна спільна Docker-мережа для всіх мікросервісів і БД ламає патерн *Database-per-Service*. Кожна БД має жити в окремій `internal: true` мережі (без виходу в інтернет і без доступу з чужих сервісів), а самі контейнери — працювати як `non-root` (`--no-log-init`), із `cap_drop: [ALL]`, `no-new-privileges:true`, `read_only: true` та лімітами пам'яті/CPU/PIDs.
5. **Ефемерність контейнерів і коректний PID 1 (*Twelve-Factor App*, *Docker Best Practices*):** Контейнер додатку має бути stateless і завершуватися чисто за `SIGTERM` (*Graceful Shutdown*). Міграції БД та сідінг — це окремий one-shot крок, а не гілка `if` у `CMD` веб-сервера; основний процес запускається через exec-form `CMD ["uvicorn", ...]` або `exec`, щоб саме він отримував сигнали ОС.
6. **Fail-Fast конфігурація та гігієна секретів (*Twelve-Factor App*, *Cybersecurity Architect's Handbook*):** Жодних dev-паролів як тихих фолбеків у production Compose (`${JWT_SECRET:?required}` замість `:-dev-secret` у prod-оверлейі). `.dockerignore` має блокувати `.env.*`, ключі `*.pem`/`*.key`, тести та документацію так само жорстко, як `.gitignore`, щоб секрети ніколи не потрапили в Docker build context.
7. **Безпечний Bash та утиліти автоматизації (*BashNotesForProfessionals*):** Будь-який shell-скрипт починається з `set -euo pipefail`, змінні завжди в подвійних лапках (`"$VAR"`), а в Python-скриптах зовнішні команди викликаються виключно списком аргументів (`subprocess.run([...])`) без `shell=True`, із перевіркою схеми URL і backoff при збоях.
8. **Атомарний Git + Автоматичний CI Quality Gate (*GitNotesForProfessionals*, *Backend Roadmap*):** Ручний `make lint && make test` не масштабується. На кожен `push`/`pull_request` GitHub Actions проганяє паралельні джоби: `lint` (`ruff` + `mypy`), `unit-tests`, `integration-tests` (із реальним сервісом `postgres:18-alpine`) та `docker-build-check` без пушу.

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### Критичні (P0 — безпека, ізоляція, відсутність CI)
- **Плоска Docker-мережа ламає ізоляцію Database-per-Service (`docker-compose.yml:30-31, 74-75, 118-119, 138-139, 162-163, 173-175`):** Усі 5 сервісів (`db`, `migrate`, `api`, `bank-db`, `bank`) підключені до єдиної мережі `corpus_net`. Контейнер `api` має прямий TCP-доступ до `bank-db:5432`, а `bank` — до `db:5432`. За компрометації одного сервісу атакуючий дістає чужу БД в обхід API та HMAC.
- **Сервіс `bank` працює під суперкористувачем БД (`docker-compose.yml:149`):** `BANK_DATABASE_URL` використовує `bank_admin` (роль із `POSTGRES_USER` на `docker-compose.yml:128`), на відміну від `api`, який коректно працює під least-privilege роллю `corpus_app` (`docker-compose.yml:88`). У `bank_service/` бракує окремого `bank-migrate` і ролі `bank_app` (лише DML).
- **Повна відсутність CI/CD пайплайну (корінь репозиторію):** У проєкті немає `.github/workflows/ci.yml` і `.pre-commit-config.yaml`. Усі перевірки `ruff` та `pytest` тримаються на людській дисципліні.
- **Діра в `.dockerignore:17-20`:** Ігноруються лише `.env`, `.env.local`, `.env.*.local`, але **не** `.env.*` (на відміну від `.gitignore:13-15`, де є `.env.*` і `!.env.example`). Файл `.env.production` або `.env.staging` тихо потрапить у Docker build context. Також у контекст зайво летять `research_factory/`, `scripts/`, `CHANGELOG.md`.

### Середні (P1 — Docker Hardening, Tooling, DX)
- **Незафіксовані mutable-теги в обох Dockerfile (`Dockerfile:4, 7, 25`, `bank_service/Dockerfile:4, 6, 17`):** Використовуються `FROM python:3.12-slim` та `COPY --from=ghcr.io/astral-sh/uv:latest`. Оновлення `uv:latest` або базового Debian-образу може зламати збірку без жодної зміни коду.
- **Немає BuildKit cache mount для `uv` (`Dockerfile:20`, `bank_service/Dockerfile:15`):** `RUN uv sync --frozen --no-dev --no-install-project` щоразу заново качає пакети при зміні `uv.lock`. Крім того, `builder`-стейдж повністю продубльований у двох Dockerfile.
- **Відсутній container runtime hardening (`docker-compose.yml:77-119, 141-163`):** У `api` і `bank` не задано `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `read_only: true` (+ `tmpfs: [/tmp]`) та `mem_limit`/`pids_limit`.
- **Вузький набір правил Ruff і відсутність `mypy` (`pyproject.toml:12-24`):** `select = ["E", "F", "I", "UP", "B", "SIM"]` не ловить security-дефекти (`S`), блокуючий I/O в `async def` (`ASYNC`), naive `datetime` (`DTZ`), сліпі `except` (`BLE`) чи помилки `Decimal(0.1)` (`RUF032`). Статичний type-checker (`mypy`) відсутній у `dependency-groups.dev`.
- **Несинхронізований `.env.example:1-32`:** Відсутні 9 змінних із `docker-compose.yml` (`BANK_POSTGRES_USER`, `BANK_POSTGRES_PASSWORD`, `BANK_POSTGRES_HOST_PORT`, `POSTGRES_HOST_PORT`, `BANK_MERCHANT_KEY`, `BANK_WEBHOOK_SECRET`, `BANK_PUBLIC_URL`, `STORE_PUBLIC_URL`, `LOG_SQL`), а `DATABASE_URL` на рядку 18 вказує порт `5432` замість `5433` для Docker.
- **Тихий ризик у `scripts/mac_bank_notifier.py:28, 55-56, 66-67`:** (1) `BANK_PUBLIC_URL` не перевіряється на схему `http://`/`https://` перед `opener.open()` (`S310` — ризик `file://`); (2) `ev['amount']:,.2f` впаде з `ValueError`, якщо API перейде на серіалізацію `Decimal` у рядок; (3) при недоступному `bank` цикл спамить `stderr` кожні 2 с без exponential backoff і не обробляє `SIGTERM`.

### Дрібні борги та сильні сторони (P2 + що вже зроблено добре)
- **Мертвий код і неконсистентність у `Makefile:7, 25, 45, 48`:** Змінна `LINT_PATHS` на рядку 7 ніде не використовується; `migrate` (рядок 25) відкриває `conn` без `with`-менеджера; `docker-seed-demo` (рядок 45) хардкодить `postgres_dev_super`; `bank-notify` (рядок 48) запускає системний `python3` замість `uv run python`.
- **Змішана відповідальність `CMD` (`Dockerfile:55`) та дублювання `HEALTHCHECK` (`docker-compose.yml:104-117, 155-161`):** `CMD` в `Dockerfile` містить умовний `RUN_SEED=1`, хоча в Compose уже є окремий сервіс `migrate`; а `healthcheck` для `api` і `bank` продубльований і в Dockerfile, і в Compose.
- **Що вже зроблено якісно (зберегти):** multi-stage білд із non-root користувачами `appuser`/`bankuser` (`Dockerfile:33-44`), `exec uvicorn` для PID 1 (`Dockerfile:55`), zero-`curl` Python healthcheck із `ProxyHandler({})` (`Dockerfile:49-50`), прив'язка портів лише до `127.0.0.1` (`docker-compose.yml:17, 99, 131, 154`) і безпечний `subprocess.run([...])` без `shell=True` у `scripts/mac_bank_notifier.py:19-22`.

## 3. Бібліотека шаблонів і патернів (Tooling / Docker / Compose / CI / Bash)

### Патерн 1. Розширений `pyproject.toml` (Ruff Security/Async + Mypy)
```toml
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM", "S", "ASYNC", "DTZ", "BLE", "PT", "FAST", "RUF"]
ignore = ["S104"]  # 0.0.0.0 дозволений усередині Docker-контейнера

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S105", "S106"]  # assert і тестові паролі в pytest

[tool.mypy]
python_version = "3.12"
mypy_path = ["src", "bank_service/src"]
warn_unused_ignores = true
disallow_untyped_defs = true
check_untyped_defs = true
```
- **Коли застосовувати:** На будь-якому backend-проєкті, де є гроші, auth, `async` або БД — автоматично ловить `shell=True`, `urlopen` без перевірки схеми, `Decimal(0.1)` (`RUF032`), `datetime.now()` без UTC (`DTZ005`) і блокуючі виклики в `async def` ще до код-рев'ю.
- **Коли НЕ застосовувати:** Не вмикати `select = ["ALL"]` або `mypy --strict` одразу на всьому legacy-репо без `per-file-ignores` — отримаєте сотні шумних попереджень і команда почне масово ліпити `# noqa`.
- **Куди лягає в проєкті:** `pyproject.toml:23-28` (з подальшим додаванням `mypy` у `dependency-groups.dev` і `make typecheck`).

### Патерн 2. Hardened Multi-Stage `Dockerfile` із `uv` BuildKit Cache та Pinning
```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.12.9-slim-bookworm AS builder
COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /uvx /bin/
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_PREFERENCE=only-system UV_PYTHON_DOWNLOADS=never
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project

FROM python:3.12.9-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src PATH="/app/.venv/bin:$PATH"
RUN groupadd --system --gid 1001 appuser \
    && useradd --system --no-log-init --uid 1001 --gid appuser --home-dir /app --shell /usr/sbin/nologin appuser
WORKDIR /app
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
COPY --chown=appuser:appuser src/ /app/src/
USER appuser
EXPOSE 8000
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
```
- **Коли застосовувати:** Для всіх сервісних Python-контейнерів — дає миттєві повторні білди через BuildKit cache mount, детермінований supply-chain (pinned `uv` і `python`), `--no-log-init` проти багу sparse-файлів і чистий PID 1 (`exec`-форма).
- **Коли НЕ застосовувати:** Якщо контейнер збирається на старому Docker без BuildKit (`DOCKER_BUILDKIT=0`) або для одноразового локального CLI-скрипта, де multi-stage лише ускладнює відлагодження.
- **Куди лягає в проєкті:** `Dockerfile` та `bank_service/Dockerfile` (з винесенням спільного builder-таргета або окремим `uv.lock` для банку).

### Патерн 3. Мікросегментація мереж і Runtime Hardening у `docker-compose.yml`
```yaml
services:
  db:
    networks: [store_internal]
  api:
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 512m
    pids_limit: 128
    networks: [store_internal, edge_mesh]
  bank-db:
    networks: [bank_internal]
  bank:
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 256m
    pids_limit: 64
    networks: [bank_internal, edge_mesh]

networks:
  store_internal:
    internal: true
  bank_internal:
    internal: true
  edge_mesh:
    driver: bridge
```
- **Коли застосовувати:** Завжди, коли в одному стеку живуть 2+ автономні сервіси зі своїми БД (*Database-per-Service*) — гарантує Zero Trust на рівні L3/L4 і не дає скомпрометованому контейнеру записувати бінарники у ФС чи піднімати привілеї.
- **Коли НЕ застосовувати:** `read_only: true` зламає сервіс, який пише локальні файли без змонтованого volume (для `api` каталог `/app/src/static/assets/images/uploads` уже винесений у volume `uploads`, але треба перевірити всі тимчасові файли); `internal: true` не можна вішати на мережу, через яку сервіс ходить у зовнішній API (Нова Пошта — тому `api` також в `edge_mesh`).
- **Куди лягає в проєкті:** `docker-compose.yml` (заміна єдиної `corpus_net` на `store_internal` + `bank_internal` + `edge_mesh`).

### Патерн 4. GitHub Actions CI Quality Gate (`.github/workflows/ci.yml`)
```yaml
name: CI Quality Gate
on: [push, pull_request]
permissions:
  contents: read
jobs:
  lint-and-typecheck:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
        with: { enable-cache: true }
      - run: uv sync --frozen
      - run: uv run ruff format --check && uv run ruff check
      - run: uv run mypy src bank_service/src
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:18-alpine
        env: { POSTGRES_DB: store_db, POSTGRES_USER: postgres, POSTGRES_PASSWORD: ci_test_password }
        ports: ["5432:5432"]
        options: >-
          --health-cmd="pg_isready -U postgres -d store_db"
          --health-interval=5s --health-timeout=5s --health-retries=10
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
        with: { enable-cache: true }
      - run: uv sync --frozen
      - env:
          DATABASE_URL: postgresql://postgres:ci_test_password@127.0.0.1:5432/store_db
          PYTHONPATH: src
        run: uv run pytest -v
```
- **Коли застосовувати:** Одразу після появи перших тестів і командної/портфолійної розробки — дає мінімальний `permissions: contents: read` (Least Privilege у CI), кешований `uv` і реальну PostgreSQL 18 для integration-тестів.
- **Коли НЕ застосовувати:** Не запускати важкий `docker build` усіх образів на кожен draft-коміт без `paths`-фільтра або кешу `gha` — це спалить CI-хвилини без користі.
- **Куди лягає в проєкті:** Новий файл `.github/workflows/ci.yml` + локальний дзеркальний таргет `make ci` у `Makefile`.

### Патерн 5. Безпечний URL-валідатор та Exponential Backoff для утиліт
```python
from decimal import Decimal
from urllib.parse import urlparse

def validate_http_url(raw_url: str) -> str:
    """Дозволяємо лише схеми http/https перед викликом urllib.request (захист S310)."""
    parsed = urlparse(raw_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Небезпечна або невалідна URL-схема: {raw_url!r}")
    return raw_url.rstrip("/")

def format_uah(raw_value: str | int | Decimal) -> str:
    """Форматуємо гроші через Decimal без ризику float-похибок або TypeError."""
    amount = Decimal(str(raw_value)).quantize(Decimal("0.01"))
    return f"{amount:,.2f} ₴".replace(",", " ")
```
- **Коли застосовувати:** У будь-яких CLI/daemon-скриптах, які читають URL із env і форматують фінансові суми з JSON.
- **Коли НЕ застосовувати:** Якщо скрипт вже використовує `httpx.Client` (який відкидає `file://` за замовчуванням) і Pydantic-схеми для десеріалізації відповіді.
- **Куди лягає в проєкті:** `scripts/mac_bank_notifier.py:28-68` (плюс додавання `backoff = min(backoff * 2, 30)` у `except (OSError, ValueError)`).

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому в `Dockerfile` ми використовуємо `multi-stage build`, `non-root` користувача і `exec uvicorn` у `CMD`?**
   *Еталонна відповідь:* Multi-stage відсікає `uv`, компілятори та кеші з фінального образу — це зменшує розмір і поверхню атаки (*attack surface*). `non-root` (`appuser`) обмежує наслідки RCE всередині контейнера (принцип *Least Privilege*). А `exec` або JSON-форма `CMD ["uvicorn", ...]` гарантує, що `uvicorn` отримає PID 1 і зможе коректно обробити `SIGTERM` для *Graceful Shutdown*, а не буде вбитий `SIGKILL` через 10 секунд, бо `/bin/sh` проковтнув сигнал.

2. **У вас `CORPUS TERRAE` і `CORPUS BANK` у `docker-compose.yml` сидять в одній мережі `corpus_net`. Який тут архітектурний та безпековий ризик?**
   *Еталонна відповідь:* Це порушує *Database-per-Service* на мережевому рівні. Якщо в `api` знайдуть SSRF або RCE, атакуючий зможе напряму підключитися до `bank-db:5432` в обхід HTTP API банку, HMAC-підписів і Double-Entry валідації. Правильне рішення — мікросегментація: `store_internal` (`internal: true` для `db` + `api`), `bank_internal` (`internal: true` для `bank-db` + `bank`) і спільна `edge_mesh` тільки для HTTP/webhook-трафіку між `api` та `bank`.

3. **Чим відрізняється `uv sync --frozen` від `uv sync --locked` у Docker-білді та навіщо потрібен `--mount=type=cache`?**
   *Еталонна відповідь:* `--frozen` встановлює залежності строго з `uv.lock`, навіть не перевіряючи, чи змінився `pyproject.toml` — це зручно на проміжному шарі, коли ми ще не скопіювали весь проєкт. `--locked` додатково валідує, що `uv.lock` синхронізований із `pyproject.toml`, і падає при розходженні (ідеально для CI). А BuildKit `--mount=type=cache,target=/root/.cache/uv` зберігає завантажені wheels між збірками на хості, не роздуваючи шари самого Docker-образу.

4. **Які конкретні баги у FastAPI + Fintech коді ловлять розширені правила Ruff (`S`, `ASYNC`, `DTZ`, `RUF`) і навіщо ще `mypy`, якщо вже є Ruff?**
   *Еталонна відповідь:* Ruff працює по AST кожного файлу локально — це миттєвий лінтер, який через `S` ловить `shell=True`/SQL-ін'єкції, через `ASYNC` — `time.sleep` чи синхронний `open()` в `async def`, через `DTZ` — naive `datetime`, а через `RUF032` — `Decimal(0.1)` із float. Але Ruff не будує повний граф типів між модулями: якщо репозиторій почав повертати `Order | None`, а сервіс очікує `Order`, це зловить лише `mypy` (cross-module static type checking).

5. **Чому `subprocess.run(["osascript", ...])` без `shell=True` у `scripts/mac_bank_notifier.py` критично важливий, і яка ще вразливість там лишилася?**
   *Еталонна відповідь:* Передача списку аргументів напряму в `execve` без `shell=True` виключає *Command Injection* — навіть якщо в описі платежу прийде `$(rm -rf ...)` або лапки, ОС передасть це як звичайний текст в `argv`. Але в скрипті лишився ризик `S310`: `urllib.request` підтримує схему `file://`, тож `BANK_PUBLIC_URL` треба валідувати на `http`/`https`, плюс суми варто парсити через `Decimal`, а не покладатися на `float` у f-string.

## 5. Апгрейд AI-вчителя та AI-кодера (`.agents/skills/`)

1. **Оновити `.agents/skills/python-hypermodern-tooling/SKILL.md`:**
   - Додати в обов'язковий Quality Gate перевірку `mypy` та розширений список Ruff-груп (`S, ASYNC, DTZ, BLE, PT, FAST, RUF`), а також правило: ніколи не писати `FROM ...:latest` у Dockerfile.
   - Додати в `references/testing-and-ci-playbook.md` шаблон мікросегментованого `docker-compose.yml` (`internal: true` мережі + `cap_drop: [ALL]` + `no-new-privileges`) та готовий `.github/workflows/ci.yml` із `permissions: contents: read`.
2. **Оновити `.agents/skills/corpus-ops-and-verify/SKILL.md`:**
   - Виправити застарілу перевірку `total_tables == 21` (рядок 39) — у `AGENTS.md` вже 25 таблиць у `store_db` (+ 6 у `bank_db`), тож AI-кодер зараз перевіряє хибне число!
   - Додати у чеклист верифікації перевірку `.dockerignore` (чи не течуть `.env.*`) і синхронізацію `.env.example` з `docker-compose.yml` при додаванні будь-якої нової env-змінної.
3. **Апгрейд методики навчання Святослава (Top-Down 80/20):**
   - Провести практичну лабораторну **«Зламай свій Docker-стек як Blue Team»**: показати вживу `docker compose exec api python -c ...` підключення до `bank-db:5432` у плоскій мережі `corpus_net`, а потім розрізати мережу на `store_internal` / `bank_internal` / `edge_mesh` і переконатися, що зв'язок заблоковано на рівні L3. Це закріпить *Database-per-Service* краще за будь-яку теорію.
   - Перевести `make lint` + `make test` у реальний `.github/workflows/ci.yml` із червоним/зеленим статусом у PR: на співбесіді Strong Junior посилання на живий CI-пайплайн із PostgreSQL 18 та hardened multi-stage Docker — один із найсильніших доказів інженерної зрілості.
