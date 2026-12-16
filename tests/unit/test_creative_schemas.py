"""Юніт-тести Pydantic DTO, безпеки шляхів, magic bytes і рендера промптів DAM."""

import pytest
from pydantic import ValidationError

from schemas.creative import (
    BrandModelCreate,
    InboxIngestRequest,
    MediaAssetCreate,
    MediaTemplateCreate,
    ModelLookCreate,
    ModelLookItemInput,
)
from services.creative_service import (
    matches_media_magic,
    render_prompt_template,
    resolve_local_asset_path,
)


def test_media_asset_schema_enforces_safe_url_and_mime_pair() -> None:
    """MediaAssetCreate блокує Path Traversal, небезпечні URL і розбіжний MIME."""
    # 1. Валідний приватний референс і валідне відео проходять без помилок
    priv = MediaAssetCreate(
        code="ref-sviatoslav-01",
        asset_kind="model_reference",
        media_type="image",
        url="private://creative/models/sviatoslav/references/face.webp",
        mime_type="image/webp",
        is_public=False,
    )
    assert priv.url.startswith("private://creative/")

    vid = MediaAssetCreate(
        code="vid-loop-01",
        asset_kind="video_loop",
        media_type="video",
        url="/static/assets/video/ascent-night.mp4",
        mime_type="video/mp4",
    )
    assert vid.media_type == "video"

    # 2. Path Traversal і javascript: URL відхиляються
    for bad_url in (
        "/static/../.env",
        "private://creative/../../etc/passwd",
        "javascript:alert(1)",
        "http://insecure.example/a.webp",
    ):
        with pytest.raises(ValidationError):
            MediaAssetCreate(
                code="bad-url",
                asset_kind="product_studio",
                url=bad_url,
            )

    # 3. Невідповідність media_type <-> mime_type (відео з image/webp) відхиляється
    with pytest.raises(ValidationError):
        MediaAssetCreate(
            code="bad-mime",
            asset_kind="video_loop",
            media_type="video",
            url="/static/assets/video/bad.mp4",
            mime_type="image/webp",
        )


def test_brand_model_and_look_schemas_enforce_bounds_and_uniqueness() -> None:
    """BrandModelCreate й ModelLookCreate перевіряють межі, extra='forbid' і дублі."""
    # 1. Заборонені зайві поля та некоректний зріст
    with pytest.raises(ValidationError):
        BrandModelCreate(
            code="MDL-BAD",
            slug="bad-model",
            display_name="Test Model",
            height_cm=99,
        )
    with pytest.raises(ValidationError):
        BrandModelCreate(
            code="MDL-EXTRA",
            slug="extra-model",
            display_name="Test Model",
            unknown_field="nope",  # type: ignore[call-arg]
        )

    # 2. Дублікат product_id в межах одного фулл-лука заборонений
    with pytest.raises(ValidationError):
        ModelLookCreate(
            code="LOOK-DUP",
            title="Duplicate Test",
            model_id=1,
            items=[
                ModelLookItemInput(product_id=10, layer_group="base", layer_order=1),
                ModelLookItemInput(product_id=10, layer_group="shell", layer_order=2),
            ],
        )


def test_inbox_ingest_and_template_dir_reject_traversal() -> None:
    """InboxIngestRequest та MediaTemplateCreate блокують слеші й '..'."""
    with pytest.raises(ValidationError):
        InboxIngestRequest(
            inbox_filename="../secret.png",
            asset_code="bad-ingest",
            asset_kind="model_reference",
        )

    with pytest.raises(ValidationError):
        MediaTemplateCreate(
            code="tpl-bad-dir",
            title="Bad Dir Template",
            target_asset_kind="product_studio",
            generator_tool="google_flow_nano_banana_3",
            output_dir="/etc/passwd",
            filename_pattern="{product_slug}.webp",
            prompt_template="Studio packshot of {product_name}",
        )


def test_render_prompt_template_is_immune_to_format_string_traversal() -> None:
    """render_prompt_template підставляє лише [a-z0-9_] без доступу до атрибутів."""
    # 1. Спроба format-string traversal залишається нешкідливим текстом
    tpl = (
        "Model {model_name} wearing {items_list} "
        "hack={model_name.__class__.__init__.__globals__}"
    )
    rendered = render_prompt_template(
        tpl,
        {"model_name": "Sviatoslav", "items_list": "Terroni Shell"},
    )
    assert "Model Sviatoslav wearing Terroni Shell" in rendered
    assert "{model_name.__class__.__init__.__globals__}" in rendered


def test_matches_media_magic_and_local_path_resolution() -> None:
    """matches_media_magic розпізнає PNG/JPEG/WebP/MP4/WebM і відкидає підробку."""
    # 1. Валідні сигнатури кожного формату
    assert matches_media_magic(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, "image/png")
    assert matches_media_magic(b"\xff\xd8\xff\xe0" + b"\x00" * 100, "image/jpeg")
    webp_raw = b"RIFF\x24\x00\x00\x00WEBP" + b"\x00" * 100
    assert matches_media_magic(webp_raw, "image/webp")
    assert matches_media_magic(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100, "video/mp4")
    assert matches_media_magic(b"\x1a\x45\xdf\xa3" + b"\x00" * 100, "video/webm")

    # 2. Підробка заголовків відхиляється
    assert not matches_media_magic(b"<html>not an image</html>", "image/webp")
    assert not matches_media_magic(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, "video/mp4")

    # 3. Локальний шлях коректно розв'язується для /static/ і private://creative/
    p_pub = resolve_local_asset_path("/static/assets/images/sutura-logo.webp")
    p_priv = resolve_local_asset_path(
        "private://creative/models/sviatoslav/references/face.webp"
    )
    assert p_pub is not None
    assert p_pub.name == "sutura-logo.webp"
    assert p_priv is not None
    assert "storage/creative/models/sviatoslav" in str(p_priv)
    assert resolve_local_asset_path("https://cdn.example.com/a.webp") is None


def test_security_regressions_private_public_flag_double_slash_and_quantize() -> None:
    """Регресійні тести на приватність URL, подвійний слеш, патерни й duration_sec."""
    from decimal import Decimal

    # 1. private:// автоматично отримує is_public=False і забороняє явний is_public=True
    auto_priv = MediaAssetCreate(
        code="auto-priv-ref",
        asset_kind="model_reference",
        url="private://creative/models/sviatoslav/references/sheet.webp",
    )
    assert auto_priv.is_public is False

    with pytest.raises(ValidationError):
        MediaAssetCreate(
            code="bad-priv-pub",
            asset_kind="model_reference",
            url="private://creative/models/sviatoslav/references/sheet.webp",
            is_public=True,
        )

    # 2. Подвійні слеші після префікса та патерн із '/' відхиляються
    for bad in ("/static//etc/passwd", "private://creative//x.webp"):
        with pytest.raises(ValidationError):
            MediaAssetCreate(code="bad-dbl", asset_kind="product_studio", url=bad)

    with pytest.raises(ValidationError):
        MediaTemplateCreate(
            code="tpl-bad-pat",
            title="Bad Pattern",
            target_asset_kind="product_studio",
            generator_tool="google_flow_nano_banana_3",
            aspect_ratio="4:3",
            output_dir="/static/assets/media/products",
            filename_pattern="../../js/{product_slug}.webp",
            prompt_template="Valid prompt template text",
        )

    # 3. 4:3 підтримується, а duration_sec=0.001 (округлюється до 0.00) відхиляється
    tpl_43 = MediaTemplateCreate(
        code="tpl-ref-43",
        title="Model Sheet 4:3",
        target_asset_kind="model_reference",
        generator_tool="google_flow_nano_banana_3",
        aspect_ratio="4:3",
        output_dir="private://creative/models/{model_slug}/references",
        filename_pattern="ref-{model_slug}.webp",
        prompt_template="Three-panel 4:3 casting sheet of {model_name}",
    )
    assert tpl_43.aspect_ratio == "4:3"

    with pytest.raises(ValidationError):
        MediaAssetCreate(
            code="bad-dur",
            asset_kind="video_loop",
            media_type="video",
            url="/static/assets/media/video/tiny.mp4",
            mime_type="video/mp4",
            duration_sec=Decimal("0.001"),
        )
