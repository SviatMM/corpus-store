---
name: corpus-ops-and-verify
description: >-
  Runbook for starting the CORPUS TERRAE FastAPI server, running
  ruff/pytest/CLI checks, executing proxy-safe localhost HTTP E2E verification,
  and cleaning up test database records without touching user data. Activate
  whenever starting the server, verifying changes, debugging runtime issues, or
  setting up Redis/Docker/CI.
---

# CORPUS TERRAE — Запуск, перевірки та верифікація (Runbook)

## 1. Середовище (macOS)
- Python 3.12 через `uv` (`.venv` у корені проєкту).
- PostgreSQL 18 (Homebrew): база `store_db`, бінарник `/opt/homebrew/opt/postgresql@18/bin/psql`.
- **Локальний проксі:** завжди обходь системний проксі для запитів до `127.0.0.1:8000`:
  - `curl --noproxy '*' http://127.0.0.1:8000/...`
  - Python: `urllib.request.build_opener(urllib.request.ProxyHandler({}))`

## 2. Запуск FastAPI-сервера (Docker Compose або локально)
```bash
# Варіант A — Повний Docker Compose стек в OrbStack (db :5433 + migrate + api :8000 з LOG_SQL=1)
make docker-up          # або: docker compose up -d
make docker-logs        # живі HTTP + SQL логи в реальному часі

# Варіант B — Локальний запуск без Docker (із чистим середовищем без проксі)
make dev                # або: env -u HTTP_PROXY -u HTTPS_PROXY PYTHONPATH=src uv run uvicorn api:app --host 127.0.0.1 --port 8000 --reload
```
- Головна вітрина: `http://127.0.0.1:8000/`
- OpenAPI Swagger: `http://127.0.0.1:8000/docs`
- Healthcheck: `http://127.0.0.1:8000/api/v1/health`

## 3. Повний чеклист верифікації після змін бекенду
```bash
uv run ruff format --check
uv run ruff check
PYTHONPATH=src uv run pytest -v
PYTHONPATH=src uv run python src/main.py
node --check src/static/js/*.js
```

## 4. Чеклист живого E2E-тесту (і чистого прибирання БД)
1. Перевірити `GET /` (`200`), усі CSS/JS, відео `ascent-night.mp4`, 6 lookbook PNG і 15 `ct-*.png` (`200`).
2. Перевірити `GET /api/v1/products` (15 моделей CORPUS TERRAE, 38 SKU, 5 локацій у кожного SKU) та `GET /api/v1/db/stats` (`total_tables == 21`).
3. Перевірити `GET /api/v1/shipping/cities?q=Львів` і `GET /api/v1/shipping/warehouses?city=Львів`.
4. Перевірити кошик `GET /api/v1/cart?promo_code=CORPUS10` (`product_name`, `unit_price`, `line_total`, `discount_amount > 0`, доставка `120` до `4000` і `0` від `4000`).
5. Перевірити повний цикл замовлення:
   - онлайн-оплата Bogus Bank: `POST /api/v1/orders` (`201`) → `outcome: "decline"` (`402`) → `outcome: "approve"` (`200`, ТТН + ПРРО) → `cancel` (`200`, `refunded` + повернення залишку).
   - післяплата COD: `POST /api/v1/orders` (`payment_method: "cod"`, `201`, `status: "packing"`, ТТН одразу) → `cancel` (`200`, `cancelled` + повернення залишку).
6. **Обов'язкове прибирання після E2E-тесту:** видалити ТІЛЬКИ створені тестові замовлення (`outbox_events` + `orders`) і тестові відкликані токени (`WHERE revoked_at IS NOT NULL AND created_at > NOW() - INTERVAL '15 minutes'`), НЕ чіпаючи дані користувача (`hmarasvatoslav@gmail.com`).
