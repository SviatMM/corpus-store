"""Точка входу навчального проєкту для G09."""

from reporter import eligible_ids


def main():
    records = [
        {"id": "B1", "amount_uah": 499, "active": True},
        {"id": "B2", "amount_uah": 500, "active": True},
        {"id": "B3", "amount_uah": 501, "active": True},
    ]
    print(eligible_ids(records, 500))


if __name__ == "__main__":
    main()
