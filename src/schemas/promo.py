"""Pydantic DTO-схеми движка промокодів: валідація, створення та оновлення."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PromoDiscountType = Literal["percent", "fixed"]
_MAX_MONEY = Decimal("100000000")
_TWO_DP = Decimal("0.01")


def _normalize_promo_code(value: str) -> str:
    """Очистити код промокоду, перевести у верхній регістр і перевірити 2..40."""
    # 1. Видаляємо зайві пробіли та переводимо код у верхній регістр
    clean = value.strip().upper()

    # 2. Перевіряємо межі довжини синхронно з chk_promo_codes_code
    if len(clean) < 2 or len(clean) > 40:
        raise ValueError("Промокод має містити від 2 до 40 символів")
    return clean


def _ensure_utc(dt: datetime) -> datetime:
    """Гарантувати часову зону UTC для безпечного порівняння TIMESTAMPTZ."""
    # 1. Якщо дата без часової зони — вважаємо її UTC
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


class PromoValidateRequest(BaseModel):
    """Запит на публічну перевірку промокоду проти PostgreSQL для суми кошика."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=40)
    subtotal: Decimal = Field(
        ge=Decimal("0"),
        lt=_MAX_MONEY,
        allow_inf_nan=False,
    )

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        """Нормалізувати введений промокод до верхнього регістру."""
        return _normalize_promo_code(value)

    @field_validator("subtotal")
    @classmethod
    def check_subtotal_precision(cls, value: Decimal) -> Decimal:
        """Округлити суму кошика до 2 знаків після коми у межах NUMERIC(10, 2)."""
        quantized = value.quantize(_TWO_DP)
        if quantized < Decimal("0.00") or quantized >= _MAX_MONEY:
            raise ValueError("Сума кошика має бути в межах від 0.00 до 99 999 999.99")
        return quantized


class PromoCreateRequest(BaseModel):
    """Схема створення нового промокоду адміністратором із лімітами використань."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=40)
    discount_type: PromoDiscountType
    discount_value: Decimal = Field(
        gt=Decimal("0"),
        lt=_MAX_MONEY,
        allow_inf_nan=False,
    )
    min_order_total: Decimal = Field(
        default=Decimal("0.00"),
        ge=Decimal("0"),
        lt=_MAX_MONEY,
        allow_inf_nan=False,
    )
    valid_until: datetime
    is_active: bool = True
    max_uses: int | None = Field(default=None, gt=0)
    per_user_limit: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def check_promo_invariants(self) -> "PromoCreateRequest":
        """Перевірити код, Decimal-точність, верхню межу % і часову зону UTC."""
        # 1. Нормалізуємо код промокоду до верхнього регістру (2..40 символів)
        self.code = _normalize_promo_code(self.code)

        # 2. Округлюємо discount_value до 2 знаків і звіряємо з CHECK-правилами БД
        quantized_discount = self.discount_value.quantize(_TWO_DP)
        if quantized_discount <= Decimal("0.00") or quantized_discount >= _MAX_MONEY:
            raise ValueError("Значення знижки має бути більшим за 0.00")
        if self.discount_type == "percent" and quantized_discount > Decimal("100.00"):
            raise ValueError("Відсоткова знижка не може перевищувати 100%")
        self.discount_value = quantized_discount

        # 3. Округлюємо min_order_total до 2 знаків і приводимо valid_until до UTC
        quantized_min = self.min_order_total.quantize(_TWO_DP)
        if quantized_min < Decimal("0.00") or quantized_min >= _MAX_MONEY:
            raise ValueError("Мінімальна сума замовлення має бути >= 0.00")
        self.min_order_total = quantized_min
        self.valid_until = _ensure_utc(self.valid_until)
        return self


class PromoUpdateRequest(BaseModel):
    """Схема часткового оновлення активності, порогу, терміну й лімітів промокоду."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool | None = None
    min_order_total: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        lt=_MAX_MONEY,
        allow_inf_nan=False,
    )
    valid_until: datetime | None = None
    max_uses: int | None = Field(default=None, gt=0)
    per_user_limit: int | None = Field(default=None, gt=0)

    @field_validator("min_order_total")
    @classmethod
    def check_min_order_total(cls, value: Decimal | None) -> Decimal | None:
        """Округлити мінімальну суму замовлення до 2 знаків після коми."""
        if value is None:
            return None
        quantized = value.quantize(_TWO_DP)
        if quantized < Decimal("0.00") or quantized >= _MAX_MONEY:
            raise ValueError("Мінімальна сума замовлення має бути >= 0.00")
        return quantized

    @field_validator("valid_until")
    @classmethod
    def check_valid_until(cls, value: datetime | None) -> datetime | None:
        """Привести оновлений термін дії до часової зони UTC."""
        if value is None:
            return None
        return _ensure_utc(value)
