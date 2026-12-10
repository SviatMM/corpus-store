"""Точка входу FastAPI-застосунку CORPUS TERRAE (модульний моноліт)."""

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from core import config as app_config
from core.exceptions import StoreError
from db.connection import check_db_connection, close_db_pool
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
_HSTS_VALUE = "max-age=31536000; includeSubDomains"

if app_config.settings.log_sql:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        datefmt="%H:%M:%S",
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Підготувати PostgreSQL у threadpool при старті й закрити пул при зупинці."""
    # 1. Виносимо синхронний DDL/сідінг у threadpool, щоб не блокувати Event Loop
    if not app_config.settings.skip_startup_ddl:
        await run_in_threadpool(init_db)
    try:
        yield
    finally:
        # 2. Коректно закриваємо singleton-пул підключень PostgreSQL
        await run_in_threadpool(close_db_pool)


def create_app() -> FastAPI:
    """Створити та сконфігурувати FastAPI-застосунок CORPUS TERRAE."""
    # 1. У production-режимі приховуємо Swagger/ReDoc/OpenAPI (M-06)
    is_prod = app_config.settings.app_env == "production"
    application = FastAPI(
        title="CORPUS TERRAE · Omnichannel Modular Backend",
        version="0.7.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    @application.middleware("http")
    async def attach_security_headers(request: Request, call_next):
        """Додати HTTP-заголовки безпеки й опційно залогувати тривалість API-запиту."""
        # 1. Заміряємо час обробки й пропускаємо запит далі до роутерів
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        # 2. Якщо увімкнено LOG_SQL=1 — друкуємо структурований HTTP-лог для API
        path = request.url.path
        if (
            app_config.settings.log_sql
            and path.startswith("/api/")
            and path != "/api/v1/health"
        ):
            http_logger.info(
                "[HTTP] %s %s -> %s (%.1fms)",
                request.method,
                path,
                response.status_code,
                elapsed_ms,
            )

        # 3. Встановлюємо захисні заголовки проти MIME-sniffing, clickjacking, XSS, MITM
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        csp_policy = _DOCS_CSP if path in _DOCS_PATHS else _DEFAULT_CSP
        response.headers.setdefault("Content-Security-Policy", csp_policy)
        if app_config.settings.app_env == "production":
            response.headers.setdefault("Strict-Transport-Security", _HSTS_VALUE)
        return response

    @application.exception_handler(StoreError)
    async def handle_store_error(_request: Request, exc: StoreError) -> JSONResponse:
        """Перетворити доменний виняток StoreError у чисту JSON-відповідь HTTP."""
        return JSONResponse(
            status_code=exc.status_code, content={"detail": exc.message}
        )

    # 2. Монтуємо статику вітрини та підключаємо всі модульні роутери
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    for router_obj in ALL_ROUTERS:
        application.include_router(router_obj)

    @application.get("/api/v1/health", tags=["system"])
    def health_route() -> JSONResponse:
        """Перевірити працездатність API та живе підключення до PostgreSQL."""
        # 1. Виконуємо легкий запит SELECT 1 до PostgreSQL
        try:
            if check_db_connection():
                return JSONResponse(
                    status_code=200,
                    content={"status": "ok", "db": "connected"},
                )
        except (psycopg.Error, OSError, TimeoutError, RuntimeError):
            pass

        # 2. Якщо база недоступна — повертаємо 503 Service Unavailable
        return JSONResponse(
            status_code=503,
            content={"status": "error", "db": "disconnected"},
        )

    @application.get("/")
    def store_app() -> FileResponse:
        """Віддати головну вітрину інтернет-магазину CORPUS TERRAE."""
        return FileResponse(STATIC_DIR / "index.html")

    return application


app = create_app()
