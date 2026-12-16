"""Pydantic DTO-схеми Студії каталогу (PIM): колекції, моделі, SKU, фото й медіа."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

StudioStatus = Literal["draft", "in_review", "published", "archived"]
MediaContentType = Literal["image/png", "image/jpeg", "image/webp"]
LayerGroup = Literal[
    "base",
    "mid",
    "shell",
    "insulation",
    "footwear",
    "accessories",
]

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def validate_safe_image_url(value: str | None, *, required: bool = False) -> str | None:
    """Перевірити, що URL зображення починається з /static/ або https:// без XSS."""
    # 1. Очищуємо рядок і обробляємо порожнє значення залежно від обов'язковості
    if value is None:
        if required:
            raise ValueError("URL зображення є обов'язковим")
        return None
    clean = value.strip()
    if not clean:
        if required:
            raise ValueError("URL зображення не може бути порожнім")
        return None

    # 2. Дозволяємо лише локальний /static/ (без ..) або захищений https://
    if clean.startswith("/static/"):
        if ".." in clean:
            raise ValueError("Некоректний відносний шлях зображення")
        return clean
    if clean.startswith("https://"):
        return clean
    raise ValueError("URL зображення має починатися з /static/ або https://")


def _normalize_slug(value: str) -> str:
    """Нормалізувати slug до нижнього регістру та перевірити довжину й символи."""
    # 1. Очищуємо пробіли й переводимо slug у нижній регістр
    clean = value.strip().lower()

    # 2. Перевіряємо межі довжини (2..120) та формат латиниці, цифр, дефісів і _
    if len(clean) < 2 or len(clean) > 120:
        raise ValueError("Slug має містити від 2 до 120 символів")
    if not _SLUG_RE.match(clean):
        raise ValueError(
            "Slug має містити лише малі латинські літери, цифри, дефіси або _"
        )
    return clean


def _dedupe_positive_ids(ids: list[int] | None) -> list[int] | None:
    """Перевірити, що всі ID додатні, і прибрати дублікати зі збереженням порядку."""
    if ids is None:
        return None
    seen: set[int] = set()
    result: list[int] = []
    for item_id in ids:
        if item_id <= 0:
            raise ValueError("Ідентифікатори мають бути додатними цілими числами")
        if item_id not in seen:
            seen.add(item_id)
            result.append(item_id)
    return result


class StudioCollectionCreate(BaseModel):
    """Схема створення нової колекції у чернетці (status='draft')."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=40)
    slug: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=2, max_length=200)
    subtitle: str = Field(default="", max_length=300)
    season: str = Field(default="", max_length=40)
    description: str = Field(default="", max_length=2000)
    cover_image_url: str | None = Field(default=None, max_length=500)
    release_at: datetime | None = None

    @field_validator("subtitle", "season", "description", mode="before")
    @classmethod
    def coerce_optional_text(cls, value: object) -> object:
        """Перетворити None на порожній рядок для опційних полів колекції."""
        if value is None:
            return ""
        return value

    @field_validator("code", "title")
    @classmethod
    def check_required_text(cls, value: str) -> str:
        """Очистити й перевірити непорожність коду та назви колекції."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Поле має містити щонайменше 2 символи")
        return clean

    @field_validator("slug")
    @classmethod
    def check_slug(cls, value: str) -> str:
        """Перевірити канонічний формат slug колекції."""
        return _normalize_slug(value)

    @field_validator("cover_image_url")
    @classmethod
    def check_cover_image(cls, value: str | None) -> str | None:
        """Перевірити безпечний URL обкладинки колекції."""
        return validate_safe_image_url(value, required=False)


class StudioCollectionUpdate(BaseModel):
    """Схема оновлення метаданих, статусу й складу моделей колекції."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=200)
    subtitle: str | None = Field(default=None, max_length=300)
    season: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=2000)
    cover_image_url: str | None = Field(default=None, max_length=500)
    status: StudioStatus | None = None
    product_ids: list[int] | None = None

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str | None) -> str | None:
        """Перевірити непорожню назву колекції при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Назва колекції має містити щонайменше 2 символи")
        return clean

    @field_validator("cover_image_url")
    @classmethod
    def check_cover_image(cls, value: str | None) -> str | None:
        """Перевірити безпечний URL обкладинки при оновленні колекції."""
        return validate_safe_image_url(value, required=False)

    @field_validator("product_ids")
    @classmethod
    def check_product_ids(cls, value: list[int] | None) -> list[int] | None:
        """Валідувати та дедуплікувати список product_ids колекції."""
        return _dedupe_positive_ids(value)


class PublishCollectionRequest(BaseModel):
    """Схема публікації колекції адміністратором із переведенням чернеток у live."""

    model_config = ConfigDict(extra="forbid")

    publish_products: bool = True
    publish_creative: bool = False


class StudioVariantCreate(BaseModel):
    """Схема додавання SKU-варіанта (розмір, колір, вага в грамах, ціна в Decimal)."""

    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=2, max_length=64)
    size: str = Field(min_length=1, max_length=40)
    color: str = Field(min_length=1, max_length=80)
    weight_grams: int = Field(gt=0, le=50000)
    price: Decimal = Field(
        ge=Decimal("0.01"),
        lt=Decimal("100000000"),
        allow_inf_nan=False,
    )

    @field_validator("sku")
    @classmethod
    def check_sku(cls, value: str) -> str:
        """Очистити SKU та перевірити мінімальну довжину 2 символи."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("SKU має містити щонайменше 2 символи")
        return clean

    @field_validator("size", "color")
    @classmethod
    def check_variant_strings(cls, value: str) -> str:
        """Очистити розмір і колір та заборонити порожні рядки."""
        clean = value.strip()
        if not clean:
            raise ValueError("Поле варіанта не може бути порожнім")
        return clean

    @field_validator("price")
    @classmethod
    def check_price_precision(cls, value: Decimal) -> Decimal:
        """Перевірити, що округлена ціна відповідає NUMERIC(10, 2) у PostgreSQL."""
        quantized = value.quantize(Decimal("0.01"))
        if quantized < Decimal("0.01") or quantized >= Decimal("100000000"):
            raise ValueError("Ціна має бути в межах від 0.01 до 99 999 999.99 UAH")
        return value


class StudioProductCreate(BaseModel):
    """Схема створення нової моделі в чернетці з початковими SKU й фото."""

    model_config = ConfigDict(extra="forbid")

    category_id: int = Field(gt=0)
    slug: str = Field(min_length=2, max_length=120)
    name: str = Field(min_length=2, max_length=200)
    brand: str = Field(default="CORPUS TERRAE", min_length=1, max_length=120)
    description: str = Field(default="", max_length=3000)
    safety_cert: str | None = Field(default=None, max_length=120)
    collection_ids: list[int] = Field(default_factory=list)
    image_url: str | None = Field(default=None, max_length=500)
    variants: list[StudioVariantCreate] = Field(min_length=1, max_length=50)

    @field_validator("description", mode="before")
    @classmethod
    def coerce_description(cls, value: object) -> object:
        """Перетворити None на порожній рядок для опційного опису моделі."""
        if value is None:
            return ""
        return value

    @field_validator("slug")
    @classmethod
    def check_slug(cls, value: str) -> str:
        """Перевірити канонічний формат slug моделі."""
        return _normalize_slug(value)

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str) -> str:
        """Очистити й перевірити мінімальну довжину назви моделі (2 символи)."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Назва моделі має містити щонайменше 2 символи")
        return clean

    @field_validator("brand")
    @classmethod
    def check_brand(cls, value: str) -> str:
        """Очистити й перевірити непорожність бренду моделі."""
        clean = value.strip()
        if not clean:
            raise ValueError("Бренд моделі не може бути порожнім")
        return clean

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, value: str | None) -> str | None:
        """Перевірити безпечний URL головного зображення моделі."""
        return validate_safe_image_url(value, required=False)

    @field_validator("collection_ids")
    @classmethod
    def check_collection_ids(cls, value: list[int]) -> list[int]:
        """Валідувати та дедуплікувати список collection_ids моделі."""
        return _dedupe_positive_ids(value) or []


class StudioProductUpdate(BaseModel):
    """Схема оновлення атрибутів, PIM-статусу й колекцій існуючої моделі."""

    model_config = ConfigDict(extra="forbid")

    category_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=3000)
    safety_cert: str | None = Field(default=None, max_length=120)
    status: StudioStatus | None = None
    collection_ids: list[int] | None = None

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str | None) -> str | None:
        """Перевірити непорожність назви моделі при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Назва моделі має містити щонайменше 2 символи")
        return clean

    @field_validator("collection_ids")
    @classmethod
    def check_collection_ids(cls, value: list[int] | None) -> list[int] | None:
        """Валідувати та дедуплікувати список collection_ids при оновленні."""
        return _dedupe_positive_ids(value)


class StudioImageCreate(BaseModel):
    """Схема прикріплення зображення до картки товару в Студії каталогу."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=500)
    is_primary: bool = True
    media_asset_id: int | None = Field(default=None, gt=0)
    image_role: Literal["product_studio", "product_detail", "product_on_model"] = (
        "product_studio"
    )
    model_id: int | None = Field(default=None, gt=0)
    worn_size_note: str = Field(default="", max_length=120)

    @field_validator("url")
    @classmethod
    def check_url(cls, value: str) -> str:
        """Перевірити обов'язковий безпечний URL (/static/ або https://)."""
        validated = validate_safe_image_url(value, required=True)
        if validated is None:
            raise ValueError("URL зображення є обов'язковим")
        return validated

    @field_validator("worn_size_note", mode="before")
    @classmethod
    def coerce_worn_size_note(cls, value: object) -> object:
        """Перетворити None на порожній рядок для нотатки розміру на моделі."""
        if value is None:
            return ""
        return value


class MediaUploadRequest(BaseModel):
    """Схема завантаження PNG/JPEG/WebP зображення у base64 до Студії каталогу."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    content_type: MediaContentType
    data_base64: str = Field(min_length=1, max_length=10_000_000)


class StudioVariantUpdate(BaseModel):
    """Схема оновлення параметрів існуючого SKU-варіанта (ціна, розмір, колір, вага)."""

    model_config = ConfigDict(extra="forbid")

    size: str | None = Field(default=None, min_length=1, max_length=40)
    color: str | None = Field(default=None, min_length=1, max_length=80)
    weight_grams: int | None = Field(default=None, gt=0, le=50000)
    price: Decimal | None = Field(
        default=None,
        ge=Decimal("0.01"),
        lt=Decimal("100000000"),
        allow_inf_nan=False,
    )
    is_active: bool | None = None

    @field_validator("size", "color")
    @classmethod
    def check_optional_variant_strings(cls, value: str | None) -> str | None:
        """Очистити розмір або колір і заборонити порожній рядок при оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("Поле варіанта не може бути порожнім")
        return clean

    @field_validator("price")
    @classmethod
    def check_optional_price_precision(cls, value: Decimal | None) -> Decimal | None:
        """Перевірити, що оновлена ціна відповідає NUMERIC(10, 2) у PostgreSQL."""
        if value is None:
            return None
        quantized = value.quantize(Decimal("0.01"))
        if quantized < Decimal("0.01") or quantized >= Decimal("100000000"):
            raise ValueError("Ціна має бути в межах від 0.01 до 99 999 999.99 UAH")
        return quantized


class StudioLookbookCreate(BaseModel):
    """Схема створення нового образу Lookbook із прив'язкою до колекції й моделей."""

    model_config = ConfigDict(extra="forbid")

    collection_id: int = Field(gt=0)
    code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=1, max_length=160)
    subtitle: str = Field(default="", max_length=300)
    image_url: str = Field(min_length=1, max_length=500)
    sort_order: int = Field(default=0, ge=0, le=9999)
    is_active: bool = True
    product_ids: list[int] = Field(default_factory=list)
    media_asset_id: int | None = Field(default=None, gt=0)
    video_asset_id: int | None = Field(default=None, gt=0)

    @field_validator("subtitle", mode="before")
    @classmethod
    def coerce_subtitle(cls, value: object) -> object:
        """Перетворити None на порожній рядок для підзаголовка Lookbook."""
        if value is None:
            return ""
        return value

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        """Очистити код образу Lookbook і перевірити мінімум 2 символи."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Код образу Lookbook має містити щонайменше 2 символи")
        return clean

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str) -> str:
        """Очистити заголовок образу Lookbook і заборонити порожній рядок."""
        clean = value.strip()
        if not clean:
            raise ValueError("Назва образу Lookbook не може бути порожньою")
        return clean

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, value: str) -> str:
        """Перевірити обов'язковий безпечний URL кадру Lookbook."""
        validated = validate_safe_image_url(value, required=True)
        if validated is None:
            raise ValueError("URL зображення Lookbook є обов'язковим")
        return validated

    @field_validator("product_ids")
    @classmethod
    def check_product_ids(cls, value: list[int]) -> list[int]:
        """Валідувати та дедуплікувати список product_ids образу Lookbook."""
        return _dedupe_positive_ids(value) or []


class StudioLookbookUpdate(BaseModel):
    """Схема часткового оновлення образу Lookbook та його M:N списку моделей."""

    model_config = ConfigDict(extra="forbid")

    collection_id: int | None = Field(default=None, gt=0)
    code: str | None = Field(default=None, min_length=2, max_length=40)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    subtitle: str | None = Field(default=None, max_length=300)
    image_url: str | None = Field(default=None, min_length=1, max_length=500)
    sort_order: int | None = Field(default=None, ge=0, le=9999)
    is_active: bool | None = None
    product_ids: list[int] | None = None
    media_asset_id: int | None = Field(default=None, gt=0)
    video_asset_id: int | None = Field(default=None, gt=0)

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str | None) -> str | None:
        """Очистити код образу Lookbook при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Код образу Lookbook має містити щонайменше 2 символи")
        return clean

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str | None) -> str | None:
        """Очистити заголовок образу Lookbook при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("Назва образу Lookbook не може бути порожньою")
        return clean

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, value: str | None) -> str | None:
        """Перевірити безпечний URL кадру Lookbook при оновленні."""
        if value is None:
            return None
        validated = validate_safe_image_url(value, required=True)
        if validated is None:
            raise ValueError("URL зображення Lookbook є обов'язковим")
        return validated

    @field_validator("product_ids")
    @classmethod
    def check_product_ids(cls, value: list[int] | None) -> list[int] | None:
        """Валідувати та дедуплікувати список product_ids при оновленні Lookbook."""
        return _dedupe_positive_ids(value)


def _quantize_decimal_range(
    value: Decimal,
    *,
    min_val: Decimal,
    max_val: Decimal,
    label: str,
) -> Decimal:
    """Округлити Decimal до 2 знаків і перевірити потрапляння у межі PostgreSQL."""
    quantized = value.quantize(Decimal("0.01"))
    if quantized < min_val or quantized > max_val:
        raise ValueError(f"{label} має бути в межах від {min_val} до {max_val}")
    return quantized


def _validate_unique_subject_items(
    items: list["StudioLookbookSubjectItemInput"] | None,
) -> list["StudioLookbookSubjectItemInput"] | None:
    """Заборонити дублікати product_id серед пошарових елементів одного персонажа."""
    if items is None:
        return None
    seen: set[int] = set()
    for item in items:
        if item.product_id in seen:
            raise ValueError(
                "У межах одного персонажа не може бути дублікатів product_id"
            )
        seen.add(item.product_id)
    return items


class StudioLookbookSubjectItemInput(BaseModel):
    """Схема одного пошарового товару у складі персонажа Lookbook."""

    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    layer_group: LayerGroup
    layer_order: int = Field(default=0, ge=0, le=9999)
    layer_note: str = Field(default="", max_length=240)

    @field_validator("layer_note", mode="before")
    @classmethod
    def coerce_layer_note(cls, value: object) -> object:
        """Перетворити None на порожній рядок для коментаря до шару."""
        if value is None:
            return ""
        return value

    @field_validator("layer_note")
    @classmethod
    def strip_layer_note(cls, value: str) -> str:
        """Очистити зайві пробіли в коментарі шару."""
        return value.strip()


class StudioLookbookSubjectCreate(BaseModel):
    """Схема створення інтерактивного персонажа Lookbook із хотспотом і шарами."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=1, max_length=160)
    portrait_image_url: str = Field(min_length=1, max_length=500)
    hotspot_x: Decimal = Field(
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        allow_inf_nan=False,
    )
    hotspot_y: Decimal = Field(
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        allow_inf_nan=False,
    )
    zoom_scale: Decimal = Field(
        default=Decimal("1.25"),
        ge=Decimal("1.00"),
        le=Decimal("3.00"),
        allow_inf_nan=False,
    )
    sort_order: int = Field(default=0, ge=0, le=9999)
    model_id: int | None = Field(default=None, gt=0)
    model_look_id: int | None = Field(default=None, gt=0)
    portrait_media_asset_id: int | None = Field(default=None, gt=0)
    items: list[StudioLookbookSubjectItemInput] = Field(
        default_factory=list,
        max_length=50,
    )

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        """Очистити код персонажа Lookbook і перевірити мінімум 2 символи."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Код персонажа має містити щонайменше 2 символи")
        return clean

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str) -> str:
        """Очистити назву персонажа Lookbook і заборонити порожній рядок."""
        clean = value.strip()
        if not clean:
            raise ValueError("Назва персонажа не може бути порожньою")
        return clean

    @field_validator("portrait_image_url")
    @classmethod
    def check_portrait_url(cls, value: str) -> str:
        """Перевірити обов'язковий безпечний URL портрета персонажа."""
        validated = validate_safe_image_url(value, required=True)
        if validated is None:
            raise ValueError("URL портрета персонажа є обов'язковим")
        return validated

    @field_validator("hotspot_x", "hotspot_y")
    @classmethod
    def check_hotspot_coords(cls, value: Decimal) -> Decimal:
        """Округлити координати хотспота до NUMERIC(5, 2) у межах 0.00..100.00."""
        return _quantize_decimal_range(
            value,
            min_val=Decimal("0.00"),
            max_val=Decimal("100.00"),
            label="Координата хотспота",
        )

    @field_validator("zoom_scale")
    @classmethod
    def check_zoom_scale(cls, value: Decimal) -> Decimal:
        """Округлити масштаб наближення до NUMERIC(3, 2) у межах 1.00..3.00."""
        return _quantize_decimal_range(
            value,
            min_val=Decimal("1.00"),
            max_val=Decimal("3.00"),
            label="Масштаб наближення",
        )

    @field_validator("items")
    @classmethod
    def check_items(
        cls, value: list[StudioLookbookSubjectItemInput]
    ) -> list[StudioLookbookSubjectItemInput]:
        """Заборонити повторення одного товару в межах одного персонажа."""
        return _validate_unique_subject_items(value) or []


class StudioLookbookSubjectUpdate(BaseModel):
    """Схема часткового оновлення персонажа Lookbook, його хотспота та шарів."""

    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=2, max_length=40)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    portrait_image_url: str | None = Field(default=None, min_length=1, max_length=500)
    hotspot_x: Decimal | None = Field(
        default=None,
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        allow_inf_nan=False,
    )
    hotspot_y: Decimal | None = Field(
        default=None,
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        allow_inf_nan=False,
    )
    zoom_scale: Decimal | None = Field(
        default=None,
        ge=Decimal("1.00"),
        le=Decimal("3.00"),
        allow_inf_nan=False,
    )
    sort_order: int | None = Field(default=None, ge=0, le=9999)
    model_id: int | None = Field(default=None, gt=0)
    model_look_id: int | None = Field(default=None, gt=0)
    portrait_media_asset_id: int | None = Field(default=None, gt=0)
    items: list[StudioLookbookSubjectItemInput] | None = Field(
        default=None,
        max_length=50,
    )

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str | None) -> str | None:
        """Очистити код персонажа при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Код персонажа має містити щонайменше 2 символи")
        return clean

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str | None) -> str | None:
        """Очистити назву персонажа при частковому оновленні."""
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("Назва персонажа не може бути порожньою")
        return clean

    @field_validator("portrait_image_url")
    @classmethod
    def check_portrait_url(cls, value: str | None) -> str | None:
        """Перевірити безпечний URL портрета персонажа при оновленні."""
        if value is None:
            return None
        validated = validate_safe_image_url(value, required=True)
        if validated is None:
            raise ValueError("URL портрета персонажа є обов'язковим")
        return validated

    @field_validator("hotspot_x", "hotspot_y")
    @classmethod
    def check_hotspot_coords(cls, value: Decimal | None) -> Decimal | None:
        """Округлити оновлені координати хотспота до NUMERIC(5, 2)."""
        if value is None:
            return None
        return _quantize_decimal_range(
            value,
            min_val=Decimal("0.00"),
            max_val=Decimal("100.00"),
            label="Координата хотспота",
        )

    @field_validator("zoom_scale")
    @classmethod
    def check_zoom_scale(cls, value: Decimal | None) -> Decimal | None:
        """Округлити оновлений масштаб наближення до NUMERIC(3, 2)."""
        if value is None:
            return None
        return _quantize_decimal_range(
            value,
            min_val=Decimal("1.00"),
            max_val=Decimal("3.00"),
            label="Масштаб наближення",
        )

    @field_validator("items")
    @classmethod
    def check_items(
        cls, value: list[StudioLookbookSubjectItemInput] | None
    ) -> list[StudioLookbookSubjectItemInput] | None:
        """Заборонити повторення одного товару при оновленні шарів персонажа."""
        return _validate_unique_subject_items(value)
