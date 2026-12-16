"""Pydantic DTO-схеми для оформлення замовлень із доставкою, післяплатою й Bogus PSP."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from logic.auth import normalize_pib
from schemas.auth import CarrierType


class CheckoutRequest(BaseModel):
    """Схема оформлення замовлення: доставка/самовивіз, ref-коди, ПІБ і оплата."""

    model_config = ConfigDict(extra="forbid")

    promo_code: str | None = Field(default=None, max_length=40)
    address_id: int | None = Field(default=None, gt=0)
    idempotency_key: str | None = Field(default=None, max_length=120)
    provider: Literal[
        "monobank_sandbox",
        "liqpay_sandbox",
        "stripe_sandbox",
        "bogus_bank_sandbox",
        "corpus_bank",
        "cod",
    ] = "bogus_bank_sandbox"
    payment_method: Literal["online_card", "cod"] = "online_card"
    fulfillment_type: Literal["delivery", "pickup"] = "delivery"
    pickup_location_id: int | None = Field(default=None, gt=0)
    carrier: CarrierType | None = None
    delivery_city: str | None = Field(default=None, max_length=200)
    city_ref: str | None = Field(default=None, max_length=120)
    delivery_branch: str | None = Field(default=None, max_length=300)
    warehouse_ref: str | None = Field(default=None, max_length=120)
    street_ref: str | None = Field(default=None, max_length=120)
    building: str | None = Field(default=None, max_length=40)
    apartment: str | None = Field(default=None, max_length=40)
    recipient_last_name: str | None = Field(default=None, max_length=80)
    recipient_first_name: str | None = Field(default=None, max_length=80)
    recipient_middle_name: str | None = Field(default=None, max_length=80)
    recipient_name: str | None = Field(default=None, max_length=200)
    recipient_phone: str | None = Field(default=None, max_length=32)
    save_address: bool = True

    @model_validator(mode="after")
    def check_checkout_bounds(self) -> "CheckoutRequest":
        """Перевірити межі ПІБ (<= 200), відділення (<= 300) і адреси (<= 500)."""
        # 1. Валідуємо сумарну та покомпонентну довжину ПІБ отримувача
        ln, fn, mn, rec_full = normalize_pib(
            last_name=self.recipient_last_name,
            first_name=self.recipient_first_name,
            middle_name=self.recipient_middle_name,
            full_name=self.recipient_name,
            default_first_name="Отримувач",
        )
        if len(rec_full) > 200:
            raise ValueError("Повне ПІБ отримувача не може перевищувати 200 символів")
        if len(ln) > 80 or len(fn) > 80 or (mn is not None and len(mn) > 80):
            raise ValueError(
                "Окремі частини ПІБ отримувача не можуть перевищувати 80 символів"
            )

        # 2. Перевіряємо місто, складену вулицю/відділення (<= 300) і пару (<= 500)
        clean_city = (self.delivery_city or "").strip()
        clean_branch = (self.delivery_branch or "").strip()
        if clean_city and len(clean_city) < 2:
            raise ValueError("Місто доставки має містити щонайменше 2 символи")
        if clean_branch:
            if len(clean_branch) < 2:
                raise ValueError(
                    "Відділення або вулиця має містити щонайменше 2 символи"
                )
            composed_branch = clean_branch
            clean_bldg = (self.building or "").strip()
            clean_apt = (self.apartment or "").strip()
            if clean_bldg and f"буд. {clean_bldg}" not in composed_branch:
                composed_branch = f"{composed_branch}, буд. {clean_bldg}"
            if clean_apt and f"кв. {clean_apt}" not in composed_branch:
                composed_branch = f"{composed_branch}, кв. {clean_apt}"
            if len(composed_branch) > 300:
                raise ValueError(
                    "Адреса доставки з будинком і квартирою "
                    "не може перевищувати 300 символів"
                )
            if clean_city and len(f"{clean_city}, {composed_branch}") > 500:
                raise ValueError(
                    "Повна адреса доставки (місто та відділення) "
                    "не може перевищувати 500 символів"
                )
        return self


class PayOrderRequest(BaseModel):
    """Параметри симуляції зовнішнього тестового банку (Shopify Bogus Gateway)."""

    model_config = ConfigDict(extra="forbid")

    outcome: Literal["approve", "decline"] = "approve"
    test_scenario: str | None = Field(default=None, max_length=120)


class OrderTrackRequest(BaseModel):
    """Публічний запит гостьового відстеження замовлення за номером і контактом."""

    model_config = ConfigDict(extra="forbid")

    order_id: int = Field(gt=0)
    contact: str = Field(min_length=3, max_length=254)

    @field_validator("contact")
    @classmethod
    def check_contact_non_empty(cls, value: str) -> str:
        """Очистити email або телефон і перевірити мінімальну довжину."""
        clean = value.strip()
        if len(clean) < 3:
            raise ValueError("Вкажіть коректний email або номер телефону")
        return clean
