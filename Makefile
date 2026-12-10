# ==============================================================================
# CORPUS STORE · Makefile для локальної розробки, міграцій і перевірок (v0.7.0)
# Оркестрація 7-контейнерного Docker-стеку живе в ../corpus-infra/Makefile
# ==============================================================================

.DEFAULT_GOAL := help

.PHONY: help dev seed seed-demo migrate alembic-current alembic-stamp lint format test bank-notify

help: ## Показати список доступних команд corpus-store
	@echo "CORPUS STORE (v0.7.0) — доступні команди:"
	@grep -E '^[a-zA-Z0-9_-]+:.*##' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

dev: ## Запустити локальний FastAPI-сервер (:8000) із hot-reload без системного проксі
	env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy \
		-u ALL_PROXY -u all_proxy -u SSL_CERT_FILE \
		PYTHONPATH=src uv run uvicorn api:app --host 127.0.0.1 --port 8000 --reload

seed: ## Ініціалізувати схему store_db (29 табл.) та каталог (неруйнівно)
	PYTHONPATH=src uv run python -c "from db.seed import init_db; init_db(); print('OK: схему store_db і каталог синхронізовано.')"

seed-demo: ## Згенерувати 35 українських покупців і ~70 замовлень у локальній store_db
	PYTHONPATH=src uv run python -m db.seed_demo_data

migrate: seed ## Застосувати схему, сідінг і ролі найменших привілеїв (corpus_app / corpus_readonly)
	PYTHONPATH=src uv run python -c "from pathlib import Path; from db.connection import get_connection; sql_text = Path('src/db/roles.sql').read_text(encoding='utf-8'); conn = get_connection(); conn.execute(sql_text); conn.commit(); conn.close(); print('OK: ролі corpus_app та corpus_readonly застосовано.')"

alembic-current: ## Показати поточну ревізію Alembic у store_db
	uv run alembic current

alembic-stamp: ## Позначити існуючу БД store_db на baseline-ревізії 0001_baseline
	uv run alembic stamp 0001_baseline

lint: ## Перевірити стиль і форматування коду через ruff і node --check
	uv run ruff check
	uv run ruff format --check
	for f in src/static/js/*.js; do node --check "$$f"; done

format: ## Автоматично виправити імпорти та відформатувати код через ruff
	uv run ruff check --fix
	uv run ruff format

test: ## Запустити unit- і integration-тести corpus-store через pytest
	PYTHONPATH=src uv run pytest -v

bank-notify: ## Увімкнути нативні macOS-сповіщення про транзакції CORPUS BANK
	python3 scripts/mac_bank_notifier.py
