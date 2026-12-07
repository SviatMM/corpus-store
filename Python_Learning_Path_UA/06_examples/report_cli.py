"""Еталон G03/G04. Вхід тільки читається, наявний вихід не перезаписується."""

import argparse
import json
from pathlib import Path
import sys
from typing import Any
from report_core import build_report

MAX_BYTES = 2_000_000


def read_json(path: Path) -> Any:
    with path.open("rb") as file:
        raw = file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Вхід перевищує навчальний ліміт 2 000 000 байтів")
    return json.loads(raw.decode("utf-8"))


def write_json_exclusive(path: Path, value: Any) -> None:
    # Серіалізуємо до відкриття файла; режим x не перезаписує наявний файл.
    # Збій диска під час write усе ще може залишити частковий новий файл.
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8") as file:
        file.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Звіт за вигаданими замовленнями")
    parser.add_argument("input", type=Path)
    parser.add_argument("--threshold", type=int, default=1000)
    parser.add_argument(
        "--output", type=Path, help="Новий файл; наявний не перезаписується"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Не записувати навіть із --output"
    )
    args = parser.parse_args(argv)
    try:
        result = build_report(read_json(args.input), args.threshold)
        if args.output is not None and not args.dry_run:
            write_json_exclusive(args.output, result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print(f"Не вдалося створити звіт: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
