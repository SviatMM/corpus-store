"""Pydantic v2 DTO-схеми Домену 2B: Creative Studio, DAM, Моделі, Луки й AI-шаблони."""

import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from schemas.catalog_studio import LayerGroup

AssetKind = Literal[
    "product_studio",
    "product_detail",
    "product_on_model",
    "editorial_scene",
    "model_full_look",
    "model_reference",
    "brand_reference",
    "video_loop",
]
MediaType = Literal["image", "video"]
MediaMimeType = Literal[
    "image/webp",
    "image/png",
    "image/jpeg",
    "image/svg+xml",
    "video/mp4",
    "video/webm",
]
UploadContentType = Literal[
    "image/webp",
    "image/png",
    "image/jpeg",
    "video/mp4",
    "video/webm",
]
CreativeStatus = Literal["draft", "ready", "published", "archived"]
SourceType = Literal["manual_upload", "ai_generated", "photoshoot", "brand_static"]
GeneratorTool = Literal[
    "google_flow_nano_banana_3",
    "google_flow_omni_1_2_flash",
    "google_flow_veo_3_1_lite",
    "manual_studio",
    "external_ai",
]
AspectRatio = Literal["3:4", "4:3", "4:5", "1:1", "16:9", "9:16", "2:3", "custom"]
TemplateAspectRatio = Literal["3:4", "4:3", "4:5", "1:1", "16:9", "9:16", "2:3"]
OutputFormat = Literal["webp", "mp4", "png", "jpg"]
RelationRole = Literal[
    "reference_model",
    "reference_product",
    "reference_brand",
    "reference_style",
    "base_full_look",
    "base_scene_frame",
]
ReferenceRole = Literal[
    "face_front",
    "face_profile",
    "face_three_quarter",
    "full_body_neutral",
    "pose_ref",
    "style_ref",
]
BriefStatus = Literal["queued", "in_progress", "completed", "cancelled"]
GenderPresentation = Literal["male", "female", "unisex", "non_binary"]

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")


def validate_safe_media_url(value: str) -> str:
    """Перевірити, що URL належить до /static/, private://creative/ або https://."""
    # 1. Очищуємо рядок і забороняємо порожні значення, '..' та '\'
    clean = value.strip()
    if not clean:
        raise ValueError("URL медіа-асету не може бути порожнім")
    if ".." in clean or "\\" in clean:
        raise ValueError("Небезпечний шлях медіа-асету (заборонено '..' та '\\')")

    # 2. Перевіряємо дозволені префікси схем без подвійних слешів після префікса
    if clean.startswith("/static/"):
        rel = clean.removeprefix("/static/")
        if not rel or rel.startswith("/"):
            raise ValueError("Некоректний відносний шлях після /static/")
        return clean
    if clean.startswith("private://creative/"):
        rel = clean.removeprefix("private://creative/")
        if not rel or rel.startswith("/"):
            raise ValueError("Некоректний шлях після private://creative/")
        return clean
    if clean.startswith("https://"):
        if len(clean) <= len("https://"):
            raise ValueError("Некоректний HTTPS URL медіа-асету")
        return clean
    raise ValueError(
        "URL медіа-асету має починатися з /static/, private://creative/ або https://"
    )


def validate_safe_output_dir(value: str) -> str:
    """Перевірити, що директорія шаблону належить до /static/ або private://creative/."""
    clean = value.strip().rstrip("/")
    if len(clean) < 8 or len(clean) > 200:
        raise ValueError("Шлях директорії має містити від 8 до 200 символів")
    if ".." in clean or "\\" in clean:
        raise ValueError("Небезпечний шлях директорії шаблону")
    if clean.startswith("/static/"):
        rel = clean.removeprefix("/static/")
        if not rel or rel.startswith("/") or "//" in rel:
            raise ValueError("Некоректний відносний шлях директорії після /static/")
        return clean
    if clean.startswith("private://creative/"):
        rel = clean.removeprefix("private://creative/")
        if not rel or rel.startswith("/") or "//" in rel:
            raise ValueError("Некоректний шлях після private://creative/")
        return clean
    raise ValueError(
        "Директорія шаблону має починатися з /static/ або private://creative/"
    )


def _check_non_empty_stripped(value: str, *, min_len: int = 1) -> str:
    """Очистити рядок від пробілів та перевірити мінімальну довжину."""
    clean = value.strip()
    if len(clean) < min_len:
        raise ValueError(f"Поле має містити щонайменше {min_len} символи(ів)")
    return clean


def _check_safe_filename_pattern(value: str) -> str:
    """Перевірити, що filename_pattern є односегментним без '/', '\\' та '..'."""
    clean = _check_non_empty_stripped(value, min_len=2)
    if "/" in clean or "\\" in clean or ".." in clean:
        raise ValueError(
            "filename_pattern має бути односегментним без '/', '\\' та '..'"
        )
    return clean


def _quantize_duration_sec(value: Decimal | None) -> Decimal | None:
    """Округлити duration_sec до NUMERIC(6, 2) та перевірити межу 0.01..600.00."""
    if value is None:
        return None
    quantized = value.quantize(Decimal("0.01"))
    if quantized < Decimal("0.01") or quantized > Decimal("600.00"):
        raise ValueError("Тривалість відео має бути в межах 0.01..600.00 с")
    return quantized


def _normalize_slug(value: str, *, max_len: int = 120) -> str:
    """Нормалізувати slug до нижнього регістру й перевірити канонічний формат."""
    clean = value.strip().lower()
    if len(clean) < 2 or len(clean) > max_len:
        raise ValueError(f"Код/slug має містити від 2 до {max_len} символів")
    if not _SLUG_RE.match(clean):
        raise ValueError(
            "Код/slug має містити лише малі латинські літери, цифри, дефіс або _"
        )
    return clean


def _coerce_empty(value: object) -> object:
    """Перетворити None на порожній рядок для опційних текстових полів."""
    return "" if value is None else value


def _check_media_mime_pair(media_type: str, mime_type: str) -> None:
    """Гарантувати узгодженість media_type і mime_type (chk_media_assets_type_mime)."""
    if media_type == "image" and not mime_type.startswith("image/"):
        raise ValueError("Для media_type='image' потрібний image/* MIME-тип")
    if media_type == "video" and not mime_type.startswith("video/"):
        raise ValueError("Для media_type='video' потрібний video/* MIME-тип")


class BrandModelCreate(BaseModel):
    """Схема створення картки моделі бренду (Talent Profile)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=40)
    slug: str = Field(min_length=2, max_length=120)
    display_name: str = Field(min_length=2, max_length=160)
    user_id: int | None = Field(default=None, gt=0)
    gender_presentation: GenderPresentation = "unisex"
    height_cm: int | None = Field(default=None, ge=120, le=230)
    chest_cm: int | None = Field(default=None, ge=60, le=160)
    waist_cm: int | None = Field(default=None, ge=45, le=150)
    hips_cm: int | None = Field(default=None, ge=60, le=165)
    default_top_size: str = Field(default="", max_length=24)
    default_bottom_size: str = Field(default="", max_length=24)
    default_shoe_size: str = Field(default="", max_length=24)
    appearance_prompt: str = Field(default="", max_length=1500)
    flow_character_ref: str | None = Field(default=None, max_length=160)
    bio: str = Field(default="", max_length=1000)
    avatar_asset_id: int | None = Field(default=None, gt=0)
    is_public: bool = True
    is_active: bool = True

    @field_validator(
        "default_top_size",
        "default_bottom_size",
        "default_shoe_size",
        "appearance_prompt",
        "bio",
        mode="before",
    )
    @classmethod
    def coerce_optional_strings(cls, value: object) -> object:
        """Перетворити None на порожній рядок для опційних полів моделі."""
        return _coerce_empty(value)

    @field_validator("code", "display_name")
    @classmethod
    def check_required_text(cls, value: str) -> str:
        """Очистити й перевірити непорожність коду та імені моделі."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Поле має містити щонайменше 2 символи")
        return clean

    @field_validator("slug")
    @classmethod
    def check_slug(cls, value: str) -> str:
        """Перевірити канонічний формат slug моделі."""
        return _normalize_slug(value, max_len=120)


class BrandModelUpdate(BaseModel):
    """Схема часткового оновлення картки моделі бренду."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=2, max_length=160)
    user_id: int | None = Field(default=None, gt=0)
    gender_presentation: GenderPresentation | None = None
    height_cm: int | None = Field(default=None, ge=120, le=230)
    chest_cm: int | None = Field(default=None, ge=60, le=160)
    waist_cm: int | None = Field(default=None, ge=45, le=150)
    hips_cm: int | None = Field(default=None, ge=60, le=165)
    default_top_size: str | None = Field(default=None, max_length=24)
    default_bottom_size: str | None = Field(default=None, max_length=24)
    default_shoe_size: str | None = Field(default=None, max_length=24)
    appearance_prompt: str | None = Field(default=None, max_length=1500)
    flow_character_ref: str | None = Field(default=None, max_length=160)
    bio: str | None = Field(default=None, max_length=1000)
    avatar_asset_id: int | None = Field(default=None, gt=0)
    is_public: bool | None = None
    is_active: bool | None = None

    @field_validator("display_name")
    @classmethod
    def check_display_name(cls, value: str | None) -> str | None:
        """Перевірити непорожнє ім'я моделі при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Ім'я моделі має містити щонайменше 2 символи")
        return clean


class ModelReferenceCreate(BaseModel):
    """Схема прикріплення референс-асету (обличчя/фігура/поза) до моделі."""

    model_config = ConfigDict(extra="forbid")

    media_asset_id: int = Field(gt=0)
    reference_role: ReferenceRole
    is_primary: bool = False
    is_public: bool = False
    sort_order: int = Field(default=0, ge=0, le=9999)
    notes: str = Field(default="", max_length=240)

    @field_validator("notes", mode="before")
    @classmethod
    def coerce_notes(cls, value: object) -> object:
        """Перетворити None на порожній рядок для нотатки референсу."""
        return _coerce_empty(value)


class MediaAssetCreate(BaseModel):
    """Схема реєстрації нового медіа-асету (фото або відео) в єдиному DAM."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=80)
    asset_kind: AssetKind
    media_type: MediaType = "image"
    url: str = Field(min_length=1, max_length=500)
    mime_type: MediaMimeType = "image/webp"
    width_px: int | None = Field(default=None, gt=0, le=16384)
    height_px: int | None = Field(default=None, gt=0, le=16384)
    duration_sec: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("600"),
        allow_inf_nan=False,
    )
    size_bytes: int | None = Field(default=None, ge=0)
    aspect_ratio: AspectRatio | None = None
    alt_text: str = Field(default="", max_length=300)
    source_type: SourceType = "manual_upload"
    generator_tool: GeneratorTool | None = None
    template_id: int | None = Field(default=None, gt=0)
    prompt_used: str = Field(default="", max_length=4000)
    status: CreativeStatus = "draft"
    is_public: bool = True

    @field_validator("alt_text", "prompt_used", mode="before")
    @classmethod
    def coerce_text(cls, value: object) -> object:
        """Перетворити None на порожній рядок для alt_text та prompt_used."""
        return _coerce_empty(value)

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        """Очистити й перевірити мінімальну довжину коду асету."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Код медіа-асету має містити щонайменше 2 символи")
        return clean

    @field_validator("url")
    @classmethod
    def check_url(cls, value: str) -> str:
        """Перевірити безпечний шлях або URL медіа-асету."""
        return validate_safe_media_url(value)

    @field_validator("duration_sec")
    @classmethod
    def check_duration(cls, value: Decimal | None) -> Decimal | None:
        """Округлити duration_sec до 2 знаків і перевірити межі 0.01..600.00."""
        return _quantize_duration_sec(value)

    @model_validator(mode="after")
    def check_mime_matches_media_type(self) -> "MediaAssetCreate":
        """Перевірити узгодженість media_type, mime_type і приватності URL."""
        _check_media_mime_pair(self.media_type, self.mime_type)
        if self.url.startswith("private://"):
            if "is_public" in self.model_fields_set and self.is_public:
                raise ValueError(
                    "Приватний асет private://creative/... не може мати is_public=True"
                )
            self.is_public = False
        return self


class MediaAssetUpdate(BaseModel):
    """Схема часткового оновлення метаданих або статусу DAM-асету."""

    model_config = ConfigDict(extra="forbid")

    asset_kind: AssetKind | None = None
    alt_text: str | None = Field(default=None, max_length=300)
    aspect_ratio: AspectRatio | None = None
    width_px: int | None = Field(default=None, gt=0, le=16384)
    height_px: int | None = Field(default=None, gt=0, le=16384)
    duration_sec: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("600"),
        allow_inf_nan=False,
    )
    generator_tool: GeneratorTool | None = None
    template_id: int | None = Field(default=None, gt=0)
    prompt_used: str | None = Field(default=None, max_length=4000)
    status: CreativeStatus | None = None
    is_public: bool | None = None

    @field_validator("duration_sec")
    @classmethod
    def check_duration(cls, value: Decimal | None) -> Decimal | None:
        """Округлити duration_sec до 2 знаків і перевірити межі 0.01..600.00."""
        return _quantize_duration_sec(value)


class MediaAssetSourceLinkCreate(BaseModel):
    """Схема фіксації зв'язку родоводу (інгредієнт/база -> похідний асет)."""

    model_config = ConfigDict(extra="forbid")

    source_asset_id: int = Field(gt=0)
    relation_role: RelationRole
    notes: str = Field(default="", max_length=240)

    @field_validator("notes", mode="before")
    @classmethod
    def coerce_notes(cls, value: object) -> object:
        """Перетворити None на порожній рядок для коментаря зв'язку."""
        return _coerce_empty(value)


class CreativeMediaUploadRequest(BaseModel):
    """Схема завантаження файлу (фото/відео) у публічну або приватну зону DAM."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    content_type: UploadContentType
    data_base64: str = Field(min_length=1, max_length=35_000_000)
    asset_kind: AssetKind
    visibility: Literal["public", "private"] = "public"
    model_slug: str | None = Field(default=None, min_length=2, max_length=120)
    code: str | None = Field(default=None, min_length=2, max_length=80)
    alt_text: str = Field(default="", max_length=300)
    source_type: SourceType = "manual_upload"

    @field_validator("code")
    @classmethod
    def check_optional_code(cls, value: str | None) -> str | None:
        """Очистити опційний код асету й заборонити рядки з самих пробілів."""
        if value is None:
            return None
        return _check_non_empty_stripped(value, min_len=2)

    @field_validator("alt_text", mode="before")
    @classmethod
    def coerce_alt(cls, value: object) -> object:
        """Перетворити None на порожній рядок для alt_text."""
        return _coerce_empty(value)

    @field_validator("model_slug")
    @classmethod
    def check_model_slug(cls, value: str | None) -> str | None:
        """Перевірити канонічний формат model_slug для приватної папки референсів."""
        if value is None:
            return None
        return _normalize_slug(value, max_len=120)


class ModelLookItemInput(BaseModel):
    """Схема одного товару у складі фулл-лука моделі (із точним розміром/варіантом)."""

    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    variant_id: int | None = Field(default=None, gt=0)
    layer_group: LayerGroup
    layer_order: int = Field(default=0, ge=0, le=9999)
    worn_size_note: str = Field(default="", max_length=160)
    layer_note: str = Field(default="", max_length=240)
    is_visible_on_photo: bool = True

    @field_validator("worn_size_note", "layer_note", mode="before")
    @classmethod
    def coerce_notes(cls, value: object) -> object:
        """Перетворити None на порожній рядок для нотаток речі в луці."""
        return _coerce_empty(value)


def _validate_unique_look_items(
    items: list[ModelLookItemInput] | None,
) -> list[ModelLookItemInput] | None:
    """Заборонити дублікати product_id у межах одного фулл-лука моделі."""
    if items is None:
        return None
    seen: set[int] = set()
    for item in items:
        if item.product_id in seen:
            raise ValueError("У межах одного фулл-лука не може бути дублікатів товару")
        seen.add(item.product_id)
    return items


class ModelLookCreate(BaseModel):
    """Схема створення самостійної картки фулл-лука моделі з переліком шмоток."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=2, max_length=160)
    subtitle: str = Field(default="", max_length=300)
    model_id: int = Field(gt=0)
    collection_id: int | None = Field(default=None, gt=0)
    full_look_asset_id: int | None = Field(default=None, gt=0)
    status: CreativeStatus = "draft"
    styling_notes: str = Field(default="", max_length=1000)
    sort_order: int = Field(default=0, ge=0, le=9999)
    items: list[ModelLookItemInput] = Field(default_factory=list, max_length=50)

    @field_validator("subtitle", "styling_notes", mode="before")
    @classmethod
    def coerce_optional(cls, value: object) -> object:
        """Перетворити None на порожній рядок для опційних описів фулл-лука."""
        return _coerce_empty(value)

    @field_validator("code", "title")
    @classmethod
    def check_required_text(cls, value: str) -> str:
        """Очистити й перевірити непорожність коду та назви фулл-лука."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Поле має містити щонайменше 2 символи")
        return clean

    @field_validator("items")
    @classmethod
    def check_items(cls, value: list[ModelLookItemInput]) -> list[ModelLookItemInput]:
        """Заборонити дублювання одного товару в межах одного лука."""
        return _validate_unique_look_items(value) or []


class ModelLookUpdate(BaseModel):
    """Схема часткового оновлення фулл-лука моделі, його фото та переліку шмоток."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=160)
    subtitle: str | None = Field(default=None, max_length=300)
    model_id: int | None = Field(default=None, gt=0)
    collection_id: int | None = Field(default=None, gt=0)
    full_look_asset_id: int | None = Field(default=None, gt=0)
    status: CreativeStatus | None = None
    styling_notes: str | None = Field(default=None, max_length=1000)
    sort_order: int | None = Field(default=None, ge=0, le=9999)
    items: list[ModelLookItemInput] | None = Field(default=None, max_length=50)

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str | None) -> str | None:
        """Очистити назву фулл-лука при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Назва фулл-лука має містити щонайменше 2 символи")
        return clean

    @field_validator("items")
    @classmethod
    def check_items(
        cls, value: list[ModelLookItemInput] | None
    ) -> list[ModelLookItemInput] | None:
        """Заборонити дублікати товарів при оновленні складу фулл-лука."""
        return _validate_unique_look_items(value)


class MediaTemplateCreate(BaseModel):
    """Схема створення шаблону AI-генерації або студійної зйомки."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=2, max_length=160)
    target_asset_kind: AssetKind
    generator_tool: GeneratorTool
    aspect_ratio: TemplateAspectRatio = "3:4"
    target_resolution: str = Field(default="2K", min_length=1, max_length=32)
    output_format: OutputFormat = "webp"
    output_dir: str = Field(
        default="/static/assets/media/products",
        min_length=8,
        max_length=200,
    )
    filename_pattern: str = Field(min_length=2, max_length=160)
    required_ingredients: list[AssetKind] = Field(default_factory=list, max_length=10)
    prompt_template: str = Field(min_length=5, max_length=4000)
    negative_prompt: str = Field(default="", max_length=1500)
    quality_checklist: list[str] = Field(default_factory=list, max_length=20)
    is_active: bool = True

    @field_validator("negative_prompt", mode="before")
    @classmethod
    def coerce_neg(cls, value: object) -> object:
        """Перетворити None на порожній рядок для negative_prompt."""
        return _coerce_empty(value)

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        """Перевірити канонічний slug-формат коду шаблону."""
        return _normalize_slug(value, max_len=64)

    @field_validator("output_dir")
    @classmethod
    def check_output_dir(cls, value: str) -> str:
        """Перевірити безпечну директорію виводу шаблону."""
        return validate_safe_output_dir(value)

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str) -> str:
        """Очистити й перевірити непорожню назву шаблону."""
        return _check_non_empty_stripped(value, min_len=2)

    @field_validator("target_resolution")
    @classmethod
    def check_resolution(cls, value: str) -> str:
        """Очистити й перевірити непорожню роздільність шаблону."""
        return _check_non_empty_stripped(value, min_len=1)

    @field_validator("filename_pattern")
    @classmethod
    def check_filename_pattern(cls, value: str) -> str:
        """Перевірити односегментний безпечний патерн імені файлу."""
        return _check_safe_filename_pattern(value)

    @field_validator("prompt_template")
    @classmethod
    def check_prompt_template(cls, value: str) -> str:
        """Очистити й перевірити непорожній шаблон промпта."""
        return _check_non_empty_stripped(value, min_len=5)


class MediaTemplateUpdate(BaseModel):
    """Схема часткового оновлення шаблону генерації з інкрементом версії."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=160)
    generator_tool: GeneratorTool | None = None
    aspect_ratio: TemplateAspectRatio | None = None
    target_resolution: str | None = Field(default=None, min_length=1, max_length=32)
    output_format: OutputFormat | None = None
    output_dir: str | None = Field(default=None, min_length=8, max_length=200)
    filename_pattern: str | None = Field(default=None, min_length=2, max_length=160)
    required_ingredients: list[AssetKind] | None = Field(default=None, max_length=10)
    prompt_template: str | None = Field(default=None, min_length=5, max_length=4000)
    negative_prompt: str | None = Field(default=None, max_length=1500)
    quality_checklist: list[str] | None = Field(default=None, max_length=20)
    is_active: bool | None = None

    @field_validator("output_dir")
    @classmethod
    def check_output_dir(cls, value: str | None) -> str | None:
        """Перевірити безпечну директорію при оновленні шаблону."""
        if value is None:
            return None
        return validate_safe_output_dir(value)

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str | None) -> str | None:
        """Очистити назву шаблону при частковому оновленні."""
        if value is None:
            return None
        return _check_non_empty_stripped(value, min_len=2)

    @field_validator("target_resolution")
    @classmethod
    def check_resolution(cls, value: str | None) -> str | None:
        """Очистити роздільність шаблону при оновленні."""
        if value is None:
            return None
        return _check_non_empty_stripped(value, min_len=1)

    @field_validator("filename_pattern")
    @classmethod
    def check_filename_pattern(cls, value: str | None) -> str | None:
        """Перевірити односегментний патерн імені файлу при оновленні."""
        if value is None:
            return None
        return _check_safe_filename_pattern(value)

    @field_validator("prompt_template")
    @classmethod
    def check_prompt_template(cls, value: str | None) -> str | None:
        """Очистити шаблон промпта при частковому оновленні."""
        if value is None:
            return None
        return _check_non_empty_stripped(value, min_len=5)


class MediaBriefCreate(BaseModel):
    """Схема створення ТЗ (брифу) на генерацію або зйомку асету."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=2, max_length=200)
    template_id: int = Field(gt=0)
    target_asset_kind: AssetKind | None = None
    collection_id: int | None = Field(default=None, gt=0)
    product_id: int | None = Field(default=None, gt=0)
    model_id: int | None = Field(default=None, gt=0)
    model_look_id: int | None = Field(default=None, gt=0)
    lookbook_id: int | None = Field(default=None, gt=0)
    source_asset_id: int | None = Field(default=None, gt=0)
    prompt_overrides: dict[str, str] = Field(default_factory=dict)
    assigned_to_user_id: int | None = Field(default=None, gt=0)
    notes: str = Field(default="", max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def coerce_notes(cls, value: object) -> object:
        """Перетворити None на порожній рядок для нотаток брифу."""
        return _coerce_empty(value)

    @field_validator("code", "title")
    @classmethod
    def check_text(cls, value: str) -> str:
        """Очистити й перевірити непорожність коду та назви брифу."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Поле має містити щонайменше 2 символи")
        return clean


class MediaBriefUpdate(BaseModel):
    """Схема часткового оновлення статусу, параметрів або виконавця брифу."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=200)
    status: BriefStatus | None = None
    prompt_overrides: dict[str, str] | None = None
    assigned_to_user_id: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str | None) -> str | None:
        """Очистити назву брифу при оновленні."""
        if value is None:
            return None
        return _check_non_empty_stripped(value, min_len=2)


class MediaBriefCompleteRequest(BaseModel):
    """Схема завершення брифу: реєстрація асету в DAM, родоводу й авто-прив'язка."""

    model_config = ConfigDict(extra="forbid")

    asset_code: str = Field(min_length=2, max_length=80)
    url: str = Field(min_length=1, max_length=500)
    media_type: MediaType = "image"
    mime_type: MediaMimeType = "image/webp"
    width_px: int | None = Field(default=None, gt=0, le=16384)
    height_px: int | None = Field(default=None, gt=0, le=16384)
    duration_sec: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("600"),
        allow_inf_nan=False,
    )
    size_bytes: int | None = Field(default=None, ge=0)
    aspect_ratio: AspectRatio | None = None
    alt_text: str = Field(default="", max_length=300)
    prompt_used: str = Field(default="", max_length=4000)
    source_links: list[MediaAssetSourceLinkCreate] = Field(
        default_factory=list,
        max_length=30,
    )
    is_public: bool = True
    mark_asset_ready: bool = True
    auto_attach: bool = True

    @field_validator("alt_text", "prompt_used", mode="before")
    @classmethod
    def coerce_text(cls, value: object) -> object:
        """Перетворити None на порожній рядок для alt_text та prompt_used."""
        return _coerce_empty(value)

    @field_validator("asset_code")
    @classmethod
    def check_asset_code(cls, value: str) -> str:
        """Очистити й перевірити непорожній код результуючого асету."""
        return _check_non_empty_stripped(value, min_len=2)

    @field_validator("url")
    @classmethod
    def check_url(cls, value: str) -> str:
        """Перевірити безпечний шлях результуючого асету."""
        return validate_safe_media_url(value)

    @field_validator("duration_sec")
    @classmethod
    def check_duration(cls, value: Decimal | None) -> Decimal | None:
        """Округлити duration_sec до 2 знаків і перевірити межі 0.01..600.00."""
        return _quantize_duration_sec(value)

    @model_validator(mode="after")
    def check_mime_matches_media_type(self) -> "MediaBriefCompleteRequest":
        """Перевірити узгодженість media_type, mime_type і приватності URL."""
        _check_media_mime_pair(self.media_type, self.mime_type)
        if self.url.startswith("private://"):
            if "is_public" in self.model_fields_set and self.is_public:
                raise ValueError(
                    "Приватний асет private://creative/... не може мати is_public=True"
                )
            self.is_public = False
        return self


class InboxIngestRequest(BaseModel):
    """Схема прийому ручного файлу зі storage/creative/inbox/ у DAM і цільову папку."""

    model_config = ConfigDict(extra="forbid")

    inbox_filename: str = Field(min_length=1, max_length=180)
    asset_code: str = Field(min_length=2, max_length=80)
    asset_kind: AssetKind
    visibility: Literal["public", "private"] = "public"
    target_filename: str | None = Field(default=None, min_length=3, max_length=180)
    model_id: int | None = Field(default=None, gt=0)
    reference_role: ReferenceRole | None = None
    model_look_id: int | None = Field(default=None, gt=0)
    product_id: int | None = Field(default=None, gt=0)
    alt_text: str = Field(default="", max_length=300)
    prompt_used: str = Field(default="", max_length=4000)
    source_type: SourceType = "manual_upload"

    @field_validator("alt_text", "prompt_used", mode="before")
    @classmethod
    def coerce_text(cls, value: object) -> object:
        """Перетворити None на порожній рядок для опційних полів прийому."""
        return _coerce_empty(value)

    @field_validator("asset_code")
    @classmethod
    def check_asset_code(cls, value: str) -> str:
        """Очистити й перевірити непорожній код асету прийому з inbox."""
        return _check_non_empty_stripped(value, min_len=2)

    @field_validator("inbox_filename", "target_filename")
    @classmethod
    def check_bare_filename(cls, value: str | None) -> str | None:
        """Дозволити лише безпечне односегментне ім'я файлу без слешів і '..'."""
        if value is None:
            return None
        clean = value.strip()
        if not _SAFE_FILENAME_RE.match(clean) or ".." in clean:
            raise ValueError("Ім'я файлу має бути односегментним без слешів та '..'")
        return clean
