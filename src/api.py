"""Точка входу FastAPI-застосунку CORPUS TERRAE (модульний моноліт)."""

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from core.config import settings
from core.exceptions import StoreError
from db.connection import check_db_connection
from db.seed import init_db
from routers import ALL_ROUTERS

STATIC_DIR = Path(__file__).parent / "static"
http_logger = logging.getLogger("corpus.http")

_DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: https:; "
    "media-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)
_DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)
_DOCS_PATHS = frozenset({"/docs", "/redoc", "/docs/oauth2-redirect"})

if settings.log_sql:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        datefmt="%H:%M:%S",
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Підготувати PostgreSQL при старті, якщо не вимкнено SKIP_STARTUP_DDL."""
    if not settings.skip_startup_ddl:
        init_db()
    yield


app = FastAPI(
    title="CORPUS TERRAE · Omnichannel Modular Backend",
    version="0.7.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def attach_security_headers(request: Request, call_next):
    """Додати HTTP-заголовки безпеки й опційно залогувати тривалість API-запиту."""
    # 1. Заміряємо час обробки й пропускаємо запит далі до роутерів
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    # 2. Якщо увімкнено LOG_SQL=1 — друкуємо структурований HTTP-лог для API
    path = request.url.path
    if settings.log_sql and path.startswith("/api/") and path != "/api/v1/health":
        http_logger.info(
            "[HTTP] %s %s -> %s (%.1fms)",
            request.method,
            path,
            response.status_code,
            elapsed_ms,
        )

    # 3. Встановлюємо захисні заголовки проти MIME-sniffing, clickjacking і XSS
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    csp_policy = _DOCS_CSP if path in _DOCS_PATHS else _DEFAULT_CSP
    response.headers.setdefault("Content-Security-Policy", csp_policy)
    return response


@app.exception_handler(StoreError)
async def handle_store_error(_request: Request, exc: StoreError) -> JSONResponse:
    """Перетворити доменний виняток StoreError у чисту JSON-відповідь HTTP."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

for _router in ALL_ROUTERS:
    app.include_router(_router)


@app.get("/api/v1/health", tags=["system"])
def health_route() -> JSONResponse:
    """Перевірити працездатність API та живе підключення до PostgreSQL."""
    # 1. Виконуємо легкий запит SELECT 1 до PostgreSQL
    try:
        if check_db_connection():
            return JSONResponse(
                status_code=200,
                content={"status": "ok", "db": "connected"},
            )
    except Exception:
        pass

    # 2. Якщо база недоступна — повертаємо 503 Service Unavailable
    return JSONResponse(
        status_code=503,
        content={"status": "error", "db": "disconnected"},
    )


@app.get("/")
def store_app() -> FileResponse:
    """Віддати головну вітрину інтернет-магазину CORPUS TERRAE."""
    return FileResponse(STATIC_DIR / "index.html")
