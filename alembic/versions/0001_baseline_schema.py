"""Baseline-схема store_db (29 таблиць, 36 індексів, неруйнівний DDL).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-10 06:00:00
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0001_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA_SQL_PATH = Path(__file__).resolve().parents[2] / "src" / "db" / "schema.sql"


def upgrade() -> None:
    """Ідемпотентно застосувати базову схему store_db із src/db/schema.sql."""
    # 1. Зчитуємо канонічний DDL (усі CREATE TABLE / INDEX IF NOT EXISTS)
    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")

    # 2. Виконуємо скрипт через базове з'єднання psycopg3 у поточній транзакції
    bind = op.get_bind()
    raw_conn = bind.connection.dbapi_connection
    if raw_conn is None:
        raise RuntimeError("Відсутнє активне DBAPI-з'єднання для виконання schema.sql")
    with raw_conn.cursor() as cur:
        cur.execute(schema_sql)


def downgrade() -> None:
    """Заборонити руйнівний відкат baseline-схеми для збереження реальних даних."""
    raise NotImplementedError(
        "Baseline-міграція store_db (0001_baseline) є неруйнівною — відкат заборонено."
    )
