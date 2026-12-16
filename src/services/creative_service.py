"""Сервіс Домену 2B: Creative Studio, DAM, Картки Моделей, Readiness і AI-конвеєр."""

import base64
import binascii
import contextlib
import re
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

from core.exceptions import ForbiddenError, NotFoundError, StoreError
from repositories import media_repo, model_repo
from schemas.creative import (
    BrandModelCreate,
    BrandModelUpdate,
    CreativeMediaUploadRequest,
    InboxIngestRequest,
    MediaAssetCreate,
    MediaAssetSourceLinkCreate,
    MediaAssetUpdate,
    MediaBriefCompleteRequest,
    MediaBriefCreate,
    MediaBriefUpdate,
    MediaTemplateCreate,
    MediaTemplateUpdate,
    ModelLookCreate,
    ModelLookUpdate,
    ModelReferenceCreate,
    validate_safe_media_url,
)

STATIC_ROOT = Path(__file__).resolve().parents[1] / "static"
CREATIVE_STORAGE_ROOT = Path(__file__).resolve().parents[2] / "storage" / "creative"
INBOX_DIR = CREATIVE_STORAGE_ROOT / "inbox"

MIN_MEDIA_BYTES = 100
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_VIDEO_BYTES = 25 * 1024 * 1024

_PLACEHOLDER_RE = re.compile(r"\{([a-z0-9_]+)\}")

_UPLOAD_MIME_META: dict[str, tuple[str, str]] = {
    "image/png": ("image", "png"),
    "image/jpeg": ("image", "jpg"),
    "image/webp": ("image", "webp"),
    "video/mp4": ("video", "mp4"),
    "video/webm": ("video", "webm"),
}

_EXT_TO_UPLOAD_MIME: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}

_PUBLIC_SUBDIR_BY_KIND: dict[str, str] = {
    "product_studio": "assets/media/products",
    "product_detail": "assets/media/products",
    "product_on_model": "assets/media/products",
    "model_full_look": "assets/media/looks",
    "editorial_scene": "assets/media/scenes",
    "model_reference": "assets/media/models",
    "brand_reference": "assets/media/brand",
    "video_loop": "assets/media/video",
}


def _sanitize_path_segment(value: str) -> str:
    """Очистити змінну для безпечної підстановки в ім'я файлу чи сегмент шляху."""
    clean = re.sub(r"[^a-z0-9._-]+", "-", value.strip().lower()).strip(".-")
    clean = clean.replace("..", "")
    return clean or "asset"


def matches_media_magic(raw: bytes, content_type: str) -> bool:
    """Перевірити сигнатурні байти (magic bytes) PNG, JPEG, WebP, MP4 або WebM."""
    if content_type == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    if content_type == "video/mp4":
        return len(raw) >= 12 and raw[4:8] == b"ftyp"
    if content_type == "video/webm":
        return raw.startswith(b"\x1a\x45\xdf\xa3")
    return False


def render_prompt_template(template: str, variables: dict[str, str]) -> str:
    """Безпечно підставити {key} змінні в промпт-шаблон без str.format traversal."""
    return _PLACEHOLDER_RE.sub(
        lambda match: variables.get(match.group(1), match.group(0)),
        template,
    )


def resolve_local_asset_path(url: str) -> Path | None:
    """Перетворити /static/... або private://creative/... на безпечний Path на диску."""
    if url.startswith("/static/"):
        rel = url.removeprefix("/static/")
        candidate = (STATIC_ROOT / rel).resolve()
        if not candidate.is_relative_to(STATIC_ROOT.resolve()):
            raise StoreError("Некоректний шлях статичного медіафайлу")
        return candidate
    if url.startswith("private://creative/"):
        rel = url.removeprefix("private://creative/")
        candidate = (CREATIVE_STORAGE_ROOT / rel).resolve()
        if not candidate.is_relative_to(CREATIVE_STORAGE_ROOT.resolve()):
            raise StoreError("Некоректний шлях приватного медіафайлу")
        return candidate
    return None


def _decode_and_validate_upload(
    req: CreativeMediaUploadRequest,
) -> tuple[bytes, str, str]:
    """Декодувати base64-медіа, перевірити розмір і magic bytes (фото або відео)."""
    # 1. Знімаємо опційний data-URL префікс
    raw_b64 = req.data_base64.strip()
    if raw_b64.lower().startswith("data:"):
        if ";base64," not in raw_b64:
            raise StoreError("Некоректний формат data URL для base64-медіа")
        raw_b64 = raw_b64.split(";base64,", 1)[1].strip()

    # 2. Строго декодуємо base64 і перевіряємо ліміти розміру
    compact = "".join(raw_b64.split())
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as err:
        raise StoreError("Некоректні base64-дані медіафайлу") from err

    media_type, ext = _UPLOAD_MIME_META[req.content_type]
    max_bytes = MAX_VIDEO_BYTES if media_type == "video" else MAX_IMAGE_BYTES
    if len(raw) < MIN_MEDIA_BYTES:
        raise StoreError("Файл занадто малий для медіа-асету (мінімум 100 байтів)")
    if len(raw) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise StoreError(f"Розмір файлу перевищує ліміт {limit_mb} МБ")
    if not matches_media_magic(raw, req.content_type):
        raise StoreError("Вміст файлу не відповідає заявленому MIME-типу (magic bytes)")
    return raw, media_type, ext


def _resolve_target_location(
    *,
    asset_kind: str,
    visibility: str,
    filename: str,
    model_slug: str | None = None,
) -> tuple[Path, str, bool]:
    """Визначити цільовий шлях на диску, URL для БД і прапорець is_public."""
    # 1. Приватні референси та private-асети кладемо строго в storage/creative/
    if visibility == "private" or asset_kind == "model_reference":
        if model_slug:
            rel_dir = Path("models") / model_slug / "references"
        else:
            rel_dir = Path("private")
        target_dir = (CREATIVE_STORAGE_ROOT / rel_dir).resolve()
        target_path = (target_dir / filename).resolve()
        if not target_path.is_relative_to(CREATIVE_STORAGE_ROOT.resolve()):
            raise StoreError("Небезпечний шлях збереження приватного медіафайлу")
        rel_url = (rel_dir / filename).as_posix()
        return target_path, f"private://creative/{rel_url}", False

    # 2. Публічні асети вітрини кладемо в організовані підпапки src/static/assets/
    subdir = _PUBLIC_SUBDIR_BY_KIND.get(asset_kind, "assets/media/products")
    target_dir = (STATIC_ROOT / subdir).resolve()
    target_path = (target_dir / filename).resolve()
    if not target_path.is_relative_to(STATIC_ROOT.resolve()):
        raise StoreError("Небезпечний шлях збереження публічного медіафайлу")
    return target_path, f"/static/{subdir}/{filename}", True


def get_creative_overview(*, actor: dict[str, Any] | None = None) -> dict[str, Any]:
    """Повернути зведений стан Creative Studio: моделі, луки, асети, шаблони й бріфи."""
    is_admin = bool(actor and actor.get("role") == "admin")
    models = model_repo.list_brand_models(include_email=is_admin)
    looks = model_repo.list_model_looks()
    assets = media_repo.list_media_assets(limit=100)
    templates = media_repo.list_media_templates()
    briefs = media_repo.list_media_briefs()
    return {
        "counts": {
            "models": len(models),
            "model_looks": len(looks),
            "media_assets": len(assets),
            "templates": len(templates),
            "briefs_open": sum(
                1 for b in briefs if b["status"] in ("queued", "in_progress")
            ),
        },
        "models": models,
        "model_looks": looks,
        "templates": templates,
        "briefs": briefs,
    }


def list_models(
    *,
    only_active: bool = False,
    actor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Повернути список карток моделей бренду для Creative Studio."""
    is_admin = bool(actor and actor.get("role") == "admin")
    return {
        "models": model_repo.list_brand_models(
            only_active=only_active,
            include_email=is_admin,
        )
    }


def get_model_detail(
    model_id: int,
    *,
    actor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Повернути повну картку моделі з референсами та фулл-луками або 404."""
    is_admin = bool(actor and actor.get("role") == "admin")
    model = model_repo.get_brand_model_by_id(model_id, include_email=is_admin)
    if model is None:
        raise NotFoundError("Картку моделі не знайдено")
    return {"model": model}


def create_model(actor: dict[str, Any], req: BrandModelCreate) -> dict[str, Any]:
    """Створити нову картку моделі та підготувати її приватну папку референсів."""
    model = model_repo.create_brand_model(actor, req)
    refs_dir = (
        CREATIVE_STORAGE_ROOT / "models" / model["slug"] / "references"
    ).resolve()
    if refs_dir.is_relative_to(CREATIVE_STORAGE_ROOT.resolve()):
        with contextlib.suppress(OSError):
            refs_dir.mkdir(parents=True, exist_ok=True)
    return {
        "model": model,
        "private_references_dir": f"storage/creative/models/{model['slug']}/references",
        "message": f"Картку моделі «{model['display_name']}» створено.",
    }


def update_model(
    model_id: int,
    actor: dict[str, Any],
    req: BrandModelUpdate,
) -> dict[str, Any]:
    """Оновити параметри, заміри або AI-профіль картки моделі."""
    model = model_repo.update_brand_model(model_id, actor, req)
    return {
        "model": model,
        "message": f"Картку моделі «{model['display_name']}» оновлено.",
    }


def add_model_reference(
    model_id: int,
    actor: dict[str, Any],
    req: ModelReferenceCreate,
) -> dict[str, Any]:
    """Прикріпити референс-фото до картки моделі."""
    ref = model_repo.add_model_reference(model_id, actor, req)
    return {
        "reference": ref,
        "message": "Референс-фото прикріплено до картки моделі.",
    }


def delete_model_reference(
    model_id: int,
    ref_id: int,
    actor: dict[str, Any],
) -> dict[str, Any]:
    """Відв'язати референс-фото від картки моделі."""
    deleted = model_repo.delete_model_reference(model_id, ref_id, actor)
    return {
        **deleted,
        "message": "Референс-фото відв'язано від картки моделі.",
    }


def get_my_model_profile(user: dict[str, Any]) -> dict[str, Any]:
    """IDOR-безпечно повернути особисту картку моделі поточного користувача."""
    profile = model_repo.get_brand_model_by_user_id(int(user["id"]))
    if profile is None:
        raise NotFoundError("Для вашого акаунту ще не прив'язано картку моделі бренду")
    return {"model": profile}


def list_assets(
    *,
    asset_kind: str | None = None,
    status: str | None = None,
    media_type: str | None = None,
    source_type: str | None = None,
    query: str = "",
    limit: int = 100,
) -> dict[str, Any]:
    """Повернути відфільтрований список DAM-асетів із родоводом."""
    assets = media_repo.list_media_assets(
        asset_kind=asset_kind,
        status=status,
        media_type=media_type,
        source_type=source_type,
        query=query,
        limit=limit,
    )
    return {"assets": assets, "total": len(assets)}


def get_asset_detail(asset_id: int) -> dict[str, Any]:
    """Повернути повну картку DAM-асету разом із джерелами та похідними."""
    asset = media_repo.get_media_asset_by_id(asset_id)
    if asset is None:
        raise NotFoundError("Медіа-асет не знайдено")
    return {"asset": asset}


def resolve_authorized_asset_file(
    asset_id: int,
    user: dict[str, Any],
) -> tuple[Path, str, bool]:
    """Перевірити RBAC/IDOR на читання файлу й повернути Path, MIME та is_public."""
    # 1. Завантажуємо метадані асету з DAM
    asset = media_repo.get_media_asset_by_id(asset_id)
    if asset is None:
        raise NotFoundError("Медіа-асет не знайдено")

    # 2. Перевіряємо права: staff студії -> дозволено; інакше public або модель-власник
    role = user.get("role")
    is_creative_staff = role in ("admin", "creative_producer", "merchandiser")
    is_private_url = asset["url"].startswith("private://")
    is_live_public = (
        asset["is_public"] and asset["status"] == "published" and not is_private_url
    )
    if not is_creative_staff and not is_live_public:
        owner_ids = media_repo.get_asset_owner_user_ids(asset_id)
        if int(user["id"]) not in owner_ids:
            raise ForbiddenError("Недостатньо прав для перегляду приватного асету")

    # 3. Знаходимо фізичний файл на диску з перевіркою Path Traversal
    local_path = resolve_local_asset_path(asset["url"])
    if local_path is None or not local_path.is_file():
        raise NotFoundError("Фізичний файл медіа-асету відсутній на диску")
    return local_path, asset["mime_type"], is_live_public


def create_asset(actor: dict[str, Any], req: MediaAssetCreate) -> dict[str, Any]:
    """Зареєструвати новий DAM-асет у PostgreSQL."""
    asset = media_repo.create_media_asset(actor, req)
    return {"asset": asset, "message": f"Медіа-асет «{asset['code']}» зареєстровано."}


def update_asset(
    asset_id: int,
    actor: dict[str, Any],
    req: MediaAssetUpdate,
) -> dict[str, Any]:
    """Оновити метадані або статус медіа-асету в DAM."""
    asset = media_repo.update_media_asset(asset_id, actor, req)
    return {"asset": asset, "message": f"Медіа-асет «{asset['code']}» оновлено."}


def add_asset_source(
    target_asset_id: int,
    actor: dict[str, Any],
    req: MediaAssetSourceLinkCreate,
) -> dict[str, Any]:
    """Зафіксувати родовід між вихідним і похідним медіа-асетом."""
    link = media_repo.add_media_asset_source(target_asset_id, actor, req)
    return {"source_link": link, "message": "Зв'язок походження асету збережено."}


def delete_asset_source(
    target_asset_id: int,
    link_id: int,
    actor: dict[str, Any],
) -> dict[str, Any]:
    """Видалити зв'язок походження медіа-асету."""
    deleted = media_repo.delete_media_asset_source(target_asset_id, link_id, actor)
    return {**deleted, "message": "Зв'язок походження асету видалено."}


def upload_creative_media(
    actor: dict[str, Any],
    req: CreativeMediaUploadRequest,
) -> dict[str, Any]:
    """Перевірити magic bytes, зберегти файл у потрібну зону та зареєструвати в DAM."""
    # 1. Декодуємо та перевіряємо сигнатурні байти й ліміт розміру
    raw, media_type, ext = _decode_and_validate_upload(req)
    file_uuid = uuid4().hex
    stored_name = f"{file_uuid}.{ext}"
    target_path, asset_url, is_public = _resolve_target_location(
        asset_kind=req.asset_kind,
        visibility=req.visibility,
        filename=stored_name,
        model_slug=req.model_slug,
    )

    # 2. Записуємо файл на диск і реєструємо запис у media_assets із відкатом при збої
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(raw)
    asset_code = req.code or f"{req.asset_kind.replace('_', '-')}-{file_uuid[:12]}"
    try:
        asset = media_repo.create_media_asset(
            actor,
            MediaAssetCreate(
                code=asset_code[:80],
                asset_kind=req.asset_kind,
                media_type=media_type,  # type: ignore[arg-type]
                url=asset_url,
                mime_type=req.content_type,
                size_bytes=len(raw),
                alt_text=req.alt_text,
                source_type=req.source_type,
                status="draft",
                is_public=is_public,
            ),
        )
    except Exception:
        target_path.unlink(missing_ok=True)
        raise

    return {
        "asset": asset,
        "url": asset_url,
        "size_bytes": len(raw),
        "message": f"Медіафайл збережено й зареєстровано як «{asset['code']}».",
    }


def list_inbox_files() -> dict[str, Any]:
    """Повернути перелік сирих файлів у приватній папці storage/creative/inbox/."""
    # 1. На read-only ФС (наприклад Vercel) без падіння повертаємо порожній список
    if not INBOX_DIR.is_dir():
        try:
            INBOX_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            return {
                "inbox_dir": "storage/creative/inbox",
                "files": [],
                "total": 0,
            }
    files: list[dict[str, Any]] = []
    for entry in sorted(INBOX_DIR.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_file() or entry.name.startswith("."):
            continue
        mime = _EXT_TO_UPLOAD_MIME.get(entry.suffix.lower())
        files.append(
            {
                "filename": entry.name,
                "size_bytes": entry.stat().st_size,
                "detected_mime_type": mime,
                "supported": mime is not None,
            }
        )
    return {
        "inbox_dir": "storage/creative/inbox",
        "files": files,
        "total": len(files),
    }


def ingest_inbox_file(
    actor: dict[str, Any],
    req: InboxIngestRequest,
) -> dict[str, Any]:
    """Перенести ручну пробу зі storage/creative/inbox/ у цільову папку й DAM."""
    # 1. Безпечно знаходимо вихідний файл у storage/creative/inbox/
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    source_path = (INBOX_DIR / req.inbox_filename).resolve()
    if not source_path.is_relative_to(INBOX_DIR.resolve()) or not source_path.is_file():
        raise NotFoundError(f"Файл «{req.inbox_filename}» не знайдено в inbox/")

    ext = source_path.suffix.lower()
    mime_type = _EXT_TO_UPLOAD_MIME.get(ext)
    if mime_type is None:
        raise StoreError(
            "Непідтримуваний формат файлу в inbox (дозволено png, jpg, webp, mp4, webm)"
        )
    media_type = "video" if mime_type.startswith("video/") else "image"
    max_bytes = MAX_VIDEO_BYTES if media_type == "video" else MAX_IMAGE_BYTES
    file_size = source_path.stat().st_size
    if file_size < MIN_MEDIA_BYTES:
        raise StoreError("Файл в inbox занадто малий (мінімум 100 байтів)")
    if file_size > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise StoreError(f"Файл в inbox перевищує ліміт {limit_mb} МБ")

    raw = source_path.read_bytes()
    if not matches_media_magic(raw, mime_type):
        raise StoreError(
            "Файл в inbox пошкоджений або не відповідає своєму розширенню (magic bytes)"
        )

    # 2. Визначаємо model_slug (якщо передано model_id) і цільовий шлях
    model_slug: str | None = None
    if req.model_id is not None:
        mdl = model_repo.get_brand_model_by_id(req.model_id)
        if mdl is None:
            raise NotFoundError("Картку моделі не знайдено")
        model_slug = mdl["slug"]

    final_name = req.target_filename or req.inbox_filename
    if Path(final_name).suffix.lower() != ext:
        final_name = f"{Path(final_name).stem}{ext}"

    target_path, asset_url, is_public = _resolve_target_location(
        asset_kind=req.asset_kind,
        visibility=req.visibility,
        filename=final_name,
        model_slug=model_slug,
    )
    if target_path.exists():
        raise StoreError(
            f"Цільовий файл «{final_name}» уже існує — задайте інше target_filename"
        )

    # 3. Копіюємо файл і виконуємо ВСІ записи в БД однією ACID-транзакцією
    target_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, target_path)
    try:
        asset_req = MediaAssetCreate(
            code=req.asset_code,
            asset_kind=req.asset_kind,
            media_type=media_type,  # type: ignore[arg-type]
            url=asset_url,
            mime_type=mime_type,  # type: ignore[arg-type]
            size_bytes=len(raw),
            alt_text=req.alt_text or req.asset_code,
            source_type=req.source_type,
            prompt_used=req.prompt_used,
            status="ready",
            is_public=is_public,
        )
        asset, attached = media_repo.ingest_media_asset_atomically(
            actor,
            asset_req=asset_req,
            model_id=req.model_id,
            reference_role=req.reference_role,
            model_look_id=req.model_look_id,
            product_id=req.product_id,
        )
    except Exception:
        target_path.unlink(missing_ok=True)
        raise

    # 4. Після успішного коміту в БД видаляємо оброблений оригінал із inbox/
    source_path.unlink(missing_ok=True)
    return {
        "asset": asset,
        "attached": attached,
        "message": (
            f"Файл «{req.inbox_filename}» прийнято з inbox і зареєстровано як "
            f"«{asset['code']}»."
        ),
    }


def list_looks(
    *,
    model_id: int | None = None,
    collection_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Повернути фулл-луки моделей для Creative Studio."""
    looks = model_repo.list_model_looks(
        model_id=model_id,
        collection_id=collection_id,
        status=status,
    )
    return {"looks": looks, "total": len(looks)}


def get_look_detail(look_id: int) -> dict[str, Any]:
    """Повернути повну картку фулл-лука моделі за ID або 404."""
    look = model_repo.get_model_look_by_id(look_id)
    if look is None:
        raise NotFoundError("Фулл-лук моделі не знайдено")
    return {"look": look}


def create_look(actor: dict[str, Any], req: ModelLookCreate) -> dict[str, Any]:
    """Створити самостійний фулл-лук моделі з переліком шмоток."""
    look = model_repo.create_model_look(actor, req)
    return {"look": look, "message": f"Фулл-лук «{look['title']}» створено."}


def update_look(
    look_id: int,
    actor: dict[str, Any],
    req: ModelLookUpdate,
) -> dict[str, Any]:
    """Оновити фулл-лук моделі, його фото або склад товарів."""
    look = model_repo.update_model_look(look_id, actor, req)
    return {"look": look, "message": f"Фулл-лук «{look['title']}» оновлено."}


def delete_look(look_id: int, actor: dict[str, Any]) -> dict[str, Any]:
    """Видалити фулл-лук моделі."""
    deleted = model_repo.delete_model_look(look_id, actor)
    return {**deleted, "message": f"Фулл-лук «{deleted['code']}» видалено."}


def list_templates(
    *,
    target_asset_kind: str | None = None,
    only_active: bool = False,
) -> dict[str, Any]:
    """Повернути список шаблонів генерації фото й відео."""
    templates = media_repo.list_media_templates(
        target_asset_kind=target_asset_kind,
        only_active=only_active,
    )
    return {"templates": templates}


def create_template(
    actor: dict[str, Any],
    req: MediaTemplateCreate,
) -> dict[str, Any]:
    """Створити новий шаблон генерації фото/відео."""
    template = media_repo.create_media_template(actor, req)
    return {
        "template": template,
        "message": f"Шаблон «{template['code']}» створено.",
    }


def update_template(
    template_id: int,
    actor: dict[str, Any],
    req: MediaTemplateUpdate,
) -> dict[str, Any]:
    """Оновити шаблон генерації (версія зростає автоматично)."""
    template = media_repo.update_media_template(template_id, actor, req)
    return {
        "template": template,
        "message": f"Шаблон «{template['code']}» оновлено до v{template['version']}.",
    }


def list_briefs(
    *,
    collection_id: int | None = None,
    status: str | None = None,
    target_asset_kind: str | None = None,
) -> dict[str, Any]:
    """Повернути список виробничих брифів (ТЗ на генерацію)."""
    briefs = media_repo.list_media_briefs(
        collection_id=collection_id,
        status=status,
        target_asset_kind=target_asset_kind,
    )
    return {"briefs": briefs, "total": len(briefs)}


def create_brief(actor: dict[str, Any], req: MediaBriefCreate) -> dict[str, Any]:
    """Створити новий бриф для AI-генератора або студійної зйомки."""
    brief = media_repo.create_media_brief(actor, req)
    return {"brief": brief, "message": f"Бриф «{brief['code']}» додано в чергу."}


def update_brief(
    brief_id: int,
    actor: dict[str, Any],
    req: MediaBriefUpdate,
) -> dict[str, Any]:
    """Оновити статус або параметри виробничого брифу."""
    brief = media_repo.update_media_brief(brief_id, actor, req)
    return {"brief": brief, "message": f"Бриф «{brief['code']}» оновлено."}


def build_render_packet(brief_id: int) -> dict[str, Any]:
    """Сформувати готовий JSON-пакет (промпт + шляхи референсів + ім'я) для AI."""
    # 1. Завантажуємо повний контекст брифу з PostgreSQL
    ctx = media_repo.get_brief_render_context(brief_id)
    if ctx is None:
        raise NotFoundError("Бриф генерації не знайдено")

    brief = ctx["brief"]
    tpl = ctx["template"]
    model = ctx["model"]
    product = ctx["product"]
    collection = ctx["collection"]
    model_look = ctx["model_look"]
    look_items = ctx["look_items"]

    # 2. Збираємо список усіх наявних інгредієнтів-референсів із фізичними шляхами
    ingredients: list[dict[str, Any]] = []
    present_kinds: set[str] = set()

    def _add_ing(
        *,
        asset_id: int,
        code: str,
        asset_kind: str,
        relation_role: str,
        url: str,
        mime_type: str,
        note: str = "",
    ) -> None:
        local_p = resolve_local_asset_path(url)
        ingredients.append(
            {
                "asset_id": int(asset_id),
                "code": code,
                "asset_kind": asset_kind,
                "relation_role": relation_role,
                "url": url,
                "local_path": str(local_p) if local_p is not None else None,
                "exists_on_disk": bool(local_p and local_p.is_file()),
                "mime_type": mime_type,
                "note": note,
            }
        )
        present_kinds.add(asset_kind)

    for br in ctx["brand_references"]:
        _add_ing(
            asset_id=br["id"],
            code=br["code"],
            asset_kind="brand_reference",
            relation_role="reference_brand",
            url=br["url"],
            mime_type=br["mime_type"],
            note="Фірмовий логотип бренду",
        )

    for ref in ctx["model_references"]:
        _add_ing(
            asset_id=ref["asset_id"],
            code=ref["code"],
            asset_kind="model_reference",
            relation_role="reference_model",
            url=ref["url"],
            mime_type=ref["mime_type"],
            note=f"Роль референсу: {ref['reference_role']}",
        )

    for pa in ctx["product_assets"]:
        _add_ing(
            asset_id=pa["id"],
            code=pa["code"],
            asset_kind=pa["asset_kind"],
            relation_role="reference_product",
            url=pa["url"],
            mime_type=pa["mime_type"],
            note="Фото цільового товару",
        )

    for lpa in ctx["look_product_assets"]:
        _add_ing(
            asset_id=lpa["id"],
            code=lpa["code"],
            asset_kind=lpa["asset_kind"],
            relation_role="reference_product",
            url=lpa["url"],
            mime_type=lpa["mime_type"],
            note="Товар зі складу фулл-лука",
        )

    if ctx["look_full_asset"] is not None:
        lfa = ctx["look_full_asset"]
        _add_ing(
            asset_id=lfa["id"],
            code=lfa["code"],
            asset_kind=lfa["asset_kind"],
            relation_role="base_full_look",
            url=lfa["url"],
            mime_type=lfa["mime_type"],
            note="Готовий фулл-лук моделі",
        )

    if ctx["source_asset"] is not None:
        sa = ctx["source_asset"]
        rel_role = (
            "base_scene_frame"
            if brief["target_asset_kind"] == "video_loop"
            else "reference_style"
        )
        _add_ing(
            asset_id=sa["id"],
            code=sa["code"],
            asset_kind=sa["asset_kind"],
            relation_role=rel_role,
            url=sa["url"],
            mime_type=sa["mime_type"],
            note="Базовий асет із брифу",
        )

    # 3. Перевіряємо обов'язкові інгредієнти шаблону (щоб AI бачив, чого бракує)
    missing_ingredients = [
        req_kind
        for req_kind in tpl["required_ingredients"]
        if req_kind not in present_kinds
    ]

    # 4. Формуємо безпечний словник підстановок і рендеримо промпт + ім'я файлу
    items_desc = ", ".join(
        f"{item['product_name']}"
        + (f" ({item['variant_color']})" if item.get("variant_color") else "")
        + (f" [{item['layer_group']}]" if item.get("layer_group") else "")
        for item in look_items
    )
    variables: dict[str, str] = {
        "collection_title": collection["title"] if collection else "CORPUS TERRAE",
        "collection_code": collection["code"].lower() if collection else "drop",
        "product_name": product["name"] if product else "",
        "product_slug": product["slug"] if product else "item",
        "product_color": product["primary_color"] if product else "",
        "product_description": product["description"] if product else "",
        "model_name": model["display_name"] if model else "CORPUS Model",
        "model_slug": model["slug"] if model else "model",
        "model_code": model["code"].lower() if model else "model",
        "model_height": (
            f"{model['height_cm']}cm" if model and model.get("height_cm") else ""
        ),
        "model_appearance": model["appearance_prompt"] if model else "",
        "look_code": (
            model_look["code"].lower() if model_look else brief["code"].lower()
        ),
        "items_list": items_desc or (product["name"] if product else ""),
        "styling_notes": model_look["styling_notes"] if model_look else "",
        "reference_role": "face_front",
        "scene_mood": "minimalist raw stone alpine dusk, atmospheric fog",
        "motion_direction": "subtle cold wind and drifting mountain mist",
    }
    for k, v in brief["prompt_overrides"].items():
        if re.fullmatch(r"[a-z0-9_]+", str(k)):
            variables[str(k)] = str(v)

    rendered_prompt = render_prompt_template(tpl["prompt_template"], variables)
    safe_path_vars = {k: _sanitize_path_segment(v) for k, v in variables.items()}
    rendered_dir = render_prompt_template(tpl["output_dir"], safe_path_vars).rstrip("/")
    rendered_filename = render_prompt_template(
        tpl["filename_pattern"], safe_path_vars
    ).strip()
    if (
        not rendered_filename
        or "/" in rendered_filename
        or "\\" in rendered_filename
        or ".." in rendered_filename
    ):
        raise StoreError("Небезпечне згенероване ім'я файлу у шаблоні render-packet")
    recommended_url = validate_safe_media_url(f"{rendered_dir}/{rendered_filename}")
    base_dir_local = resolve_local_asset_path(rendered_dir)
    recommended_local = resolve_local_asset_path(recommended_url)
    if (
        base_dir_local is not None
        and recommended_local is not None
        and not recommended_local.is_relative_to(base_dir_local)
    ):
        raise StoreError("Шлях виводу виходить за межі директорії шаблону")

    return {
        "brief_id": brief["id"],
        "brief_code": brief["code"],
        "status": brief["status"],
        "target_asset_kind": brief["target_asset_kind"],
        "generator_settings": {
            "tool": tpl["generator_tool"],
            "template_code": tpl["code"],
            "template_version": tpl["version"],
            "aspect_ratio": tpl["aspect_ratio"],
            "target_resolution": tpl["target_resolution"],
            "output_format": tpl["output_format"],
        },
        "rendered_prompt": rendered_prompt,
        "negative_prompt": tpl["negative_prompt"],
        "recommended_output": {
            "url": recommended_url,
            "filename": rendered_filename,
            "local_path": str(recommended_local) if recommended_local else None,
        },
        "ingredients": ingredients,
        "missing_ingredients": missing_ingredients,
        "ready_to_generate": len(missing_ingredients) == 0,
        "quality_checklist": tpl["quality_checklist"],
        "complete_endpoint": f"/api/v1/creative/briefs/{brief['id']}/complete",
    }


def complete_brief(
    brief_id: int,
    actor: dict[str, Any],
    req: MediaBriefCompleteRequest,
) -> dict[str, Any]:
    """Завершити бриф, зареєструвати результат у DAM, записати родовід і прив'язати."""
    result = media_repo.complete_media_brief(brief_id, actor, req)
    return {
        **result,
        "message": (
            f"Бриф «{result['brief']['code']}» завершено, асет "
            f"«{result['asset']['code']}» збережено в DAM."
        ),
    }


def get_collection_readiness(collection_id: int) -> dict[str, Any]:
    """Повернути живу виробничу дошку готовності дропу з PostgreSQL."""
    return media_repo.get_collection_readiness(collection_id)


def plan_collection_briefs(
    collection_id: int,
    actor: dict[str, Any],
) -> dict[str, Any]:
    """Автоматично створити відсутні виробничі бріфи для чернеток колекції."""
    result = media_repo.plan_collection_briefs(collection_id, actor)
    return {
        **result,
        "message": (
            f"Створено брифів: {result['created_count']} "
            f"(пропущено вже існуючих: {result['skipped_existing']})."
        ),
    }


def list_public_models() -> dict[str, Any]:
    """Повернути публічний каталог активних моделей для майбутнього фронтенду."""
    return {"models": model_repo.list_public_models()}


def get_public_model_detail(slug: str) -> dict[str, Any]:
    """Повернути публічну картку моделі за slug або 404."""
    model = model_repo.get_public_model_by_slug(slug)
    if model is None:
        raise NotFoundError(f"Модель «{slug}» не знайдено")
    return {"model": model}


def list_public_looks(
    *,
    model_slug: str | None = None,
    collection_slug: str | None = None,
) -> dict[str, Any]:
    """Повернути опубліковані фулл-луки моделей для вітрини."""
    looks = model_repo.list_public_looks(
        model_slug=model_slug,
        collection_slug=collection_slug,
    )
    return {"looks": looks}


def get_public_look_detail(code: str) -> dict[str, Any]:
    """Повернути опублікований фулл-лук за кодом або 404."""
    look = model_repo.get_public_look_by_code(code)
    if look is None:
        raise NotFoundError(f"Фулл-лук «{code}» не знайдено")
    return {"look": look}
