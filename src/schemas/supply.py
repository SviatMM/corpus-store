"""Pydantic DTO-схеми для поставок із Китаю/Бангладешу та переміщень."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PurchaseOrderRequest(BaseModel):
    """Схема створення або прийняття поставки від постачальника на Склад."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: int = Field(gt=0)
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=500)
    unit_cost_usd: Decimal = Field(
        ge=Decimal("0.01"),
        lt=Decimal("100000000"),
        allow_inf_nan=False,
    )
    status: Literal["draft", "ordered", "in_transit", "received"] = "received"
    expected_arrival_at: datetime | None = None
    notes: str = Field(default="", max_length=500)

    @field_validator("unit_cost_usd")
    @classmethod
    def check_unit_cost_precision(cls, value: Decimal) -> Decimal:
        """Перевірити, що округлена ціна відповідає NUMERIC(10, 2) у PostgreSQL."""
        quantized = value.quantize(Decimal("0.01"))
        if quantized < Decimal("0.01") or quantized >= Decimal("100000000"):
            raise ValueError(
                "Закупівельна ціна має бути в межах від 0.01 до 99 999 999.99 USD"
            )
        return value


class PurchaseOrderStatusRequest(BaseModel):
    """Схема зміни етапу поставки від фабрики на Центральний склад."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["draft", "ordered", "in_transit", "received", "cancelled"]
    expected_arrival_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=500)


class StockTransferRequest(BaseModel):
    """Схема переміщення товару з Центрального складу у фізичний магазин."""

    model_config = ConfigDict(extra="forbid")

    to_location_id: int = Field(gt=0)
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100)
    status: Literal["created", "in_transit", "received"] = "received"
    expected_arrival_at: datetime | None = None
    notes: str = Field(default="", max_length=500)


class StockTransferStatusRequest(BaseModel):
    """Схема зміни етапу внутрішньої погрузки Склад -> Магазин."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["created", "in_transit", "received", "cancelled"]
    expected_arrival_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=500)
