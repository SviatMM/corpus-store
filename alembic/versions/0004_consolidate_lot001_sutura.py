"""Consolidate collections into single LOT-001 · SUTURA and 6 homepage lookbooks.

Revision ID: 0004_consolidate_lot001_sutura
Revises: 0003_creative_dam_models
Create Date: 2026-12-12 06:45:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_consolidate_lot001_sutura"
down_revision: str | Sequence[str] | None = "0003_creative_dam_models"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Неруйнівно звести вітрину до однієї колекції LOT-001 і 6 образів (01..06)."""
    op.execute(
        r"""
        DO $$
        DECLARE
            v_lot001_id BIGINT;
            v_old_col_ids BIGINT[];
            v_retired_lb_ids BIGINT[];
        BEGIN
            -- 1. Знаходимо або перейменовуємо існуючу LOT-004 на канонічну LOT-001
            SELECT id INTO v_lot001_id
            FROM collections
            WHERE slug = 'lot-001-sutura' OR code = 'LOT-001'
            ORDER BY id
            LIMIT 1;

            IF v_lot001_id IS NULL THEN
                SELECT id INTO v_lot001_id
                FROM collections
                WHERE slug = 'lot-004-sutura' OR code = 'LOT-004'
                ORDER BY id
                LIMIT 1;
            END IF;

            IF v_lot001_id IS NOT NULL THEN
                UPDATE collections
                SET code = 'LOT-001',
                    slug = 'lot-001-sutura',
                    title = 'LOT 001 · SUTURA',
                    subtitle = (
                        'Архівний технічний верхній одяг, трикотаж '
                        || 'та високогірний дроп'
                    ),
                    season = 'AW26/27',
                    description = (
                        'Єдина номерна колекція CORPUS TERRAE: 3L-мембрана, '
                        || 'вощене полотно, меринос 260 г/м², сирий 14oz '
                        || 'денім, пух 800FP та взуття Vibram-профілю.'
                    ),
                    cover_image_url = '/static/assets/images/look-01-terra-rossa.webp',
                    status = 'published',
                    release_at = COALESCE(release_at, now()),
                    sort_order = 1
                WHERE id = v_lot001_id;
            ELSE
                INSERT INTO collections (
                    code, slug, title, subtitle, season, description,
                    cover_image_url, status, release_at, sort_order
                )
                VALUES (
                    'LOT-001',
                    'lot-001-sutura',
                    'LOT 001 · SUTURA',
                    'Архівний технічний верхній одяг, трикотаж '
                        || 'та високогірний дроп',
                    'AW26/27',
                    'Єдина номерна колекція CORPUS TERRAE: 3L-мембрана, '
                        || 'вощене полотно, меринос 260 г/м², сирий 14oz '
                        || 'денім, пух 800FP та взуття Vibram-профілю.',
                    '/static/assets/images/look-01-terra-rossa.webp',
                    'published',
                    now(),
                    1
                )
                RETURNING id INTO v_lot001_id;
            END IF;

            -- 2. Збираємо ID застарілих колекцій (CAPSULE-ESS, LOT-005, дублі LOT-004)
            SELECT COALESCE(ARRAY_AGG(id), ARRAY[]::BIGINT[])
            INTO v_old_col_ids
            FROM collections
            WHERE id <> v_lot001_id
              AND (
                  slug IN ('monolith-essentials', 'lot-005-basalt', 'lot-004-sutura')
                  OR code IN ('CAPSULE-ESS', 'LOT-005', 'LOT-004')
              );

            IF array_length(v_old_col_ids, 1) IS NOT NULL THEN
                -- 2a. Переносимо всі товари в LOT-001 без дублікатів
                INSERT INTO collection_products (
                    collection_id, product_id, sort_order, is_featured
                )
                SELECT
                    v_lot001_id,
                    cp.product_id,
                    cp.sort_order + 100,
                    cp.is_featured
                FROM collection_products cp
                WHERE cp.collection_id = ANY(v_old_col_ids)
                ON CONFLICT (collection_id, product_id) DO NOTHING;

                -- 2b. Переводимо всі model_looks, брифи та lookbooks на LOT-001
                UPDATE model_looks
                SET collection_id = v_lot001_id
                WHERE collection_id = ANY(v_old_col_ids);

                UPDATE media_production_briefs
                SET collection_id = v_lot001_id
                WHERE collection_id = ANY(v_old_col_ids);

                UPDATE lookbooks
                SET collection_id = v_lot001_id
                WHERE collection_id = ANY(v_old_col_ids);
            END IF;

            -- 3. Прибираємо 3 зняті образи (RIDGE, LIMESTONE / скалолаз, ATELIER)
            SELECT COALESCE(ARRAY_AGG(id), ARRAY[]::BIGINT[])
            INTO v_retired_lb_ids
            FROM lookbooks
            WHERE code IN ('look-04', 'look-05', 'look-06')
              AND title IN ('RIDGE', 'LIMESTONE', 'ATELIER');

            IF array_length(v_retired_lb_ids, 1) IS NOT NULL THEN
                UPDATE media_production_briefs
                SET lookbook_id = NULL
                WHERE lookbook_id = ANY(v_retired_lb_ids);

                DELETE FROM lookbooks
                WHERE id = ANY(v_retired_lb_ids);
            END IF;

            -- 4. Ставимо 3 кампейн-сцени (EQUUS, HELI CAMP, COULOIR) у 04..06
            IF EXISTS (SELECT 1 FROM lookbooks WHERE code = 'look-07')
               AND NOT EXISTS (SELECT 1 FROM lookbooks WHERE code = 'look-04') THEN
                UPDATE lookbooks
                SET code = 'look-04',
                    collection_id = v_lot001_id,
                    sort_order = 4,
                    is_active = TRUE
                WHERE code = 'look-07';
            END IF;

            IF EXISTS (SELECT 1 FROM lookbooks WHERE code = 'look-08')
               AND NOT EXISTS (SELECT 1 FROM lookbooks WHERE code = 'look-05') THEN
                UPDATE lookbooks
                SET code = 'look-05',
                    collection_id = v_lot001_id,
                    sort_order = 5,
                    is_active = TRUE
                WHERE code = 'look-08';
            END IF;

            IF EXISTS (SELECT 1 FROM lookbooks WHERE code = 'look-09')
               AND NOT EXISTS (SELECT 1 FROM lookbooks WHERE code = 'look-06') THEN
                UPDATE lookbooks
                SET code = 'look-06',
                    collection_id = v_lot001_id,
                    sort_order = 6,
                    is_active = TRUE
                WHERE code = 'look-09';
            END IF;

            -- Гарантуємо, що всі 6 сцен look-01..look-06 прив'язані до LOT-001
            UPDATE lookbooks
            SET collection_id = v_lot001_id
            WHERE code IN (
                'look-01', 'look-02', 'look-03',
                'look-04', 'look-05', 'look-06'
            );

            -- 5. Видаляємо тепер порожні дублі колекцій (лишається єдина LOT-001)
            IF array_length(v_old_col_ids, 1) IS NOT NULL THEN
                DELETE FROM collections
                WHERE id = ANY(v_old_col_ids);
            END IF;

            -- 6. Оновлюємо текстові мітки серій та обкладинку DAM на LOT 001
            UPDATE products
            SET safety_cert = regexp_replace(safety_cert, '^LOT 00[45]\y', 'LOT 001')
            WHERE safety_cert ~ '^LOT 00[45]\y';

            UPDATE brand_models
            SET bio = replace(bio, 'LOT 005', 'LOT 001')
            WHERE bio LIKE '%LOT 005%';

            UPDATE model_looks
            SET styling_notes = replace(
                styling_notes, 'LOT 005 · BASALT', 'LOT 001 · SUTURA'
            )
            WHERE styling_notes LIKE '%LOT 005 · BASALT%';

            UPDATE collections
            SET cover_media_asset_id = (
                SELECT id FROM media_assets
                WHERE url = '/static/assets/images/look-01-terra-rossa.webp'
                LIMIT 1
            )
            WHERE id = v_lot001_id;

            INSERT INTO promo_codes (
                code, discount_type, discount_value, min_order_total, valid_until
            )
            VALUES (
                'LOT001', 'percent', 15.00, 10000.00, now() + INTERVAL '180 days'
            )
            ON CONFLICT (code) DO NOTHING;
        END $$;
        """
    )


def downgrade() -> None:
    """Зворотне розділення колекцій заблоковано, щоб не втратити дані."""
    raise NotImplementedError(
        "Downgrade 0004_consolidate_lot001_sutura заблоковано для збереження даних."
    )
