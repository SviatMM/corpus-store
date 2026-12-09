"""Pydantic v2 DTO-схеми мосту CORPUS TERRAE ↔ CORPUS CRM (Back-in-Stock, тікети)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SupportCategory = Literal["order", "delivery", "sizing", "payment", "return", "other"]


class BackInStockSubscribeRequest(BaseModel):
    """Запит клієнта на підписку Back-in-Stock для конкретного SKU-варіанта."""

    model_config = ConfigDict(extra="forbid")

    variant_id: int = Field(gt=0)


class SupportTicketCreateRequest(BaseModel):
    """Запит клієнта на створення звернення в підтримку CORPUS CRM."""

    model_config = ConfigDict(extra="forbid")

    order_id: int | None = Field(default=None, gt=0)
    subject: str = Field(min_length=2, max_length=200)
    category: SupportCategory = "order"
    message: str = Field(min_length=2, max_length=3000)

    @field_validator("subject", "message")
    @classmethod
    def check_non_empty(cls, value: str) -> str:
        """Очистити й перевірити непорожність теми та тексту звернення."""
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Поле має містити щонайменше 2 символи")
        return clean


class SupportTicketMessageRequest(BaseModel):
    """Повідомлення клієнта в існуючий власний тікет підтримки."""

    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=3000)

    @field_validator("body")
    @classmethod
    def check_body(cls, value: str) -> str:
        """Перевірити непорожність повідомлення клієнта."""
        clean = value.strip()
        if not clean:
            raise ValueError("Повідомлення не може бути порожнім")
        return clean
