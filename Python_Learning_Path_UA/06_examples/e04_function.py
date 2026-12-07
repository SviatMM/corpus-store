# Навчальний приклад G01-05. Визначення та виклики є різними діями.
def delivery_text(amount):
    if amount >= 1000:
        return "Доставка безкоштовна"
    return "Доставка платна"


if __name__ == "__main__":
    # Цей захист потрібен для тестового імпорту; докладно вивчається на G04.
    print(delivery_text(800))
    print(delivery_text(1000))
    print(delivery_text(1200))
