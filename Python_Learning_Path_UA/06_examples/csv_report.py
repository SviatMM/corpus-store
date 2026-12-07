"""Еталон читання CSV після G03-02; не змінює файлів."""

import csv
from pathlib import Path
from typing import Any
from report_core import build_report


def read_orders_csv(path: Path, max_rows: int = 10000) -> list[dict[str, Any]]:
    if type(max_rows) is not int or max_rows < 1:
        raise ValueError("max_rows має бути додатним цілим")
    result = []
    with path.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        required = {"id", "amount_uah", "active"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError("CSV не має потрібних колонок")
        for row in reader:
            if len(result) >= max_rows:
                raise ValueError("Перевищено ліміт рядків CSV")
            if row["active"] not in {"true", "false"}:
                raise ValueError("CSV active допускає тільки true або false")
            try:
                amount = int(row["amount_uah"])
            except (TypeError, ValueError) as error:
                raise ValueError(
                    "CSV amount_uah має бути записом цілого числа"
                ) from error
            result.append(
                {
                    "id": row["id"],
                    "amount_uah": amount,
                    "active": row["active"] == "true",
                    "category": row.get("category") or "other",
                }
            )
    return result


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Читання навчального CSV без запису")
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            build_report(read_orders_csv(args.input)), ensure_ascii=False, indent=2
        )
    )
