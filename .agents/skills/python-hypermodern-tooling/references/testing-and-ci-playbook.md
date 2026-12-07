# Testing, Tooling & GitHub Actions CI Playbook (CORPUS TERRAE + CORPUS BANK)

> Практичний конспект за *Hypermodern Python Tooling* (Claudio Jolowicz), адаптований під поточний стек (`uv`, `ruff`, `pytest`, Docker Compose).

## 1. Мінімальний чеклист для нового модуля або ендпоінта

1. **Схема (DTO):** додати Pydantic v2 модель у `src/schemas/` із точними обмеженнями (`Field(ge=..., le=..., min_length=..., max_length=...)`, `Literal[...]`).
2. **БД (Defense in Depth):** синхронізувати іменований `CONSTRAINT chk_* CHECK (...)` у `src/db/schema.sql` (або `bank_service/src/schema.sql`).
3. **Unit-тест (`tests/unit/`):** перевірити чисту логіку та межові значення через `@pytest.mark.parametrize`.
4. **Integration-тест (`tests/integration/`):** перевірити права RBAC (`customer` / `manager` / `merchandiser` / `admin`) + негативний сценарій (400/401/403/404/409).
5. **Quality Gate:**
   ```bash
   uv run ruff format --check
   uv run ruff check
   PYTHONPATH=src uv run pytest -v
   node --check src/static/js/*.js bank_service/src/static/bank.js
   ```

## 2. Шаблон параметризованого тесту (AAA)

```python
@pytest.mark.parametrize(
    ("subtotal", "expected_delivery"),
    [
        (Decimal("3999.99"), Decimal("120.00")),
        (Decimal("4000.00"), Decimal("0.00")),
        (Decimal("12500.00"), Decimal("0.00")),
    ],
)
def test_delivery_threshold_boundaries(
    subtotal: Decimal, expected_delivery: Decimal
) -> None:
    """Перевіряємо точну межу безкоштовної доставки від 4000 UAH."""
    # 1. Рахуємо вартість доставки
    cost = calculate_delivery_cost(subtotal)
    # 2. Звіряємо очікуваний тариф
    assert cost == expected_delivery
```

## 3. Blueprint для GitHub Actions CI (`.github/workflows/ci.yml` — Блок 2.5)

Коли дійдемо до налаштування CI, пайплайн має проганяти 3 незалежні кроки на кожен `push` і `pull_request`:
1. **`lint`:** `astral-sh/setup-uv` → `uv run ruff format --check` + `uv run ruff check`.
2. **`unit-tests`:** швидкі тести без БД (`PYTHONPATH=src uv run pytest tests/unit -v`).
3. **`integration-tests`:** піднятий `services: postgres:18` → ініціалізація схеми `schema.sql` + `seed.py` → `PYTHONPATH=src uv run pytest tests/integration -v`.

## 4. Гігієна Git (*GitNotesForProfessionals*)

- Атомарні коміти у форматі Conventional Commits: `feat(bank): add HMAC-SHA256 webhook retries`, `fix(db): sync CHECK limits with Pydantic DTO`, `test(rbac): cover merchandiser draft permissions`.
- Ніколи не комітити `.env`, приватні ключі, дампи БД з особистими даними чи локальні `uploads/` користувача.
