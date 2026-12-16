"""Точка входу Vercel Functions для FastAPI-застосунку CORPUS STORE."""

import sys
from pathlib import Path

# 1. Додаємо директорію src до sys.path для узгоджених внутрішніх імпортів
_SRC_DIR = str(Path(__file__).resolve().parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# 2. Реекспортуємо головний ASGI-застосунок із src/api.py (без створення src/api/)
from api import app  # noqa: E402

__all__ = ["app"]
