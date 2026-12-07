"""Навчальний read-only сканер довіреної папки. Не є захисною пісочницею."""

import argparse
import json
import os
from pathlib import Path
import sys


def scan_docs(root: Path, max_files: int = 1000, max_bytes: int = 1_000_000) -> dict:
    if type(max_files) is not int or max_files < 1:
        raise ValueError("max_files має бути додатним цілим")
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError("max_bytes має бути додатним цілим")
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Потрібна звичайна наявна папка, не symlink")
    root = root.resolve()
    entries = []

    def walk_error(error: OSError) -> None:
        raise error

    for folder, directories, filenames in os.walk(
        root, followlinks=False, onerror=walk_error
    ):
        base = Path(folder)
        directories[:] = sorted(
            name
            for name in directories
            if not name.startswith(".") and not (base / name).is_symlink()
        )
        for name in sorted(filenames):
            path = base / name
            if (
                name.startswith(".")
                or path.suffix.lower() != ".md"
                or path.is_symlink()
            ):
                continue
            if not path.is_file():
                continue
            if len(entries) >= max_files:
                raise ValueError("Перевищено ліміт файлів")
            with path.open("rb") as file:
                data = file.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError("Файл перевищує навчальний ліміт розміру")
            text = data.decode("utf-8")
            entries.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "bytes": len(data),
                    "lines": len(text.splitlines()),
                }
            )
    entries.sort(key=lambda item: item["path"])
    return {
        "files": entries,
        "total_files": len(entries),
        "total_bytes": sum(item["bytes"] for item in entries),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only інвентаризація навчальних Markdown-файлів"
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("--max-files", type=int, default=1000)
    args = parser.parse_args(argv)
    try:
        report = scan_docs(args.root, max_files=args.max_files)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print(f"Інвентаризацію не виконано: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
