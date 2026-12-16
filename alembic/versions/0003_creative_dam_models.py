"""Неруйнівне додавання Домену 2B: Creative Studio, DAM, Картки Моделей та AI-шаблони.

Revision ID: 0003_creative_dam_models
Revises: 0002_lookbook_subjects
Create Date: 2026-12-11 12:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_creative_dam_models"
down_revision: str | Sequence[str] | None = "0002_lookbook_subjects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UPGRADE_SQL = """
-- 1. Розширюємо RBAC-ролі на 6 ролей (+ creative_producer та model)
ALTER TABLE roles DROP CONSTRAINT IF EXISTS chk_roles_code;
ALTER TABLE roles
    ADD CONSTRAINT chk_roles_code CHECK (
        code IN (
            'customer',
            'model',
            'manager',
            'merchandiser',
            'creative_producer',
            'admin'
        )
    );

INSERT INTO roles (code, title, is_staff, description)
VALUES
    (
        'model',
        'Модель бренду',
        FALSE,
        'Кабінет таланту: власна картка моделі, референси та фулл-луки'
    ),
    (
        'creative_producer',
        'Креативний продюсер',
        TRUE,
        'Веде картки моделей, референси, DAM-медіа, фулл-луки, шаблони й ТЗ генерації'
    )
ON CONFLICT (code) DO NOTHING;

ALTER TABLE users DROP CONSTRAINT IF EXISTS chk_users_role;
ALTER TABLE users
    ADD CONSTRAINT chk_users_role CHECK (
        role IN (
            'customer',
            'model',
            'manager',
            'merchandiser',
            'creative_producer',
            'admin'
        )
    );

-- 2. Створюємо 8 таблиць Домену 2B (Creative Studio, DAM, Картки Моделей, AI-конвеєр)
CREATE TABLE IF NOT EXISTS media_templates (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_media_templates_code CHECK (
            code ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(code) BETWEEN 2 AND 64
        ),
    title TEXT NOT NULL
        CONSTRAINT chk_media_templates_title CHECK (
            btrim(title) <> '' AND char_length(title) <= 160
        ),
    target_asset_kind TEXT NOT NULL
        CONSTRAINT chk_media_templates_kind CHECK (
            target_asset_kind IN (
                'product_studio',
                'product_detail',
                'product_on_model',
                'editorial_scene',
                'model_full_look',
                'model_reference',
                'brand_reference',
                'video_loop'
            )
        ),
    generator_tool TEXT NOT NULL
        CONSTRAINT chk_media_templates_tool CHECK (
            generator_tool IN (
                'google_flow_nano_banana_3',
                'google_flow_omni_1_2_flash',
                'google_flow_veo_3_1_lite',
                'manual_studio',
                'external_ai'
            )
        ),
    aspect_ratio TEXT NOT NULL DEFAULT '3:4'
        CONSTRAINT chk_media_templates_aspect CHECK (
            aspect_ratio IN ('3:4', '4:3', '4:5', '1:1', '16:9', '9:16', '2:3')
        ),
    target_resolution TEXT NOT NULL DEFAULT '2K'
        CONSTRAINT chk_media_templates_res CHECK (
            btrim(target_resolution) <> '' AND char_length(target_resolution) <= 32
        ),
    output_format TEXT NOT NULL DEFAULT 'webp'
        CONSTRAINT chk_media_templates_fmt CHECK (
            output_format IN ('webp', 'mp4', 'png', 'jpg')
        ),
    output_dir TEXT NOT NULL DEFAULT '/static/assets/media/products'
        CONSTRAINT chk_media_templates_dir CHECK (
            char_length(output_dir) BETWEEN 8 AND 200
            AND (
                output_dir LIKE '/static/%'
                OR output_dir LIKE 'private://creative/%'
            )
            AND position('..' IN output_dir) = 0
        ),
    filename_pattern TEXT NOT NULL
        CONSTRAINT chk_media_templates_pattern CHECK (
            btrim(filename_pattern) <> '' AND char_length(filename_pattern) <= 160
        )
        CONSTRAINT chk_media_templates_pattern_safe CHECK (
            position('/' IN filename_pattern) = 0
            AND position(chr(92) IN filename_pattern) = 0
            AND position('..' IN filename_pattern) = 0
        ),
    required_ingredients_json JSONB NOT NULL DEFAULT '[]'::jsonb
        CONSTRAINT chk_media_templates_req_ing CHECK (
            jsonb_typeof(required_ingredients_json) = 'array'
        ),
    prompt_template TEXT NOT NULL
        CONSTRAINT chk_media_templates_prompt CHECK (
            btrim(prompt_template) <> '' AND char_length(prompt_template) <= 4000
        ),
    negative_prompt TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_media_templates_neg CHECK (char_length(negative_prompt) <= 1500),
    quality_checklist_json JSONB NOT NULL DEFAULT '[]'::jsonb
        CONSTRAINT chk_media_templates_checklist CHECK (
            jsonb_typeof(quality_checklist_json) = 'array'
        ),
    version INTEGER NOT NULL DEFAULT 1
        CONSTRAINT chk_media_templates_version CHECK (version >= 1),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS media_assets (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_media_assets_code CHECK (
            btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 80
        ),
    asset_kind TEXT NOT NULL
        CONSTRAINT chk_media_assets_kind CHECK (
            asset_kind IN (
                'product_studio',
                'product_detail',
                'product_on_model',
                'editorial_scene',
                'model_full_look',
                'model_reference',
                'brand_reference',
                'video_loop'
            )
        ),
    media_type TEXT NOT NULL DEFAULT 'image'
        CONSTRAINT chk_media_assets_media_type CHECK (
            media_type IN ('image', 'video')
        ),
    url TEXT UNIQUE NOT NULL
        CONSTRAINT chk_media_assets_url CHECK (
            char_length(url) BETWEEN 1 AND 500
            AND (
                url LIKE '/static/%'
                OR url LIKE 'private://creative/%'
                OR url LIKE 'https://%'
            )
            AND position('..' IN url) = 0
        ),
    mime_type TEXT NOT NULL DEFAULT 'image/webp'
        CONSTRAINT chk_media_assets_mime CHECK (
            mime_type IN (
                'image/webp',
                'image/png',
                'image/jpeg',
                'image/svg+xml',
                'video/mp4',
                'video/webm'
            )
        ),
    width_px INTEGER
        CONSTRAINT chk_media_assets_width CHECK (
            width_px IS NULL OR (width_px > 0 AND width_px <= 16384)
        ),
    height_px INTEGER
        CONSTRAINT chk_media_assets_height CHECK (
            height_px IS NULL OR (height_px > 0 AND height_px <= 16384)
        ),
    duration_sec NUMERIC(6, 2)
        CONSTRAINT chk_media_assets_duration CHECK (
            duration_sec IS NULL OR (duration_sec > 0 AND duration_sec <= 600)
        ),
    size_bytes BIGINT
        CONSTRAINT chk_media_assets_size CHECK (
            size_bytes IS NULL OR size_bytes >= 0
        ),
    aspect_ratio TEXT
        CONSTRAINT chk_media_assets_aspect CHECK (
            aspect_ratio IS NULL
            OR aspect_ratio IN (
                '3:4', '4:3', '4:5', '1:1', '16:9', '9:16', '2:3', 'custom'
            )
        ),
    alt_text TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_media_assets_alt CHECK (char_length(alt_text) <= 300),
    source_type TEXT NOT NULL DEFAULT 'manual_upload'
        CONSTRAINT chk_media_assets_source CHECK (
            source_type IN (
                'manual_upload',
                'ai_generated',
                'photoshoot',
                'brand_static'
            )
        ),
    generator_tool TEXT
        CONSTRAINT chk_media_assets_tool CHECK (
            generator_tool IS NULL
            OR generator_tool IN (
                'google_flow_nano_banana_3',
                'google_flow_omni_1_2_flash',
                'google_flow_veo_3_1_lite',
                'manual_studio',
                'external_ai'
            )
        ),
    template_id BIGINT REFERENCES media_templates(id) ON DELETE SET NULL,
    prompt_used TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_media_assets_prompt CHECK (char_length(prompt_used) <= 4000),
    status TEXT NOT NULL DEFAULT 'draft'
        CONSTRAINT chk_media_assets_status CHECK (
            status IN ('draft', 'ready', 'published', 'archived')
        ),
    is_public BOOLEAN NOT NULL DEFAULT TRUE,
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    approved_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_media_assets_type_mime CHECK (
        (media_type = 'image' AND mime_type LIKE 'image/%')
        OR (media_type = 'video' AND mime_type LIKE 'video/%')
    ),
    CONSTRAINT chk_media_assets_private_not_public CHECK (
        url NOT LIKE 'private://%' OR is_public = FALSE
    )
);

CREATE TABLE IF NOT EXISTS media_asset_sources (
    id BIGSERIAL PRIMARY KEY,
    target_asset_id BIGINT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
    source_asset_id BIGINT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
    relation_role TEXT NOT NULL
        CONSTRAINT chk_media_sources_role CHECK (
            relation_role IN (
                'reference_model',
                'reference_product',
                'reference_brand',
                'reference_style',
                'base_full_look',
                'base_scene_frame'
            )
        ),
    notes TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_media_sources_notes CHECK (char_length(notes) <= 240),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_media_sources_not_self CHECK (target_asset_id <> source_asset_id),
    UNIQUE (target_asset_id, source_asset_id, relation_role)
);

CREATE TABLE IF NOT EXISTS brand_models (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_brand_models_code CHECK (
            btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 40
        ),
    slug TEXT UNIQUE NOT NULL
        CONSTRAINT chk_brand_models_slug CHECK (
            slug ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(slug) BETWEEN 2 AND 120
        ),
    display_name TEXT NOT NULL
        CONSTRAINT chk_brand_models_name CHECK (
            btrim(display_name) <> '' AND char_length(display_name) BETWEEN 2 AND 160
        ),
    user_id BIGINT UNIQUE REFERENCES users(id) ON DELETE SET NULL,
    gender_presentation TEXT NOT NULL DEFAULT 'unisex'
        CONSTRAINT chk_brand_models_gender CHECK (
            gender_presentation IN ('male', 'female', 'unisex', 'non_binary')
        ),
    height_cm INTEGER
        CONSTRAINT chk_brand_models_height CHECK (
            height_cm IS NULL OR height_cm BETWEEN 120 AND 230
        ),
    chest_cm INTEGER
        CONSTRAINT chk_brand_models_chest CHECK (
            chest_cm IS NULL OR chest_cm BETWEEN 60 AND 160
        ),
    waist_cm INTEGER
        CONSTRAINT chk_brand_models_waist CHECK (
            waist_cm IS NULL OR waist_cm BETWEEN 45 AND 150
        ),
    hips_cm INTEGER
        CONSTRAINT chk_brand_models_hips CHECK (
            hips_cm IS NULL OR hips_cm BETWEEN 60 AND 165
        ),
    default_top_size TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_brand_models_top_size CHECK (
            char_length(default_top_size) <= 24
        ),
    default_bottom_size TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_brand_models_bottom_size CHECK (
            char_length(default_bottom_size) <= 24
        ),
    default_shoe_size TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_brand_models_shoe_size CHECK (
            char_length(default_shoe_size) <= 24
        ),
    appearance_prompt TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_brand_models_prompt CHECK (
            char_length(appearance_prompt) <= 1500
        ),
    flow_character_ref TEXT
        CONSTRAINT chk_brand_models_flow_ref CHECK (
            flow_character_ref IS NULL OR char_length(flow_character_ref) <= 160
        ),
    bio TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_brand_models_bio CHECK (char_length(bio) <= 1000),
    avatar_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL,
    is_public BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS model_reference_assets (
    id BIGSERIAL PRIMARY KEY,
    model_id BIGINT NOT NULL REFERENCES brand_models(id) ON DELETE CASCADE,
    media_asset_id BIGINT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
    reference_role TEXT NOT NULL
        CONSTRAINT chk_model_refs_role CHECK (
            reference_role IN (
                'face_front',
                'face_profile',
                'face_three_quarter',
                'full_body_neutral',
                'pose_ref',
                'style_ref'
            )
        ),
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    is_public BOOLEAN NOT NULL DEFAULT FALSE,
    sort_order INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_model_refs_sort CHECK (sort_order >= 0),
    notes TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_model_refs_notes CHECK (char_length(notes) <= 240),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (model_id, media_asset_id)
);

CREATE TABLE IF NOT EXISTS model_looks (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_model_looks_code CHECK (
            btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 64
        ),
    title TEXT NOT NULL
        CONSTRAINT chk_model_looks_title CHECK (
            btrim(title) <> '' AND char_length(title) BETWEEN 2 AND 160
        ),
    subtitle TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_model_looks_subtitle CHECK (char_length(subtitle) <= 300),
    model_id BIGINT NOT NULL REFERENCES brand_models(id) ON DELETE RESTRICT,
    collection_id BIGINT REFERENCES collections(id) ON DELETE SET NULL,
    full_look_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'draft'
        CONSTRAINT chk_model_looks_status CHECK (
            status IN ('draft', 'ready', 'published', 'archived')
        ),
    styling_notes TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_model_looks_notes CHECK (char_length(styling_notes) <= 1000),
    sort_order INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_model_looks_sort CHECK (sort_order >= 0),
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS model_look_items (
    id BIGSERIAL PRIMARY KEY,
    model_look_id BIGINT NOT NULL REFERENCES model_looks(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_id BIGINT REFERENCES product_variants(id) ON DELETE SET NULL,
    layer_group TEXT NOT NULL
        CONSTRAINT chk_model_look_items_layer_group CHECK (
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
        CONSTRAINT chk_model_look_items_layer_order CHECK (layer_order >= 0),
    worn_size_note TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_model_look_items_worn_note CHECK (
            char_length(worn_size_note) <= 160
        ),
    layer_note TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_model_look_items_layer_note CHECK (
            char_length(layer_note) <= 240
        ),
    UNIQUE (model_look_id, product_id)
);

CREATE TABLE IF NOT EXISTS media_production_briefs (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_media_briefs_code CHECK (
            btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 64
        ),
    title TEXT NOT NULL
        CONSTRAINT chk_media_briefs_title CHECK (
            btrim(title) <> '' AND char_length(title) BETWEEN 2 AND 200
        ),
    template_id BIGINT NOT NULL REFERENCES media_templates(id) ON DELETE RESTRICT,
    target_asset_kind TEXT NOT NULL
        CONSTRAINT chk_media_briefs_kind CHECK (
            target_asset_kind IN (
                'product_studio',
                'product_detail',
                'product_on_model',
                'editorial_scene',
                'model_full_look',
                'model_reference',
                'brand_reference',
                'video_loop'
            )
        ),
    collection_id BIGINT REFERENCES collections(id) ON DELETE SET NULL,
    product_id BIGINT REFERENCES products(id) ON DELETE SET NULL,
    model_id BIGINT REFERENCES brand_models(id) ON DELETE SET NULL,
    model_look_id BIGINT REFERENCES model_looks(id) ON DELETE SET NULL,
    lookbook_id BIGINT REFERENCES lookbooks(id) ON DELETE SET NULL,
    source_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL,
    prompt_overrides_json JSONB NOT NULL DEFAULT '{}'::jsonb
        CONSTRAINT chk_media_briefs_overrides CHECK (
            jsonb_typeof(prompt_overrides_json) = 'object'
        ),
    status TEXT NOT NULL DEFAULT 'queued'
        CONSTRAINT chk_media_briefs_status CHECK (
            status IN ('queued', 'in_progress', 'completed', 'cancelled')
        ),
    result_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL,
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    assigned_to_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    notes TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_media_briefs_notes CHECK (char_length(notes) <= 1000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);

-- 3. Неруйнівно додаємо нові зв'язки на існуючі таблиці каталогу й Lookbook
ALTER TABLE product_images
    ADD COLUMN IF NOT EXISTS media_asset_id BIGINT
        REFERENCES media_assets(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS image_role TEXT NOT NULL DEFAULT 'product_studio',
    ADD COLUMN IF NOT EXISTS model_id BIGINT
        REFERENCES brand_models(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS worn_size_note TEXT NOT NULL DEFAULT '';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_product_images_role'
          AND conrelid = 'public.product_images'::regclass
    ) THEN
        ALTER TABLE product_images
            ADD CONSTRAINT chk_product_images_role CHECK (
                image_role IN (
                    'product_studio',
                    'product_detail',
                    'product_on_model'
                )
            );
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_product_images_worn_note'
          AND conrelid = 'public.product_images'::regclass
    ) THEN
        ALTER TABLE product_images
            ADD CONSTRAINT chk_product_images_worn_note CHECK (
                char_length(worn_size_note) <= 120
            );
    END IF;
END
$$;

ALTER TABLE collections
    ADD COLUMN IF NOT EXISTS cover_media_asset_id BIGINT
        REFERENCES media_assets(id) ON DELETE SET NULL;

ALTER TABLE lookbooks
    ADD COLUMN IF NOT EXISTS media_asset_id BIGINT
        REFERENCES media_assets(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS video_asset_id BIGINT
        REFERENCES media_assets(id) ON DELETE SET NULL;

ALTER TABLE lookbook_subjects
    ADD COLUMN IF NOT EXISTS model_id BIGINT
        REFERENCES brand_models(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS model_look_id BIGINT
        REFERENCES model_looks(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS portrait_media_asset_id BIGINT
        REFERENCES media_assets(id) ON DELETE SET NULL;

-- 4. Створюємо індекси для пакетних вибірок без N+1
CREATE INDEX IF NOT EXISTS idx_media_templates_kind_active
    ON media_templates (target_asset_kind, is_active);
CREATE INDEX IF NOT EXISTS idx_media_assets_kind_status
    ON media_assets (asset_kind, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_assets_template
    ON media_assets (template_id);
CREATE INDEX IF NOT EXISTS idx_media_asset_sources_target
    ON media_asset_sources (target_asset_id);
CREATE INDEX IF NOT EXISTS idx_media_asset_sources_source
    ON media_asset_sources (source_asset_id);
CREATE INDEX IF NOT EXISTS idx_brand_models_public_active
    ON brand_models (is_public, is_active, id);
CREATE INDEX IF NOT EXISTS idx_model_refs_model_sort
    ON model_reference_assets (model_id, is_primary DESC, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_model_looks_model_status
    ON model_looks (model_id, status, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_model_looks_collection_status
    ON model_looks (collection_id, status, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_model_look_items_look_order
    ON model_look_items (model_look_id, layer_order, id);
CREATE INDEX IF NOT EXISTS idx_model_look_items_product
    ON model_look_items (product_id);
CREATE INDEX IF NOT EXISTS idx_media_briefs_status_created
    ON media_production_briefs (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_briefs_collection
    ON media_production_briefs (collection_id, status);
CREATE INDEX IF NOT EXISTS idx_product_images_media_asset
    ON product_images (media_asset_id);
CREATE INDEX IF NOT EXISTS idx_lookbooks_media_asset
    ON lookbooks (media_asset_id);
CREATE INDEX IF NOT EXISTS idx_lookbook_subjects_model_look
    ON lookbook_subjects (model_look_id, model_id);

-- 5. Надаємо права least-privilege ролям corpus_app та corpus_readonly (якщо існують)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corpus_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON TABLE
                media_templates,
                media_assets,
                media_asset_sources,
                brand_models,
                model_reference_assets,
                model_looks,
                model_look_items,
                media_production_briefs
            TO corpus_app;
        GRANT USAGE, SELECT
            ON SEQUENCE
                media_templates_id_seq,
                media_assets_id_seq,
                media_asset_sources_id_seq,
                brand_models_id_seq,
                model_reference_assets_id_seq,
                model_looks_id_seq,
                model_look_items_id_seq,
                media_production_briefs_id_seq
            TO corpus_app;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corpus_readonly') THEN
        GRANT SELECT
            ON TABLE
                media_templates,
                media_assets,
                media_asset_sources,
                brand_models,
                model_reference_assets,
                model_looks,
                model_look_items,
                media_production_briefs
            TO corpus_readonly;
    END IF;
END
$$;
"""


def upgrade() -> None:
    """Неруйнівно створити таблиці Creative/DAM/Models, ролі, колонки й права."""
    # 1. Виконуємо ідемпотентний DDL у межах поточної транзакції Alembic
    bind = op.get_bind()
    raw_conn = bind.connection.dbapi_connection
    if raw_conn is None:
        raise RuntimeError(
            "Відсутнє активне DBAPI-з'єднання для виконання міграції 0003"
        )
    with raw_conn.cursor() as cur:
        cur.execute(_UPGRADE_SQL)


def downgrade() -> None:
    """Відкотити нові колонки й таблиці Домену 2B без знищення базового каталогу."""
    # 1. Знімаємо додаткові колонки з існуючих таблиць
    op.execute(
        """
        ALTER TABLE lookbook_subjects
            DROP COLUMN IF EXISTS portrait_media_asset_id,
            DROP COLUMN IF EXISTS model_look_id,
            DROP COLUMN IF EXISTS model_id;
        ALTER TABLE lookbooks
            DROP COLUMN IF EXISTS video_asset_id,
            DROP COLUMN IF EXISTS media_asset_id;
        ALTER TABLE collections
            DROP COLUMN IF EXISTS cover_media_asset_id;
        ALTER TABLE product_images
            DROP CONSTRAINT IF EXISTS chk_product_images_worn_note,
            DROP CONSTRAINT IF EXISTS chk_product_images_role,
            DROP COLUMN IF EXISTS worn_size_note,
            DROP COLUMN IF EXISTS model_id,
            DROP COLUMN IF EXISTS media_asset_id,
            DROP COLUMN IF EXISTS image_role;
        """
    )

    # 2. Видаляємо 8 таблиць Домену 2B у зворотному порядку залежностей FK
    op.execute("DROP TABLE IF EXISTS media_production_briefs")
    op.execute("DROP TABLE IF EXISTS model_look_items")
    op.execute("DROP TABLE IF EXISTS model_looks")
    op.execute("DROP TABLE IF EXISTS model_reference_assets")
    op.execute("DROP TABLE IF EXISTS brand_models")
    op.execute("DROP TABLE IF EXISTS media_asset_sources")
    op.execute("DROP TABLE IF EXISTS media_assets")
    op.execute("DROP TABLE IF EXISTS media_templates")
