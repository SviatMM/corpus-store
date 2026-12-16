"""Ідемпотентний сідер і backfill Домену 2B (DAM, Моделі, Фулл-луки, Шаблони)."""

import json
import os
import re
from pathlib import Path
from typing import Any

from core import config as app_config
from core.security import hash_password
from db.connection import get_connection

STATIC_ROOT = Path(__file__).resolve().parents[1] / "static"

SEED_CREATIVE_DEMO_USERS: list[tuple[str, str, str, str, str | None, str, str, str]] = [
    (
        "creative.producer@corpusterrae.ua",
        "creative2026",
        "Лисенко",
        "Артем",
        "Вікторович",
        "+380671000031",
        "creative_producer",
        "standard",
    ),
    (
        "model.talent@corpusterrae.ua",
        "model2026",
        "Романенко",
        "Аліна",
        "Ігорівна",
        "+380671000041",
        "model",
        "standard",
    ),
]

SEED_MEDIA_TEMPLATES: list[dict[str, Any]] = [
    {
        "code": "tpl-product-studio-white",
        "title": "Товарна картка (прозорий RGBA-виріз .webp без фону)",
        "target_asset_kind": "product_studio",
        "generator_tool": "google_flow_nano_banana_3",
        "aspect_ratio": "3:4",
        "target_resolution": "2K",
        "output_format": "webp",
        "output_dir": "/static/assets/media/products",
        "filename_pattern": "ct-{product_slug}.webp",
        "required_ingredients_json": ["brand_reference"],
        "version": 2,
        "prompt_template": (
            "Ghost mannequin studio e-commerce packshot of {product_name} "
            "({product_color}) by CORPUS TERRAE. Pure #FFFFFF seamless background "
            "for clean alpha matting, soft architectural studio lighting, crisp "
            "fabric texture, exact garment silhouette matching SKU category, "
            "subtle SUTURA 3-crossbar mark, zero props, centered 3:4 framing. "
            "Details: {product_description}"
        ),
        "negative_prompt": (
            "colored background, harsh shadow, human model, text watermark, "
            "extra logos, wrong garment category, wrinkled messy layout"
        ),
        "quality_checklist_json": [
            "Видалено білий фон через Apple Vision у прозорий RGBA .webp (alpha=0)",
            "1 товар = 1 унікальний файл ct-{product_slug}.webp (без заглушок!)",
            "Точна категорія, силует і колір SKU (біні=біні, рукавиці=рукавиці)",
            "Перевірено на темному фоні #121110: нуль білої обводки чи залишків фону",
        ],
    },
    {
        "code": "tpl-model-reference-sheet",
        "title": "Референс-карта моделі (4:3 · 3 панелі) для AI-консистентності",
        "target_asset_kind": "model_reference",
        "generator_tool": "google_flow_nano_banana_3",
        "aspect_ratio": "4:3",
        "target_resolution": "2K",
        "output_format": "webp",
        "output_dir": "private://creative/models/{model_slug}/references",
        "filename_pattern": "ref-{model_slug}-{reference_role}.webp",
        "required_ingredients_json": [],
        "prompt_template": (
            "Three-panel 4:3 casting reference sheet of {model_name} "
            "({model_appearance}) on plain #E5E5E5 matte studio wall: "
            "left 1/3 macro front face close-up, middle 1/3 front neck-to-toe "
            "body silhouette in minimal fitted black tank and shorts, right 1/3 "
            "back neck-to-toe body silhouette, even soft daylight."
        ),
        "negative_prompt": (
            "heavy makeup, dramatic colored gel lighting, sunglasses, hats, "
            "busy background, motion blur"
        ),
        "quality_checklist_json": [
            "Чіткі пропорції обличчя й фігури без спотворень лінзи",
            "Збережено виключно у приватній папці storage/creative/models/",
            "Рівне нейтральне освітлення для стабільного переносу в Google Flow",
        ],
    },
    {
        "code": "tpl-model-full-look",
        "title": "Повноростовий студійний фулл-лук моделі (1-до-1 видимість речей)",
        "target_asset_kind": "model_full_look",
        "generator_tool": "google_flow_nano_banana_3",
        "aspect_ratio": "3:4",
        "target_resolution": "2K",
        "output_format": "webp",
        "output_dir": "/static/assets/media/looks",
        "filename_pattern": "look-{look_code}-full.webp",
        "required_ingredients_json": [
            "model_reference",
            "product_studio",
            "brand_reference",
        ],
        "version": 2,
        "prompt_template": (
            "Clean minimalist European fashion e-commerce full-body studio lookbook "
            "portrait of {model_name} ({model_height}, {model_appearance}) wearing "
            "ONLY these simultaneously visible CORPUS TERRAE garments: {items_list}. "
            "Uniform matte #E4E5E7 studio backdrop, diffused studio lighting, 85mm "
            "sharpness, head-to-toe framing showing footwear clearly. Every visible "
            "garment MUST match its attached product_studio cutout pixel-for-pixel "
            "(exact mittens vs gloves, lace boots vs ski boots, beanie vs hood). "
            "Styling notes: {styling_notes}"
        ),
        "negative_prompt": (
            "cropped head, cropped shoes, missing garments, swapped garment type, "
            "distorted hands, glossy plastic skin, neon colors, extra text"
        ),
        "quality_checklist_json": [
            "Кожна річ із is_visible_on_photo=TRUE реально видима і 1-в-1 з ct-*.webp",
            "Приховані шари під курткою/рюкзаки за спиною -> is_visible_on_photo=FALSE",
            "Рюкзаки для PDP знімаються зі спини/3-4, термобілизна — окремим сетом",
            "Обличчя й статура моделі точно збігаються з 3-панельним model_reference",
        ],
    },
    {
        "code": "tpl-editorial-scene",
        "title": "Дизайнерська кампейн-сцена Lookbook (Editorial)",
        "target_asset_kind": "editorial_scene",
        "generator_tool": "google_flow_nano_banana_3",
        "aspect_ratio": "16:9",
        "target_resolution": "2K",
        "output_format": "webp",
        "output_dir": "/static/assets/media/scenes",
        "filename_pattern": "scene-{look_code}.webp",
        "required_ingredients_json": ["model_full_look", "brand_reference"],
        "prompt_template": (
            "Cinematic 35mm architectural fashion campaign frame for CORPUS TERRAE "
            "{collection_title}. Subject {model_name} in exact full-look outfit "
            "({items_list}) placed in atmospheric natural environment: {scene_mood}. "
            "Muted mineral earth tones, film grain, authentic candid movement, "
            "editorial wide composition leaving clean space for hotspot zoom."
        ),
        "negative_prompt": (
            "stock photo aesthetic, oversaturated HDR, AI plastic gloss, "
            "altered garment colors, text overlay"
        ),
        "quality_checklist_json": [
            "Силует і кольори одягу ідентичні базовому model_full_look",
            "Модель читається чітко для наведення хотспота та зуму",
            "Атмосфера й палітра відповідають стилістиці CORPUS TERRAE",
        ],
    },
    {
        "code": "tpl-video-loop-lookbook",
        "title": "Атмосферний відео-луп вітрини (5с)",
        "target_asset_kind": "video_loop",
        "generator_tool": "google_flow_omni_1_2_flash",
        "aspect_ratio": "16:9",
        "target_resolution": "720p",
        "output_format": "mp4",
        "output_dir": "/static/assets/media/video",
        "filename_pattern": "{look_code}-loop.mp4",
        "required_ingredients_json": ["editorial_scene"],
        "prompt_template": (
            "Subtle 5-second seamless atmospheric motion loop starting from the "
            "editorial scene frame: {motion_direction}. Static locked 35mm camera, "
            "natural wind/mist/fabric micro-movement, zero sudden cuts, muted "
            "cinematic color grade."
        ),
        "negative_prompt": (
            "fast camera pan, morphing face, flickering clothes, text overlays, "
            "unnatural warping"
        ),
        "quality_checklist_json": [
            "Перевірено вартість у кредитах Google Flow перед генерацією",
            "Без артефактів морфінгу обличчя чи тканини",
            "Плавний 5-секундний .mp4 цикл готовий до autoplay muted",
        ],
    },
]

SEED_BRAND_MODELS: list[dict[str, Any]] = [
    {
        "code": "MODEL-SVIATOSLAV",
        "slug": "sviatoslav",
        "display_name": "Святослав · Засновник",
        "user_email": "hmarasvatoslav@gmail.com",
        "gender_presentation": "male",
        "height_cm": None,
        "chest_cm": None,
        "waist_cm": None,
        "hips_cm": None,
        "default_top_size": "L",
        "default_bottom_size": "L",
        "default_shoe_size": "43",
        "appearance_prompt": (
            "Founder of CORPUS TERRAE; load private face/body reference photos "
            "from storage/creative/models/sviatoslav/references/"
        ),
        "flow_character_ref": None,
        "bio": "Засновник CORPUS TERRAE та модель фірмових технічних дропів.",
        "avatar_url": None,
        "is_public": True,
        "is_active": True,
    },
    {
        "code": "MODEL-EQUUS-01",
        "slug": "equus-rider",
        "display_name": "Аліна · Equus Editorial",
        "user_email": "model.talent@corpusterrae.ua",
        "gender_presentation": "female",
        "height_cm": 175,
        "chest_cm": 86,
        "waist_cm": 63,
        "hips_cm": 92,
        "default_top_size": "S",
        "default_bottom_size": "S",
        "default_shoe_size": "39",
        "appearance_prompt": (
            "Eastern European female model, 175cm, athletic poised posture, "
            "dark tied hair, sharp editorial features, calm focused gaze."
        ),
        "flow_character_ref": "flow:ct-equus-rider-01",
        "bio": "Головна модель нічної експедиційної серії LOT 001 · EQUUS NIGHT.",
        "avatar_url": "/static/assets/images/subject-01-equus-full.webp",
        "is_public": True,
        "is_active": True,
    },
    {
        "code": "MODEL-CAMP-02",
        "slug": "alpine-camp",
        "display_name": "Данило · Alpine Camp",
        "user_email": None,
        "gender_presentation": "male",
        "height_cm": 184,
        "chest_cm": 100,
        "waist_cm": 82,
        "hips_cm": 98,
        "default_top_size": "L",
        "default_bottom_size": "L",
        "default_shoe_size": "43",
        "appearance_prompt": (
            "Eastern European male alpine model, 184cm, rugged structured build, "
            "short dark hair, calm weathered mountaineer expression."
        ),
        "flow_character_ref": "flow:ct-alpine-camp-02",
        "bio": "Модель високогірної табірної капсули LOT 001 · HELI CAMP (-20°C).",
        "avatar_url": "/static/assets/images/subject-02-camp-full.webp",
        "is_public": True,
        "is_active": True,
    },
    {
        "code": "MODEL-COULOIR-03",
        "slug": "couloir-rider",
        "display_name": "Марко · Couloir Alpine",
        "user_email": None,
        "gender_presentation": "male",
        "height_cm": 182,
        "chest_cm": 98,
        "waist_cm": 80,
        "hips_cm": 96,
        "default_top_size": "M",
        "default_bottom_size": "M",
        "default_shoe_size": "42",
        "appearance_prompt": (
            "Eastern European male freeride athlete model, 182cm, lean agile "
            "frame, crisp technical mountain stance."
        ),
        "flow_character_ref": "flow:ct-couloir-rider-03",
        "bio": "Модель технічного гірськолижного комплекту LOT 001 · COULOIR MIST.",
        "avatar_url": "/static/assets/images/subject-03-couloir-full.webp",
        "is_public": True,
        "is_active": True,
    },
]

_LOT05_SUBJECT_TO_MODEL = {
    "EQUUS-RIDER-01": ("MODEL-EQUUS-01", "LOOK-EQUUS-01"),
    "CAMP-ALPINIST-01": ("MODEL-CAMP-02", "LOOK-CAMP-02"),
    "COULOIR-RIDER-01": ("MODEL-COULOIR-03", "LOOK-COULOIR-03"),
}

_EXT_TO_MIME = {
    ".webp": ("image", "image/webp"),
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".svg": ("image", "image/svg+xml"),
    ".mp4": ("video", "video/mp4"),
    ".webm": ("video", "video/webm"),
}


def _is_production_env() -> bool:
    """Перевірити, чи працює застосунок у production-середовищі."""
    return (
        app_config.settings.app_env == "production"
        or os.getenv("APP_ENV", "").strip().lower() == "production"
    )


def _derive_asset_code(prefix: str, url: str) -> str:
    """Сформувати стабільний унікальний код DAM-асету з префікса й імені файлу."""
    stem = Path(url).stem.lower()
    clean = re.sub(r"[^a-z0-9_-]+", "-", stem).strip("-") or "asset"
    return f"{prefix}-{clean}"[:80]


def _inspect_static_file(url: str) -> tuple[str, str, int | None]:
    """Визначити media_type, mime_type і реальний розмір файлу в src/static/."""
    ext = Path(url).suffix.lower()
    media_type, mime_type = _EXT_TO_MIME.get(ext, ("image", "image/webp"))
    size_bytes: int | None = None
    if url.startswith("/static/"):
        rel = url.removeprefix("/static/")
        candidate = (STATIC_ROOT / rel).resolve()
        if candidate.is_relative_to(STATIC_ROOT.resolve()) and candidate.is_file():
            size_bytes = candidate.stat().st_size
    return media_type, mime_type, size_bytes


def _upsert_media_asset(
    cur: Any,
    *,
    code: str,
    asset_kind: str,
    url: str,
    alt_text: str = "",
    aspect_ratio: str | None = None,
    source_type: str = "brand_static",
    status: str = "published",
    is_public: bool = True,
    template_id: int | None = None,
    created_by_user_id: int | None = None,
) -> int:
    """Ідемпотентно створити або отримати запис у media_assets за унікальним URL."""
    # 1. Якщо асет із таким URL уже існує — оновлюємо size_bytes з диска і повертаємо ID
    _, _, live_size = _inspect_static_file(url)
    cur.execute("SELECT id, size_bytes FROM media_assets WHERE url = %s", (url,))
    existing = cur.fetchone()
    if existing is not None:
        if live_size is not None and existing["size_bytes"] != live_size:
            cur.execute(
                "UPDATE media_assets SET size_bytes = %s WHERE id = %s",
                (live_size, existing["id"]),
            )
        return int(existing["id"])

    # 2. Визначаємо MIME і розмір файлу на диску та вставляємо новий запис DAM
    media_type, mime_type, size_bytes = _inspect_static_file(url)
    candidate_code = code
    cur.execute("SELECT 1 FROM media_assets WHERE code = %s", (candidate_code,))
    if cur.fetchone() is not None:
        ext_tag = Path(url).suffix.lstrip(".").lower() or "f"
        candidate_code = f"{code[:72]}-{ext_tag}"

    cur.execute(
        """
        INSERT INTO media_assets (
            code, asset_kind, media_type, url, mime_type, size_bytes,
            aspect_ratio, alt_text, source_type, template_id, status,
            is_public, created_by_user_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (url) DO UPDATE SET
            size_bytes = COALESCE(media_assets.size_bytes, EXCLUDED.size_bytes)
        RETURNING id
        """,
        (
            candidate_code,
            asset_kind,
            media_type,
            url,
            mime_type,
            size_bytes,
            aspect_ratio,
            alt_text[:300],
            source_type,
            template_id,
            status,
            is_public,
            created_by_user_id,
        ),
    )
    return int(cur.fetchone()["id"])


def seed_creative_domain(cur: Any) -> dict[str, int]:
    """Синхронізувати ролі, шаблони, DAM backfill, картки моделей і фулл-луки у TX."""
    # 1. Додаємо демо-користувачів creative_producer і model (лише у non-production)
    if not _is_production_env():
        for (
            email,
            raw_pwd,
            last_name,
            first_name,
            middle_name,
            phone,
            role,
            tier,
        ) in SEED_CREATIVE_DEMO_USERS:
            full_name = f"{last_name} {first_name}".strip()
            cur.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO users (
                        email, password_hash, full_name, last_name, first_name,
                        middle_name, phone, role, customer_tier, location_id
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NULL)
                    """,
                    (
                        email,
                        hash_password(raw_pwd),
                        full_name,
                        last_name,
                        first_name,
                        middle_name,
                        phone,
                        role,
                        tier,
                    ),
                )

    cur.execute(
        "SELECT id FROM users WHERE LOWER(email) = %s",
        ("creative.producer@corpusterrae.ua",),
    )
    producer_row = cur.fetchone()
    producer_id = int(producer_row["id"]) if producer_row else None

    # 2. Ідемпотентно засідимо 5 канонічних шаблонів генерації у media_templates
    template_ids: dict[str, int] = {}
    for tpl in SEED_MEDIA_TEMPLATES:
        cur.execute(
            """
            INSERT INTO media_templates (
                code, title, target_asset_kind, generator_tool, aspect_ratio,
                target_resolution, output_format, output_dir, filename_pattern,
                required_ingredients_json, prompt_template, negative_prompt,
                quality_checklist_json, version, is_active, created_by_user_id
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s::jsonb, %s, %s, %s::jsonb, %s, TRUE, %s
            )
            ON CONFLICT (code) DO UPDATE SET
                title = EXCLUDED.title,
                target_asset_kind = EXCLUDED.target_asset_kind,
                generator_tool = EXCLUDED.generator_tool,
                aspect_ratio = EXCLUDED.aspect_ratio,
                target_resolution = EXCLUDED.target_resolution,
                output_format = EXCLUDED.output_format,
                output_dir = EXCLUDED.output_dir,
                filename_pattern = EXCLUDED.filename_pattern,
                required_ingredients_json = EXCLUDED.required_ingredients_json,
                prompt_template = EXCLUDED.prompt_template,
                negative_prompt = EXCLUDED.negative_prompt,
                quality_checklist_json = EXCLUDED.quality_checklist_json,
                version = GREATEST(media_templates.version, EXCLUDED.version)
            RETURNING id
            """,
            (
                tpl["code"],
                tpl["title"],
                tpl["target_asset_kind"],
                tpl["generator_tool"],
                tpl["aspect_ratio"],
                tpl["target_resolution"],
                tpl["output_format"],
                tpl["output_dir"],
                tpl["filename_pattern"],
                json.dumps(tpl["required_ingredients_json"], ensure_ascii=False),
                tpl["prompt_template"],
                tpl["negative_prompt"],
                json.dumps(tpl["quality_checklist_json"], ensure_ascii=False),
                int(tpl.get("version", 1)),
                producer_id,
            ),
        )
        template_ids[tpl["code"]] = int(cur.fetchone()["id"])

    # 3. Backfill базових брендових референсів і відео вітрини в media_assets
    asset_id_by_url: dict[str, int] = {}
    static_brand_assets = [
        (
            "brand-sutura-logo-webp",
            "brand_reference",
            "/static/assets/images/sutura-logo.webp",
            "Фірмовий знак SUTURA CORPUS TERRAE",
            "1:1",
            None,
        ),
        (
            "brand-sutura-logo-svg",
            "brand_reference",
            "/static/assets/images/sutura-logo.svg",
            "Векторний логотип SUTURA CORPUS TERRAE",
            "1:1",
            None,
        ),
        (
            "video-ascent-night",
            "video_loop",
            "/static/assets/video/ascent-night.mp4",
            "Атмосферний відео-луп Entry Gate CORPUS TERRAE",
            "16:9",
            template_ids.get("tpl-video-loop-lookbook"),
        ),
    ]
    for code, kind, url, alt_text, ratio, tpl_id in static_brand_assets:
        rel = url.removeprefix("/static/")
        if (STATIC_ROOT / rel).is_file():
            asset_id_by_url[url] = _upsert_media_asset(
                cur,
                code=code,
                asset_kind=kind,
                url=url,
                alt_text=alt_text,
                aspect_ratio=ratio,
                source_type="brand_static",
                status="published",
                is_public=True,
                template_id=tpl_id,
                created_by_user_id=producer_id,
            )

    # 4. Backfill product_images -> media_assets і проставлення media_asset_id
    cur.execute(
        """
        SELECT DISTINCT ON (pi.url) pi.url, p.name, p.status
        FROM product_images pi
        JOIN products p ON p.id = pi.product_id
        WHERE pi.image_role = 'product_studio'
        ORDER BY pi.url, (p.status = 'published') DESC, pi.id
        """
    )
    for row in cur.fetchall():
        url = row["url"]
        asset_status = "published" if row["status"] == "published" else "draft"
        aid = _upsert_media_asset(
            cur,
            code=_derive_asset_code("prod", url),
            asset_kind="product_studio",
            url=url,
            alt_text=f"Студійна картка {row['name']}",
            aspect_ratio="3:4",
            source_type="ai_generated",
            status=asset_status,
            is_public=True,
            template_id=template_ids.get("tpl-product-studio-white"),
            created_by_user_id=producer_id,
        )
        asset_id_by_url[url] = aid
        cur.execute(
            """
            UPDATE product_images
            SET media_asset_id = %s
            WHERE url = %s AND media_asset_id IS NULL
            """,
            (aid, url),
        )

    # 5. Backfill lookbooks -> media_assets та collections.cover_media_asset_id
    cur.execute(
        """
        SELECT lb.id, lb.code, lb.title, lb.image_url, c.status AS col_status
        FROM lookbooks lb
        JOIN collections c ON c.id = lb.collection_id
        ORDER BY lb.id
        """
    )
    lookbook_asset_by_id: dict[int, int] = {}
    for row in cur.fetchall():
        url = row["image_url"]
        aid = _upsert_media_asset(
            cur,
            code=_derive_asset_code("scene", url),
            asset_kind="editorial_scene",
            url=url,
            alt_text=f"Дизайнерська сцена Lookbook {row['title']}",
            aspect_ratio="16:9",
            source_type="ai_generated",
            status="published" if row["col_status"] == "published" else "draft",
            is_public=True,
            template_id=template_ids.get("tpl-editorial-scene"),
            created_by_user_id=producer_id,
        )
        asset_id_by_url[url] = aid
        lookbook_asset_by_id[int(row["id"])] = aid
        cur.execute(
            """
            UPDATE lookbooks
            SET media_asset_id = %s
            WHERE id = %s AND media_asset_id IS NULL
            """,
            (aid, row["id"]),
        )

    cur.execute(
        """
        SELECT id, title, cover_image_url, status
        FROM collections
        WHERE cover_image_url IS NOT NULL
        """
    )
    for row in cur.fetchall():
        url = row["cover_image_url"]
        cover_aid: int | None = asset_id_by_url.get(url)
        if cover_aid is None:
            cover_aid = _upsert_media_asset(
                cur,
                code=_derive_asset_code("cover", url),
                asset_kind="editorial_scene",
                url=url,
                alt_text=f"Обкладинка колекції {row['title']}",
                aspect_ratio="16:9",
                source_type="ai_generated",
                status="published" if row["status"] == "published" else "draft",
                is_public=True,
                created_by_user_id=producer_id,
            )
            asset_id_by_url[url] = cover_aid
        cur.execute(
            """
            UPDATE collections
            SET cover_media_asset_id = %s
            WHERE id = %s AND cover_media_asset_id IS NULL
            """,
            (cover_aid, row["id"]),
        )

    # 6. Backfill lookbook_subjects.portrait_image_url -> media_assets (model_full_look)
    cur.execute(
        """
        SELECT ls.id, ls.lookbook_id, ls.code, ls.title, ls.portrait_image_url,
               ls.sort_order, lb.collection_id, c.status AS col_status
        FROM lookbook_subjects ls
        JOIN lookbooks lb ON lb.id = ls.lookbook_id
        JOIN collections c ON c.id = lb.collection_id
        ORDER BY ls.id
        """
    )
    subject_rows = cur.fetchall()
    subject_asset_by_id: dict[int, int] = {}
    for row in subject_rows:
        url = row["portrait_image_url"]
        aid = _upsert_media_asset(
            cur,
            code=_derive_asset_code("full-look", url),
            asset_kind="model_full_look",
            url=url,
            alt_text=f"Фулл-лук моделі: {row['title']}",
            aspect_ratio="3:4",
            source_type="ai_generated",
            status="published" if row["col_status"] == "published" else "draft",
            is_public=True,
            template_id=template_ids.get("tpl-model-full-look"),
            created_by_user_id=producer_id,
        )
        asset_id_by_url[url] = aid
        subject_asset_by_id[int(row["id"])] = aid
        cur.execute(
            """
            UPDATE lookbook_subjects
            SET portrait_media_asset_id = %s
            WHERE id = %s AND portrait_media_asset_id IS NULL
            """,
            (aid, row["id"]),
        )

    # 7. Ідемпотентно створюємо 4 картки моделей (включно з MODEL-SVIATOSLAV)
    model_ids_by_code: dict[str, int] = {}
    model_meta_by_code: dict[str, dict[str, Any]] = {}
    for mdl in SEED_BRAND_MODELS:
        linked_user_id: int | None = None
        if mdl["user_email"]:
            cur.execute(
                "SELECT id FROM users WHERE LOWER(email) = %s",
                (mdl["user_email"].lower(),),
            )
            u_row = cur.fetchone()
            if u_row is not None:
                linked_user_id = int(u_row["id"])

        avatar_asset_id = (
            asset_id_by_url.get(mdl["avatar_url"]) if mdl["avatar_url"] else None
        )
        cur.execute(
            """
            INSERT INTO brand_models (
                code, slug, display_name, user_id, gender_presentation,
                height_cm, chest_cm, waist_cm, hips_cm,
                default_top_size, default_bottom_size, default_shoe_size,
                appearance_prompt, flow_character_ref, bio, avatar_asset_id,
                is_public, is_active, created_by_user_id
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s
            )
            ON CONFLICT (code) DO UPDATE SET
                user_id = COALESCE(brand_models.user_id, EXCLUDED.user_id),
                bio = CASE
                    WHEN strpos(brand_models.bio, 'storage/creative/') > 0
                    THEN EXCLUDED.bio
                    ELSE brand_models.bio
                END,
                avatar_asset_id = COALESCE(
                    brand_models.avatar_asset_id,
                    EXCLUDED.avatar_asset_id
                )
            RETURNING id, height_cm, default_top_size
            """,
            (
                mdl["code"],
                mdl["slug"],
                mdl["display_name"],
                linked_user_id,
                mdl["gender_presentation"],
                mdl["height_cm"],
                mdl["chest_cm"],
                mdl["waist_cm"],
                mdl["hips_cm"],
                mdl["default_top_size"],
                mdl["default_bottom_size"],
                mdl["default_shoe_size"],
                mdl["appearance_prompt"],
                mdl["flow_character_ref"],
                mdl["bio"],
                avatar_asset_id,
                mdl["is_public"],
                mdl["is_active"],
                producer_id,
            ),
        )
        saved_model = cur.fetchone()
        model_ids_by_code[mdl["code"]] = int(saved_model["id"])
        model_meta_by_code[mdl["code"]] = saved_model

    # 8. Backfill model_looks + model_look_items для існуючих персонажів LOT 005
    looks_synced = 0
    brand_logo_id = asset_id_by_url.get("/static/assets/images/sutura-logo.webp")

    for subj in subject_rows:
        mapping = _LOT05_SUBJECT_TO_MODEL.get(subj["code"])
        if mapping is None:
            continue
        model_code, look_code = mapping
        model_id = model_ids_by_code.get(model_code)
        if model_id is None:
            continue
        full_look_asset_id = subject_asset_by_id.get(int(subj["id"]))
        look_status = "published" if subj["col_status"] == "published" else "draft"

        cur.execute(
            """
            INSERT INTO model_looks (
                code, title, subtitle, model_id, collection_id,
                full_look_asset_id, status, styling_notes, sort_order,
                created_by_user_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (code) DO UPDATE SET
                full_look_asset_id = COALESCE(
                    model_looks.full_look_asset_id,
                    EXCLUDED.full_look_asset_id
                ),
                status = CASE
                    WHEN model_looks.status = 'draft' AND EXCLUDED.status = 'published'
                    THEN 'published'
                    ELSE model_looks.status
                END
            RETURNING id
            """,
            (
                look_code,
                subj["title"],
                f"Пошаровий фулл-лук · {subj['code']}",
                model_id,
                subj["collection_id"],
                full_look_asset_id,
                look_status,
                "Імпортовано зі стартової сцени LOT 001 · SUTURA.",
                int(subj["sort_order"]),
                producer_id,
            ),
        )
        look_id = int(cur.fetchone()["id"])
        looks_synced += 1

        # Прив'язуємо lookbook_subjects до model_id та model_look_id
        cur.execute(
            """
            UPDATE lookbook_subjects
            SET model_id = COALESCE(model_id, %s),
                model_look_id = COALESCE(model_look_id, %s)
            WHERE id = %s
            """,
            (model_id, look_id, subj["id"]),
        )

        # Копіюємо пошарові елементи з lookbook_subject_items у model_look_items
        cur.execute(
            """
            SELECT lsi.product_id, lsi.layer_group, lsi.layer_order, lsi.layer_note
            FROM lookbook_subject_items lsi
            WHERE lsi.subject_id = %s
            ORDER BY lsi.layer_order, lsi.id
            """,
            (subj["id"],),
        )
        subj_items = cur.fetchall()
        m_meta = model_meta_by_code.get(model_code, {})
        pref_size = m_meta.get("default_top_size") or ""
        m_height = m_meta.get("height_cm")

        for item in subj_items:
            cur.execute(
                """
                SELECT id, size
                FROM product_variants
                WHERE product_id = %s AND is_active = TRUE
                ORDER BY (size = %s) DESC, id ASC
                LIMIT 1
                """,
                (item["product_id"], pref_size),
            )
            var_row = cur.fetchone()
            variant_id = int(var_row["id"]) if var_row else None
            worn_note = ""
            if var_row and m_height:
                worn_note = f"На моделі {m_height} см, розмір {var_row['size']}"
            elif var_row:
                worn_note = f"Розмір {var_row['size']}"

            cur.execute(
                """
                INSERT INTO model_look_items (
                    model_look_id, product_id, variant_id, layer_group,
                    layer_order, worn_size_note, layer_note
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (model_look_id, product_id) DO NOTHING
                """,
                (
                    look_id,
                    item["product_id"],
                    variant_id,
                    item["layer_group"],
                    item["layer_order"],
                    worn_note,
                    item["layer_note"],
                ),
            )

            # Фіксуємо родовід: product_studio -> model_full_look
            if full_look_asset_id is not None:
                cur.execute(
                    """
                    SELECT media_asset_id
                    FROM product_images
                    WHERE product_id = %s AND media_asset_id IS NOT NULL
                    ORDER BY is_primary DESC, sort_order, id
                    LIMIT 1
                    """,
                    (item["product_id"],),
                )
                pimg_row = cur.fetchone()
                if pimg_row and int(pimg_row["media_asset_id"]) != full_look_asset_id:
                    cur.execute(
                        """
                        INSERT INTO media_asset_sources (
                            target_asset_id, source_asset_id, relation_role, notes
                        )
                        VALUES (%s, %s, 'reference_product', 'Товар у складі фулл-лука')
                        ON CONFLICT (target_asset_id, source_asset_id, relation_role)
                            DO NOTHING
                        """,
                        (full_look_asset_id, int(pimg_row["media_asset_id"])),
                    )

        # Фіксуємо родовід: model_full_look + brand_logo -> editorial_scene
        scene_asset_id = lookbook_asset_by_id.get(int(subj["lookbook_id"]))
        if (
            scene_asset_id is not None
            and full_look_asset_id is not None
            and scene_asset_id != full_look_asset_id
        ):
            cur.execute(
                """
                INSERT INTO media_asset_sources (
                    target_asset_id, source_asset_id, relation_role, notes
                )
                VALUES (%s, %s, 'base_full_look', 'Базовий фулл-лук персонажа сцени')
                ON CONFLICT (target_asset_id, source_asset_id, relation_role)
                    DO NOTHING
                """,
                (scene_asset_id, full_look_asset_id),
            )
        if (
            scene_asset_id is not None
            and brand_logo_id is not None
            and scene_asset_id != brand_logo_id
        ):
            cur.execute(
                """
                INSERT INTO media_asset_sources (
                    target_asset_id, source_asset_id, relation_role, notes
                )
                VALUES (%s, %s, 'reference_brand', 'Еталонний символ бренду SUTURA')
                ON CONFLICT (target_asset_id, source_asset_id, relation_role)
                    DO NOTHING
                """,
                (scene_asset_id, brand_logo_id),
            )

    return {
        "templates": len(template_ids),
        "media_assets": len(asset_id_by_url),
        "models": len(model_ids_by_code),
        "model_looks": looks_synced,
    }


def seed_creative() -> dict[str, int]:
    """Запустити ідемпотентний backfill Домену 2B в окремій ACID-транзакції."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        return seed_creative_domain(cur)


def main() -> None:
    """CLI-точка входу для ідемпотентної синхронізації DAM, моделей і шаблонів."""
    summary = seed_creative()
    print(
        "OK: Домен Creative & DAM синхронізовано — "
        f"шаблонів: {summary['templates']}, "
        f"медіа-асетів: {summary['media_assets']}, "
        f"карток моделей: {summary['models']}, "
        f"фулл-луків: {summary['model_looks']}."
    )


if __name__ == "__main__":
    main()
