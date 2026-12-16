-- Фізична схема БД магазину CORPUS TERRAE (PostgreSQL 18 · 3NF)
-- 41 сутність у 6 доменах (включно з Доменом 2B: Creative Studio, DAM, Картки Моделей та AI-шаблони) + 56 індексів
-- Defense in Depth: 100% іменовані CHECK-обмеження (chk_*), синхронізовані з Pydantic DTO (src/schemas/)
-- Склад (Київ-Хаб) + 4 фізичні простори (Київ, Львів, Одеса, Харків)
-- Постачальники з Китаю та Бангладешу + 3NF RBAC (6 ролей: roles -> users) + Audit Logs + Order Status History
-- Колекції (M:N), живий Lookbook у БД, DAM-реєстр медіа, Картки Моделей, Фулл-луки та AI-конвеєр генерації
-- Неруйнівна та ідемпотентна: безпечно запускається як на чистій, так і на живій store_db

-- ============================================================================
-- ДОМЕН 1 · РОЛІ (3NF), КОРИСТУВАЧІ, RBAC, АДРЕСИ ТА АУДИТ (6 таблиць)
-- ============================================================================

CREATE TABLE IF NOT EXISTS roles (
    code TEXT PRIMARY KEY
        CONSTRAINT chk_roles_code CHECK (
            code IN (
                'customer',
                'model',
                'manager',
                'merchandiser',
                'creative_producer',
                'admin'
            )
        ),
    title TEXT NOT NULL
        CONSTRAINT chk_roles_title CHECK (
            btrim(title) <> '' AND char_length(title) <= 80
        ),
    is_staff BOOLEAN NOT NULL DEFAULT FALSE,
    description TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_roles_description CHECK (char_length(description) <= 300)
);

-- Оновлюємо CHECK-обмеження roles.code на живій БД перед ідемпотентним INSERT нових ролей
DO $$
BEGIN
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
END
$$;

INSERT INTO roles (code, title, is_staff, description)
VALUES
    (
        'customer',
        'Покупець',
        FALSE,
        'Роздрібний або VIP-клієнт інтернет-магазину CORPUS TERRAE'
    ),
    (
        'model',
        'Модель бренду',
        FALSE,
        'Особистий кабінет таланту: перегляд власної картки моделі, референсів та фулл-луків'
    ),
    (
        'manager',
        'Менеджер бутика',
        TRUE,
        'Керує замовленнями, POS та залишками закріпленого фізичного простору'
    ),
    (
        'merchandiser',
        'Мерчендайзер Студії',
        TRUE,
        'Готує чернетки товарів, колекцій, SKU, фото та Lookbook у PIM-студії'
    ),
    (
        'creative_producer',
        'Креативний продюсер',
        TRUE,
        'Веде картки моделей, референси, DAM-медіа, фулл-луки, шаблони й ТЗ генерації'
    ),
    (
        'admin',
        'Адміністратор',
        TRUE,
        'Повний доступ до публікації дропів, поставок, користувачів і налаштувань'
    )
ON CONFLICT (code) DO NOTHING;

CREATE TABLE IF NOT EXISTS locations (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_locations_code CHECK (btrim(code) <> '' AND char_length(code) <= 40),
    location_type TEXT NOT NULL
        CONSTRAINT chk_locations_type CHECK (location_type IN ('warehouse', 'store')),
    name TEXT NOT NULL
        CONSTRAINT chk_locations_name CHECK (btrim(name) <> '' AND char_length(name) <= 160),
    city TEXT NOT NULL
        CONSTRAINT chk_locations_city CHECK (btrim(city) <> '' AND char_length(city) <= 120),
    address TEXT NOT NULL
        CONSTRAINT chk_locations_address CHECK (btrim(address) <> '' AND char_length(address) <= 300),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    email TEXT UNIQUE NOT NULL
        CONSTRAINT chk_users_email CHECK (
            char_length(email) BETWEEN 5 AND 254 AND position('@' IN email) > 1
        ),
    password_hash TEXT NOT NULL
        CONSTRAINT chk_users_password_hash CHECK (
            char_length(password_hash) BETWEEN 40 AND 512
        ),
    full_name TEXT NOT NULL
        CONSTRAINT chk_users_full_name CHECK (
            btrim(full_name) <> '' AND char_length(full_name) <= 200
        ),
    last_name TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_users_last_name CHECK (char_length(last_name) <= 80),
    first_name TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_users_first_name CHECK (char_length(first_name) <= 80),
    middle_name TEXT
        CONSTRAINT chk_users_middle_name CHECK (
            middle_name IS NULL OR char_length(middle_name) <= 80
        ),
    phone TEXT
        CONSTRAINT chk_users_phone CHECK (phone IS NULL OR char_length(phone) <= 32),
    role TEXT NOT NULL DEFAULT 'customer'
        CONSTRAINT fk_users_role REFERENCES roles(code)
        CONSTRAINT chk_users_role CHECK (
            role IN (
                'customer',
                'model',
                'manager',
                'merchandiser',
                'creative_producer',
                'admin'
            )
        ),
    customer_tier TEXT NOT NULL DEFAULT 'standard'
        CONSTRAINT chk_users_customer_tier CHECK (customer_tier IN ('standard', 'vip')),
    location_id BIGINT REFERENCES locations(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_users_failed_login CHECK (failed_login_attempts >= 0),
    locked_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL
        CONSTRAINT chk_refresh_tokens_hash CHECK (
            char_length(token_hash) BETWEEN 32 AND 256
        ),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS addresses (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    carrier TEXT NOT NULL DEFAULT 'NovaPoshta'
        CONSTRAINT chk_addresses_carrier CHECK (
            carrier IN (
                'NovaPoshta',
                'NovaPoshtaPostomat',
                'NovaPoshtaCourier',
                'Ukrposhta',
                'Meest',
                'StorePickup'
            )
        ),
    city TEXT NOT NULL
        CONSTRAINT chk_addresses_city CHECK (
            btrim(city) <> '' AND char_length(city) BETWEEN 2 AND 200
        ),
    city_ref TEXT
        CONSTRAINT chk_addresses_city_ref CHECK (
            city_ref IS NULL OR char_length(city_ref) <= 120
        ),
    branch_or_street TEXT NOT NULL
        CONSTRAINT chk_addresses_branch CHECK (
            btrim(branch_or_street) <> '' AND char_length(branch_or_street) BETWEEN 2 AND 300
        ),
    warehouse_ref TEXT
        CONSTRAINT chk_addresses_warehouse_ref CHECK (
            warehouse_ref IS NULL OR char_length(warehouse_ref) <= 120
        ),
    street_ref TEXT
        CONSTRAINT chk_addresses_street_ref CHECK (
            street_ref IS NULL OR char_length(street_ref) <= 120
        ),
    building TEXT
        CONSTRAINT chk_addresses_building CHECK (
            building IS NULL OR char_length(building) <= 40
        ),
    apartment TEXT
        CONSTRAINT chk_addresses_apartment CHECK (
            apartment IS NULL OR char_length(apartment) <= 40
        ),
    recipient_name TEXT NOT NULL
        CONSTRAINT chk_addresses_recipient_name CHECK (
            btrim(recipient_name) <> '' AND char_length(recipient_name) <= 200
        ),
    recipient_last_name TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_addresses_rec_last CHECK (char_length(recipient_last_name) <= 80),
    recipient_first_name TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_addresses_rec_first CHECK (char_length(recipient_first_name) <= 80),
    recipient_middle_name TEXT
        CONSTRAINT chk_addresses_rec_middle CHECK (
            recipient_middle_name IS NULL OR char_length(recipient_middle_name) <= 80
        ),
    recipient_phone TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_addresses_rec_phone CHECK (char_length(recipient_phone) <= 32),
    is_default BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    actor_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL
        CONSTRAINT chk_audit_logs_action CHECK (
            btrim(action) <> '' AND char_length(action) <= 80
        ),
    entity_type TEXT NOT NULL
        CONSTRAINT chk_audit_logs_entity_type CHECK (
            btrim(entity_type) <> '' AND char_length(entity_type) <= 80
        ),
    entity_id BIGINT
        CONSTRAINT chk_audit_logs_entity_id CHECK (
            entity_id IS NULL OR entity_id > 0
        ),
    old_values_json JSONB,
    new_values_json JSONB,
    ip_address TEXT
        CONSTRAINT chk_audit_logs_ip CHECK (
            ip_address IS NULL OR char_length(ip_address) <= 64
        ),
    request_id TEXT
        CONSTRAINT chk_audit_logs_request_id CHECK (
            request_id IS NULL OR char_length(request_id) <= 80
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================================
-- ДОМЕН 2 · КАТАЛОГ, КОЛЕКЦІЇ (M:N), LOOKBOOK, ПОШАРОВІ ОБРАЗИ І PIM-СТУДІЯ (10 таблиць)
-- ============================================================================

CREATE TABLE IF NOT EXISTS categories (
    id BIGSERIAL PRIMARY KEY,
    parent_id BIGINT REFERENCES categories(id) ON DELETE SET NULL,
    slug TEXT UNIQUE NOT NULL
        CONSTRAINT chk_categories_slug CHECK (
            slug ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(slug) BETWEEN 2 AND 120
        ),
    name TEXT NOT NULL
        CONSTRAINT chk_categories_name CHECK (
            btrim(name) <> '' AND char_length(name) <= 120
        ),
    CONSTRAINT chk_categories_not_self CHECK (parent_id IS NULL OR parent_id <> id)
);

CREATE TABLE IF NOT EXISTS products (
    id BIGSERIAL PRIMARY KEY,
    category_id BIGINT NOT NULL REFERENCES categories(id),
    slug TEXT UNIQUE NOT NULL
        CONSTRAINT chk_products_slug CHECK (
            slug ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(slug) BETWEEN 2 AND 120
        ),
    name TEXT NOT NULL
        CONSTRAINT chk_products_name CHECK (
            btrim(name) <> '' AND char_length(name) BETWEEN 2 AND 200
        ),
    brand TEXT NOT NULL
        CONSTRAINT chk_products_brand CHECK (
            btrim(brand) <> '' AND char_length(brand) <= 120
        ),
    description TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_products_description CHECK (char_length(description) <= 3000),
    safety_cert TEXT
        CONSTRAINT chk_products_safety_cert CHECK (
            safety_cert IS NULL OR char_length(safety_cert) <= 120
        ),
    status TEXT NOT NULL DEFAULT 'published'
        CONSTRAINT chk_products_status CHECK (
            status IN ('draft', 'in_review', 'published', 'archived')
        ),
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS product_variants (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    sku TEXT UNIQUE NOT NULL
        CONSTRAINT chk_variants_sku CHECK (
            btrim(sku) <> '' AND char_length(sku) BETWEEN 2 AND 64
        ),
    size TEXT NOT NULL
        CONSTRAINT chk_variants_size CHECK (
            btrim(size) <> '' AND char_length(size) <= 40
        ),
    color TEXT NOT NULL
        CONSTRAINT chk_variants_color CHECK (
            btrim(color) <> '' AND char_length(color) <= 80
        ),
    weight_grams INTEGER NOT NULL
        CONSTRAINT chk_variants_weight CHECK (weight_grams > 0 AND weight_grams <= 50000),
    price NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_variants_price CHECK (price > 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS product_images (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_id BIGINT REFERENCES product_variants(id) ON DELETE SET NULL,
    url TEXT NOT NULL
        CONSTRAINT chk_product_images_url CHECK (
            char_length(url) BETWEEN 1 AND 500
            AND (url LIKE '/static/%' OR url LIKE 'https://%')
        ),
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS collections (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_collections_code CHECK (
            btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 40
        ),
    slug TEXT UNIQUE NOT NULL
        CONSTRAINT chk_collections_slug CHECK (
            slug ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(slug) BETWEEN 2 AND 120
        ),
    title TEXT NOT NULL
        CONSTRAINT chk_collections_title CHECK (
            btrim(title) <> '' AND char_length(title) BETWEEN 2 AND 200
        ),
    subtitle TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_collections_subtitle CHECK (char_length(subtitle) <= 300),
    season TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_collections_season CHECK (char_length(season) <= 40),
    description TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_collections_description CHECK (char_length(description) <= 2000),
    cover_image_url TEXT
        CONSTRAINT chk_collections_cover_url CHECK (
            cover_image_url IS NULL
            OR (
                char_length(cover_image_url) <= 500
                AND (
                    cover_image_url LIKE '/static/%'
                    OR cover_image_url LIKE 'https://%'
                )
            )
        ),
    status TEXT NOT NULL DEFAULT 'draft'
        CONSTRAINT chk_collections_status CHECK (
            status IN ('draft', 'in_review', 'published', 'archived')
        ),
    release_at TIMESTAMPTZ,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS collection_products (
    collection_id BIGINT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_featured BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (collection_id, product_id)
);

CREATE TABLE IF NOT EXISTS lookbooks (
    id BIGSERIAL PRIMARY KEY,
    collection_id BIGINT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_lookbooks_code CHECK (
            btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 40
        ),
    title TEXT NOT NULL
        CONSTRAINT chk_lookbooks_title CHECK (
            btrim(title) <> '' AND char_length(title) <= 160
        ),
    subtitle TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_lookbooks_subtitle CHECK (char_length(subtitle) <= 300),
    image_url TEXT NOT NULL
        CONSTRAINT chk_lookbooks_image_url CHECK (
            char_length(image_url) BETWEEN 1 AND 500
            AND (image_url LIKE '/static/%' OR image_url LIKE 'https://%')
        ),
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS lookbook_products (
    lookbook_id BIGINT NOT NULL REFERENCES lookbooks(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (lookbook_id, product_id)
);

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
        CONSTRAINT chk_lookbook_subjects_zoom_scale CHECK (zoom_scale BETWEEN 1.00 AND 3.00),
    sort_order INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_lookbook_subjects_sort_order CHECK (sort_order >= 0),
    UNIQUE (lookbook_id, code)
);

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
        CONSTRAINT chk_lookbook_subject_items_layer_note CHECK (char_length(layer_note) <= 240),
    UNIQUE (subject_id, product_id)
);

-- ============================================================================
-- ДОМЕН 2B · КРЕАТИВНА СТУДІЯ, DAM-МЕДІА, КАРТКИ МОДЕЛЕЙ І AI-ШАБЛОНИ (8 табл.)
-- ============================================================================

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
        CONSTRAINT chk_brand_models_top_size CHECK (char_length(default_top_size) <= 24),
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
    is_visible_on_photo BOOLEAN NOT NULL DEFAULT TRUE,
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

-- ============================================================================
-- ДОМЕН 3 · СКЛАД, 4 ФІЗИЧНІ ПРОСТОРИ ТА ПЕРЕМІЩЕННЯ (2 таблиці + locations вище)
-- ============================================================================

CREATE TABLE IF NOT EXISTS inventory (
    id BIGSERIAL PRIMARY KEY,
    location_id BIGINT NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    variant_id BIGINT NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
    stock_qty INTEGER NOT NULL
        CONSTRAINT chk_inventory_stock_qty CHECK (stock_qty >= 0),
    reserved_qty INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_inventory_reserved_qty CHECK (
            reserved_qty >= 0 AND reserved_qty <= stock_qty
        ),
    UNIQUE (location_id, variant_id)
);

CREATE TABLE IF NOT EXISTS stock_transfers (
    id BIGSERIAL PRIMARY KEY,
    from_location_id BIGINT NOT NULL REFERENCES locations(id),
    to_location_id BIGINT NOT NULL REFERENCES locations(id),
    variant_id BIGINT REFERENCES product_variants(id),
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    quantity INTEGER NOT NULL
        CONSTRAINT chk_stock_transfers_qty CHECK (quantity > 0 AND quantity <= 5000),
    status TEXT NOT NULL DEFAULT 'received'
        CONSTRAINT chk_stock_transfers_status CHECK (
            status IN ('created', 'in_transit', 'received', 'cancelled')
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expected_arrival_at TIMESTAMPTZ,
    received_at TIMESTAMPTZ,
    notes TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_stock_transfers_notes CHECK (char_length(notes) <= 500),
    CONSTRAINT chk_stock_transfers_diff_loc CHECK (from_location_id <> to_location_id)
);

CREATE TABLE IF NOT EXISTS stock_transfer_items (
    id BIGSERIAL PRIMARY KEY,
    transfer_id BIGINT NOT NULL REFERENCES stock_transfers(id) ON DELETE CASCADE,
    variant_id BIGINT NOT NULL REFERENCES product_variants(id),
    quantity INTEGER NOT NULL
        CONSTRAINT chk_stock_transfer_items_qty CHECK (quantity > 0 AND quantity <= 500),
    UNIQUE (transfer_id, variant_id)
);

-- ============================================================================
-- ДОМЕН 4 · ПОСТАЧАЛЬНИКИ (КИТАЙ, БАНГЛАДЕШ) ТА ЗАКУПІВЛІ (3 таблиці)
-- ============================================================================

CREATE TABLE IF NOT EXISTS suppliers (
    id BIGSERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL
        CONSTRAINT chk_suppliers_name CHECK (btrim(name) <> '' AND char_length(name) <= 200),
    country TEXT NOT NULL
        CONSTRAINT chk_suppliers_country CHECK (country IN ('China', 'Bangladesh')),
    city TEXT NOT NULL
        CONSTRAINT chk_suppliers_city CHECK (btrim(city) <> '' AND char_length(city) <= 120),
    contact_email TEXT NOT NULL
        CONSTRAINT chk_suppliers_email CHECK (
            char_length(contact_email) BETWEEN 5 AND 254
            AND position('@' IN contact_email) > 1
        ),
    lead_time_days INTEGER NOT NULL
        CONSTRAINT chk_suppliers_lead_time CHECK (
            lead_time_days > 0 AND lead_time_days <= 365
        ),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id BIGSERIAL PRIMARY KEY,
    supplier_id BIGINT NOT NULL REFERENCES suppliers(id),
    destination_location_id BIGINT NOT NULL REFERENCES locations(id),
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'received'
        CONSTRAINT chk_po_status CHECK (
            status IN ('draft', 'ordered', 'in_transit', 'received', 'cancelled')
        ),
    total_cost_usd NUMERIC(12, 2) NOT NULL
        CONSTRAINT chk_po_total_cost CHECK (total_cost_usd >= 0),
    currency TEXT NOT NULL DEFAULT 'USD'
        CONSTRAINT chk_po_currency CHECK (currency IN ('USD', 'EUR', 'UAH')),
    ordered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expected_arrival_at TIMESTAMPTZ,
    received_at TIMESTAMPTZ,
    notes TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_po_notes CHECK (char_length(notes) <= 500)
);

CREATE TABLE IF NOT EXISTS purchase_order_items (
    id BIGSERIAL PRIMARY KEY,
    purchase_order_id BIGINT NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
    variant_id BIGINT NOT NULL REFERENCES product_variants(id),
    quantity_ordered INTEGER NOT NULL
        CONSTRAINT chk_po_items_qty_ordered CHECK (
            quantity_ordered > 0 AND quantity_ordered <= 500
        ),
    quantity_received INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_po_items_qty_received CHECK (
            quantity_received >= 0 AND quantity_received <= quantity_ordered
        ),
    unit_cost_usd NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_po_items_unit_cost CHECK (unit_cost_usd > 0)
);

-- ============================================================================
-- ДОМЕН 5 · КОШИК, WISHLIST, ПРОМО, ЗАМОВЛЕННЯ, ІСТОРІЯ, ДОСТАВКА Й ГРОШІ (10 табл.)
-- ============================================================================

CREATE TABLE IF NOT EXISTS cart_items (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    variant_id BIGINT NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL
        CONSTRAINT chk_cart_items_qty CHECK (quantity > 0 AND quantity <= 50),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, variant_id)
);

CREATE TABLE IF NOT EXISTS wishlist_items (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, product_id)
);

CREATE TABLE IF NOT EXISTS promo_codes (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_promo_codes_code CHECK (
            btrim(code) <> '' AND char_length(code) <= 40
        ),
    discount_type TEXT NOT NULL
        CONSTRAINT chk_promo_discount_type CHECK (discount_type IN ('percent', 'fixed')),
    discount_value NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_promo_discount_value CHECK (discount_value > 0),
    min_order_total NUMERIC(10, 2) NOT NULL DEFAULT 0
        CONSTRAINT chk_promo_min_order_total CHECK (min_order_total >= 0),
    valid_until TIMESTAMPTZ NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    max_uses INTEGER
        CONSTRAINT chk_promo_max_uses CHECK (max_uses IS NULL OR max_uses > 0),
    used_count INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_promo_used_count CHECK (used_count >= 0),
    per_user_limit INTEGER
        CONSTRAINT chk_promo_per_user_limit CHECK (
            per_user_limit IS NULL OR per_user_limit > 0
        ),
    CONSTRAINT chk_promo_used_le_max CHECK (
        max_uses IS NULL OR used_count <= max_uses
    ),
    CONSTRAINT chk_promo_percent_le_100 CHECK (
        discount_type <> 'percent' OR discount_value <= 100
    )
);

CREATE TABLE IF NOT EXISTS orders (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    created_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    fulfillment_location_id BIGINT REFERENCES locations(id) ON DELETE SET NULL,
    promo_code_id BIGINT REFERENCES promo_codes(id),
    channel TEXT NOT NULL DEFAULT 'web'
        CONSTRAINT chk_orders_channel CHECK (channel IN ('web', 'pos', 'phone')),
    status TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT chk_orders_status CHECK (
            status IN (
                'pending',
                'paid',
                'packing',
                'shipped',
                'delivered',
                'cancelled',
                'expired',
                'refunded'
            )
        ),
    subtotal NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_orders_subtotal CHECK (subtotal >= 0),
    discount_amount NUMERIC(10, 2) NOT NULL DEFAULT 0
        CONSTRAINT chk_orders_discount_amount CHECK (
            discount_amount >= 0 AND discount_amount <= subtotal
        ),
    delivery_cost NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_orders_delivery_cost CHECK (delivery_cost >= 0),
    total NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_orders_total_math CHECK (
            total = subtotal - discount_amount + delivery_cost AND total >= 0
        ),
    idempotency_key TEXT NOT NULL
        CONSTRAINT chk_orders_idempotency CHECK (
            btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 120
        ),
    reserved_until TIMESTAMPTZ,
    manager_note TEXT
        CONSTRAINT chk_orders_manager_note CHECK (
            manager_note IS NULL OR char_length(manager_note) <= 500
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS order_items (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    variant_id BIGINT NOT NULL REFERENCES product_variants(id),
    sku_snapshot TEXT NOT NULL
        CONSTRAINT chk_order_items_sku CHECK (btrim(sku_snapshot) <> '' AND char_length(sku_snapshot) <= 64),
    product_name TEXT NOT NULL
        CONSTRAINT chk_order_items_name CHECK (btrim(product_name) <> '' AND char_length(product_name) <= 200),
    size_and_color TEXT NOT NULL
        CONSTRAINT chk_order_items_sc CHECK (btrim(size_and_color) <> '' AND char_length(size_and_color) <= 140),
    unit_price NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_order_items_unit_price CHECK (unit_price > 0),
    quantity INTEGER NOT NULL
        CONSTRAINT chk_order_items_qty CHECK (quantity > 0 AND quantity <= 50),
    line_total NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_order_items_line_total CHECK (line_total = unit_price * quantity)
);

CREATE TABLE IF NOT EXISTS order_status_history (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    from_status TEXT
        CONSTRAINT chk_osh_from_status CHECK (
            from_status IS NULL
            OR from_status IN (
                'pending',
                'paid',
                'packing',
                'shipped',
                'delivered',
                'cancelled',
                'expired',
                'refunded'
            )
        ),
    to_status TEXT NOT NULL
        CONSTRAINT chk_osh_to_status CHECK (
            to_status IN (
                'pending',
                'paid',
                'packing',
                'shipped',
                'delivered',
                'cancelled',
                'expired',
                'refunded'
            )
        ),
    changed_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    reason TEXT
        CONSTRAINT chk_osh_reason CHECK (
            reason IS NULL OR char_length(reason) <= 500
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS shipments (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT UNIQUE NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    source_location_id BIGINT NOT NULL REFERENCES locations(id),
    fulfillment_type TEXT NOT NULL DEFAULT 'delivery'
        CONSTRAINT chk_shipments_fulfillment_type CHECK (
            fulfillment_type IN ('delivery', 'pickup')
        ),
    carrier TEXT NOT NULL DEFAULT 'NovaPoshta'
        CONSTRAINT chk_shipments_carrier CHECK (
            carrier IN (
                'NovaPoshta',
                'NovaPoshtaPostomat',
                'NovaPoshtaCourier',
                'Ukrposhta',
                'Meest',
                'StorePickup'
            )
        ),
    tracking_number TEXT UNIQUE
        CONSTRAINT chk_shipments_tracking CHECK (
            tracking_number IS NULL OR char_length(tracking_number) <= 80
        ),
    city_and_branch TEXT NOT NULL
        CONSTRAINT chk_shipments_city_branch CHECK (
            btrim(city_and_branch) <> '' AND char_length(city_and_branch) <= 500
        ),
    delivery_city TEXT
        CONSTRAINT chk_shipments_city CHECK (
            delivery_city IS NULL OR char_length(delivery_city) <= 200
        ),
    city_ref TEXT
        CONSTRAINT chk_shipments_city_ref CHECK (
            city_ref IS NULL OR char_length(city_ref) <= 120
        ),
    warehouse_ref TEXT
        CONSTRAINT chk_shipments_wh_ref CHECK (
            warehouse_ref IS NULL OR char_length(warehouse_ref) <= 120
        ),
    street_ref TEXT
        CONSTRAINT chk_shipments_street_ref CHECK (
            street_ref IS NULL OR char_length(street_ref) <= 120
        ),
    recipient_last_name TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_shipments_rec_last CHECK (char_length(recipient_last_name) <= 80),
    recipient_first_name TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_shipments_rec_first CHECK (char_length(recipient_first_name) <= 80),
    recipient_middle_name TEXT
        CONSTRAINT chk_shipments_rec_middle CHECK (
            recipient_middle_name IS NULL OR char_length(recipient_middle_name) <= 80
        ),
    recipient_phone TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_shipments_rec_phone CHECK (char_length(recipient_phone) <= 32),
    status TEXT NOT NULL DEFAULT 'created'
        CONSTRAINT chk_shipments_status CHECK (
            status IN (
                'created',
                'in_transit',
                'ready_for_pickup',
                'delivered',
                'cancelled'
            )
        ),
    shipped_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS payments (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    provider TEXT NOT NULL
        CONSTRAINT chk_payments_provider CHECK (
            provider IN (
                'monobank_sandbox',
                'liqpay_sandbox',
                'stripe_sandbox',
                'bogus_bank_sandbox',
                'corpus_bank',
                'cod',
                'pos_terminal'
            )
        ),
    provider_payment_id TEXT UNIQUE NOT NULL
        CONSTRAINT chk_payments_ext_id CHECK (
            btrim(provider_payment_id) <> '' AND char_length(provider_payment_id) <= 160
        ),
    amount NUMERIC(10, 2) NOT NULL
        CONSTRAINT chk_payments_amount CHECK (amount >= 0),
    currency TEXT NOT NULL DEFAULT 'UAH'
        CONSTRAINT chk_payments_currency CHECK (currency IN ('UAH', 'USD', 'EUR')),
    status TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT chk_payments_status CHECK (
            status IN ('pending', 'succeeded', 'failed', 'refunded')
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS fiscal_receipts (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    payment_id BIGINT REFERENCES payments(id),
    receipt_type TEXT NOT NULL
        CONSTRAINT chk_fiscal_receipt_type CHECK (receipt_type IN ('sell', 'return')),
    fiscal_code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_fiscal_code CHECK (
            btrim(fiscal_code) <> '' AND char_length(fiscal_code) <= 80
        ),
    qr_url TEXT NOT NULL
        CONSTRAINT chk_fiscal_qr_url CHECK (
            char_length(qr_url) <= 500 AND qr_url LIKE 'https://%'
        ),
    status TEXT NOT NULL DEFAULT 'issued'
        CONSTRAINT chk_fiscal_status CHECK (status IN ('pending', 'issued', 'failed')),
    issued_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (order_id, receipt_type)
);

CREATE TABLE IF NOT EXISTS outbox_events (
    id UUID PRIMARY KEY,
    aggregate_type TEXT NOT NULL
        CONSTRAINT chk_outbox_agg_type CHECK (
            btrim(aggregate_type) <> '' AND char_length(aggregate_type) <= 80
        ),
    aggregate_id BIGINT NOT NULL,
    event_type TEXT NOT NULL
        CONSTRAINT chk_outbox_event_type CHECK (
            btrim(event_type) <> '' AND char_length(event_type) <= 80
        ),
    payload_json JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT chk_outbox_status CHECK (status IN ('pending', 'published', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0
        CONSTRAINT chk_outbox_attempts CHECK (attempts >= 0 AND attempts <= 20),
    next_retry_at TIMESTAMPTZ,
    last_error TEXT
        CONSTRAINT chk_outbox_last_error CHECK (
            last_error IS NULL OR char_length(last_error) <= 1000
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS webhook_processed_events (
    event_id TEXT PRIMARY KEY
        CONSTRAINT chk_webhook_processed_event_id CHECK (
            btrim(event_id) <> '' AND char_length(event_id) <= 200
        ),
    source_service TEXT NOT NULL
        CONSTRAINT chk_webhook_processed_source CHECK (
            btrim(source_service) <> '' AND char_length(source_service) <= 64
        ),
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================================
-- НЕРУЙНІВНІ МІГРАЦІЇ ЖИВОЇ store_db (26 -> 29 табл., нові колонки, FK, chk_*)
-- ============================================================================

ALTER TABLE product_variants
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE orders
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

ALTER TABLE outbox_events
    ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_error TEXT,
    ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ;

-- Неруйнівні колонки зв'язку існуючого каталогу та Lookbook із DAM і Картками Моделей
ALTER TABLE product_images
    ADD COLUMN IF NOT EXISTS media_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS image_role TEXT NOT NULL DEFAULT 'product_studio',
    ADD COLUMN IF NOT EXISTS model_id BIGINT REFERENCES brand_models(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS worn_size_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS source_model_look_id BIGINT REFERENCES model_looks(id) ON DELETE SET NULL;

ALTER TABLE model_look_items
    ADD COLUMN IF NOT EXISTS is_visible_on_photo BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE collections
    ADD COLUMN IF NOT EXISTS cover_media_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL;

ALTER TABLE lookbooks
    ADD COLUMN IF NOT EXISTS media_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS video_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL;

ALTER TABLE lookbook_subjects
    ADD COLUMN IF NOT EXISTS model_id BIGINT REFERENCES brand_models(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS model_look_id BIGINT REFERENCES model_looks(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS portrait_media_asset_id BIGINT REFERENCES media_assets(id) ON DELETE SET NULL;

DO $$
DECLARE
    rec RECORD;
    chk_def RECORD;
BEGIN
    -- 1. Ідемпотентно додаємо 3NF FK users.role -> roles(code) та оновлюємо chk_users_role (6 ролей)
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_users_role'
          AND conrelid = 'users'::regclass
    ) THEN
        ALTER TABLE users
            ADD CONSTRAINT fk_users_role
            FOREIGN KEY (role) REFERENCES roles(code);
    END IF;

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

    -- 1b. Гарантуємо актуальні обмеження Домену 2B (4:3, приватність, безпечний шаблон)
    ALTER TABLE media_templates DROP CONSTRAINT IF EXISTS chk_media_templates_aspect;
    ALTER TABLE media_templates
        ADD CONSTRAINT chk_media_templates_aspect CHECK (
            aspect_ratio IN ('3:4', '4:3', '4:5', '1:1', '16:9', '9:16', '2:3')
        );
    ALTER TABLE media_templates DROP CONSTRAINT IF EXISTS chk_media_templates_pattern_safe;
    ALTER TABLE media_templates
        ADD CONSTRAINT chk_media_templates_pattern_safe CHECK (
            position('/' IN filename_pattern) = 0
            AND position(chr(92) IN filename_pattern) = 0
            AND position('..' IN filename_pattern) = 0
        );
    ALTER TABLE media_assets DROP CONSTRAINT IF EXISTS chk_media_assets_aspect;
    ALTER TABLE media_assets
        ADD CONSTRAINT chk_media_assets_aspect CHECK (
            aspect_ratio IS NULL
            OR aspect_ratio IN (
                '3:4', '4:3', '4:5', '1:1', '16:9', '9:16', '2:3', 'custom'
            )
        );
    UPDATE media_assets SET is_public = FALSE
        WHERE url LIKE 'private://%' AND is_public = TRUE;
    ALTER TABLE media_assets DROP CONSTRAINT IF EXISTS chk_media_assets_private_not_public;
    ALTER TABLE media_assets
        ADD CONSTRAINT chk_media_assets_private_not_public CHECK (
            url NOT LIKE 'private://%' OR is_public = FALSE
        );

    -- 2. Гарантуємо наявність усіх іменованих CHECK-обмежень (chk_*) на живій БД
    FOR chk_def IN
        SELECT * FROM (VALUES
            ('locations', 'chk_locations_type', $c$location_type IN ('warehouse', 'store')$c$),
            ('users', 'chk_users_role', $c$role IN ('customer', 'model', 'manager', 'merchandiser', 'creative_producer', 'admin')$c$),
            ('product_images', 'chk_product_images_role', $c$image_role IN ('product_studio', 'product_detail', 'product_on_model')$c$),
            ('product_images', 'chk_product_images_worn_note', $c$char_length(worn_size_note) <= 120$c$),
            ('product_images', 'chk_product_images_studio_no_look', $c$image_role <> 'product_studio' OR source_model_look_id IS NULL$c$),
            ('users', 'chk_users_customer_tier', $c$customer_tier IN ('standard', 'vip')$c$),
            ('users', 'chk_users_failed_login', $c$failed_login_attempts >= 0$c$),
            ('addresses', 'chk_addresses_carrier', $c$carrier IN ('NovaPoshta', 'NovaPoshtaPostomat', 'NovaPoshtaCourier', 'Ukrposhta', 'Meest', 'StorePickup')$c$),
            ('categories', 'chk_categories_not_self', $c$parent_id IS NULL OR parent_id <> id$c$),
            ('products', 'chk_products_status', $c$status IN ('draft', 'in_review', 'published', 'archived')$c$),
            ('product_variants', 'chk_variants_weight', $c$weight_grams > 0 AND weight_grams <= 50000$c$),
            ('product_variants', 'chk_variants_price', $c$price > 0$c$),
            ('collections', 'chk_collections_status', $c$status IN ('draft', 'in_review', 'published', 'archived')$c$),
            ('inventory', 'chk_inventory_stock_qty', $c$stock_qty >= 0$c$),
            ('inventory', 'chk_inventory_reserved_qty', $c$reserved_qty >= 0 AND reserved_qty <= stock_qty$c$),
            ('stock_transfers', 'chk_stock_transfers_qty', $c$quantity > 0 AND quantity <= 100$c$),
            ('stock_transfers', 'chk_stock_transfers_status', $c$status IN ('created', 'in_transit', 'received', 'cancelled')$c$),
            ('stock_transfers', 'chk_stock_transfers_diff_loc', $c$from_location_id <> to_location_id$c$),
            ('suppliers', 'chk_suppliers_country', $c$country IN ('China', 'Bangladesh')$c$),
            ('suppliers', 'chk_suppliers_lead_time', $c$lead_time_days > 0 AND lead_time_days <= 365$c$),
            ('purchase_orders', 'chk_po_status', $c$status IN ('draft', 'ordered', 'in_transit', 'received', 'cancelled')$c$),
            ('purchase_orders', 'chk_po_total_cost', $c$total_cost_usd >= 0$c$),
            ('purchase_order_items', 'chk_po_items_qty_ordered', $c$quantity_ordered > 0 AND quantity_ordered <= 500$c$),
            ('purchase_order_items', 'chk_po_items_qty_received', $c$quantity_received >= 0 AND quantity_received <= quantity_ordered$c$),
            ('purchase_order_items', 'chk_po_items_unit_cost', $c$unit_cost_usd > 0$c$),
            ('cart_items', 'chk_cart_items_qty', $c$quantity > 0 AND quantity <= 50$c$),
            ('promo_codes', 'chk_promo_discount_type', $c$discount_type IN ('percent', 'fixed')$c$),
            ('promo_codes', 'chk_promo_discount_value', $c$discount_value > 0$c$),
            ('promo_codes', 'chk_promo_min_order_total', $c$min_order_total >= 0$c$),
            ('promo_codes', 'chk_promo_percent_le_100', $c$discount_type <> 'percent' OR discount_value <= 100$c$),
            ('orders', 'chk_orders_channel', $c$channel IN ('web', 'pos', 'phone')$c$),
            ('orders', 'chk_orders_status', $c$status IN ('pending', 'paid', 'packing', 'shipped', 'delivered', 'cancelled', 'expired', 'refunded')$c$),
            ('orders', 'chk_orders_subtotal', $c$subtotal >= 0$c$),
            ('orders', 'chk_orders_discount_amount', $c$discount_amount >= 0 AND discount_amount <= subtotal$c$),
            ('orders', 'chk_orders_delivery_cost', $c$delivery_cost >= 0$c$),
            ('orders', 'chk_orders_total_math', $c$total = subtotal - discount_amount + delivery_cost AND total >= 0$c$),
            ('order_items', 'chk_order_items_unit_price', $c$unit_price > 0$c$),
            ('order_items', 'chk_order_items_qty', $c$quantity > 0 AND quantity <= 50$c$),
            ('order_items', 'chk_order_items_line_total', $c$line_total = unit_price * quantity$c$),
            ('shipments', 'chk_shipments_fulfillment_type', $c$fulfillment_type IN ('delivery', 'pickup')$c$),
            ('shipments', 'chk_shipments_carrier', $c$carrier IN ('NovaPoshta', 'NovaPoshtaPostomat', 'NovaPoshtaCourier', 'Ukrposhta', 'Meest', 'StorePickup')$c$),
            ('shipments', 'chk_shipments_status', $c$status IN ('created', 'in_transit', 'ready_for_pickup', 'delivered', 'cancelled')$c$),
            ('payments', 'chk_payments_provider', $c$provider IN ('monobank_sandbox', 'liqpay_sandbox', 'stripe_sandbox', 'bogus_bank_sandbox', 'corpus_bank', 'cod', 'pos_terminal')$c$),
            ('payments', 'chk_payments_amount', $c$amount >= 0$c$),
            ('payments', 'chk_payments_status', $c$status IN ('pending', 'succeeded', 'failed', 'refunded')$c$),
            ('fiscal_receipts', 'chk_fiscal_receipt_type', $c$receipt_type IN ('sell', 'return')$c$),
            ('fiscal_receipts', 'chk_fiscal_status', $c$status IN ('pending', 'issued', 'failed')$c$),
            ('outbox_events', 'chk_outbox_status', $c$status IN ('pending', 'published', 'failed')$c$),
            ('outbox_events', 'chk_outbox_attempts', $c$attempts >= 0 AND attempts <= 20$c$),
            ('outbox_events', 'chk_outbox_last_error', $c$last_error IS NULL OR char_length(last_error) <= 1000$c$),
            ('lookbook_subjects', 'chk_lookbook_subjects_code', $c$btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 40$c$),
            ('lookbook_subjects', 'chk_lookbook_subjects_title', $c$btrim(title) <> '' AND char_length(title) <= 160$c$),
            ('lookbook_subjects', 'chk_lookbook_subjects_portrait_url', $c$char_length(portrait_image_url) BETWEEN 1 AND 500 AND (portrait_image_url LIKE '/static/%' OR portrait_image_url LIKE 'https://%')$c$),
            ('lookbook_subjects', 'chk_lookbook_subjects_hotspot_x', $c$hotspot_x BETWEEN 0 AND 100$c$),
            ('lookbook_subjects', 'chk_lookbook_subjects_hotspot_y', $c$hotspot_y BETWEEN 0 AND 100$c$),
            ('lookbook_subjects', 'chk_lookbook_subjects_zoom_scale', $c$zoom_scale BETWEEN 1.00 AND 3.00$c$),
            ('lookbook_subjects', 'chk_lookbook_subjects_sort_order', $c$sort_order >= 0$c$),
            ('lookbook_subject_items', 'chk_lookbook_subject_items_layer_group', $c$layer_group IN ('base', 'mid', 'shell', 'insulation', 'footwear', 'accessories')$c$),
            ('lookbook_subject_items', 'chk_lookbook_subject_items_layer_order', $c$layer_order >= 0$c$),
            ('lookbook_subject_items', 'chk_lookbook_subject_items_layer_note', $c$char_length(layer_note) <= 240$c$)
        ) AS t(tbl, cname, expr)
    LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = chk_def.cname
              AND conrelid = format('%I.%I', current_schema(), chk_def.tbl)::regclass
        ) THEN
            EXECUTE format(
                'ALTER TABLE %I.%I ADD CONSTRAINT %I CHECK (%s)',
                current_schema(),
                chk_def.tbl,
                chk_def.cname,
                chk_def.expr
            );
        END IF;
    END LOOP;

    -- 3. Прибираємо застарілі безіменні *_check на живій БД (усі замінені на chk_*)
    FOR rec IN
        SELECT c.relname AS tbl_name, con.conname AS con_name
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = current_schema()
          AND con.contype = 'c'
          AND con.conname NOT LIKE 'chk_%'
    LOOP
        EXECUTE format(
            'ALTER TABLE %I.%I DROP CONSTRAINT IF EXISTS %I',
            current_schema(),
            rec.tbl_name,
            rec.con_name
        );
    END LOOP;
END
$$;

ALTER TABLE purchase_orders
    ADD COLUMN IF NOT EXISTS expected_arrival_at TIMESTAMPTZ;
ALTER TABLE purchase_orders
    ADD COLUMN IF NOT EXISTS notes TEXT NOT NULL DEFAULT '';
ALTER TABLE stock_transfers
    ADD COLUMN IF NOT EXISTS expected_arrival_at TIMESTAMPTZ;
ALTER TABLE stock_transfers
    ADD COLUMN IF NOT EXISTS notes TEXT NOT NULL DEFAULT '';
ALTER TABLE stock_transfers
    ALTER COLUMN variant_id DROP NOT NULL;
DO $$
BEGIN
    ALTER TABLE stock_transfers DROP CONSTRAINT IF EXISTS chk_stock_transfers_qty;
    ALTER TABLE stock_transfers
        ADD CONSTRAINT chk_stock_transfers_qty CHECK (quantity > 0 AND quantity <= 5000);
END
$$;

-- ============================================================================
-- ІНДЕКСИ ДЛЯ ШВИДКОГО ПОШУКУ ТА ПРОДАКШЕН-ЗАПИТІВ (40 індексів)
-- ============================================================================

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users (LOWER(email));
CREATE INDEX IF NOT EXISTS idx_users_role_location ON users (role, location_id);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens (user_id);
CREATE INDEX IF NOT EXISTS idx_addresses_user_default
    ON addresses (user_id, is_default DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_entity
    ON audit_logs (entity_type, entity_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_actor_created
    ON audit_logs (actor_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_products_category ON products (category_id);
CREATE INDEX IF NOT EXISTS idx_products_status_active ON products (status, is_active);
CREATE INDEX IF NOT EXISTS idx_variants_product ON product_variants (product_id);
CREATE INDEX IF NOT EXISTS idx_product_images_primary
    ON product_images (product_id, is_primary DESC, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_collections_status_sort
    ON collections (status, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_collection_products_product
    ON collection_products (product_id);
CREATE INDEX IF NOT EXISTS idx_lookbooks_collection_sort
    ON lookbooks (collection_id, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_lookbook_products_product
    ON lookbook_products (product_id);
CREATE INDEX IF NOT EXISTS idx_lookbook_subjects_lookbook_sort
    ON lookbook_subjects (lookbook_id, sort_order, id);
CREATE INDEX IF NOT EXISTS idx_lookbook_subject_items_subject_order
    ON lookbook_subject_items (subject_id, layer_order, id);
CREATE INDEX IF NOT EXISTS idx_lookbook_subject_items_product
    ON lookbook_subject_items (product_id);
CREATE INDEX IF NOT EXISTS idx_inventory_variant ON inventory (variant_id);
CREATE INDEX IF NOT EXISTS idx_inventory_low_stock
    ON inventory (location_id, variant_id)
    WHERE (stock_qty - reserved_qty) <= 3;
CREATE INDEX IF NOT EXISTS idx_transfers_locations
    ON stock_transfers (from_location_id, to_location_id);
CREATE INDEX IF NOT EXISTS idx_stock_transfer_items_transfer
    ON stock_transfer_items (transfer_id);
CREATE INDEX IF NOT EXISTS idx_po_supplier ON purchase_orders (supplier_id);
CREATE INDEX IF NOT EXISTS idx_po_items_po ON purchase_order_items (purchase_order_id);
CREATE INDEX IF NOT EXISTS idx_cart_user ON cart_items (user_id);
CREATE INDEX IF NOT EXISTS idx_wishlist_user
    ON wishlist_items (user_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_promo_code_upper ON promo_codes (UPPER(code));
CREATE INDEX IF NOT EXISTS idx_orders_user_id_desc ON orders (user_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_orders_user_promo
    ON orders (user_id, promo_code_id) WHERE promo_code_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_orders_location_status
    ON orders (fulfillment_location_id, status, id DESC);
CREATE INDEX IF NOT EXISTS idx_orders_created_status
    ON orders (created_at DESC, status);
CREATE INDEX IF NOT EXISTS idx_orders_pending_expiry
    ON orders (reserved_until) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items (order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_variant ON order_items (variant_id);
CREATE INDEX IF NOT EXISTS idx_order_status_history_order
    ON order_status_history (order_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_shipments_source_status
    ON shipments (source_location_id, status);
CREATE INDEX IF NOT EXISTS idx_payments_order ON payments (order_id);
CREATE INDEX IF NOT EXISTS idx_payments_provider_created
    ON payments (provider, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_fiscal_receipts_order ON fiscal_receipts (order_id);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox_events (status, created_at);
CREATE INDEX IF NOT EXISTS idx_outbox_pending_retry
    ON outbox_events (next_retry_at NULLS FIRST, created_at ASC)
    WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_webhook_processed_at
    ON webhook_processed_events (processed_at DESC);

-- Індекси Домену 2B (Creative Studio, DAM, Картки Моделей та AI-конвеєр)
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
CREATE INDEX IF NOT EXISTS idx_product_images_source_look
    ON product_images (source_model_look_id)
    WHERE source_model_look_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_lookbooks_media_asset
    ON lookbooks (media_asset_id);
CREATE INDEX IF NOT EXISTS idx_lookbook_subjects_model_look
    ON lookbook_subjects (model_look_id, model_id);
