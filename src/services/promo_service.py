"""Сервіс движка промокодів: публічна валідація для кошика та адмін-CRUD."""

from decimal import Decimal

from core.exceptions import UnauthorizedError
from db.connection import money_float
from logic.promo import calculate_discount, validate_promo_eligibility
from repositories import promo_repo
from schemas.promo import PromoCreateRequest, PromoUpdateRequest, PromoValidateRequest
from services import auth_service


def list_promos() -> dict:
    """Повернути повний список промокодів із лічильниками використань для адмінки."""
    return {"promos": promo_repo.list_promos()}


def create_promo(req: PromoCreateRequest) -> dict:
    """Створити новий промокод і повернути його картку для адмін-панелі."""
    promo = promo_repo.create_promo(req)
    return {
        "promo": promo,
        "message": f"Промокод «{promo['code']}» створено.",
    }


def update_promo(promo_id: int, req: PromoUpdateRequest) -> dict:
    """Оновити активність, поріг, термін або ліміти існуючого промокоду."""
    promo = promo_repo.update_promo(promo_id, req)
    return {
        "promo": promo,
        "message": f"Промокод «{promo['code']}» оновлено.",
    }


def validate_promo(
    req: PromoValidateRequest,
    *,
    user_id: int | None = None,
) -> dict:
    """Перевірити промокод у PostgreSQL і порахувати точну знижку в Decimal."""
    # 1. Шукаємо промокод у таблиці promo_codes без урахування регістру
    promo = promo_repo.get_promo_by_code(req.code)
    if promo is None:
        return {
            "valid": False,
            "code": req.code,
            "discount_type": None,
            "discount_value": None,
            "min_order_total": None,
            "discount_amount": 0.0,
            "error": f"Промокод «{req.code}» не знайдено",
        }

    # 2. Якщо користувач авторизований — рахуємо його попередні застосування коду
    user_used_count = (
        promo_repo.count_user_promo_uses(user_id, promo["id"])
        if user_id is not None
        else 0
    )

    # 3. Перевіряємо активність, термін, ліміти та мінімальну суму замовлення
    min_total = Decimal(str(promo["min_order_total"]))
    try:
        validate_promo_eligibility(promo, user_used_count=user_used_count)
        if req.subtotal < min_total:
            raise ValueError(f"Промокод «{promo['code']}» діє від {int(min_total)} грн")
        discount = calculate_discount(
            req.subtotal,
            promo,
            user_used_count=user_used_count,
        )
    except ValueError as err:
        return {
            "valid": False,
            "code": promo["code"],
            "discount_type": promo["discount_type"],
            "discount_value": money_float(promo["discount_value"]),
            "min_order_total": money_float(min_total),
            "discount_amount": 0.0,
            "error": str(err),
        }

    # 4. Повертаємо підтверджену знижку та метадані промокоду
    return {
        "valid": True,
        "code": promo["code"],
        "discount_type": promo["discount_type"],
        "discount_value": money_float(promo["discount_value"]),
        "min_order_total": money_float(min_total),
        "discount_amount": money_float(discount),
        "error": None,
    }


def validate_promo_for_header(
    req: PromoValidateRequest,
    *,
    authorization: str | None = None,
) -> dict:
    """Публічно перевірити промокод із опційним визначенням user_id із JWT."""
    # 1. Якщо передано коректний Bearer JWT — враховуємо per_user_limit покупця
    user_id: int | None = None
    if authorization and authorization.startswith("Bearer "):
        try:
            user = auth_service.authenticate_token(authorization)
            user_id = user["id"]
        except UnauthorizedError:
            user_id = None

    # 2. Делегуємо перевірку й розрахунок знижки до validate_promo
    return validate_promo(req, user_id=user_id)
