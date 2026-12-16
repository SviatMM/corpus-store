# ==============================================================================
# Stage 1: Builder — встановлення зафіксованих production-залежностей через uv
# ==============================================================================
FROM python:3.12-slim AS builder

# Копіюємо бінарники uv із офіційного образу Astral
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Використовуємо системний Python 3.12, щоб .venv коректно працював у runtime-образі
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_PREFERENCE=only-system \
    UV_PYTHON_DOWNLOADS=never

# Копіюємо спершу лише маніфести залежностей для надійного кешування Docker-шарів
COPY pyproject.toml uv.lock ./

# Встановлюємо точно зафіксовані production-залежності (без dev-групи pytest/ruff)
RUN uv sync --frozen --no-dev --no-install-project

# ==============================================================================
# Stage 2: Runtime — мінімальний non-root образ FastAPI для CORPUS TERRAE
# ==============================================================================
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PATH="/app/.venv/bin:$PATH"

# Створюємо системного непривілейованого користувача (Least Privilege у контейнері)
RUN groupadd --system --gid 1001 appuser \
    && useradd --system --uid 1001 --gid appuser --home-dir /app --shell /usr/sbin/nologin appuser

WORKDIR /app

# Копіюємо готове віртуальне середовище з builder та код додатку з правами appuser
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
COPY --chown=appuser:appuser src/ /app/src/
RUN mkdir -p \
        /app/src/static/assets/images/uploads \
        /app/src/static/assets/media \
        /app/storage/creative/inbox \
        /app/storage/creative/models \
    && chown -R appuser:appuser \
        /app/src/static/assets/images/uploads \
        /app/src/static/assets/media \
        /app/storage/creative

USER appuser

EXPOSE 8000

# Healthcheck без додаткових OS-пакетів (curl) і з обходом системного проксі
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; opener = urllib.request.build_opener(urllib.request.ProxyHandler({})); resp = opener.open('http://127.0.0.1:8000/api/v1/health', timeout=3); sys.exit(0 if resp.status == 200 else 1)"]

# Опційний сідінг лише за RUN_SEED=1; у Docker Compose це робить окремий сервіс migrate.
# exec передає PID 1 процесу uvicorn для коректного graceful shutdown (SIGTERM).
CMD ["/bin/sh", "-c", "if [ \"${RUN_SEED:-0}\" = \"1\" ]; then python -c 'from db.seed import init_db; init_db()'; fi && exec uvicorn api:app --host 0.0.0.0 --port 8000"]
