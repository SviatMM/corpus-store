"""HTTP-маршрути Домену 2B: Creative Studio, DAM, Моделі, Фулл-луки та AI-конвеєр."""

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from routers.deps import CreativeReadUser, CreativeUser, CurrentUser
from schemas.creative import (
    AssetKind,
    BrandModelCreate,
    BrandModelUpdate,
    BriefStatus,
    CreativeMediaUploadRequest,
    CreativeStatus,
    InboxIngestRequest,
    MediaAssetCreate,
    MediaAssetSourceLinkCreate,
    MediaAssetUpdate,
    MediaBriefCompleteRequest,
    MediaBriefCreate,
    MediaBriefUpdate,
    MediaTemplateCreate,
    MediaTemplateUpdate,
    MediaType,
    ModelLookCreate,
    ModelLookUpdate,
    ModelReferenceCreate,
    SourceType,
)
from services import creative_service

router = APIRouter(prefix="/api/v1", tags=["creative"])


# ============================================================================
# 1. ВНУТРІШНЯ КРЕАТИВНА СТУДІЯ, DAM, КАРТКИ МОДЕЛЕЙ І AI-КОНВЕЄР
# ============================================================================


@router.get("/creative/overview")
def get_creative_overview_route(user: CreativeReadUser) -> dict:
    """Повернути зведений стан Creative Studio: моделі, фулл-луки, шаблони й бріфи."""
    return creative_service.get_creative_overview(actor=user)


@router.get("/creative/collections/{collection_id}/readiness")
def get_collection_readiness_route(
    collection_id: int,
    _user: CreativeReadUser,
) -> dict:
    """Повернути живу виробничу дошку готовності дропу прямо з PostgreSQL."""
    return creative_service.get_collection_readiness(collection_id)


@router.post("/creative/collections/{collection_id}/plan-briefs", status_code=201)
def plan_collection_briefs_route(
    collection_id: int,
    user: CreativeUser,
) -> dict:
    """Автоматично спланувати відсутні бріфи генерації для товарів і луків дропу."""
    return creative_service.plan_collection_briefs(collection_id, user)


@router.get("/creative/inbox")
def list_creative_inbox_route(_user: CreativeReadUser) -> dict:
    """Повернути список ручних проб у приватній папці storage/creative/inbox/."""
    return creative_service.list_inbox_files()


@router.post("/creative/inbox/ingest", status_code=201)
def ingest_creative_inbox_route(
    body: InboxIngestRequest,
    user: CreativeUser,
) -> dict:
    """Прийняти файл зі storage/creative/inbox/ у цільову папку та DAM-реєстр."""
    return creative_service.ingest_inbox_file(user, body)


@router.get("/creative/models")
def list_creative_models_route(
    user: CreativeReadUser,
    only_active: bool = False,
) -> dict:
    """Повернути всі картки моделей бренду разом із референс-фото."""
    return creative_service.list_models(only_active=only_active, actor=user)


@router.post("/creative/models", status_code=201)
def create_creative_model_route(
    body: BrandModelCreate,
    user: CreativeUser,
) -> dict:
    """Створити нову картку моделі бренду та її приватну папку референсів."""
    return creative_service.create_model(user, body)


@router.get("/creative/models/{model_id}")
def get_creative_model_route(
    model_id: int,
    user: CreativeReadUser,
) -> dict:
    """Повернути повну картку моделі за ID з референсами та фулл-луками."""
    return creative_service.get_model_detail(model_id, actor=user)


@router.patch("/creative/models/{model_id}")
def update_creative_model_route(
    model_id: int,
    body: BrandModelUpdate,
    user: CreativeUser,
) -> dict:
    """Оновити параметри, заміри, AI-профіль або видимість картки моделі."""
    return creative_service.update_model(model_id, user, body)


@router.post("/creative/models/{model_id}/references", status_code=201)
def add_model_reference_route(
    model_id: int,
    body: ModelReferenceCreate,
    user: CreativeUser,
) -> dict:
    """Прикріпити референс-асет до картки моделі для AI-генератора."""
    return creative_service.add_model_reference(model_id, user, body)


@router.delete("/creative/models/{model_id}/references/{ref_id}")
def delete_model_reference_route(
    model_id: int,
    ref_id: int,
    user: CreativeUser,
) -> dict:
    """Відв'язати референс-асет від картки моделі."""
    return creative_service.delete_model_reference(model_id, ref_id, user)


@router.get("/creative/assets")
def list_creative_assets_route(
    _user: CreativeReadUser,
    asset_kind: AssetKind | None = None,
    status: CreativeStatus | None = None,
    media_type: MediaType | None = None,
    source_type: SourceType | None = None,
    q: str = "",
    limit: Annotated[int, Query(ge=1, le=300)] = 100,
) -> dict:
    """Повернути відфільтрований DAM-реєстр фото й відео з родоводом."""
    return creative_service.list_assets(
        asset_kind=asset_kind,
        status=status,
        media_type=media_type,
        source_type=source_type,
        query=q,
        limit=limit,
    )


@router.post("/creative/assets", status_code=201)
def create_creative_asset_route(
    body: MediaAssetCreate,
    user: CreativeUser,
) -> dict:
    """Зареєструвати новий медіа-асет у DAM."""
    return creative_service.create_asset(user, body)


@router.post("/creative/media/upload", status_code=201)
def upload_creative_media_route(
    body: CreativeMediaUploadRequest,
    user: CreativeUser,
) -> dict:
    """Завантажити фото або відео (base64 + magic bytes) у публічну чи приватну зону."""
    return creative_service.upload_creative_media(user, body)


@router.get("/creative/assets/{asset_id}")
def get_creative_asset_route(
    asset_id: int,
    _user: CreativeReadUser,
) -> dict:
    """Повернути картку DAM-асету разом із sources та derivatives."""
    return creative_service.get_asset_detail(asset_id)


@router.get("/creative/assets/{asset_id}/file")
def download_creative_asset_file_route(
    asset_id: int,
    user: CurrentUser,
) -> FileResponse:
    """Авторизовано віддати фізичний файл (включно з приватними референсами моделі)."""
    file_path, mime_type, is_public = creative_service.resolve_authorized_asset_file(
        asset_id, user
    )
    headers = None if is_public else {"Cache-Control": "private, no-store"}
    return FileResponse(path=file_path, media_type=mime_type, headers=headers)


@router.patch("/creative/assets/{asset_id}")
def update_creative_asset_route(
    asset_id: int,
    body: MediaAssetUpdate,
    user: CreativeUser,
) -> dict:
    """Оновити метадані або статус DAM-асету (published — лише адміністратор)."""
    return creative_service.update_asset(asset_id, user, body)


@router.post("/creative/assets/{asset_id}/sources", status_code=201)
def add_asset_source_route(
    asset_id: int,
    body: MediaAssetSourceLinkCreate,
    user: CreativeUser,
) -> dict:
    """Зафіксувати зв'язок родоводу (інгредієнт/референс -> похідний асет)."""
    return creative_service.add_asset_source(asset_id, user, body)


@router.delete("/creative/assets/{asset_id}/sources/{link_id}")
def delete_asset_source_route(
    asset_id: int,
    link_id: int,
    user: CreativeUser,
) -> dict:
    """Видалити зв'язок родоводу DAM-асету."""
    return creative_service.delete_asset_source(asset_id, link_id, user)


@router.get("/creative/looks")
def list_creative_looks_route(
    _user: CreativeReadUser,
    model_id: Annotated[int | None, Query(gt=0)] = None,
    collection_id: Annotated[int | None, Query(gt=0)] = None,
    status: CreativeStatus | None = None,
) -> dict:
    """Повернути фулл-луки моделей із переліком шмоток і сцен для Creative Studio."""
    return creative_service.list_looks(
        model_id=model_id,
        collection_id=collection_id,
        status=status,
    )


@router.post("/creative/looks", status_code=201)
def create_creative_look_route(
    body: ModelLookCreate,
    user: CreativeUser,
) -> dict:
    """Створити самостійний фулл-лук моделі з переліком шмоток і розмірами."""
    return creative_service.create_look(user, body)


@router.get("/creative/looks/{look_id}")
def get_creative_look_route(
    look_id: int,
    _user: CreativeReadUser,
) -> dict:
    """Повернути детальний фулл-лук моделі за ID."""
    return creative_service.get_look_detail(look_id)


@router.patch("/creative/looks/{look_id}")
def update_creative_look_route(
    look_id: int,
    body: ModelLookUpdate,
    user: CreativeUser,
) -> dict:
    """Оновити фулл-лук моделі, його фото, статус або склад товарів."""
    return creative_service.update_look(look_id, user, body)


@router.delete("/creative/looks/{look_id}")
def delete_creative_look_route(
    look_id: int,
    user: CreativeUser,
) -> dict:
    """Видалити фулл-лук моделі (опублікований видаляє лише адміністратор)."""
    return creative_service.delete_look(look_id, user)


@router.get("/creative/templates")
def list_creative_templates_route(
    _user: CreativeReadUser,
    target_asset_kind: AssetKind | None = None,
    only_active: bool = False,
) -> dict:
    """Повернути список версіонованих шаблонів генерації фото й відео."""
    return creative_service.list_templates(
        target_asset_kind=target_asset_kind,
        only_active=only_active,
    )


@router.post("/creative/templates", status_code=201)
def create_creative_template_route(
    body: MediaTemplateCreate,
    user: CreativeUser,
) -> dict:
    """Створити новий шаблон генерації фото або відео."""
    return creative_service.create_template(user, body)


@router.patch("/creative/templates/{template_id}")
def update_creative_template_route(
    template_id: int,
    body: MediaTemplateUpdate,
    user: CreativeUser,
) -> dict:
    """Оновити шаблон генерації з автоматичним збільшенням версії."""
    return creative_service.update_template(template_id, user, body)


@router.get("/creative/briefs")
def list_creative_briefs_route(
    _user: CreativeReadUser,
    collection_id: Annotated[int | None, Query(gt=0)] = None,
    status: BriefStatus | None = None,
    target_asset_kind: AssetKind | None = None,
) -> dict:
    """Повернути чергу виробничих брифів (ТЗ на генерацію)."""
    return creative_service.list_briefs(
        collection_id=collection_id,
        status=status,
        target_asset_kind=target_asset_kind,
    )


@router.post("/creative/briefs", status_code=201)
def create_creative_brief_route(
    body: MediaBriefCreate,
    user: CreativeUser,
) -> dict:
    """Створити структурований бриф для AI-генератора або студійної зйомки."""
    return creative_service.create_brief(user, body)


@router.patch("/creative/briefs/{brief_id}")
def update_creative_brief_route(
    brief_id: int,
    body: MediaBriefUpdate,
    user: CreativeUser,
) -> dict:
    """Оновити статус, параметри або виконавця виробничого брифу."""
    return creative_service.update_brief(brief_id, user, body)


@router.get("/creative/briefs/{brief_id}/render-packet")
def get_brief_render_packet_route(
    brief_id: int,
    _user: CreativeReadUser,
) -> dict:
    """Зібрати готовий JSON-пакет (промпт, локальні референси, ім'я) для AI."""
    return creative_service.build_render_packet(brief_id)


@router.post("/creative/briefs/{brief_id}/complete")
def complete_creative_brief_route(
    brief_id: int,
    body: MediaBriefCompleteRequest,
    user: CreativeUser,
) -> dict:
    """Завершити бриф: зареєструвати результат у DAM, записати родовід і прив'язати."""
    return creative_service.complete_brief(brief_id, user, body)


# ============================================================================
# 2. ОСОБИСТИЙ КАБІНЕТ МОДЕЛІ (IDOR-SAFE)
# ============================================================================


@router.get("/me/model-profile")
def get_my_model_profile_route(user: CurrentUser) -> dict:
    """Повернути власну картку моделі, референси й фулл-луки поточного користувача."""
    return creative_service.get_my_model_profile(user)


# ============================================================================
# 3. ПУБЛІЧНІ ВІТРИННІ КОНТРАКТИ (ДЛЯ МАЙБУТНЬОГО ФРОНТЕНДУ)
# ============================================================================


@router.get("/models")
def list_public_models_route() -> dict:
    """Повернути публічні картки активних моделей бренду без приватних полів."""
    return creative_service.list_public_models()


@router.get("/models/{slug}")
def get_public_model_route(slug: str) -> dict:
    """Повернути публічну картку моделі за slug з її опублікованими фулл-луками."""
    return creative_service.get_public_model_detail(slug)


@router.get("/looks")
def list_public_looks_route(
    model: str | None = None,
    collection: str | None = None,
) -> dict:
    """Повернути опубліковані фулл-луки моделей із фільтрами model та collection."""
    return creative_service.list_public_looks(
        model_slug=model,
        collection_slug=collection,
    )


@router.get("/looks/{code}")
def get_public_look_route(code: str) -> dict:
    """Повернути деталі опублікованого фулл-лука з переліком шмоток і сцен."""
    return creative_service.get_public_look_detail(code)
