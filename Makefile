# ==============================================================================
# CORPUS TERRAE · Makefile для локальної розробки, перевірок і Docker Compose
# ==============================================================================

.DEFAULT_GOAL := help

LINT_PATHS := src/core src/schemas src/db src/repositories src/services src/routers src/logic src/api.py src/data/cart.py src/main.py tests

.PHONY: help dev seed seed-demo migrate lint format test docker-up docker-down docker-logs docker-seed-demo bank-notify

help: ## Показати список доступних команд
	@echo "CORPUS TERRAE — доступні команди:"
	@grep -E '^[a-zA-Z0-9_-]+:.*##' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

dev: ## Запустити локальний FastAPI-сервер із hot-reload (без системного проксі для Нової Пошти)
	env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy \
		-u ALL_PROXY -u all_proxy -u SSL_CERT_FILE \
		PYTHONPATH=src uv run uvicorn api:app --host 127.0.0.1 --port 8000 --reload

seed: ## Ініціалізувати схему PostgreSQL та синхронізувати каталог CORPUS TERRAE (неруйнівно)
	PYTHONPATH=src uv run python -c "from db.seed import init_db; init_db(); print('OK: схему і каталог синхронізовано.')"

seed-demo: ## Згенерувати 35 реалістичних українських покупців і ~70 історичних замовлень у локальній БД
	PYTHONPATH=src uv run python -m db.seed_demo_data

migrate: seed ## Застосувати схему, сідінг і ролі найменших привілеїв (corpus_app / corpus_readonly)
	PYTHONPATH=src uv run python -c "from pathlib import Path; from db.connection import get_connection; sql_text = Path('src/db/roles.sql').read_text(encoding='utf-8'); conn = get_connection(); conn.execute(sql_text); conn.commit(); conn.close(); print('OK: ролі corpus_app та corpus_readonly застосовано.')"

lint: ## Перевірити стиль і форматування коду через ruff
	uv run ruff check
	uv run ruff format --check

format: ## Автоматично виправити імпорти та відформатувати код через ruff
	uv run ruff check --fix
	uv run ruff format

test: ## Запустити unit- і integration-тести через pytest
	PYTHONPATH=src uv run pytest -v

docker-up: ## Зібрати образи та підняти стек db -> migrate -> api у Docker Compose
	docker compose up --build -d

docker-down: ## Зупинити контейнери Docker Compose (дані у volume pgdata зберігаються)
	docker compose down

docker-logs: ## Переглядати живі логи сервісів Docker Compose (store + bank)
	docker compose logs -f api bank db bank-db

docker-seed-demo: ## Наповнити Docker-базу (:5433) 35 реалістичними клієнтами й ~72 замовленнями
	DATABASE_URL=postgresql://postgres:postgres_dev_super@127.0.0.1:5433/store_db PYTHONPATH=src uv run python -m db.seed_demo_data

bank-notify: ## Увімкнути нативні системні сповіщення macOS (зі звуком Glass) про всі транзакції CORPUS BANK
	python3 scripts/mac_bank_notifier.py
