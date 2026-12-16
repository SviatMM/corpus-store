"""Точка входу FastAPI-застосунку CORPUS TERRAE (модульний моноліт)."""

import logging
import mimetypes
import os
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
from core.logging_setup import configure_store_logging, install_health_check_filter
from core.request_context import (
    get_sql_metrics,
    reset_request_context,
    sanitize_request_id,
    set_request_context,
)
from db.connection import check_db_connection, close_db_pool
from db.seed import init_db
from routers import ALL_ROUTERS
from schemas.responses import HealthResponse, PublicConfigResponse

# Явно реєструємо сучасні веб-формати зображень для slim Linux-контейнерів (nosniff)
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")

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

configure_store_logging(log_format=app_config.settings.log_format)


def _compute_static_asset_version() -> str:
    """Обчислити мітку версії зображень за останнім mtime на диску (cache-busting)."""
    images_dir = STATIC_DIR / "assets" / "images"
    latest_sec = 0
    try:
        with os.scandir(images_dir) as entries:
            for entry in entries:
                if entry.is_file() and entry.name.endswith(".webp"):
                    mtime_sec = int(entry.stat().st_mtime)
                    if mtime_sec > latest_sec:
                        latest_sec = mtime_sec
    except OSError:
        return "0"
    return str(latest_sec)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Підготувати PostgreSQL у threadpool при старті й закрити пул при зупинці."""
    # 1. Підключаємо фільтр /api/v1/health до uvicorn.access і запускаємо init_db
    install_health_check_filter()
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
        """Прокинути X-Request-ID, додати заголовки безпеки й залогувати HTTP-запит."""
        # 1. Валідуємо або генеруємо X-Request-ID і фіксуємо ContextVar запиту
        req_id = sanitize_request_id(request.headers.get("X-Request-ID"))
        client_ip = request.client.host if request.client else None
        path = request.url.path
        ctx_tokens = set_request_context(
            req_id,
            client_ip,
            is_health=(path == "/api/v1/health"),
        )
        started = time.perf_counter()
        try:
            response = await call_next(request)
            sql_count, sql_total_ms = get_sql_metrics()
        finally:
            reset_request_context(ctx_tokens)
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        # 2. Логуємо структурований HTTP-запит із SQL-метриками (без /health 200)
        is_ok_health = path == "/api/v1/health" and response.status_code == 200
        if (
            app_config.settings.log_http
            and path.startswith("/api/")
            and not is_ok_health
        ):
            http_logger.info(
                "[HTTP] [req=%s] %s %s -> %s (%.1fms | sql=%d | %.1fms)",
                req_id,
                request.method,
                path,
                response.status_code,
                elapsed_ms,
                sql_count,
                sql_total_ms,
                extra={
                    "request_id": req_id,
                    "method": request.method,
                    "path": path,
                    "status_code": response.status_code,
                    "elapsed_ms": round(elapsed_ms, 2),
                    "sql_count": sql_count,
                    "sql_total_ms": round(sql_total_ms, 2),
                },
            )

        # 3. Встановлюємо X-Request-ID та захисні заголовки проти XSS/clickjacking/MITM
        response.headers["X-Request-ID"] = req_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        csp_policy = _DOCS_CSP if path in _DOCS_PATHS else _DEFAULT_CSP
        response.headers.setdefault("Content-Security-Policy", csp_policy)
        if app_config.settings.app_env == "production":
            response.headers.setdefault("Strict-Transport-Security", _HSTS_VALUE)
        elif path == "/" or path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-cache")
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

    @application.get(
        "/api/v1/health",
        tags=["system"],
        response_model=HealthResponse,
    )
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

    @application.get(
        "/api/v1/config",
        tags=["system"],
        response_model=PublicConfigResponse,
    )
    def public_config_route() -> dict[str, str]:
        """Повернути публічні URL-адреси сервісів та версію статичних медіа."""
        return {
            "bank_public_url": app_config.settings.bank_public_url,
            "crm_public_url": app_config.settings.crm_public_url,
            "store_public_url": app_config.settings.store_public_url,
            "asset_version": _compute_static_asset_version(),
        }

    @application.get("/")
    def store_app() -> FileResponse:
        """Віддати головну вітрину інтернет-магазину CORPUS TERRAE."""
        return FileResponse(STATIC_DIR / "index.html")

    return application


app = create_app()
