"""Спільні фікстури й ASGI-хелпер для всіх інтеграційних тестів CORPUS STORE."""

import asyncio
import json
import time
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

import pytest

from api import app as default_app
from db.connection import close_db_pool
from services.bank_client import sign_bank_webhook_payload


def asgi_request(
    method: str,
    path: str,
    *,
    body: dict | bytes | None = None,
    headers: dict[str, str] | None = None,
    target_app: Any = None,
) -> tuple[int, dict[str, str], dict | str]:
    """Виконати реальний HTTP-запит через FastAPI ASGI без зовнішнього сокета."""
    # 1. Кодуємо тіло запиту та формуємо ASGI-заголовки
    split = urlsplit(path)
    if isinstance(body, bytes):
        raw_body = body
    elif body is not None:
        raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
    else:
        raw_body = b""

    req_headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
    lower_keys = {k.lower() for k in (headers or {})}
    if body is not None:
        if "content-type" not in lower_keys:
            req_headers.append((b"content-type", b"application/json"))
        req_headers.append((b"content-length", str(len(raw_body)).encode("ascii")))
    for key, val in (headers or {}).items():
        req_headers.append((key.lower().encode("latin-1"), val.encode("latin-1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": split.path,
        "raw_path": split.path.encode("utf-8"),
        "query_string": split.query.encode("utf-8"),
        "headers": req_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }

    sent = False
    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
            for k, v in message.get("headers", []):
                hdr_name = k.decode("latin-1").lower()
                hdr_val = v.decode("latin-1")
                if hdr_name == "set-cookie" and hdr_name in resp_headers:
                    resp_headers[hdr_name] = f"{resp_headers[hdr_name]}\n{hdr_val}"
                else:
                    resp_headers[hdr_name] = hdr_val
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    # 2. Виконуємо ASGI-цикл на переданому або дефолтному FastAPI app
    asgi_app = default_app if target_app is None else target_app
    asyncio.run(asgi_app(scope, receive, send))

    # 3. Розбираємо JSON-відповідь або повертаємо сирий рядок
    raw_resp = b"".join(chunks).decode("utf-8", errors="replace")
    try:
        parsed: dict | str = json.loads(raw_resp) if raw_resp else {}
    except json.JSONDecodeError:
        parsed = raw_resp
    return status_code, resp_headers, parsed


def make_bank_webhook_headers(
    raw_body: bytes,
    *,
    timestamp: str | None = None,
) -> dict[str, str]:
    """Сформувати валідні Timestamp-HMAC заголовки вебхука CORPUS BANK."""
    ts = str(int(time.time())) if timestamp is None else timestamp
    return {
        "X-Corpus-Bank-Timestamp": ts,
        "X-Corpus-Bank-Signature": sign_bank_webhook_payload(raw_body, ts),
    }


@pytest.fixture
def asgi() -> Any:
    """Надати спільний ASGI-хелпер через фікстуру pytest."""
    return asgi_request


@pytest.fixture(scope="session", autouse=True)
def _close_db_pool_after_tests() -> Iterator[None]:
    """Коректно закрити singleton-пул підключень PostgreSQL після завершення сесії."""
    yield
    close_db_pool()
