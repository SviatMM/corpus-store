# ==============================================================================
# МОДУЛЬ ЗВІТІВ (REPORTS ENGINE)
# ==============================================================================
# Цей модуль бере дані замовлень, застосовує до них бізнес-правила
# і формує підсумковий звіт для бізнесу.

from data.orders import daily_orders
from logic.delivery import check_delivery


def generate_daily_report():
    """Рахує замовлення дня та друкує підсумок."""
    total_sales = 0
    free_delivery_count = 0

    for amount in daily_orders:
        total_sales = total_sales + 1
        if check_delivery(amount) == "Безкоштовна":
            free_delivery_count = free_delivery_count + 1

    print("========== ЗВІТ МАГАЗИНУ ==========")
    print("Всього замовлень:", total_sales)
    print("Замовлень з безкоштовною доставкою:", free_delivery_count)
    print("===================================")
