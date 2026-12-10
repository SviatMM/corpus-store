"""Pydantic DTO-схеми для поставок із Китаю/Бангладешу та переміщень."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PurchaseOrderRequest(BaseModel):
    """Схема прийняття поставки від постачальника (Китай / Бангладеш) на Склад."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: int = Field(gt=0)
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=500)
    unit_cost_usd: Decimal = Field(
        ge=Decimal("0.01"),
        lt=Decimal("100000000"),
        allow_inf_nan=False,
    )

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


class StockTransferRequest(BaseModel):
    """Схема переміщення товару з Центрального складу у фізичний магазин."""

    model_config = ConfigDict(extra="forbid")

    to_location_id: int = Field(gt=0)
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100)
