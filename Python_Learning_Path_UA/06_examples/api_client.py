"""G05: розбір, пагінація й обмежені повтори. Типовий запуск працює offline."""

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener


class TemporaryReadError(Exception):
    """Навчальний тимчасовий збій безпечної операції читання."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Приклад не дозволяє непомітно перейти на інший сервер.
        return None


def decode_response(status: int, body: bytes, max_bytes: int = 1_000_000) -> dict:
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError("max_bytes має бути додатним цілим")
    if status != 200:
        raise ValueError(f"Неочікуваний HTTP-статус: {status}")
    if len(body) > max_bytes:
        raise ValueError("Відповідь завелика")
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Тіло відповіді має бути JSON-об’єктом")
    return payload


def read_https_json(url: str, timeout: float = 5.0, max_bytes: int = 1_000_000) -> dict:
    """Не запускається без явного виклику. GET без токенів, без автоматичних повторів."""
    if type(timeout) not in (int, float) or not 0 < timeout < float("inf"):
        raise ValueError("timeout має бути додатним скінченним числом")
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError("max_bytes має бути додатним цілим")
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
    ):
        raise ValueError("Потрібна HTTPS-адреса без облікових даних")
    request = Request(
        url, headers={"Accept": "application/json", "User-Agent": "PythonLearning/1.0"}
    )
    opener = build_opener(NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        body = response.read(max_bytes + 1)
        return decode_response(response.status, body, max_bytes)


def collect_pages(
    fetch_page: Callable[[str], dict], start: str = "page-1", max_pages: int = 20
) -> list[dict]:
    if type(max_pages) is not int or max_pages < 1:
        raise ValueError("max_pages має бути додатним цілим")
    page: str | None = start
    visited: set[str] = set()
    ids: set[str] = set()
    result = []
    while page is not None:
        if not isinstance(page, str) or not page.strip():
            raise ValueError("Ключ сторінки має бути непорожнім текстом")
        if page in visited:
            raise ValueError("Виявлено цикл сторінок")
        if len(visited) >= max_pages:
            raise ValueError("Перевищено ліміт сторінок")
        visited.add(page)
        payload = fetch_page(page)
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError("Очікується об’єкт із списком items")
        for item in payload["items"]:
            if not isinstance(item, dict):
                raise ValueError("Запис API має бути об’єктом")
            item_id, title = item.get("id"), item.get("title")
            if not isinstance(item_id, str) or not item_id.strip():
                raise ValueError("Потрібний непорожній id")
            if not isinstance(title, str) or not title.strip():
                raise ValueError("Потрібний непорожній title")
            if item_id in ids:
                raise ValueError("Повторний id у відповіді")
            ids.add(item_id)
            result.append({"id": item_id, "title": title})
        if "next_page" not in payload:
            raise ValueError("Потрібне поле next_page; null означає кінець")
        page = payload["next_page"]
    return result


def retry_read(
    operation: Callable[[], Any],
    attempts: int = 3,
    pause: float = 0.1,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Тільки для явно дозволеної повторюваної операції читання."""
    if type(attempts) is not int or attempts < 1:
        raise ValueError("attempts має бути додатним цілим")
    if type(pause) not in (int, float) or not 0 <= pause < float("inf"):
        raise ValueError("pause має бути невід’ємним скінченним числом")
    for index in range(attempts):
        try:
            return operation()
        except (TemporaryReadError, TimeoutError):
            if index == attempts - 1:
                raise
            sleep(pause * (2**index))
    raise RuntimeError("Недосяжний стан")


def offline_demo() -> list[dict]:
    base = Path(__file__).resolve().parent / "fixtures"
    pages = {
        "page-1": json.loads((base / "api_page_1.json").read_text(encoding="utf-8")),
        "page-2": json.loads((base / "api_page_2.json").read_text(encoding="utf-8")),
    }
    return collect_pages(pages.__getitem__)


if __name__ == "__main__":
    print(json.dumps(offline_demo(), ensure_ascii=False, indent=2))
