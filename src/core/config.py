"""Налаштування додатку CORPUS TERRAE із змінних середовища."""

import os
from dataclasses import dataclass

DEV_DEFAULT_JWT_SECRET = "corpus-terrae-dev-secret-change-in-prod-32b"
DEV_DEFAULT_BANK_MERCHANT_KEY = "cb_live_corpus_terrae_merchant_key_2026"
DEV_DEFAULT_BANK_WEBHOOK_SECRET = "cb_whsec_corpus_terrae_hmac_secret_2026"
DEV_DEFAULT_CRM_SERVICE_KEY = "cc_live_corpus_terrae_crm_key_2026"
DEV_DEFAULT_CRM_WEBHOOK_SECRET = "cc_whsec_corpus_terrae_crm_hmac_2026"


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    """Перетворити рядкову змінну середовища у булеве значення."""
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True, slots=True)
class Settings:
    """Конфігурація БД, оточення, доставки Нової Пошти й JWT-авторизації."""

    database_url: str
    app_env: str
    skip_startup_ddl: bool
    log_sql: bool
    novaposhta_api_key: str
    jwt_secret: str
    jwt_ttl_seconds: int
    refresh_ttl_seconds: int
    bank_api_url: str
    bank_public_url: str
    bank_merchant_key: str
    bank_webhook_secret: str
    crm_api_url: str
    crm_public_url: str
    crm_service_key: str
    crm_webhook_secret: str
    store_public_url: str
    log_http: bool = True
    log_format: str = "pretty"
    cron_secret: str = ""


def load_settings() -> Settings:
    """Зчитати конфігурацію додатку із змінних середовища з безпечними дефолтами."""
    # 1. Завантажуємо параметри оточення, БД, інтеграцій і криптографії
    database_url = os.getenv("DATABASE_URL", "dbname=store_db")
    app_env = os.getenv("APP_ENV", "development").strip().lower() or "development"
    skip_startup_ddl = _parse_bool(
        os.getenv("SKIP_STARTUP_DDL"),
        default=(os.getenv("VERCEL", "").strip() == "1"),
    )
    log_sql = _parse_bool(os.getenv("LOG_SQL", "0"))
    log_http = _parse_bool(os.getenv("LOG_HTTP", "1"), default=True)
    log_format = os.getenv("LOG_FORMAT", "pretty").strip().lower() or "pretty"
    cron_secret = os.getenv("CRON_SECRET", "").strip()
    novaposhta_api_key = os.getenv("NOVAPOSHTA_API_KEY", "").strip()
    jwt_secret = os.getenv("JWT_SECRET", DEV_DEFAULT_JWT_SECRET)
    jwt_ttl_seconds = int(os.getenv("JWT_TTL_SECONDS", "1800"))
    refresh_ttl_seconds = int(os.getenv("REFRESH_TTL_SECONDS", str(60 * 60 * 24 * 14)))
    bank_api_url = os.getenv("BANK_API_URL", "http://127.0.0.1:8101").rstrip("/")
    bank_public_url = os.getenv("BANK_PUBLIC_URL", "http://127.0.0.1:8101").rstrip("/")
    bank_merchant_key = os.getenv("BANK_MERCHANT_KEY", DEV_DEFAULT_BANK_MERCHANT_KEY)
    bank_webhook_secret = os.getenv(
        "BANK_WEBHOOK_SECRET", DEV_DEFAULT_BANK_WEBHOOK_SECRET
    )
    crm_api_url = os.getenv("CRM_API_URL", "http://127.0.0.1:8102").rstrip("/")
    crm_public_url = os.getenv("CRM_PUBLIC_URL", "http://127.0.0.1:8102").rstrip("/")
    crm_service_key = os.getenv("CRM_SERVICE_KEY", DEV_DEFAULT_CRM_SERVICE_KEY)
    crm_webhook_secret = os.getenv("CRM_WEBHOOK_SECRET", DEV_DEFAULT_CRM_WEBHOOK_SECRET)
    store_public_url = os.getenv("STORE_PUBLIC_URL", "http://127.0.0.1:8000").rstrip(
        "/"
    )

    # 2. У production-режимі блокуємо старт із дефолтними або слабкими секретами
    if app_env == "production":
        if jwt_secret == DEV_DEFAULT_JWT_SECRET or len(jwt_secret.strip()) < 32:
            raise RuntimeError(
                "У production-середовищі обов'язково задайте надійний "
                "JWT_SECRET (мінімум 32 символи)"
            )
        if (
            bank_merchant_key == DEV_DEFAULT_BANK_MERCHANT_KEY
            or len(bank_merchant_key.strip()) < 16
        ):
            raise RuntimeError(
                "У production-середовищі обов'язково задайте надійний "
                "BANK_MERCHANT_KEY (мінімум 16 символів)"
            )
        if (
            bank_webhook_secret == DEV_DEFAULT_BANK_WEBHOOK_SECRET
            or len(bank_webhook_secret.strip()) < 16
        ):
            raise RuntimeError(
                "У production-середовищі обов'язково задайте надійний "
                "BANK_WEBHOOK_SECRET (мінімум 16 символів)"
            )
        if (
            crm_service_key == DEV_DEFAULT_CRM_SERVICE_KEY
            or len(crm_service_key.strip()) < 16
        ):
            raise RuntimeError(
                "У production-середовищі обов'язково задайте надійний "
                "CRM_SERVICE_KEY (мінімум 16 символів)"
            )
        if (
            crm_webhook_secret == DEV_DEFAULT_CRM_WEBHOOK_SECRET
            or len(crm_webhook_secret.strip()) < 16
        ):
            raise RuntimeError(
                "У production-середовищі обов'язково задайте надійний "
                "CRM_WEBHOOK_SECRET (мінімум 16 символів)"
            )

    # 3. Повертаємо незмінний об'єкт налаштувань
    return Settings(
        database_url=database_url,
        app_env=app_env,
        skip_startup_ddl=skip_startup_ddl,
        log_sql=log_sql,
        novaposhta_api_key=novaposhta_api_key,
        jwt_secret=jwt_secret,
        jwt_ttl_seconds=jwt_ttl_seconds,
        refresh_ttl_seconds=refresh_ttl_seconds,
        bank_api_url=bank_api_url,
        bank_public_url=bank_public_url,
        bank_merchant_key=bank_merchant_key,
        bank_webhook_secret=bank_webhook_secret,
        crm_api_url=crm_api_url,
        crm_public_url=crm_public_url,
        crm_service_key=crm_service_key,
        crm_webhook_secret=crm_webhook_secret,
        store_public_url=store_public_url,
        log_http=log_http,
        log_format=log_format,
        cron_secret=cron_secret,
    )


settings = load_settings()
