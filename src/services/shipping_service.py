"""Сервіс живого пошуку міст, відділень і вулиць України (Нова Пошта API v2 + OSM)."""

import json
import logging
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from core.config import settings

logger = logging.getLogger(__name__)

NP_API_URL = "https://api.novaposhta.ua/v2.0/json/"
OSM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
OSM_USER_AGENT = "CorpusTerraeStore/1.0 (ops@corpusterrae.ua)"
CACHE_TTL_SECONDS = 600

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, list[dict]]] = {}


def _build_direct_opener() -> urllib.request.OpenerDirector:
    """Створити HTTP-клієнт без системного проксі з перевіреним системним TLS."""
    ssl_ctx = ssl.create_default_context()
    for ca_path in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if Path(ca_path).is_file():
            ssl_ctx = ssl.create_default_context(cafile=ca_path)
            break
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl_ctx),
    )


_DIRECT_OPENER = _build_direct_opener()

FALLBACK_CITIES: list[dict[str, Any]] = [
    {
        "ref": "e718a680-4b33-11e4-ab6d-005056801329",
        "delivery_city_ref": "8d5a980d-391c-11dd-90d9-001a92567626",
        "name": "Київ",
        "label": "м. Київ, Київська обл.",
        "area": "Київська",
        "warehouses_count": 4500,
    },
    {
        "ref": "e71abb60-4b33-11e4-ab6d-005056801329",
        "delivery_city_ref": "db5c88f5-391c-11dd-90d9-001a92567626",
        "name": "Львів",
        "label": "м. Львів, Львівська обл.",
        "area": "Львівська",
        "warehouses_count": 3800,
    },
    {
        "ref": "e71c2a15-4b33-11e4-ab6d-005056801329",
        "delivery_city_ref": "db5c88d0-391c-11dd-90d9-001a92567626",
        "name": "Одеса",
        "label": "м. Одеса, Одеська обл.",
        "area": "Одеська",
        "warehouses_count": 2100,
    },
    {
        "ref": "e71f8842-4b33-11e4-ab6d-005056801329",
        "delivery_city_ref": "db5c88e0-391c-11dd-90d9-001a92567626",
        "name": "Харків",
        "label": "м. Харків, Харківська обл.",
        "area": "Харківська",
        "warehouses_count": 1900,
    },
    {
        "ref": "e717110a-4b33-11e4-ab6d-005056801329",
        "delivery_city_ref": "db5c88f0-391c-11dd-90d9-001a92567626",
        "name": "Дніпро",
        "label": "м. Дніпро, Дніпропетровська обл.",
        "area": "Дніпропетровська",
        "warehouses_count": 1800,
    },
]


def _cache_get(key: str) -> list[dict] | None:
    """Потокобезпечно прочитати закешовану відповідь API, якщо TTL ще не вийшов."""
    with _CACHE_LOCK:
        item = _CACHE.get(key)
        if not item:
            return None
        expires_at, data = item
        if time.monotonic() > expires_at:
            _CACHE.pop(key, None)
            return None
        return data


def _cache_set(key: str, data: list[dict]) -> None:
    """Потокобезпечно зберегти непорожній результат зовнішнього пошуку в пам'яті."""
    if not data:
        return
    with _CACHE_LOCK:
        if len(_CACHE) > 256:
            _CACHE.clear()
        _CACHE[key] = (time.monotonic() + CACHE_TTL_SECONDS, data)


def _post_nova_poshta(
    model_name: str,
    called_method: str,
    method_properties: dict,
) -> list:
    """Виконати прямий запит до офіційного API Нової Пошти v2 без проксі."""
    # 1. Формуємо JSON-тіло запиту з опційним NOVAPOSHTA_API_KEY
    payload = {
        "apiKey": settings.novaposhta_api_key,
        "modelName": model_name,
        "calledMethod": called_method,
        "methodProperties": method_properties,
    }
    req = urllib.request.Request(
        NP_API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": OSM_USER_AGENT,
        },
        method="POST",
    )

    # 2. Виконуємо HTTP-виклик через прямий opener і перевіряємо success
    with _DIRECT_OPENER.open(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("success"):
        errors = data.get("errors") or []
        raise RuntimeError(f"Nova Poshta {called_method} error: {errors}")
    return data.get("data") or []


def search_cities(query: str) -> dict:
    """Знайти населені пункти України в реальному часі через Нову Пошту API v2."""
    # 1. Якщо запит порожній — повертаємо топ-5 основних міст для швидкого вибору
    clean = (query or "").strip()
    if len(clean) < 2:
        return {"cities": FALLBACK_CITIES, "source": "quick_list"}

    cache_key = f"cities:{clean.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {"cities": cached, "source": "novaposhta_live"}

    # 2. Запитуємо живий класифікатор населених пунктів Нової Пошти
    try:
        raw = _post_nova_poshta(
            "Address",
            "searchSettlements",
            {"CityName": clean, "Limit": "15", "Page": "1"},
        )
        addresses = (raw[0].get("Addresses") if raw else None) or []
        cities = []
        for item in addresses:
            delivery_ref = item.get("DeliveryCity") or item.get("Ref") or ""
            if not delivery_ref:
                continue
            cities.append(
                {
                    "ref": item.get("Ref") or delivery_ref,
                    "delivery_city_ref": delivery_ref,
                    "name": item.get("MainDescription") or clean,
                    "label": item.get("Present") or item.get("MainDescription") or "",
                    "area": item.get("Area") or "",
                    "warehouses_count": int(item.get("Warehouses") or 0),
                }
            )
        _cache_set(cache_key, cities)
        return {"cities": cities, "source": "novaposhta_live"}
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        json.JSONDecodeError,
        ValueError,
        KeyError,
        IndexError,
        RuntimeError,
    ) as err:
        # 3. У разі збою мережі логуємо попередження й повертаємо локальний fallback
        logger.warning("Помилка пошуку міст Nova Poshta (%s): %s", clean, err)
        needle = clean.lower()
        fallback = [
            c
            for c in FALLBACK_CITIES
            if needle in str(c["name"]).lower() or needle in str(c["label"]).lower()
        ]
        return {"cities": fallback, "source": "fallback"}


def _search_osm_offices(carrier: str, city: str, query: str) -> list[dict]:
    """Підтягнути реальні відділення Укрпошти або Meest через OpenStreetMap."""
    # 1. Формуємо пошуковий рядок для Nominatim із коректним User-Agent
    prefix = "Укрпошта" if carrier == "Ukrposhta" else "Meest"
    search_q = f"{prefix} {city} {query}".strip()
    params = urllib.parse.urlencode(
        {
            "format": "json",
            "addressdetails": "1",
            "countrycodes": "ua",
            "limit": "20",
            "q": search_q,
        }
    )
    req = urllib.request.Request(
        f"{OSM_SEARCH_URL}?{params}",
        headers={
            "User-Agent": OSM_USER_AGENT,
            "Accept-Language": "uk",
        },
    )

    # 2. Завантажуємо та форматуємо перелік відділень із поштовим індексом і вулицею
    with _DIRECT_OPENER.open(req, timeout=8) as resp:
        rows = json.loads(resp.read().decode("utf-8"))

    offices = []
    seen: set[str] = set()
    for idx, row in enumerate(rows, start=1):
        addr = row.get("address") or {}
        road = addr.get("road") or addr.get("pedestrian") or ""
        house = addr.get("house_number") or ""
        postcode = addr.get("postcode") or ""
        name = row.get("name") or prefix
        street_part = f"{road}, {house}".strip(", ") if road else ""
        index_part = f"Індекс {postcode}" if postcode else ""
        desc_parts = [p for p in (name, index_part, street_part) if p]
        desc = " · ".join(desc_parts) if desc_parts else row.get("display_name", "")
        if not desc or desc in seen:
            continue
        seen.add(desc)
        offices.append(
            {
                "ref": str(row.get("place_id") or idx),
                "number": postcode or str(idx),
                "description": desc,
                "short_address": street_part or row.get("display_name", ""),
                "type": carrier.lower(),
            }
        )
    return offices


def search_warehouses(
    city: str,
    city_ref: str = "",
    carrier: str = "NovaPoshta",
    query: str = "",
) -> dict:
    """Підтягнути реальні відділення або поштомати в обраному місті з інтернету."""
    # 1. Валідуємо наявність міста й перевіряємо потокобезпечний кеш
    clean_city = (city or "").strip()
    clean_ref = (city_ref or "").strip()
    clean_q = (query or "").strip()
    if not clean_city and not clean_ref:
        return {"warehouses": [], "source": "empty"}

    cache_key = f"wh:{carrier}:{clean_ref or clean_city.lower()}:{clean_q.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {"warehouses": cached, "source": "live_cache"}

    # 2. Для Укрпошти та Meest запитуємо живі точки OpenStreetMap Nominatim
    if carrier in ("Ukrposhta", "Meest"):
        try:
            offices = _search_osm_offices(carrier, clean_city, clean_q)
            _cache_set(cache_key, offices)
            return {"warehouses": offices, "source": "osm_live"}
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            ValueError,
            RuntimeError,
        ) as err:
            logger.warning(
                "Помилка пошуку відділень %s (%s): %s", carrier, clean_city, err
            )
            return {"warehouses": [], "source": "unavailable"}

    # 3. Запитуємо до 100 точок НП, щоб відділення не губилися серед поштоматів
    props: dict[str, str] = {"Limit": "100", "Page": "1"}
    if clean_ref:
        props["CityRef"] = clean_ref
    else:
        props["CityName"] = clean_city
    if clean_q:
        props["FindByString"] = clean_q
    if carrier == "NovaPoshtaPostomat":
        props["CategoryOfWarehouse"] = "Postomat"

    try:
        raw = _post_nova_poshta("Address", "getWarehouses", props)
        warehouses = []
        for item in raw:
            cat = str(item.get("CategoryOfWarehouse") or "")
            if carrier == "NovaPoshta" and cat == "Postomat":
                continue
            warehouses.append(
                {
                    "ref": item.get("Ref") or "",
                    "number": str(item.get("Number") or ""),
                    "description": item.get("Description") or "",
                    "short_address": item.get("ShortAddress") or "",
                    "type": "postomat" if cat == "Postomat" else "branch",
                }
            )
        _cache_set(cache_key, warehouses)
        return {"warehouses": warehouses, "source": "novaposhta_live"}
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        json.JSONDecodeError,
        ValueError,
        KeyError,
        RuntimeError,
    ) as err:
        logger.warning(
            "Помилка пошуку відділень Nova Poshta (%s/%s): %s",
            clean_city,
            clean_ref,
            err,
        )
        return {"warehouses": [], "source": "unavailable"}


def search_streets(
    settlement_ref: str = "",
    city: str = "",
    query: str = "",
) -> dict:
    """Знайти вулиці населеного пункту України через Нову Пошту API v2."""
    # 1. Валідуємо параметри й за потреби підтягуємо SettlementRef за назвою міста
    clean_ref = (settlement_ref or "").strip()
    clean_city = (city or "").strip()
    clean_q = (query or "").strip()
    if len(clean_q) < 2:
        return {"streets": [], "source": "empty"}

    if not clean_ref and clean_city:
        city_res = search_cities(clean_city)
        cities = city_res.get("cities") or []
        if cities:
            clean_ref = cities[0].get("ref") or ""
    if not clean_ref:
        return {"streets": [], "source": "empty"}

    cache_key = f"streets:{clean_ref}:{clean_q.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {"streets": cached, "source": "novaposhta_live"}

    # 2. Запитуємо офіційний класифікатор вулиць Нової Пошти searchSettlementStreets
    try:
        raw = _post_nova_poshta(
            "Address",
            "searchSettlementStreets",
            {"StreetName": clean_q, "SettlementRef": clean_ref, "Limit": "20"},
        )
        addresses = (raw[0].get("Addresses") if raw else None) or []
        streets = []
        for item in addresses:
            ref = item.get("SettlementStreetRef") or ""
            present = item.get("Present") or ""
            if not ref and not present:
                continue
            streets.append(
                {
                    "ref": ref,
                    "present": present,
                    "street_type": item.get("StreetsTypeDescription") or "",
                    "name": item.get("SettlementStreetDescription") or "",
                }
            )
        _cache_set(cache_key, streets)
        return {"streets": streets, "source": "novaposhta_live"}
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        json.JSONDecodeError,
        ValueError,
        KeyError,
        IndexError,
        RuntimeError,
    ) as err:
        # 3. У разі збою мережі повертаємо порожній fallback без кешування
        logger.warning("Помилка пошуку вулиць Nova Poshta (%s): %s", clean_q, err)
        return {"streets": [], "source": "fallback"}
