"""Залежності FastAPI (DI та RBAC через Depends) для захищених роутерів."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header

from core.exceptions import ForbiddenError
from services import auth_service


def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    """Дістати поточного користувача з JWT-заголовка Authorization або підняти 401."""
    return auth_service.authenticate_token(authorization)


def require_roles(*roles: str) -> Callable[[dict], dict]:
    """Створити FastAPI-залежність RBAC, яка допускає лише вказані ролі."""
    allowed = set(roles)

    def _role_guard(user: CurrentUser) -> dict:
        # 1. Перевіряємо належність ролі користувача до дозволених
        if user.get("role") not in allowed:
            raise ForbiddenError("Недостатньо прав доступу для цієї операції")
        return user

    return _role_guard


CurrentUser = Annotated[dict, Depends(get_current_user)]
StaffUser = Annotated[dict, Depends(require_roles("manager", "admin"))]
CatalogUser = Annotated[dict, Depends(require_roles("merchandiser", "admin"))]
CreativeUser = Annotated[dict, Depends(require_roles("creative_producer", "admin"))]
CreativeReadUser = Annotated[
    dict, Depends(require_roles("creative_producer", "merchandiser", "admin"))
]
AdminUser = Annotated[dict, Depends(require_roles("admin"))]
