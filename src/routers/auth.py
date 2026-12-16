"""HTTP-маршрути автентифікації 2.0 (JWT, HttpOnly Refresh-cookie, JTI) та адрес."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Header, Response

from core import config as app_config
from core.exceptions import UnauthorizedError
from routers.deps import CurrentUser
from schemas.auth import (
    AddressRequest,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    UpdateProfileRequest,
)
from schemas.responses import (
    AddressDeleteResponse,
    AddressListResponse,
    AddressMutationResponse,
    AuthSessionResponse,
    ChangePasswordResponse,
    LogoutResponse,
    ProfileResponse,
    RefreshResponse,
)
from services import auth_service

router = APIRouter(prefix="/api/v1", tags=["auth"])
REFRESH_COOKIE_NAME = "corpus_refresh_token"
_REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    """Встановити HttpOnly cookie для Refresh-токена на шляху /api/v1/auth."""
    # 1. Захищаємо cookie прапорцями HttpOnly, SameSite=lax та Secure у production
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        samesite="lax",
        secure=(app_config.settings.app_env == "production"),
        path=_REFRESH_COOKIE_PATH,
        max_age=app_config.settings.refresh_ttl_seconds,
    )


def _clear_refresh_cookie(response: Response) -> None:
    """Очистити HttpOnly cookie Refresh-токена при виході з акаунта."""
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=_REFRESH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=(app_config.settings.app_env == "production"),
    )


@router.post("/auth/login", response_model=AuthSessionResponse)
def login_route(body: LoginRequest, response: Response) -> dict:
    """Перевірити email і пароль, видати JWT та встановити HttpOnly Refresh-cookie."""
    # 1. Виконуємо автентифікацію й дублюємо refresh_token у захищений HttpOnly cookie
    result = auth_service.login_user(body.email, body.password)
    _set_refresh_cookie(response, result["refresh_token"])
    return result


@router.post("/auth/register", status_code=201, response_model=AuthSessionResponse)
def register_route(body: RegisterRequest, response: Response) -> dict:
    """Зареєструвати нового покупця з роздільним ПІБ і видати JWT + Refresh-cookie."""
    # 1. Створюємо профіль покупця й встановлюємо HttpOnly Refresh-cookie
    result = auth_service.register_from_dto(body)
    _set_refresh_cookie(response, result["refresh_token"])
    return result


@router.post("/auth/refresh", response_model=RefreshResponse)
def refresh_route(
    response: Response,
    body: RefreshRequest | None = None,
    refresh_cookie: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> dict:
    """Оновити access-токен та атомарно ротувати Refresh-токен із JSON або cookie."""
    # 1. Зчитуємо Refresh-токен із JSON-тіла або HttpOnly cookie
    raw_refresh = (body.refresh_token if body is not None else None) or refresh_cookie
    if not raw_refresh or len(raw_refresh) < 16 or len(raw_refresh) > 256:
        raise UnauthorizedError("Відсутній або некоректний Refresh-токен")

    # 2. Ротуємо сесію та оновлюємо HttpOnly cookie новим Refresh-токеном
    result = auth_service.refresh_session(raw_refresh)
    _set_refresh_cookie(response, result["refresh_token"])
    return result


@router.get("/auth/me", response_model=ProfileResponse)
def me_route(user: CurrentUser) -> dict:
    """Повернути актуальний профіль і збережені адреси поточного користувача."""
    return auth_service.get_current_profile(user)


@router.patch("/auth/me", response_model=ProfileResponse)
def update_me_route(body: UpdateProfileRequest, user: CurrentUser) -> dict:
    """Оновити ПІБ та телефон поточного автентифікованого користувача."""
    return auth_service.update_profile(user, body)


@router.post("/auth/change-password", response_model=ChangePasswordResponse)
def change_password_route(body: ChangePasswordRequest, user: CurrentUser) -> dict:
    """Змінити пароль поточного користувача після перевірки чинного пароля."""
    return auth_service.change_password(user, body)


@router.post("/auth/logout", response_model=LogoutResponse)
def logout_route(
    response: Response,
    body: LogoutRequest | None = None,
    authorization: Annotated[str | None, Header()] = None,
    refresh_cookie: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> dict:
    """Відкликати Refresh-токен, JTI access JWT та очистити HttpOnly cookie."""
    # 1. Витягуємо Refresh-токен із тіла або cookie і відкликаємо обидва токени
    raw_refresh = (body.refresh_token if body is not None else None) or refresh_cookie
    result = auth_service.logout_user(raw_refresh, authorization=authorization)

    # 2. Очищуємо HttpOnly Refresh-cookie у відповіді клієнту
    _clear_refresh_cookie(response)
    return result


@router.get("/addresses", response_model=AddressListResponse)
def list_addresses_route(user: CurrentUser) -> dict:
    """Повернути збережені відділення та адреси доставки поточного покупця."""
    return auth_service.list_addresses(user["id"])


@router.post("/addresses", status_code=201, response_model=AddressMutationResponse)
def add_address_route(body: AddressRequest, user: CurrentUser) -> dict:
    """Зберегти нову структуровану адресу доставки або відділення."""
    return auth_service.create_address(user["id"], body, user=user)


@router.delete("/addresses/{address_id}", response_model=AddressDeleteResponse)
def delete_address_route(address_id: int, user: CurrentUser) -> dict:
    """Видалити власну збережену адресу доставки (із перевіркою IDOR)."""
    return auth_service.delete_address(user["id"], address_id)


@router.patch("/addresses/{address_id}/default", response_model=AddressMutationResponse)
def set_default_address_route(address_id: int, user: CurrentUser) -> dict:
    """Позначити власну збережену адресу основною для майбутніх замовлень."""
    return auth_service.mark_default_address(user["id"], address_id)
