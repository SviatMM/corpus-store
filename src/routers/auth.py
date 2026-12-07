"""HTTP-маршрути автентифікації 2.0 (JWT + Refresh-ротація) та адрес доставки."""

from fastapi import APIRouter

from routers.deps import CurrentUser
from schemas.auth import (
    AddressRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
)
from services import auth_service

router = APIRouter(prefix="/api/v1", tags=["auth"])


@router.post("/auth/login")
def login_route(body: LoginRequest) -> dict:
    """Перевірити email і пароль, видати JWT та зберегти Refresh-токен."""
    return auth_service.login_user(body.email, body.password)


@router.post("/auth/register", status_code=201)
def register_route(body: RegisterRequest) -> dict:
    """Зареєструвати нового покупця з роздільним ПІБ і видати JWT + Refresh."""
    return auth_service.register_from_dto(body)


@router.post("/auth/refresh")
def refresh_route(body: RefreshRequest) -> dict:
    """Оновити access-токен та атомарно ротувати Refresh-токен."""
    return auth_service.refresh_session(body.refresh_token)


@router.get("/auth/me")
def me_route(user: CurrentUser) -> dict:
    """Повернути актуальний профіль і збережені адреси поточного користувача."""
    return auth_service.get_current_profile(user)


@router.post("/auth/logout")
def logout_route(body: LogoutRequest) -> dict:
    """Відкликати Refresh-токен покупця при виході з акаунта."""
    return auth_service.logout_user(body.refresh_token)


@router.get("/addresses")
def list_addresses_route(user: CurrentUser) -> dict:
    """Повернути збережені відділення та адреси доставки поточного покупця."""
    return auth_service.list_addresses(user["id"])


@router.post("/addresses", status_code=201)
def add_address_route(body: AddressRequest, user: CurrentUser) -> dict:
    """Зберегти нову структуровану адресу доставки або відділення."""
    return auth_service.create_address(user["id"], body, user=user)


@router.delete("/addresses/{address_id}")
def delete_address_route(address_id: int, user: CurrentUser) -> dict:
    """Видалити власну збережену адресу доставки (із перевіркою IDOR)."""
    return auth_service.delete_address(user["id"], address_id)


@router.patch("/addresses/{address_id}/default")
def set_default_address_route(address_id: int, user: CurrentUser) -> dict:
    """Позначити власну збережену адресу основною для майбутніх замовлень."""
    return auth_service.mark_default_address(user["id"], address_id)
