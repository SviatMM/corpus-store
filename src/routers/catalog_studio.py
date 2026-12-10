"""HTTP-маршрути Студії каталогу (PIM): колекції, чернетки, SKU, фото й медіа."""

from fastapi import APIRouter

from routers.deps import AdminUser, CatalogUser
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
from services import studio_service

router = APIRouter(prefix="/api/v1/studio", tags=["studio"])


@router.get("/overview")
def get_studio_overview_route(_user: CatalogUser) -> dict:
    """Повернути повний зріз Студії каталогу всіх статусів (мерчендайзер/адмін)."""
    return studio_service.get_studio_overview()


@router.post("/collections", status_code=201)
def create_collection_route(
    body: StudioCollectionCreate,
    user: CatalogUser,
) -> dict:
    """Створити нову колекцію в чернетці (status='draft')."""
    return studio_service.create_collection(user, body)


@router.patch("/collections/{collection_id}")
def update_collection_route(
    collection_id: int,
    body: StudioCollectionUpdate,
    user: CatalogUser,
) -> dict:
    """Оновити метадані, статус і склад моделей колекції з RBAC-контролем."""
    return studio_service.update_collection(collection_id, user, body)


@router.post("/collections/{collection_id}/publish")
def publish_collection_route(
    collection_id: int,
    user: AdminUser,
    body: PublishCollectionRequest | None = None,
) -> dict:
    """Атомарно опублікувати колекцію й чернетки моделей (лише адміністратор)."""
    req = body or PublishCollectionRequest()
    return studio_service.publish_collection(collection_id, user, req)


@router.post("/products", status_code=201)
def create_product_route(
    body: StudioProductCreate,
    user: CatalogUser,
) -> dict:
    """Створити нову модель у чернетці з SKU-варіантами, 0-залишками й фото."""
    return studio_service.create_product(user, body)


@router.patch("/products/{product_id}")
def update_product_route(
    product_id: int,
    body: StudioProductUpdate,
    user: CatalogUser,
) -> dict:
    """Оновити атрибути, PIM-статус і прив'язки колекцій існуючої моделі."""
    return studio_service.update_product(product_id, user, body)


@router.post("/products/{product_id}/variants", status_code=201)
def add_product_variant_route(
    product_id: int,
    body: StudioVariantCreate,
    user: CatalogUser,
) -> dict:
    """Додати новий SKU-варіант до моделі та створити 0-залишки по всіх локаціях."""
    return studio_service.add_product_variant(product_id, body, actor=user)


@router.post("/products/{product_id}/images", status_code=201)
def add_product_image_route(
    product_id: int,
    body: StudioImageCreate,
    user: CatalogUser,
) -> dict:
    """Прикріпити зображення до моделі та оновити primary-фото за потреби."""
    return studio_service.add_product_image(product_id, body, actor=user)


@router.post("/media/upload", status_code=201)
def upload_media_route(
    body: MediaUploadRequest,
    _user: CatalogUser,
) -> dict:
    """Завантажити PNG/JPEG/WebP зображення у base64 з перевіркою magic bytes."""
    return studio_service.upload_media(body)


@router.patch("/variants/{variant_id}")
def update_variant_route(
    variant_id: int,
    body: StudioVariantUpdate,
    user: CatalogUser,
) -> dict:
    """Оновити ціну, розмір, колір або вагу існуючого SKU-варіанта."""
    return studio_service.update_product_variant(variant_id, body, actor=user)


@router.post("/lookbooks", status_code=201)
def create_lookbook_route(
    body: StudioLookbookCreate,
    user: CatalogUser,
) -> dict:
    """Створити новий образ Lookbook із прив'язкою до колекції та моделей."""
    return studio_service.create_lookbook(body, actor=user)


@router.patch("/lookbooks/{lookbook_id}")
def update_lookbook_route(
    lookbook_id: int,
    body: StudioLookbookUpdate,
    user: CatalogUser,
) -> dict:
    """Оновити параметри образу Lookbook та його M:N список моделей."""
    return studio_service.update_lookbook(lookbook_id, body, actor=user)


@router.post("/lookbooks/{lookbook_id}/subjects", status_code=201)
def create_lookbook_subject_route(
    lookbook_id: int,
    body: StudioLookbookSubjectCreate,
    user: CatalogUser,
) -> dict:
    """Додати інтерактивного персонажа Lookbook із хотспотом і шарами товарів."""
    return studio_service.create_lookbook_subject(lookbook_id, body, actor=user)


@router.patch("/lookbooks/subjects/{subject_id}")
def update_lookbook_subject_route(
    subject_id: int,
    body: StudioLookbookSubjectUpdate,
    user: CatalogUser,
) -> dict:
    """Оновити параметри, хотспот або пошарові товари персонажа Lookbook."""
    return studio_service.update_lookbook_subject(subject_id, body, actor=user)


@router.delete("/lookbooks/subjects/{subject_id}")
def delete_lookbook_subject_route(
    subject_id: int,
    user: CatalogUser,
) -> dict:
    """Видалити персонажа Lookbook і каскадно прибрати його пошарові елементи."""
    return studio_service.delete_lookbook_subject(subject_id, actor=user)
