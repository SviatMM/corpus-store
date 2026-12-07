"""Стратегії виконання замовлення (Strategy): доставка зі складу або самовивіз."""

from decimal import Decimal
from typing import Protocol

from core.exceptions import StoreError
from logic.delivery import calculate_delivery_cost
from logic.payment import generate_pickup_code, generate_ttn


class FulfillmentStrategy(Protocol):
    """Контракт стратегії виконання замовлення (доставка чи самовивіз)."""

    mode: str

    def calculate_cost(self, discounted_subtotal: Decimal) -> Decimal:
        """Порахувати вартість доставки або самовивозу."""
        ...

    def build_shipment_meta(
        self,
        source_location: dict,
        address: dict | None,
    ) -> tuple[str, str]:
        """Сформувати перевізника та точку отримання для таблиці shipments."""
        ...

    def issue_dispatch(
        self,
        source_location_code: str,
        carrier: str,
        order_id: int,
    ) -> tuple[str, str]:
        """Видати ТТН або код самовивозу та статус відправлення після оплати."""
        ...


class WarehouseDeliveryStrategy:
    """Стратегія доставки зі складу Київ-Хаб через Нову Пошту / Укрпошту / Meest."""

    mode: str = "delivery"

    def calculate_cost(self, discounted_subtotal: Decimal) -> Decimal:
        """Порахувати доставку зі складу (безкоштовно від 4000 грн)."""
        return calculate_delivery_cost(discounted_subtotal, fulfillment_type=self.mode)

    def build_shipment_meta(
        self,
        source_location: dict,
        address: dict | None,
    ) -> tuple[str, str]:
        """Сформувати перевізника та адресу відділення без прихованого fallback."""
        # 1. Перевіряємо наявність міста й відділення/адреси доставки
        if address is None:
            raise StoreError("Оберіть місто та відділення або адресу доставки")
        city = (address.get("city") or "").strip()
        branch = (address.get("branch_or_street") or "").strip()
        if not city or not branch:
            raise StoreError("Оберіть місто та відділення або адресу доставки")

        # 2. Повертаємо перевізника і повну адресу доставки
        carrier = (address.get("carrier") or "").strip() or "NovaPoshta"
        return carrier, f"{city}, {branch}"

    def issue_dispatch(
        self,
        source_location_code: str,
        carrier: str,
        order_id: int,
    ) -> tuple[str, str]:
        """Згенерувати номер ТТН і перевести відправлення у статус in_transit."""
        return generate_ttn(carrier), "in_transit"


class StorePickupStrategy:
    """Стратегія безкоштовного самовивозу з одного з 4 фізичних магазинів."""

    mode: str = "pickup"

    def calculate_cost(self, discounted_subtotal: Decimal) -> Decimal:
        """Повернути 0 грн, оскільки самовивіз із магазину завжди безкоштовний."""
        return calculate_delivery_cost(discounted_subtotal, fulfillment_type=self.mode)

    def build_shipment_meta(
        self,
        source_location: dict,
        address: dict | None,
    ) -> tuple[str, str]:
        """Сформувати метадані самовивозу за адресою обраного магазину."""
        branch = f"{source_location['name']} ({source_location['address']})"
        return "StorePickup", branch

    def issue_dispatch(
        self,
        source_location_code: str,
        carrier: str,
        order_id: int,
    ) -> tuple[str, str]:
        """Згенерувати код самовивозу і статус готовності до видачі."""
        return generate_pickup_code(source_location_code, order_id), "ready_for_pickup"


def get_fulfillment_strategy(fulfillment_type: str) -> FulfillmentStrategy:
    """Обрати стратегію виконання замовлення за типом fulfillment_type."""
    # 1. Перевіряємо, чи обрав покупець самовивіз із фізичного магазину
    if fulfillment_type == "pickup":
        return StorePickupStrategy()

    # 2. Повертаємо стандартну стратегію доставки з Центрального складу
    return WarehouseDeliveryStrategy()
