"""Еталон після власної спроби G02/G03. Без файлових або мережевих дій."""

from typing import Any


def validate_threshold(threshold: int) -> None:
    if type(threshold) is not int or threshold < 0:
        raise ValueError("Поріг має бути цілим невід’ємним числом")


def normalize_orders(records: Any) -> list[dict[str, Any]]:
    """Повернути нові записи; зайві поля ігноруються, вхід не змінюється."""
    if not isinstance(records, list):
        raise ValueError("Очікується список замовлень")
    normalized = []
    seen = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"Запис {index}: очікується словник")
        order_id = record.get("id")
        amount = record.get("amount_uah")
        active = record.get("active")
        category = record.get("category", "other")
        if not isinstance(order_id, str) or not order_id.strip():
            raise ValueError(f"Запис {index}: потрібний непорожній id")
        if order_id in seen:
            raise ValueError(f"Запис {index}: повторний id")
        if type(amount) is not int or amount < 0:
            raise ValueError(f"Запис {index}: amount_uah має бути цілим і невід’ємним")
        if type(active) is not bool:
            raise ValueError(f"Запис {index}: active має бути bool")
        if not isinstance(category, str) or not category.strip():
            raise ValueError(f"Запис {index}: category має бути непорожнім текстом")
        seen.add(order_id)
        normalized.append(
            {
                "id": order_id,
                "amount_uah": amount,
                "active": active,
                "category": category,
            }
        )
    return normalized


def build_report(records: Any, threshold: int = 1000) -> dict[str, Any]:
    validate_threshold(threshold)
    orders = normalize_orders(records)
    active_count = 0
    active_total = 0
    free_ids = []
    groups: dict[str, dict[str, int]] = {}
    for order in orders:
        if not order["active"]:
            continue
        active_count += 1
        active_total += order["amount_uah"]
        if order["amount_uah"] >= threshold:
            free_ids.append(order["id"])
        category = order["category"]
        if category not in groups:
            groups[category] = {"count": 0, "total_uah": 0}
        groups[category]["count"] += 1
        groups[category]["total_uah"] += order["amount_uah"]
    return {
        "active_count": active_count,
        "active_total_uah": active_total,
        "free_delivery_ids": free_ids,
        "by_category": {name: groups[name] for name in sorted(groups)},
    }
