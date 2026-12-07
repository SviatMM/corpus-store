---
name: python-hypermodern-tooling
description: >-
  Modern Python engineering tooling, packaging, static typing, linting,
  pytest testing discipline, and CI/CD standards distilled from Hypermodern
  Python Tooling (Claudio Jolowicz), Effective Python (testing items), and
  GitNotesForProfessionals. Activate whenever configuring pyproject.toml, uv,
  ruff, pytest fixtures/parametrize/mocking, type annotations, Docker builds,
  or GitHub Actions CI in CORPUS TERRAE or CORPUS BANK.
---

# Hypermodern Python Tooling, Testing & CI Discipline

> Джерела: *Hypermodern Python Tooling* (Claudio Jolowicz), *Effective Python*
> (розділи про тестування й підтримуваність), *GitNotesForProfessionals* із
> бібліотеки `Rishabh-creator601/Books`.

## 1. Єдине джерело правди про проєкт (`pyproject.toml` + `uv`)

- Усі залежності, версія Python (`>=3.12`), налаштування `ruff` і `pytest` живуть у [pyproject.toml](../../../pyproject.toml).
- Встановлювати й запускати інструменти тільки через **`uv run ...`** (відтворюваний lockfile `uv.lock`, жодних «у мене глобально стоїть інша версія»).
- Розділяти runtime-залежності (`dependencies`) і dev-інструменти (`dependency-groups.dev`: `pytest`, `ruff`, `httpx`), щоб продакшен-образ Docker залишався легким і без зайвих пакетів.

## 2. Статична типізація та `ruff` як перша лінія оборони

1. **Явні анотації типів у кожній публічній функції** (`src/logic/`, `src/services/`, `src/repositories/`, `bank_service/src/`):
   - Використовувати сучасний синтаксис Python 3.12+: `list[dict]`, `str | None`, `Decimal`, `Literal[...]`, `Annotated[..., Depends(...)]`, `Protocol`.
   - Жодного «німого» `Any` там, де можна описати `TypedDict`, `dataclass` або Pydantic `BaseModel`.
2. **Обов'язковий локальний Quality Gate перед кожним комітом/здачею задачі:**
   ```bash
   uv run ruff format --check
   uv run ruff check
   PYTHONPATH=src uv run pytest -v
   ```
   Якщо будь-яка команда червона — задача НЕ вважається виконаною.

## 3. Професійна дисципліна `pytest` (Hypermodern Testing)

1. **Піраміда тестів:**
   - **Unit-тести (`tests/unit/`):** чиста бізнес-логіка (`src/logic/`, криптографія `crypto.py`, розрахунок доставки/промокодів/знижок) — миттєві (< 0.2 с), без БД і мережі.
   - **Integration-тести (`tests/integration/`):** реальні FastAPI-роути, RBAC, IDOR, `CHECK`-обмеження PostgreSQL, HMAC-вебхуки та ідемпотентність.
2. **Паттерн AAA (*Arrange → Act → Assert*):** чітко відділяти підготовку даних, один цільовий виклик і перевірку інваріантів.
3. **Параметризація замість копіпасти:** межові кейси (`qty=0`, `qty=1`, `qty=50`, `qty=51`, `amount=3999.99`, `amount=4000.00`) завжди писати через **`@pytest.mark.parametrize`**.
4. **Тестувати не тільки Happy Path, а й захист:** підроблений HMAC (`401`), нестача балансу (`402`), чуже замовлення IDOR (`403`/`404`), повторний `idempotency_key` (`409`/повернення того самого ресурсу), спроба зламати `CHECK` у БД.
5. **Ізоляція тестових даних:** ніколи не покладатися на порядок запуску тестів і ніколи не зачіпати реальний акаунт користувача (`hmarasvatoslav@gmail.com`)!

## 4. Playbook для тестів, Docker та GitHub Actions CI

При розширенні тестів або налаштуванні CI/CD відкрий [testing-and-ci-playbook.md](./references/testing-and-ci-playbook.md).
