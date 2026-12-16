"""Сервіс Студії каталогу (PIM): колекції, моделі, SKU, фото й завантаження медіа."""

import base64
import binascii
from pathlib import Path
from uuid import uuid4

from core.exceptions import StoreError
from repositories import studio_repo
from schemas.catalog_studio import (
    MediaUploadRequest,
    PublishCollectionRequest,
    StudioCollectionCreate,
    StudioCollectionUpdate,
    StudioImageCreate,
    StudioLookbookCreate,
    StudioLookbookSubjectCreate,
    StudioLookbookSubjectUpdate,
    StudioLookbookUpdate,
    StudioProductCreate,
    StudioProductUpdate,
    StudioVariantCreate,
    StudioVariantUpdate,
)

MIN_MEDIA_BYTES = 100
MAX_MEDIA_BYTES = 5 * 1024 * 1024
UPLOADS_DIR = Path(__file__).resolve().parents[1] / "static/assets/images/uploads"

_CONTENT_TYPE_TO_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}


def _matches_image_magic(raw: bytes, content_type: str) -> bool:
    """Перевірити сигнатурні байти (magic bytes) PNG, JPEG або WebP."""
    if content_type == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


def decode_and_validate_media(req: MediaUploadRequest) -> tuple[bytes, str]:
    """Декодувати base64-зображення, перевірити розмір 100Б..5МБ та magic bytes."""
    # 1. Знімаємо опційний data-URL префікс data:image/...;base64,
    raw_b64 = req.data_base64.strip()
    if raw_b64.lower().startswith("data:"):
        if ";base64," not in raw_b64:
            raise StoreError("Некоректний формат data URL для base64-зображення")
        raw_b64 = raw_b64.split(";base64,", 1)[1].strip()

    # 2. Безпечно декодуємо base64 без прийняття стороннього сміття
    compact_b64 = "".join(raw_b64.split())
    try:
        raw = base64.b64decode(compact_b64, validate=True)
    except (binascii.Error, ValueError) as err:
        raise StoreError("Некоректні base64-дані зображення") from err

    # 3. Перевіряємо межі розміру файлу та відповідність magic bytes типу контенту
    if len(raw) < MIN_MEDIA_BYTES:
        raise StoreError("Файл занадто малий для зображення (мінімум 100 байтів)")
    if len(raw) > MAX_MEDIA_BYTES:
        raise StoreError("Розмір зображення перевищує ліміт 5 МБ")

    if not _matches_image_magic(raw, req.content_type):
        raise StoreError(
            "Вміст файлу не відповідає заявленому типу зображення (magic bytes)"
        )

    return raw, _CONTENT_TYPE_TO_EXT[req.content_type]


def get_studio_overview() -> dict:
    """Повернути повний зріз Студії каталогу: колекції, моделі, категорії, Lookbook."""
    return studio_repo.get_studio_overview()


def create_collection(actor: dict, req: StudioCollectionCreate) -> dict:
    """Створити нову колекцію в чернетці та повернути підтвердження."""
    # 1. Зберігаємо колекцію зі статусом draft у PostgreSQL
    collection = studio_repo.create_collection(actor, req)

    # 2. Повертаємо картку колекції та повідомлення для інтерфейсу Студії
    return {
        "collection": collection,
        "message": f"Колекцію «{collection['title']}» створено в чернетці.",
    }


def update_collection(
    collection_id: int,
    actor: dict,
    req: StudioCollectionUpdate,
) -> dict:
    """Оновити метадані, статус і склад моделей колекції з перевіркою RBAC."""
    # 1. Оновлюємо колекцію та M:N зв'язки у транзакції PostgreSQL
    collection = studio_repo.update_collection(collection_id, actor, req)

    # 2. Повертаємо оновлену колекцію та повідомлення
    return {
        "collection": collection,
        "message": f"Колекцію «{collection['title']}» оновлено.",
    }


def publish_collection(
    collection_id: int,
    actor: dict,
    req: PublishCollectionRequest,
) -> dict:
    """Атомарно опублікувати колекцію (і чернетки моделей та медіа) адміністратором."""
    # 1. Проводимо перевірки готовності, публікацію й запис у Transactional Outbox
    collection, published_count = studio_repo.publish_collection(
        collection_id,
        actor,
        publish_products=req.publish_products,
        publish_creative=req.publish_creative,
    )

    # 2. Повертаємо результат публікації та лічильники переведених у live сутностей
    creative_stats = collection.pop("published_creative", None) or {}
    payload: dict = {
        "collection": collection,
        "published_products_count": published_count,
        "message": (
            f"Колекцію «{collection['title']}» опубліковано "
            f"(опубліковано товарів: {published_count})."
        ),
    }
    if req.publish_creative:
        payload["published_looks_count"] = creative_stats.get(
            "published_looks_count", 0
        )
        payload["published_assets_count"] = creative_stats.get(
            "published_assets_count", 0
        )
    return payload


def create_product(actor: dict, req: StudioProductCreate) -> dict:
    """Створити нову модель у чернетці разом із SKU, 0-залишками та фото."""
    # 1. Зберігаємо модель, варіанти, inventory, колекції й фото в одній транзакції
    product = studio_repo.create_product(actor, req)

    # 2. Повертаємо повну картку моделі
    return {
        "product": product,
        "message": f"Модель «{product['name']}» створено в чернетці.",
    }


def update_product(
    product_id: int,
    actor: dict,
    req: StudioProductUpdate,
) -> dict:
    """Оновити атрибути, PIM-статус і прив'язки колекцій існуючої моделі."""
    # 1. Оновлюємо модель із перевіркою RBAC та вимог публікації
    product = studio_repo.update_product(product_id, actor, req)

    # 2. Повертаємо оновлену модель
    return {
        "product": product,
        "message": f"Модель «{product['name']}» оновлено.",
    }


def add_product_variant(
    product_id: int,
    req: StudioVariantCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Додати новий SKU-варіант до моделі з нульовим inventory по всіх локаціях."""
    # 1. Зберігаємо SKU та рядки залишків у PostgreSQL із перевіркою RBAC
    variant = studio_repo.add_product_variant(product_id, req, actor=actor)

    # 2. Повертаємо створений варіант
    return {
        "variant": variant,
        "message": f"SKU «{variant['sku']}» додано до моделі.",
    }


def add_product_image(
    product_id: int,
    req: StudioImageCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Прикріпити зображення до моделі та оновити primary-фото за потреби."""
    # 1. Зберігаємо запис у product_images із перевіркою RBAC
    image = studio_repo.add_product_image(product_id, req, actor=actor)

    # 2. Повертаємо збережене фото
    return {
        "image": image,
        "message": "Зображення моделі збережено.",
    }


def upload_media(req: MediaUploadRequest) -> dict:
    """Перевірити й зберегти зображення на диск у static/assets/images/uploads."""
    # 1. Декодуємо base64 і перевіряємо розмір та сигнатурні байти зображення
    raw, ext = decode_and_validate_media(req)

    # 2. Зберігаємо файл під унікальним UUID-іменем із перевіркою Path Traversal
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid4().hex}.{ext}"
    target_path = UPLOADS_DIR / name
    if not target_path.resolve().is_relative_to(UPLOADS_DIR.resolve()):
        raise StoreError("Некоректний шлях збереження завантаженого медіафайлу")
    target_path.write_bytes(raw)

    # 3. Повертаємо публічний шлях /static/... та фактичний розмір у байтах
    return {
        "url": f"/static/assets/images/uploads/{name}",
        "size_bytes": len(raw),
    }


def update_product_variant(
    variant_id: int,
    req: StudioVariantUpdate,
    *,
    actor: dict | None = None,
) -> dict:
    """Оновити ціну, розмір, колір, вагу або активність SKU з перевіркою RBAC."""
    # 1. Оновлюємо рядок product_variants у PostgreSQL
    variant = studio_repo.update_product_variant(variant_id, req, actor=actor)

    # 2. Повертаємо оновлений SKU та повідомлення для Студії
    return {
        "variant": variant,
        "message": f"SKU «{variant['sku']}» оновлено.",
    }


def create_lookbook(
    req: StudioLookbookCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Створити новий образ Lookbook із прив'язкою до колекції та моделей."""
    # 1. Зберігаємо образ і M:N зв'язки lookbook_products у транзакції
    lookbook = studio_repo.create_lookbook(req, actor=actor)

    # 2. Повертаємо картку створеного образу
    return {
        "lookbook": lookbook,
        "message": f"Образ Lookbook «{lookbook['title']}» створено.",
    }


def update_lookbook(
    lookbook_id: int,
    req: StudioLookbookUpdate,
    *,
    actor: dict | None = None,
) -> dict:
    """Оновити параметри образу Lookbook та його M:N список моделей."""
    # 1. Оновлюємо запис у lookbooks і синхронізуємо lookbook_products
    lookbook = studio_repo.update_lookbook(lookbook_id, req, actor=actor)

    # 2. Повертаємо оновлену картку образу
    return {
        "lookbook": lookbook,
        "message": f"Образ Lookbook «{lookbook['title']}» оновлено.",
    }


def create_lookbook_subject(
    lookbook_id: int,
    req: StudioLookbookSubjectCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Додати інтерактивного персонажа Lookbook із координатами й пошаровими речами."""
    # 1. Зберігаємо персонажа та шари в ACID-транзакції з перевіркою RBAC й аудитом
    subject = studio_repo.create_lookbook_subject(lookbook_id, req, actor=actor)

    # 2. Повертаємо картку створеного персонажа для інтерфейсу Студії
    return {
        "subject": subject,
        "message": f"Персонажа «{subject['title']}» додано до Lookbook.",
    }


def update_lookbook_subject(
    subject_id: int,
    req: StudioLookbookSubjectUpdate,
    *,
    actor: dict | None = None,
) -> dict:
    """Оновити параметри персонажа Lookbook, хотспот або пошаровий склад товарів."""
    # 1. Оновлюємо персонажа й за потреби замінюємо lookbook_subject_items
    subject = studio_repo.update_lookbook_subject(subject_id, req, actor=actor)

    # 2. Повертаємо оновлену картку персонажа
    return {
        "subject": subject,
        "message": f"Персонажа «{subject['title']}» оновлено.",
    }


def delete_lookbook_subject(
    subject_id: int,
    *,
    actor: dict | None = None,
) -> dict:
    """Видалити персонажа Lookbook із каскадним прибиранням шарів та аудитом."""
    # 1. Видаляємо персонажа з перевіркою RBAC і записом у audit_logs
    deleted = studio_repo.delete_lookbook_subject(subject_id, actor=actor)

    # 2. Повертаємо підтвердження видалення для інтерфейсу Студії
    return {
        "deleted_subject_id": deleted["deleted_subject_id"],
        "lookbook_id": deleted["lookbook_id"],
        "message": f"Персонажа «{deleted['code']}» видалено з Lookbook.",
    }
