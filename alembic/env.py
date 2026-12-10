"""Оточення Alembic для CORPUS STORE (підтримка DATABASE_URL та psycopg3)."""

import os
import shlex
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import URL

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = None


def resolve_sqlalchemy_url(raw_url: str | None = None) -> str | URL:
    """Перетворити DATABASE_URL (URI або libpq conninfo) у URL для psycopg3."""
    # 1. Беремо значення з параметра або змінної середовища DATABASE_URL
    source = (
        raw_url if raw_url is not None else os.getenv("DATABASE_URL", "dbname=store_db")
    ).strip()
    if not source:
        return "postgresql+psycopg:///store_db"

    # 2. Конвертуємо стандартні PostgreSQL URI до діалекту postgresql+psycopg
    if source.startswith("postgresql+psycopg://"):
        return source
    if source.startswith("postgresql://"):
        return "postgresql+psycopg://" + source.removeprefix("postgresql://")
    if source.startswith("postgres://"):
        return "postgresql+psycopg://" + source.removeprefix("postgres://")

    # 3. Розбираємо libpq-рядок на кшталт "dbname=store_db" у SQLAlchemy URL
    if "://" not in source:
        kv: dict[str, str] = {}
        for token in shlex.split(source):
            if "=" in token:
                key, val = token.split("=", 1)
                kv[key.strip().lower()] = val.strip()
        dbname = kv.get("dbname") or kv.get("database") or "store_db"
        raw_port = kv.get("port")
        port = int(raw_port) if raw_port and raw_port.isdigit() else None
        query = {"host": kv["host"]} if kv.get("host", "").startswith("/") else {}
        host = None if query else kv.get("host")
        return URL.create(
            drivername="postgresql+psycopg",
            username=kv.get("user"),
            password=kv.get("password"),
            host=host,
            port=port,
            database=dbname,
            query=query,
        )

    return source


def run_migrations_offline() -> None:
    """Виконати міграції в offline-режимі без відкриття живого підключення."""
    # 1. Конфігуруємо контекст Alembic за нормалізованим URL БД
    url = resolve_sqlalchemy_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Виконати міграції в online-режимі через psycopg3 та NullPool."""
    # 1. Створюємо одноразовий рушій SQLAlchemy без кешування з'єднань
    connectable = create_engine(
        resolve_sqlalchemy_url(),
        poolclass=pool.NullPool,
    )

    # 2. Запускаємо ревізії Alembic у межах транзакції PostgreSQL
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
