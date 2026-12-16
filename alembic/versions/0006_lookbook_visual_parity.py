"""Lookbook visual parity: keep only visibly worn garments in look-01..look-06.

Revision ID: 0006_lookbook_visual_parity
Revises: 0005_product_media_integrity
Create Date: 2026-12-12 07:35:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006_lookbook_visual_parity"
down_revision: str | Sequence[str] | None = "0005_product_media_integrity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Лишити в look-01..look-06 лише реально видимі на фото товари."""
    op.execute(
        r"""
        DO $$
        DECLARE
            rec RECORD;
        BEGIN
            -- 1. Прибираємо невідповідні та невидимі шари з lookbook_products
            FOR rec IN
                SELECT * FROM (VALUES
                    ('look-03', 'stratum-rib-hood'),
                    ('look-04', 'light-tech-mesh-top'),
                    ('look-04', 'trail-crew-socks'),
                    ('look-05', 'merino-core-260-top'),
                    ('look-05', 'merino-core-260-legging'),
                    ('look-05', 'summit-merino-socks'),
                    ('look-05', 'polartec-pyro-fleece'),
                    ('look-05', 'couloir-3l-pro-shell'),
                    ('look-06', 'merino-core-260-top'),
                    ('look-06', 'merino-core-260-legging'),
                    ('look-06', 'summit-merino-socks'),
                    ('look-06', 'polartec-pyro-fleece')
                ) AS rm(lb_code, prod_slug)
            LOOP
                DELETE FROM lookbook_products lp
                USING lookbooks lb, products p
                WHERE lp.lookbook_id = lb.id
                  AND lp.product_id = p.id
                  AND lb.code = rec.lb_code
                  AND p.slug = rec.prod_slug;

                DELETE FROM lookbook_subject_items lsi
                USING lookbook_subjects ls, lookbooks lb, products p
                WHERE lsi.subject_id = ls.id
                  AND ls.lookbook_id = lb.id
                  AND lsi.product_id = p.id
                  AND lb.code = rec.lb_code
                  AND p.slug = rec.prod_slug;
            END LOOP;

            -- 2. Оновлюємо підзаголовок look-05 (без відсутньої Couloir 3L Pro)
            UPDATE lookbooks
            SET subtitle = 'Magma 800 Down · Bivouac Primaloft · Talus 3L Mittens'
            WHERE code = 'look-05';

            -- 3. Прибираємо відсутню зелену куртку з LOOK-CAMP-02 у model_look_items
            DELETE FROM model_look_items mli
            USING model_looks ml, products p
            WHERE mli.model_look_id = ml.id
              AND mli.product_id = p.id
              AND ml.code = 'LOOK-CAMP-02'
              AND p.slug = 'couloir-3l-pro-shell';

            -- 4. У LOOK-COULOIR-03 рюкзак Ridge 28L видно на фото (і з лижами на спині)
            UPDATE model_look_items mli
            SET is_visible_on_photo = TRUE
            FROM model_looks ml, products p
            WHERE mli.model_look_id = ml.id
              AND mli.product_id = p.id
              AND ml.code = 'LOOK-COULOIR-03'
              AND p.slug = 'ridge-28l-ski-pack';
        END $$;
        """
    )


def downgrade() -> None:
    """Зворотне видалення очищення lookbook-сцен заблоковано."""
    raise NotImplementedError(
        "Downgrade 0006_lookbook_visual_parity заблоковано для збереження даних."
    )
