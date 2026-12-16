"""Pydantic DTO-схеми бек-офісу: POS-замовлення, статуси й керування ролями."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from logic.auth import normalize_pib
from schemas.auth import CarrierType


class PosOrderItem(BaseModel):
    """Одна позиція SKU в POS- або телефонному замовленні менеджера."""

    model_config = ConfigDict(extra="forbid")

    variant_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=50)


class PosOrderRequest(BaseModel):
    """Схема створення POS- або телефонного замовлення від імені клієнта."""

    model_config = ConfigDict(extra="forbid")

    customer_id: int | None = Field(default=None, gt=0)
    customer_email: str | None = Field(default=None, max_length=254)
    customer_last_name: str | None = Field(default=None, max_length=80)
    customer_first_name: str | None = Field(default=None, max_length=80)
    customer_middle_name: str | None = Field(default=None, max_length=80)
    customer_phone: str | None = Field(default=None, max_length=32)
    items: list[PosOrderItem] = Field(min_length=1, max_length=50)
    fulfillment_type: Literal["pickup", "delivery"] = "pickup"
    location_id: int | None = Field(default=None, gt=0)
    payment_method: Literal["pos_terminal", "cod"] = "pos_terminal"
    promo_code: str | None = Field(default=None, max_length=40)
    carrier: CarrierType | None = None
    delivery_city: str | None = Field(default=None, max_length=200)
    delivery_branch: str | None = Field(default=None, max_length=300)
    manager_note: str | None = Field(default=None, max_length=500)
    channel: Literal["pos", "phone"] = "pos"

    @model_validator(mode="after")
    def check_pos_order_bounds(self) -> "PosOrderRequest":
        """Перевірити сумарну кількість дублікатів SKU (<= 50), ПІБ і адресу."""
        # 1. Агрегуємо дублікати variant_id і звіряємо з chk_order_items_qty (<= 50)
        qty_by_variant: dict[int, int] = {}
        for item in self.items:
            total_qty = qty_by_variant.get(item.variant_id, 0) + item.quantity
            if total_qty > 50:
                raise ValueError(
                    "Сумарна кількість одного SKU в замовленні "
                    "не може перевищувати 50 шт."
                )
            qty_by_variant[item.variant_id] = total_qty

        # 2. Перевіряємо повне ПІБ гостя (<= 200) і довжину повної адреси (<= 500)
        ln, fn, mn, canonical_full = normalize_pib(
            last_name=self.customer_last_name,
            first_name=self.customer_first_name,
            middle_name=self.customer_middle_name,
            default_first_name="Гість",
        )
        if len(canonical_full) > 200:
            raise ValueError("Повне ПІБ клієнта не може перевищувати 200 символів")
        if len(ln) > 80 or len(fn) > 80 or (mn is not None and len(mn) > 80):
            raise ValueError("Окремі частини ПІБ не можуть перевищувати 80 символів")

        clean_city = (self.delivery_city or "").strip()
        clean_branch = (self.delivery_branch or "").strip()
        if clean_city and clean_branch and len(f"{clean_city}, {clean_branch}") > 500:
            raise ValueError(
                "Повна адреса доставки (місто та відділення) "
                "не може перевищувати 500 символів"
            )
        return self


class OrderStatusUpdateRequest(BaseModel):
    """Схема зміни статусу виконання замовлення менеджером або адміном."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["packing", "shipped", "delivered", "cancelled"]
    mark_paid: bool = False


class AdminUserUpdateRequest(BaseModel):
    """Схема оновлення ролі, закріпленого простору, VIP-статусу й активності."""

    model_config = ConfigDict(extra="forbid")

    role: (
        Literal[
            "customer",
            "model",
            "manager",
            "merchandiser",
            "creative_producer",
            "admin",
        ]
        | None
    ) = None
    location_id: int | None = Field(default=None, gt=0)
    customer_tier: Literal["standard", "vip"] | None = None
    is_active: bool | None = None
