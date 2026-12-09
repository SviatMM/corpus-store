# CORPUS STORE — Repository Contract (`corpus-store/AGENTS.md`)

> Незалежний репозиторій інтернет-магазину **CORPUS TERRAE** (`v0.7.0`, порт `:8000`, БД `store_db` на `:5433`, 29 таблиць, 36 індексів).
> Спільна оркестрація екосистеми (`corpus-store` + `corpus-bank` + `corpus-crm`) живе в `../corpus-infra/`.

---

## 1. Архітектура та Залізні Правила

1. **Точка входу:** файл `src/api.py` (`uvicorn api:app`). **НІКОЛИ** не створювати папку `src/api/`.
2. **Dependency Rule (чисті шари):**
   - `src/routers/` (FastAPI, HTTP, RBAC) →
   - `src/schemas/` (Pydantic v2 DTO, `extra="forbid"`) →
   - `src/services/` + `src/logic/` (чистий Python, **НУЛЬ** імпортів `fastapi` і сирого SQL, гроші тільки в `Decimal`) →
   - `src/repositories/` + `src/db/` (PostgreSQL 18, параметризований SQL `%s`).
3. **Database-per-Service:** **НУЛЬ** імпортів із `../corpus-bank` або `../corpus-crm` і **НУЛЬ** прямих підключень до `bank_db`/`crm_db`.
   - Взаємодія з `corpus-bank`: HTTPS API (`X-Merchant-Key`, `Idempotency-Key`) + HMAC-SHA256 webhook `/api/v1/webhooks/corpus-bank`.
   - Взаємодія з `corpus-crm`: Transactional Outbox (`outbox_events` → `services/outbox_relay.py` → Timestamp-HMAC `POST /api/v1/events`) + HTTPS міст (`services/crm_client.py`) + Timestamp-HMAC webhook `/api/v1/webhooks/corpus-crm`.
4. **Недоторканність даних:** у `store_db` живуть реальні дані (`hmarasvatoslav@gmail.com`, адреси, замовлення `#172`). Міграції **ТІЛЬКИ неруйнівні** (`CREATE TABLE IF NOT EXISTS`, `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`).
5. **PostgreSQL `FOR UPDATE`:** блокувати `inventory` окремим `SELECT ... FROM inventory WHERE location_id = %s AND variant_id = ANY(%s) ORDER BY variant_id FOR UPDATE` (ніколи на nullable-стороні `LEFT JOIN`).
6. **Безпека фронтенду:** у `src/static/` — **НУЛЬ `.innerHTML`** (тільки `createElement` / `textContent` / `replaceChildren`).
7. **Навчальна міна:** не виправляти баг у `src/reports/summary.py` (`total_sales = total_sales + 1`) без прямого запиту.
8. **Стиль коду:** 1-рядковий український docstring у кожному модулі й функції, пронумеровані `# 1.`, `# 2.` бізнес-кроки, SemVer 2.0.0 + Conventional Commits.

---

## 2. Перевірка після змін

```bash
uv run ruff check
uv run ruff format --check
PYTHONPATH=src uv run pytest -q
```
