"""Pydantic DTO-схеми для операцій із кошиком покупця (запити й відповідь)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CartItemRequest(BaseModel):
    """Схема додавання або зміни кількості SKU-варіанту в кошику (0 = видалити)."""

    model_config = ConfigDict(extra="forbid")

    variant_id: int = Field(gt=0)
    quantity: int = Field(ge=0, le=50)
    location_id: int | None = Field(default=None, gt=0)
    mode: Literal["set", "add"] = "set"


class CartItemResponse(BaseModel):
    """Один рядок товару в знімку кошика покупця (актуальна ціна з каталогу)."""

    variant_id: int
    product_id: int
    product_name: str
    sku: str
    size: str
    color: str
    unit_price: float
    quantity: int = Field(ge=1, le=50)
    line_total: float
    available_qty: int = Field(ge=0)
    primary_image: str | None = None


class CartResponse(BaseModel):
    """Повна відповідь кошика з розрахунком промокоду, доставки та підсумку."""

    items: list[CartItemResponse]
    subtotal: float
    discount_amount: float
    delivery_cost: float
    total: float
    fulfillment_type: Literal["delivery", "pickup"] = "delivery"
    pickup_location_id: int | None = None
    promo_code: str | None = None
    promo_error: str | None = None
