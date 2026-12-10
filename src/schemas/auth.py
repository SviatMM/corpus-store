"""Pydantic DTO-схеми для автентифікації, refresh-ротації та адрес доставки."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from logic.auth import normalize_pib, validate_email_format

CarrierType = Literal[
    "NovaPoshta",
    "NovaPoshtaPostomat",
    "NovaPoshtaCourier",
    "Ukrposhta",
    "Meest",
    "StorePickup",
]


class LoginRequest(BaseModel):
    """Схема входу користувача: email і пароль з обмеженням довжини."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    """Схема реєстрації нового покупця з роздільним ПІБ і перевіркою email."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    last_name: str | None = Field(default=None, max_length=80)
    first_name: str | None = Field(default=None, max_length=80)
    middle_name: str | None = Field(default=None, max_length=80)
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        """Перевірити синтаксис email (@ і крапка в домені) та нормалізувати."""
        clean = validate_email_format(value)
        if len(clean) < 5 or len(clean) > 254:
            raise ValueError("Email має містити від 5 до 254 символів")
        return clean

    @model_validator(mode="after")
    def check_combined_pib(self) -> "RegisterRequest":
        """Перевірити обмеження довжини повного й роздільного ПІБ під CHECK БД."""
        # 1. Нормалізуємо ПІБ так само, як auth_service перед записом у users
        ln, fn, mn, canonical_full = normalize_pib(
            last_name=self.last_name,
            first_name=self.first_name,
            middle_name=self.middle_name,
            full_name=self.full_name,
            default_first_name="Покупець",
        )

        # 2. Звіряємо сумарну й покомпонентну довжину з chk_users_*
        if len(canonical_full) > 200:
            raise ValueError("Повне ПІБ не може перевищувати 200 символів")
        if len(ln) > 80 or len(fn) > 80 or (mn is not None and len(mn) > 80):
            raise ValueError("Окремі частини ПІБ не можуть перевищувати 80 символів")
        return self


class RefreshRequest(BaseModel):
    """Схема оновлення сесії: ротація Refresh-токена з JSON-тіла або HttpOnly cookie."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, min_length=16, max_length=256)


class LogoutRequest(BaseModel):
    """Схема виходу: відкликання Refresh-токена у таблиці refresh_tokens."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, max_length=256)


class AddressRequest(BaseModel):
    """Схема збереженої адреси доставки з ref-кодами НП та роздільним ПІБ."""

    model_config = ConfigDict(extra="forbid")

    carrier: CarrierType = "NovaPoshta"
    city: str = Field(min_length=2, max_length=200)
    city_ref: str | None = Field(default=None, max_length=120)
    branch_or_street: str = Field(min_length=2, max_length=300)
    warehouse_ref: str | None = Field(default=None, max_length=120)
    street_ref: str | None = Field(default=None, max_length=120)
    building: str | None = Field(default=None, max_length=40)
    apartment: str | None = Field(default=None, max_length=40)
    recipient_last_name: str | None = Field(default=None, max_length=80)
    recipient_first_name: str | None = Field(default=None, max_length=80)
    recipient_middle_name: str | None = Field(default=None, max_length=80)
    recipient_name: str | None = Field(default=None, max_length=200)
    recipient_phone: str | None = Field(default=None, max_length=32)
    is_default: bool = True

    @field_validator("city", "branch_or_street")
    @classmethod
    def check_stripped_address_fields(cls, value: str) -> str:
        """Очистити місто й відділення та перевірити щонайменше 2 символи."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Поле адреси має містити щонайменше 2 символи")
        return clean

    @model_validator(mode="after")
    def check_address_bounds(self) -> "AddressRequest":
        """Перевірити межі ПІБ (<= 200) і повної адреси доставки (<= 500)."""
        # 1. Перевіряємо повне та роздільне ПІБ отримувача під chk_addresses_*
        ln, fn, mn, canonical_name = normalize_pib(
            last_name=self.recipient_last_name,
            first_name=self.recipient_first_name,
            middle_name=self.recipient_middle_name,
            full_name=self.recipient_name,
            default_first_name="Отримувач",
        )
        if len(canonical_name) > 200:
            raise ValueError("Повне ПІБ отримувача не може перевищувати 200 символів")
        if len(ln) > 80 or len(fn) > 80 or (mn is not None and len(mn) > 80):
            raise ValueError(
                "Окремі частини ПІБ отримувача не можуть перевищувати 80 символів"
            )

        # 2. Перевіряємо сумісну довжину city + branch_or_street під shipments (<= 500)
        if len(f"{self.city}, {self.branch_or_street}") > 500:
            raise ValueError(
                "Повна адреса доставки (місто та відділення) "
                "не може перевищувати 500 символів"
            )
        return self
