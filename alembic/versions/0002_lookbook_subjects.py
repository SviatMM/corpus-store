"""Неруйнівне додавання lookbook_subjects та lookbook_subject_items (LOT 005).

Revision ID: 0002_lookbook_subjects
Revises: 0001_baseline
Create Date: 2026-12-10 16:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_lookbook_subjects"
down_revision: str | Sequence[str] | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UPGRADE_SQL = """
-- 1. Створюємо таблицю інтерактивних персонажів на сценах Lookbook
CREATE TABLE IF NOT EXISTS lookbook_subjects (
    id BIGSERIAL PRIMARY KEY,
    lookbook_id BIGINT NOT NULL REFERENCES lookbooks(id) ON DELETE CASCADE,
    code TEXT NOT NULL
        CONSTRAINT chk_lookbook_subjects_code CHECK (
            btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 40
        ),
    title TEXT NOT NULL
        CONSTRAINT chk_lookbook_subjects_title CHECK (
            btrim(title) <> '' AND char_length(title) <= 160
        ),
    portrait_image_url TEXT NOT NULL
        CONSTRAINT chk_lookbook_subjects_portrait_url CHECK (
            char_length(portrait_image_url) BETWEEN 1 AND 500
            AND (
                portrait_image_url LIKE '/static/%'
                OR portrait_image_url LIKE 'https://%'
            )
        ),
    hotspot_x NUMERIC(5, 2) NOT NULL
        CONSTRAINT chk_lookbook_subjects_hotspot_x CHECK (hotspot_x BETWEEN 0 AND 100),
    hotspot_y NUMERIC(5, 2) NOT NULL
        CONSTRAINT chk_lookbook_subjects_hotspot_y CHECK (hotspot_y BETWEEN 0 AND 100),
    zoom_scale NUMERIC(3, 2) NOT NULL DEFAULT 1.25
        CONSTRAINT chk_lookbook_subjects_zoom_scale CHECK (
            zoom_scale BETWEEN 1.00 AND 3.00
        ),
    sort_order INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_lookbook_subjects_sort_order CHECK (sort_order >= 0),
    UNIQUE (lookbook_id, code)
);

-- 2. Створюємо таблицю пошарової прив'язки товарів до персонажа Lookbook
CREATE TABLE IF NOT EXISTS lookbook_subject_items (
    id BIGSERIAL PRIMARY KEY,
    subject_id BIGINT NOT NULL REFERENCES lookbook_subjects(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    layer_group TEXT NOT NULL
        CONSTRAINT chk_lookbook_subject_items_layer_group CHECK (
            layer_group IN (
                'base',
                'mid',
                'shell',
                'insulation',
                'footwear',
                'accessories'
            )
        ),
    layer_order INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_lookbook_subject_items_layer_order CHECK (layer_order >= 0),
    layer_note TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_lookbook_subject_items_layer_note CHECK (
            char_length(layer_note) <= 240
        ),
    UNIQUE (subject_id, product_id)
);

-- 3. Створюємо індекси для пакетних вибірок без N+1
CREATE INDEX IF NOT EXISTS idx_lookbook_subjects_lookbook_sort
    ON lookbook_subjects (lookbook_id, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_lookbook_subject_items_subject_order
    ON lookbook_subject_items (subject_id, layer_order, id);
CREATE INDEX IF NOT EXISTS idx_lookbook_subject_items_product
    ON lookbook_subject_items (product_id);

-- 4. Надаємо права least-privilege ролям corpus_app та corpus_readonly (якщо існують)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corpus_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON TABLE lookbook_subjects, lookbook_subject_items TO corpus_app;
        GRANT USAGE, SELECT
            ON SEQUENCE lookbook_subjects_id_seq, lookbook_subject_items_id_seq
            TO corpus_app;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corpus_readonly') THEN
        GRANT SELECT ON TABLE lookbook_subjects, lookbook_subject_items
            TO corpus_readonly;
    END IF;
END
$$;
"""


def upgrade() -> None:
    """Неруйнівно створити таблиці lookbook_subjects, lookbook_subject_items і права."""
    # 1. Виконуємо ідемпотентний DDL у межах поточної транзакції Alembic
    bind = op.get_bind()
    raw_conn = bind.connection.dbapi_connection
    if raw_conn is None:
        raise RuntimeError(
            "Відсутнє активне DBAPI-з'єднання для виконання міграції 0002"
        )
    with raw_conn.cursor() as cur:
        cur.execute(_UPGRADE_SQL)


def downgrade() -> None:
    """Відкотити таблиці lookbook_subject_items та lookbook_subjects."""
    # 1. Видаляємо дочірню та батьківську таблиці пошарового Lookbook
    op.execute("DROP TABLE IF EXISTS lookbook_subject_items")
    op.execute("DROP TABLE IF EXISTS lookbook_subjects")
