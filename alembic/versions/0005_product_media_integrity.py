"""Product media integrity: unique packshots, visibility flags & look lineage.

Revision ID: 0005_product_media_integrity
Revises: 0004_consolidate_lot001_sutura
Create Date: 2026-12-12 07:10:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_product_media_integrity"
down_revision: str | Sequence[str] | None = "0004_consolidate_lot001_sutura"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Додати видимість речей у луках, родовід on-model фото та виправити URL."""
    op.execute(
        r"""
        -- 1. Додаємо колонку видимості товару в луках і родовід on-model фото
        ALTER TABLE model_look_items
            ADD COLUMN IF NOT EXISTS is_visible_on_photo BOOLEAN NOT NULL DEFAULT TRUE;

        ALTER TABLE product_images
            ADD COLUMN IF NOT EXISTS source_model_look_id BIGINT
                REFERENCES model_looks(id) ON DELETE SET NULL;

        ALTER TABLE product_images
            DROP CONSTRAINT IF EXISTS chk_product_images_studio_no_look,
            ADD CONSTRAINT chk_product_images_studio_no_look CHECK (
                image_role <> 'product_studio' OR source_model_look_id IS NULL
            );

        CREATE INDEX IF NOT EXISTS idx_product_images_source_look
            ON product_images (source_model_look_id)
            WHERE source_model_look_id IS NOT NULL;

        DO $$
        DECLARE
            rec RECORD;
        BEGIN
            -- 2. Відновлюємо точні унікальні прозорі ct-*.webp для 13 товарів
            FOR rec IN
                SELECT slug, '/static/assets/images/' || fname AS canonical_url
                FROM (VALUES
                    ('light-tech-mesh-top', 'ct-light-tech-mesh.webp'),
                    ('trail-crew-socks', 'ct-trail-crew-socks.webp'),
                    ('summit-merino-socks', 'ct-summit-merino-socks.webp'),
                    ('trail-tactile-gloves', 'ct-trail-tactile-gloves.webp'),
                    ('solum-trail-low', 'ct-solum-trail-low.webp'),
                    ('ridge-ribbed-beanie', 'ct-ridge-beanie.webp'),
                    ('talus-3l-mittens', 'ct-talus-3l-mittens.webp'),
                    ('glacier-vibram-boots', 'ct-glacier-vibram.webp'),
                    ('vertex-alpine-helmet', 'ct-vertex-alpine.webp'),
                    ('sutura-frost-goggles', 'ct-sutura-frost-goggles.webp'),
                    ('ridge-28l-ski-pack', 'ct-ridge-28l-pack.webp'),
                    ('obsidian-storm-poncho', 'ct-obsidian-poncho.webp'),
                    ('feldspar-ripstop-shorts', 'ct-feldspar-shorts.webp')
                ) AS t(slug, fname)
            LOOP
                UPDATE product_images pi
                SET url = rec.canonical_url,
                    image_role = 'product_studio',
                    source_model_look_id = NULL,
                    media_asset_id = NULL
                FROM products p
                WHERE pi.product_id = p.id
                  AND p.slug = rec.slug
                  AND pi.url LIKE '/static/assets/images/ct-%'
                  AND pi.url <> rec.canonical_url;
            END LOOP;

            -- Прибираємо можливий дубль старого штани-фото у feldspar-ripstop-shorts
            DELETE FROM product_images pi
            USING products p
            WHERE pi.product_id = p.id
              AND p.slug = 'feldspar-ripstop-shorts'
              AND pi.url = '/static/assets/images/ct-nightwalk-pants.webp';

            -- 3. Проставляємо коректну роль, модель і родовід для всіх mlook-*.webp
            UPDATE product_images pi
            SET image_role = 'product_on_model',
                is_primary = FALSE,
                source_model_look_id = ml.id,
                model_id = COALESCE(pi.model_id, ml.model_id),
                media_asset_id = COALESCE(pi.media_asset_id, ml.full_look_asset_id)
            FROM model_looks ml
            JOIN media_assets ma ON ma.id = ml.full_look_asset_id
            WHERE pi.url = ma.url
              AND ma.url LIKE '/static/assets/images/mlook-%';

            -- 4. Позначаємо приховані або невідповідні речі в model_look_items
            -- 4a. Студійні mlook-* (рюкзак за спиною, інший тип рукавиць/взуття)
            FOR rec IN
                SELECT * FROM (VALUES
                    ('LOOK-STUDIO-SVIATOSLAV-TERRONI', 'radix-35l-pack'),
                    ('LOOK-STUDIO-SVIATOSLAV-FREERIDE', 'ridge-28l-ski-pack'),
                    ('LOOK-STUDIO-SVIATOSLAV-FREERIDE', 'talus-3l-mittens'),
                    ('LOOK-STUDIO-SVIATOSLAV-FREERIDE', 'glacier-vibram-boots'),
                    -- 4b. Сховані внутрішні шари й рюкзаки на subject-01..03
                    ('LOOK-EQUUS-01', 'light-tech-mesh-top'),
                    ('LOOK-EQUUS-01', 'trail-crew-socks'),
                    ('LOOK-CAMP-02', 'merino-core-260-top'),
                    ('LOOK-CAMP-02', 'merino-core-260-legging'),
                    ('LOOK-CAMP-02', 'summit-merino-socks'),
                    ('LOOK-CAMP-02', 'polartec-pyro-fleece'),
                    ('LOOK-CAMP-02', 'couloir-3l-pro-shell'),
                    ('LOOK-COULOIR-03', 'merino-core-260-top'),
                    ('LOOK-COULOIR-03', 'merino-core-260-legging'),
                    ('LOOK-COULOIR-03', 'summit-merino-socks'),
                    ('LOOK-COULOIR-03', 'polartec-pyro-fleece'),
                    ('LOOK-COULOIR-03', 'ridge-28l-ski-pack')
                ) AS h(look_code, product_slug)
            LOOP
                UPDATE model_look_items mli
                SET is_visible_on_photo = FALSE
                FROM model_looks ml, products p
                WHERE mli.model_look_id = ml.id
                  AND mli.product_id = p.id
                  AND ml.code = rec.look_code
                  AND p.slug = rec.product_slug;
            END LOOP;

            -- 5. Видаляємо з product_images усі on-model фото, де товар прихований
            DELETE FROM product_images pi
            USING model_look_items mli
            WHERE pi.image_role = 'product_on_model'
              AND pi.source_model_look_id = mli.model_look_id
              AND pi.product_id = mli.product_id
              AND mli.is_visible_on_photo = FALSE;
        END $$;
        """
    )


def downgrade() -> None:
    """Зворотне видалення перевірок цілісності медіа заблоковано."""
    raise NotImplementedError(
        "Downgrade 0005_product_media_integrity заблоковано для збереження даних."
    )
