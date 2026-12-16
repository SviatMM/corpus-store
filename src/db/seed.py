"""Ініціалізація 29 таблиць PostgreSQL, сідінг CORPUS TERRAE і синхронізація фото."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from core import config as app_config
from core.security import hash_password
from db.connection import get_connection


def _is_production_env() -> bool:
    """Перевірити, чи працює застосунок у production-середовищі."""
    return (
        app_config.settings.app_env == "production"
        or os.getenv("APP_ENV", "").strip().lower() == "production"
    )


SCHEMA_SQL_PATH = Path(__file__).parent / "schema.sql"

DEFAULT_CAPSULE_STOCK = {
    "WH-KYIV-HUB": 14,
    "ST-KYIV": 4,
    "ST-LVIV": 3,
    "ST-ODESA": 2,
    "ST-KHARKIV": 2,
}

SEED_LOCATIONS = [
    (
        "WH-KYIV-HUB",
        "warehouse",
        "Центральний склад Київ-Хаб",
        "Київ",
        "Броварський пр-т, Логістичний хаб №4",
    ),
    ("ST-KYIV", "store", "CORPUS TERRAE Київ", "Київ", "вул. Січових Стрільців, 21"),
    ("ST-LVIV", "store", "CORPUS TERRAE Львів", "Львів", "вул. Дорошенка, 15"),
    ("ST-ODESA", "store", "CORPUS TERRAE Одеса", "Одеса", "вул. Рішельєвська, 34"),
    ("ST-KHARKIV", "store", "CORPUS TERRAE Харків", "Харків", "вул. Сумська, 48"),
]

SEED_SUPPLIERS = [
    (
        "Shenzhen Technical Loom Atelier Ltd",
        "China",
        "Shenzhen",
        "export@techloom.cn",
        35,
    ),
    (
        "Dhaka Raw Wool & Denim Mill",
        "Bangladesh",
        "Dhaka",
        "orders@dhakarawmill.bd",
        40,
    ),
]

SEED_CATEGORIES = [
    ("outerwear", "Верхній одяг"),
    ("trousers", "Штани"),
    ("knitwear", "Трикотаж і Топи"),
    ("footwear", "Взуття"),
    ("accessories", "Аксесуари"),
]

SEED_PRODUCTS: list[dict[str, Any]] = [
    {
        "category_slug": "outerwear",
        "slug": "terroni-shell-anorak",
        "name": "Анорак 3L Terroni Shell",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · 3L WAX",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("112.00"),
        "description": (
            "Технічний анорак 3L із пильно-лавандової мембрани та графітових "
            "плечових вставок. Штамп SUTURA на грудях, внутрішня небілена лляна "
            "бірка на 4 стібках."
        ),
        "image": "/static/assets/images/ct-terroni-shell.webp",
        "variants": [
            ("CT-TERR-S", "S", "Лавандовий Попіл", 540, Decimal("14800.00")),
            ("CT-TERR-M", "M", "Лавандовий Попіл", 570, Decimal("14800.00")),
            ("CT-TERR-L", "L", "Лавандовий Попіл", 600, Decimal("14800.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "scoria-cargo-pants",
        "name": "Карго-штани Scoria 3L",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · 3L",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("84.00"),
        "description": (
            "Широкі архівні карго з контрастною накладною кишенею та сліпим "
            "тисненням SUTURA. Артикульовані коліна й блискавка по всій довжині."
        ),
        "image": "/static/assets/images/ct-scoria-cargo.webp",
        "variants": [
            ("CT-SCOR-S", "S", "Лавандовий Попіл / Графіт", 510, Decimal("11200.00")),
            ("CT-SCOR-M", "M", "Лавандовий Попіл / Графіт", 540, Decimal("11200.00")),
            ("CT-SCOR-L", "L", "Лавандовий Попіл / Графіт", 570, Decimal("11200.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "cruda-stripe-oversuit",
        "name": "Вощений костюм Cruda Stripe",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · TINTURA",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("142.00"),
        "description": (
            "Архівний двошаровий комплект у дрібну небілену смужку: куртка-анорак "
            "і широкі трансформовані штани зі сталевими кнопками SUTURA."
        ),
        "image": "/static/assets/images/ct-cruda-suit.webp",
        "variants": [
            ("CT-CRUD-M", "M", "Небілена Смужка", 980, Decimal("18500.00")),
            ("CT-CRUD-L", "L", "Небілена Смужка", 1040, Decimal("18500.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "stratum-rib-hood",
        "name": "Балаклава-штурмовка Stratum",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · WOOL",
        "supplier_country": "Bangladesh",
        "unit_cost_usd": Decimal("22.00"),
        "description": (
            "Щільна штурмова балаклава з вовни й технічної нитки, "
            "ручний шов по осі потилиці."
        ),
        "image": "/static/assets/images/ct-stratum-hood.webp",
        "variants": [
            ("CT-STRA-OS", "One Size", "Попеляста Смужка", 145, Decimal("3200.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "cenere-down-parka",
        "name": "Пуховик Cenere Noctis",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · 800FP",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("168.00"),
        "description": (
            "Об'ємна штурмова парка з матового нейлону кольору окисленого срібла. "
            "Високий комір-маска та 4 задні закріпки SUTURA."
        ),
        "image": "/static/assets/images/ct-cenere-parka.webp",
        "variants": [
            ("CT-CENE-S", "S", "Окислене Срібло", 840, Decimal("21900.00")),
            ("CT-CENE-M", "M", "Окислене Срібло", 890, Decimal("21900.00")),
            ("CT-CENE-L", "L", "Окислене Срібло", 940, Decimal("21900.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "radix-35l-pack",
        "name": "Рюкзак Radix 35L + Фляга",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · DYNEEMA",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("72.00"),
        "description": (
            "Гібридний технічний рюкзак 35L із посиленого ріпстопу з окисленим "
            "сталевим карабіном SUTURA та матовою металевою флягою в комплекті."
        ),
        "image": "/static/assets/images/ct-radix-pack.webp",
        "variants": [
            ("CT-RADX-35", "35L", "Графіт / Сталь", 780, Decimal("9400.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "specimen-reflect-shell",
        "name": "Куртка Specimen Reflect",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOOK_08 · IR",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("118.00"),
        "description": (
            "Вкорочена технічна куртка зі світловідбивними швами, що спалахують "
            "під прямим спалахом чи ІЧ-камерою, та вибитим клеймом SUTURA."
        ),
        "image": "/static/assets/images/ct-obsidian-poncho.webp",
        "variants": [
            ("CT-SPEC-M", "M", "Світлий Графіт / 3M", 490, Decimal("15600.00")),
            ("CT-SPEC-L", "L", "Світлий Графіт / 3M", 520, Decimal("15600.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "nightwalk-tech-pants",
        "name": "Штани Nightwalk Straight",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOOK_09 · IR",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("66.00"),
        "description": (
            "Прямі нейлонові штани кольору холодного попелу з прихованими "
            "блискавками й світловідбивною тасьмою по боковому шву."
        ),
        "image": "/static/assets/images/ct-feldspar-shorts.webp",
        "variants": [
            ("CT-NGHT-S", "S", "Холодний Попіл", 390, Decimal("8900.00")),
            ("CT-NGHT-M", "M", "Холодний Попіл", 415, Decimal("8900.00")),
            ("CT-NGHT-L", "L", "Холодний Попіл", 440, Decimal("8900.00")),
        ],
    },
    {
        "category_slug": "knitwear",
        "slug": "oxidized-knit-longsleeve",
        "name": "Лонгслів Oxidized Knit",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · MMIV",
        "supplier_country": "Bangladesh",
        "unit_cost_usd": Decimal("44.00"),
        "description": (
            "Важкий трикотажний лонгслів, виварений у графітовому барвнику, з темним "
            "трафаретним тисненням CORPUS TERRAE та SUTURA по рукавах."
        ),
        "image": "/static/assets/images/ct-oxidized-knit.webp",
        "variants": [
            ("CT-OXID-S", "S", "Вугільний Графіт", 420, Decimal("6400.00")),
            ("CT-OXID-M", "M", "Вугільний Графіт", 450, Decimal("6400.00")),
            ("CT-OXID-L", "L", "Вугільний Графіт", 480, Decimal("6400.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "basalt-wide-zip-denim",
        "name": "Широкі штани Basalt Zip",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · RAW",
        "supplier_country": "Bangladesh",
        "unit_cost_usd": Decimal("78.00"),
        "description": (
            "Ультраширокий сирий денім 14 oz у чорно-базальтовому відтінку з важкими "
            "металевими блискавками на щиколотках та знімним сталевим ланцюгом."
        ),
        "image": "/static/assets/images/ct-basalt-denim.webp",
        "variants": [
            ("CT-BASL-S", "S", "Чорний Базальт", 820, Decimal("10800.00")),
            ("CT-BASL-M", "M", "Чорний Базальт", 860, Decimal("10800.00")),
            ("CT-BASL-L", "L", "Чорний Базальт", 900, Decimal("10800.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "terra-messenger-bag",
        "name": "Сумка Terra Messenger",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · WAX",
        "supplier_country": "China",
        "unit_cost_usd": Decimal("56.00"),
        "description": (
            "Потерта вощена кросбоді-сумка відтінку темного моху з необробленим краєм "
            "та контрастним архівним принтом CORPUS TERRAE."
        ),
        "image": "/static/assets/images/ct-terra-bag.webp",
        "variants": [
            ("CT-TBAG-OS", "One Size", "Болотний Мох", 460, Decimal("7600.00")),
        ],
    },
    {
        "category_slug": "footwear",
        "slug": "solum-lug-boots",
        "name": "Черевики Solum Lug",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · CUOIO",
        "supplier_country": "Bangladesh",
        "unit_cost_usd": Decimal("124.00"),
        "description": (
            "Важкі шкіряні черевики з масивною тракторною гумовою підошвою, прошиті в "
            "техніці Goodyear, зі сліпим тисненням SUTURA на язичку."
        ),
        "image": "/static/assets/images/ct-solum-boots.webp",
        "variants": [
            ("CT-SOLM-41", "41", "Чорна Шкіра", 1320, Decimal("16200.00")),
            ("CT-SOLM-42", "42", "Чорна Шкіра", 1360, Decimal("16200.00")),
            ("CT-SOLM-43", "43", "Чорна Шкіра", 1400, Decimal("16200.00")),
            ("CT-SOLM-44", "44", "Чорна Шкіра", 1450, Decimal("16200.00")),
        ],
    },
    {
        "category_slug": "knitwear",
        "slug": "raw-rib-tank",
        "name": "Майка Raw Rib Tank",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · LINO",
        "supplier_country": "Bangladesh",
        "unit_cost_usd": Decimal("19.00"),
        "description": (
            "Щільна небілена майка в грубий рубчик з органічної бавовни й льону, "
            "мікро-штамп SUTURA на грудях."
        ),
        "image": "/static/assets/images/ct-raw-tank.webp",
        "variants": [
            ("CT-TANK-S", "S", "Небілений Льон", 180, Decimal("2900.00")),
            ("CT-TANK-M", "M", "Небілений Льон", 195, Decimal("2900.00")),
            ("CT-TANK-L", "L", "Небілений Льон", 210, Decimal("2900.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "archivio-tailored-coat",
        "name": "Пальто-блейзер Archivio",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · WOOL",
        "supplier_country": "Bangladesh",
        "unit_cost_usd": Decimal("148.00"),
        "description": (
            "Архітектурне приталене пальто-піджак із сирої сухої вовни "
            "кольору обсидіану, окислені металеві ґудзики SUTURA."
        ),
        "image": "/static/assets/images/ct-archivio-coat.webp",
        "variants": [
            ("CT-ARCH-S", "S", "Темний Обсидіан", 920, Decimal("19400.00")),
            ("CT-ARCH-M", "M", "Темний Обсидіан", 970, Decimal("19400.00")),
            ("CT-ARCH-L", "L", "Темний Обсидіан", 1020, Decimal("19400.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "pinstripe-wide-trousers",
        "name": "Штани Pinstripe Wide",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · WOOL",
        "supplier_country": "Bangladesh",
        "unit_cost_usd": Decimal("86.00"),
        "description": (
            "Широкі костюмні штани в ледь помітну світлу смужку зі складками на поясі "
            "та подовженою штаниною."
        ),
        "image": "/static/assets/images/ct-pinstripe-trousers.webp",
        "variants": [
            ("CT-PINS-S", "S", "Графіт / Смужка", 480, Decimal("11400.00")),
            ("CT-PINS-M", "M", "Графіт / Смужка", 510, Decimal("11400.00")),
            ("CT-PINS-L", "L", "Графіт / Смужка", 540, Decimal("11400.00")),
        ],
    },
]

PRODUCT_IMAGE_BY_SLUG = {item["slug"]: item["image"] for item in SEED_PRODUCTS}

SEED_PROMO_CODES = [
    ("CORPUS10", "percent", Decimal("10.00"), Decimal("2000.00")),
    ("SUTURA500", "fixed", Decimal("500.00"), Decimal("4000.00")),
    ("LOT001", "percent", Decimal("15.00"), Decimal("10000.00")),
    ("TERRAE1000", "fixed", Decimal("1000.00"), Decimal("15000.00")),
]

SEED_STAFF_AND_DEMO_USERS: list[
    tuple[str, str, str, str, str | None, str, str, str, str | None]
] = [
    (
        "admin@corpusterrae.ua",
        "admin2026",
        "Коваленко",
        "Максим",
        "Ігорович",
        "+380671000001",
        "admin",
        "vip",
        None,
    ),
    (
        "kyiv.manager@corpusterrae.ua",
        "manager2026",
        "Мельник",
        "Анна",
        "Олегівна",
        "+380671000011",
        "manager",
        "standard",
        "ST-KYIV",
    ),
    (
        "lviv.manager@corpusterrae.ua",
        "manager2026",
        "Савчук",
        "Олег",
        "Петрович",
        "+380671000012",
        "manager",
        "standard",
        "ST-LVIV",
    ),
    (
        "odesa.manager@corpusterrae.ua",
        "manager2026",
        "Бондар",
        "Марія",
        "Сергіївна",
        "+380671000013",
        "manager",
        "standard",
        "ST-ODESA",
    ),
    (
        "kharkiv.manager@corpusterrae.ua",
        "manager2026",
        "Кравченко",
        "Денис",
        "Андрійович",
        "+380671000014",
        "manager",
        "standard",
        "ST-KHARKIV",
    ),
    (
        "studio.merchandiser@corpusterrae.ua",
        "studio2026",
        "Данилюк",
        "Софія",
        "Олексіївна",
        "+380671000021",
        "merchandiser",
        "standard",
        None,
    ),
    (
        "client@corpusterrae.ua",
        "corpus2026",
        "Ткач",
        "Олександр",
        "Васильович",
        "+380671112233",
        "customer",
        "vip",
        None,
    ),
]

SEED_COLLECTIONS: list[dict[str, Any]] = [
    {
        "code": "LOT-001",
        "slug": "lot-001-sutura",
        "title": "LOT 001 · SUTURA",
        "subtitle": "Архівний технічний верхній одяг, трикотаж та високогірний дроп",
        "season": "AW26/27",
        "description": (
            "Єдина номерна колекція CORPUS TERRAE: 3L-мембрана, вощене полотно, "
            "меринос 260 г/м², сирий 14oz денім, пух 800FP та взуття Vibram-профілю."
        ),
        "cover_image_url": "/static/assets/images/look-01-terra-rossa.webp",
        "status": "published",
        "sort_order": 1,
        "product_slugs": [
            *(p["slug"] for p in SEED_PRODUCTS),
            "obsidian-storm-poncho",
            "feldspar-ripstop-shorts",
        ],
        "featured_slugs": {
            "terroni-shell-anorak",
            "cenere-down-parka",
            "basalt-wide-zip-denim",
            "solum-lug-boots",
        },
    },
]

SEED_DRAFT_PRODUCTS: list[dict[str, Any]] = [
    {
        "category_slug": "outerwear",
        "slug": "obsidian-storm-poncho",
        "name": "Плащ-пончо Obsidian Storm",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · DRAFT",
        "description": (
            "Чернетка майбутнього розширення LOT 001: ультралегке пончо з 2.5L "
            "ріпстопу зі зварними швами й магнітним клапаном капюшона."
        ),
        "image": "/static/assets/images/ct-obsidian-poncho.webp",
        "status": "draft",
        "variants": [
            ("CT-OBSD-OS", "OS", "Обсидіан", 410, Decimal("12400.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "feldspar-ripstop-shorts",
        "name": "Шорти-карго Feldspar Ripstop",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 001 · REVIEW",
        "description": (
            "Модель на перевірці перед релізом у LOT 001: подовжені шорти-бермуди "
            "з об'ємними складками та фурнітурою Cobra."
        ),
        "image": "/static/assets/images/ct-feldspar-shorts.webp",
        "status": "in_review",
        "variants": [
            ("CT-FELD-M", "M", "Сірий Польовий Шпат", 340, Decimal("7600.00")),
            ("CT-FELD-L", "L", "Сірий Польовий Шпат", 360, Decimal("7600.00")),
        ],
    },
]

SEED_LOOKBOOKS: list[dict[str, Any]] = [
    {
        "collection_slug": "lot-001-sutura",
        "code": "look-01",
        "title": "TERRA ROSSA",
        "subtitle": "3L Waxed Shell · Scoria Cargo · Cruda",
        "image_url": "/static/assets/images/look-01-terra-rossa.webp",
        "sort_order": 1,
        "slugs": [
            "terroni-shell-anorak",
            "scoria-cargo-pants",
            "cruda-stripe-oversuit",
            "stratum-rib-hood",
        ],
    },
    {
        "collection_slug": "lot-001-sutura",
        "code": "look-02",
        "title": "NOCTIS",
        "subtitle": "Cenere 800FP · Radix 35L",
        "image_url": "/static/assets/images/look-02-noctis-flash.webp",
        "sort_order": 2,
        "slugs": ["cenere-down-parka", "radix-35l-pack"],
    },
    {
        "collection_slug": "lot-001-sutura",
        "code": "look-03",
        "title": "CAM 08/09",
        "subtitle": "Specimen 3M · Nightwalk",
        "image_url": "/static/assets/images/look-03-trailcam.webp",
        "sort_order": 3,
        "slugs": ["specimen-reflect-shell", "nightwalk-tech-pants"],
    },
]


def _build_seed_sku_maps() -> tuple[dict[str, Decimal], dict[str, str]]:
    """Побудувати довідники закупівельної собівартості й країни за кодом SKU."""
    cost_by_sku: dict[str, Decimal] = {}
    country_by_sku: dict[str, str] = {}
    for item in SEED_PRODUCTS:
        for sku, *_ in item["variants"]:
            cost_by_sku[sku] = item["unit_cost_usd"]
            country_by_sku[sku] = item["supplier_country"]
    return cost_by_sku, country_by_sku


def _run_safe_migrations(cur, warehouse_id: int) -> None:
    """М'яко оновити обмеження й колонки без втрати наявних даних."""
    # 1. Прибираємо застарілі колонки залишків із product_variants
    cur.execute(
        """
        ALTER TABLE product_variants
        DROP COLUMN IF EXISTS stock_qty,
        DROP COLUMN IF EXISTS reserved_qty
        """
    )

    # 2. Перевіряємо наявність source_location_id у таблиці shipments
    cur.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'shipments' AND column_name = 'source_location_id'
        """
    )
    if cur.fetchone() is None:
        cur.execute(
            """
            ALTER TABLE shipments
            ADD COLUMN source_location_id BIGINT REFERENCES locations(id),
            ADD COLUMN fulfillment_type TEXT NOT NULL DEFAULT 'delivery'
                CHECK (fulfillment_type IN ('delivery', 'pickup'))
            """
        )
        cur.execute(
            "UPDATE shipments SET source_location_id = %s "
            "WHERE source_location_id IS NULL",
            (warehouse_id,),
        )
        cur.execute(
            "ALTER TABLE shipments ALTER COLUMN source_location_id SET NOT NULL"
        )

    # 3. Перевіряємо нові поля користувачів і замовлень на старих базах
    cur.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS last_name TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS first_name TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS middle_name TEXT,
        ADD COLUMN IF NOT EXISTS customer_tier TEXT NOT NULL DEFAULT 'standard',
        ADD COLUMN IF NOT EXISTS location_id BIGINT REFERENCES locations(id)
            ON DELETE SET NULL,
        ADD COLUMN IF NOT EXISTS failed_login_attempts INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ
        """
    )

    # 4. Оновлюємо іменовані CHECK провайдерів, ролей і PIM-статусів без дублів
    cur.execute(
        """
        ALTER TABLE payments
        DROP CONSTRAINT IF EXISTS payments_provider_check,
        DROP CONSTRAINT IF EXISTS chk_payments_provider,
        ADD CONSTRAINT chk_payments_provider CHECK (
            provider IN (
                'monobank_sandbox',
                'liqpay_sandbox',
                'stripe_sandbox',
                'bogus_bank_sandbox',
                'corpus_bank',
                'cod',
                'pos_terminal'
            )
        )
        """
    )

    # 5. Розширюємо ролі користувачів (6 ролей RBAC) та PIM-статус товарів
    cur.execute(
        """
        ALTER TABLE roles
        DROP CONSTRAINT IF EXISTS roles_code_check,
        DROP CONSTRAINT IF EXISTS chk_roles_code,
        ADD CONSTRAINT chk_roles_code CHECK (
            code IN (
                'customer',
                'model',
                'manager',
                'merchandiser',
                'creative_producer',
                'admin'
            )
        )
        """
    )
    cur.execute(
        """
        ALTER TABLE users
        DROP CONSTRAINT IF EXISTS users_role_check,
        DROP CONSTRAINT IF EXISTS chk_users_role,
        ADD CONSTRAINT chk_users_role CHECK (
            role IN (
                'customer',
                'model',
                'manager',
                'merchandiser',
                'creative_producer',
                'admin'
            )
        )
        """
    )
    cur.execute(
        """
        ALTER TABLE products
        ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'published',
        ADD COLUMN IF NOT EXISTS created_by_user_id BIGINT
            REFERENCES users(id) ON DELETE SET NULL
        """
    )
    cur.execute(
        """
        ALTER TABLE products
        DROP CONSTRAINT IF EXISTS products_status_check,
        DROP CONSTRAINT IF EXISTS chk_products_status,
        ADD CONSTRAINT chk_products_status CHECK (
            status IN ('draft', 'in_review', 'published', 'archived')
        )
        """
    )

    # 6. Неруйнівно синхронізуємо CHECK-обмеження PostgreSQL із Pydantic DTO
    _ensure_domain_constraints(cur)


STORE_DOMAIN_CONSTRAINTS: list[tuple[str, str, str]] = [
    (
        "users",
        "chk_users_email",
        "char_length(email) BETWEEN 5 AND 254 AND position('@' IN email) > 1",
    ),
    (
        "users",
        "chk_users_password_hash",
        "char_length(password_hash) BETWEEN 40 AND 512",
    ),
    (
        "users",
        "chk_users_full_name",
        "btrim(full_name) <> '' AND char_length(full_name) <= 200",
    ),
    ("users", "chk_users_last_name", "char_length(last_name) <= 80"),
    ("users", "chk_users_first_name", "char_length(first_name) <= 80"),
    (
        "users",
        "chk_users_middle_name",
        "middle_name IS NULL OR char_length(middle_name) <= 80",
    ),
    ("users", "chk_users_phone", "phone IS NULL OR char_length(phone) <= 32"),
    (
        "refresh_tokens",
        "chk_refresh_tokens_hash",
        "char_length(token_hash) BETWEEN 32 AND 256",
    ),
    (
        "addresses",
        "chk_addresses_city",
        "btrim(city) <> '' AND char_length(city) BETWEEN 2 AND 200",
    ),
    (
        "addresses",
        "chk_addresses_branch",
        "btrim(branch_or_street) <> '' "
        "AND char_length(branch_or_street) BETWEEN 2 AND 300",
    ),
    ("addresses", "chk_addresses_rec_phone", "char_length(recipient_phone) <= 32"),
    (
        "categories",
        "chk_categories_slug",
        "slug ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(slug) BETWEEN 2 AND 120",
    ),
    (
        "products",
        "chk_products_slug",
        "slug ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(slug) BETWEEN 2 AND 120",
    ),
    (
        "products",
        "chk_products_name",
        "btrim(name) <> '' AND char_length(name) BETWEEN 2 AND 200",
    ),
    (
        "products",
        "chk_products_description",
        "char_length(description) <= 3000",
    ),
    (
        "product_variants",
        "chk_variants_sku",
        "btrim(sku) <> '' AND char_length(sku) BETWEEN 2 AND 64",
    ),
    (
        "product_variants",
        "chk_variants_size",
        "btrim(size) <> '' AND char_length(size) <= 40",
    ),
    (
        "product_variants",
        "chk_variants_color",
        "btrim(color) <> '' AND char_length(color) <= 80",
    ),
    (
        "product_variants",
        "chk_variants_weight",
        "weight_grams > 0 AND weight_grams <= 50000",
    ),
    (
        "product_images",
        "chk_product_images_url",
        "char_length(url) BETWEEN 1 AND 500 "
        "AND (url LIKE '/static/%' OR url LIKE 'https://%')",
    ),
    (
        "collections",
        "chk_collections_slug",
        "slug ~ '^[a-z0-9][a-z0-9_-]*$' AND char_length(slug) BETWEEN 2 AND 120",
    ),
    (
        "collections",
        "chk_collections_code",
        "btrim(code) <> '' AND char_length(code) BETWEEN 2 AND 40",
    ),
    (
        "lookbooks",
        "chk_lookbooks_image_url",
        "char_length(image_url) BETWEEN 1 AND 500 "
        "AND (image_url LIKE '/static/%' OR image_url LIKE 'https://%')",
    ),
    ("stock_transfers", "chk_stock_transfers_qty", "quantity > 0 AND quantity <= 5000"),
    (
        "purchase_order_items",
        "chk_po_items_qty_ordered",
        "quantity_ordered > 0 AND quantity_ordered <= 500",
    ),
    ("cart_items", "chk_cart_items_qty", "quantity > 0 AND quantity <= 50"),
    (
        "promo_codes",
        "chk_promo_codes_code",
        "btrim(code) <> '' AND char_length(code) <= 40",
    ),
    (
        "orders",
        "chk_orders_idempotency",
        "btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 120",
    ),
    (
        "orders",
        "chk_orders_manager_note",
        "manager_note IS NULL OR char_length(manager_note) <= 500",
    ),
    ("order_items", "chk_order_items_qty", "quantity > 0 AND quantity <= 50"),
    (
        "payments",
        "chk_payments_currency",
        "currency IN ('UAH', 'USD', 'EUR')",
    ),
    (
        "fiscal_receipts",
        "chk_fiscal_qr_url",
        "char_length(qr_url) <= 500 AND qr_url LIKE 'https://%'",
    ),
    (
        "outbox_events",
        "chk_outbox_agg_type",
        "btrim(aggregate_type) <> '' AND char_length(aggregate_type) <= 80",
    ),
    (
        "outbox_events",
        "chk_outbox_event_type",
        "btrim(event_type) <> '' AND char_length(event_type) <= 80",
    ),
]


def _ensure_domain_constraints(cur) -> None:
    """Ідемпотентно додати відсутні CHECK-обмеження до вже наявних таблиць store_db."""
    cur.execute(
        """
        SELECT conname
        FROM pg_constraint
        WHERE contype = 'c'
        """
    )
    existing = {row["conname"] for row in cur.fetchall()}

    for table_name, constraint_name, expr in STORE_DOMAIN_CONSTRAINTS:
        if constraint_name in existing:
            continue
        cur.execute(
            f"ALTER TABLE {table_name} ADD CONSTRAINT {constraint_name} CHECK ({expr})"
        )


def _sync_catalog_and_images(cur, cat_ids: dict[str, int]) -> None:
    """Неруйнівно синхронізувати всі 15 моделей CORPUS TERRAE, SKU та фото."""
    for item in SEED_PRODUCTS:
        # 1. Знаходимо або створюємо модель товару за slug
        cur.execute("SELECT id FROM products WHERE slug = %s", (item["slug"],))
        existing = cur.fetchone()
        if existing:
            prod_id = existing["id"]
        else:
            cur.execute(
                """
                INSERT INTO products (
                    category_id, slug, name, brand, description, safety_cert
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    cat_ids[item["category_slug"]],
                    item["slug"],
                    item["name"],
                    item["brand"],
                    item["description"],
                    item["safety_cert"],
                ),
            )
            prod_id = cur.fetchone()["id"]

        # 2. Додаємо відсутні SKU-варіанти та синхронізуємо їхні фото
        for idx, (sku, size, color, weight, price) in enumerate(item["variants"]):
            cur.execute("SELECT id FROM product_variants WHERE sku = %s", (sku,))
            var_row = cur.fetchone()
            if var_row:
                var_id = var_row["id"]
            else:
                cur.execute(
                    """
                    INSERT INTO product_variants (
                        product_id, sku, size, color, weight_grams, price
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (prod_id, sku, size, color, weight, price),
                )
                var_id = cur.fetchone()["id"]

            cur.execute(
                """
                UPDATE product_images
                SET url = %s
                WHERE product_id = %s AND variant_id = %s
                """,
                (item["image"], prod_id, var_id),
            )
            if cur.rowcount == 0:
                cur.execute(
                    """
                    INSERT INTO product_images (
                        product_id, variant_id, url, sort_order, is_primary
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (prod_id, var_id, item["image"], idx, idx == 0),
                )


def _seed_supply_and_transfers(
    cur,
    all_variants: list[dict],
    loc_ids: dict[str, int],
    sup_by_country: dict[str, int],
    wh_id: int,
) -> None:
    """Узгодити документи закупівель і погрузок із inventory та додати активні етапи."""
    cost_by_sku, country_by_sku = _build_seed_sku_maps()
    if not all_variants:
        return

    var_by_id = {int(v["id"]): v for v in all_variants}

    # 1. Звіряємо отримані закупівлі (purchase_orders status='received') з inventory
    cur.execute(
        """
        SELECT variant_id, COALESCE(SUM(stock_qty), 0) AS inv_total
        FROM inventory
        GROUP BY variant_id
        """
    )
    inv_totals = {int(r["variant_id"]): int(r["inv_total"]) for r in cur.fetchall()}

    cur.execute(
        """
        SELECT poi.variant_id, COALESCE(SUM(poi.quantity_received), 0) AS po_total
        FROM purchase_order_items poi
        JOIN purchase_orders po ON po.id = poi.purchase_order_id
        WHERE po.status = 'received'
        GROUP BY poi.variant_id
        """
    )
    po_totals = {int(r["variant_id"]): int(r["po_total"]) for r in cur.fetchall()}

    cur.execute("SELECT COUNT(*) AS cnt FROM purchase_orders")
    had_existing_pos = int(cur.fetchone()["cnt"]) > 0

    po_lines: dict[str, list[tuple[int, int, Decimal]]] = {
        "China": [],
        "Bangladesh": [],
    }
    for var_id, variant in var_by_id.items():
        shortfall = inv_totals.get(var_id, 0) - po_totals.get(var_id, 0)
        if shortfall <= 0:
            continue
        country = country_by_sku.get(variant["sku"], "China")
        cost_usd = cost_by_sku.get(variant["sku"], Decimal("65.00"))
        remaining = shortfall
        while remaining > 0:
            chunk = min(remaining, 500)
            po_lines[country].append((var_id, chunk, cost_usd))
            remaining -= chunk

    po_note = (
        "Допоставка каталогу (звірка залишків з inventory)"
        if had_existing_pos
        else "Стартова закупівля каталогу CORPUS TERRAE"
    )
    for country, lines in po_lines.items():
        if not lines or country not in sup_by_country:
            continue
        po_total = sum((cost * qty for _, qty, cost in lines), Decimal("0.00"))
        cur.execute(
            """
            INSERT INTO purchase_orders (
                supplier_id, destination_location_id, status,
                total_cost_usd, currency, ordered_at, received_at, notes
            )
            VALUES (
                %s, %s, 'received', %s, 'USD',
                now() - interval '7 days', now() - interval '5 days', %s
            )
            RETURNING id
            """,
            (sup_by_country[country], wh_id, po_total, po_note),
        )
        po_id = cur.fetchone()["id"]
        for var_id, qty, cost_usd in lines:
            cur.execute(
                """
                INSERT INTO purchase_order_items (
                    purchase_order_id, variant_id,
                    quantity_ordered, quantity_received, unit_cost_usd
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                (po_id, var_id, qty, qty, cost_usd),
            )

    # 2. Звіряємо отримані погрузки (stock_transfers + items) з магазинами
    store_codes = ("ST-KYIV", "ST-LVIV", "ST-ODESA", "ST-KHARKIV")
    store_ids = [loc_ids[code] for code in store_codes if code in loc_ids]
    if store_ids:
        cur.execute(
            """
            SELECT location_id, variant_id, stock_qty
            FROM inventory
            WHERE location_id = ANY(%s) AND stock_qty > 0
            ORDER BY location_id, variant_id
            """,
            (store_ids,),
        )
        store_inv_rows = cur.fetchall()

        # Підсумовуємо отримані позиції з stock_transfer_items (+ legacy fallback)
        cur.execute(
            """
            SELECT st.to_location_id AS location_id,
                   COALESCE(sti.variant_id, st.variant_id) AS variant_id,
                   COALESCE(SUM(COALESCE(sti.quantity, st.quantity)), 0) AS tr_total
            FROM stock_transfers st
            LEFT JOIN stock_transfer_items sti ON sti.transfer_id = st.id
            WHERE st.to_location_id = ANY(%s)
              AND st.status = 'received'
              AND COALESCE(sti.variant_id, st.variant_id) IS NOT NULL
            GROUP BY st.to_location_id, COALESCE(sti.variant_id, st.variant_id)
            """,
            (store_ids,),
        )
        tr_totals = {
            (int(r["location_id"]), int(r["variant_id"])): int(r["tr_total"])
            for r in cur.fetchall()
        }

        missing_by_store: dict[int, list[tuple[int, int]]] = {}
        for row in store_inv_rows:
            loc_id = int(row["location_id"])
            var_id = int(row["variant_id"])
            delta = int(row["stock_qty"]) - tr_totals.get((loc_id, var_id), 0)
            if delta > 0:
                missing_by_store.setdefault(loc_id, []).append((var_id, delta))

        # Створюємо 1 консолідовану накладну погрузки на кожен магазин (Header + Items)
        for loc_id, items in missing_by_store.items():
            total_qty = sum(qty for _, qty in items)
            cur.execute(
                """
                INSERT INTO stock_transfers (
                    from_location_id, to_location_id, variant_id,
                    quantity, status, created_at, received_at, notes
                )
                VALUES (
                    %s, %s, NULL, %s, 'received',
                    now() - interval '3 days', now() - interval '2 days',
                    'Стартова погрузка каталогу зі складу WH-KYIV-HUB у магазин'
                )
                RETURNING id
                """,
                (wh_id, loc_id, total_qty),
            )
            tr_id = cur.fetchone()["id"]
            for var_id, qty in items:
                cur.execute(
                    """
                    INSERT INTO stock_transfer_items (transfer_id, variant_id, quantity)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (transfer_id, variant_id)
                    DO UPDATE SET
                        quantity = stock_transfer_items.quantity + EXCLUDED.quantity
                    """,
                    (tr_id, var_id, min(qty, 500)),
                )

    # 3. Забезпечуємо активні поставки (ordered / in_transit) для канбан-воронки CRM
    cur.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM purchase_orders
        WHERE status IN ('draft', 'ordered', 'in_transit')
        """
    )
    if int(cur.fetchone()["cnt"]) == 0:
        sample_vars = all_variants[:4]
        if "China" in sup_by_country and len(sample_vars) >= 2:
            china_items = [
                (
                    int(v["id"]),
                    30,
                    cost_by_sku.get(v["sku"], Decimal("72.00")),
                )
                for v in sample_vars[:2]
            ]
            china_total = sum(
                (cost * qty for _, qty, cost in china_items), Decimal("0.00")
            )
            cur.execute(
                """
                INSERT INTO purchase_orders (
                    supplier_id, destination_location_id, status,
                    total_cost_usd, currency, ordered_at, expected_arrival_at, notes
                )
                VALUES (
                    %s, %s, 'ordered', %s, 'USD',
                    now() - interval '1 day', now() + interval '12 days',
                    'Планова дозакупівля капсули LOT 004 (Шеньчжень → Київ-Хаб)'
                )
                RETURNING id
                """,
                (sup_by_country["China"], wh_id, china_total),
            )
            po_ordered_id = cur.fetchone()["id"]
            for var_id, qty, cost_usd in china_items:
                cur.execute(
                    """
                    INSERT INTO purchase_order_items (
                        purchase_order_id, variant_id,
                        quantity_ordered, quantity_received, unit_cost_usd
                    )
                    VALUES (%s, %s, %s, 0, %s)
                    """,
                    (po_ordered_id, var_id, qty, cost_usd),
                )

        if "Bangladesh" in sup_by_country and len(sample_vars) >= 4:
            bd_items = [
                (
                    int(v["id"]),
                    25,
                    cost_by_sku.get(v["sku"], Decimal("58.00")),
                )
                for v in sample_vars[2:4]
            ]
            bd_total = sum((cost * qty for _, qty, cost in bd_items), Decimal("0.00"))
            cur.execute(
                """
                INSERT INTO purchase_orders (
                    supplier_id, destination_location_id, status,
                    total_cost_usd, currency, ordered_at, expected_arrival_at, notes
                )
                VALUES (
                    %s, %s, 'in_transit', %s, 'USD',
                    now() - interval '6 days', now() + interval '5 days',
                    'Контейнер у дорозі: вовна та денім (Дакка → Київ-Хаб)'
                )
                RETURNING id
                """,
                (sup_by_country["Bangladesh"], wh_id, bd_total),
            )
            po_transit_id = cur.fetchone()["id"]
            for var_id, qty, cost_usd in bd_items:
                cur.execute(
                    """
                    INSERT INTO purchase_order_items (
                        purchase_order_id, variant_id,
                        quantity_ordered, quantity_received, unit_cost_usd
                    )
                    VALUES (%s, %s, %s, 0, %s)
                    """,
                    (po_transit_id, var_id, qty, cost_usd),
                )

    # 4. Забезпечуємо живі активні погрузки Склад -> Магазини (created / in_transit)
    cur.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM stock_transfers
        WHERE status IN ('created', 'in_transit')
        """
    )
    if int(cur.fetchone()["cnt"]) == 0 and len(all_variants) >= 3:
        active_transfers = [
            (
                "ST-KYIV",
                all_variants[0]["id"],
                8,
                "created",
                "2 days",
                "Запланована погрузка у флагман Київ",
            ),
            (
                "ST-LVIV",
                all_variants[1]["id"],
                6,
                "in_transit",
                "1 day",
                "Авто в дорозі: поповнення розмірної сітки Львів",
            ),
            (
                "ST-ODESA",
                all_variants[2]["id"],
                5,
                "in_transit",
                "2 days",
                "Авто в дорозі: поповнення шоуруму Одеса",
            ),
        ]
        for store_code, var_id, qty, st_status, eta_int, note in active_transfers:
            if store_code not in loc_ids:
                continue
            cur.execute(
                """
                INSERT INTO stock_transfers (
                    from_location_id, to_location_id, variant_id,
                    quantity, status, created_at, expected_arrival_at, notes
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    now() - interval '4 hours', now() + %s::interval, %s
                )
                RETURNING id
                """,
                (wh_id, loc_ids[store_code], var_id, qty, st_status, eta_int, note),
            )
            act_tr_id = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO stock_transfer_items (transfer_id, variant_id, quantity)
                VALUES (%s, %s, %s)
                ON CONFLICT (transfer_id, variant_id) DO NOTHING
                """,
                (act_tr_id, var_id, qty),
            )


def _sync_collections_and_lookbooks(
    cur,
    cat_ids: dict[str, int],
    loc_ids: dict[str, int],
    creator_id: int | None,
) -> None:
    """Синхронізувати колекції (M:N), чернетки LOT 005 і 6 образів Lookbook у БД."""
    # 1. Додаємо 2 стартові чернетки майбутнього дропу LOT 005 (сховані з вітрини)
    for item in SEED_DRAFT_PRODUCTS:
        cur.execute("SELECT id FROM products WHERE slug = %s", (item["slug"],))
        existing = cur.fetchone()
        if existing:
            prod_id = existing["id"]
        else:
            cur.execute(
                """
                INSERT INTO products (
                    category_id, slug, name, brand, description,
                    safety_cert, status, created_by_user_id, is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                RETURNING id
                """,
                (
                    cat_ids[item["category_slug"]],
                    item["slug"],
                    item["name"],
                    item["brand"],
                    item["description"],
                    item["safety_cert"],
                    item["status"],
                    creator_id,
                ),
            )
            prod_id = cur.fetchone()["id"]

        for idx, (sku, size, color, weight, price) in enumerate(item["variants"]):
            cur.execute("SELECT id FROM product_variants WHERE sku = %s", (sku,))
            var_row = cur.fetchone()
            if var_row:
                var_id = var_row["id"]
            else:
                cur.execute(
                    """
                    INSERT INTO product_variants (
                        product_id, sku, size, color, weight_grams, price
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (prod_id, sku, size, color, weight, price),
                )
                var_id = cur.fetchone()["id"]

            # Ініціалізуємо 0 залишків на всіх 5 локаціях до приходу поставки PO
            for loc_id in loc_ids.values():
                cur.execute(
                    """
                    INSERT INTO inventory (location_id, variant_id, stock_qty)
                    VALUES (%s, %s, 0)
                    ON CONFLICT (location_id, variant_id) DO NOTHING
                    """,
                    (loc_id, var_id),
                )

            cur.execute(
                """
                SELECT 1 FROM product_images
                WHERE product_id = %s AND variant_id = %s
                """,
                (prod_id, var_id),
            )
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO product_images (
                        product_id, variant_id, url, sort_order, is_primary
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (prod_id, var_id, item["image"], idx, idx == 0),
                )

    # 2. Завантажуємо мапу всіх товарів за slug
    cur.execute("SELECT id, slug FROM products")
    prod_by_slug = {r["slug"]: r["id"] for r in cur.fetchall()}

    # 3. Створюємо колекції та M:N зв'язки collection_products (неруйнівно)
    col_by_slug: dict[str, int] = {}
    for col in SEED_COLLECTIONS:
        cur.execute("SELECT id FROM collections WHERE slug = %s", (col["slug"],))
        row = cur.fetchone()
        if row:
            col_id = row["id"]
        else:
            release_at = datetime.now(UTC) if col["status"] == "published" else None
            cur.execute(
                """
                INSERT INTO collections (
                    code, slug, title, subtitle, season, description,
                    cover_image_url, status, release_at, sort_order, created_by_user_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    col["code"],
                    col["slug"],
                    col["title"],
                    col["subtitle"],
                    col["season"],
                    col["description"],
                    col["cover_image_url"],
                    col["status"],
                    release_at,
                    col["sort_order"],
                    creator_id,
                ),
            )
            col_id = cur.fetchone()["id"]
        col_by_slug[col["slug"]] = col_id

        for idx, prod_slug in enumerate(col["product_slugs"], start=1):
            pid = prod_by_slug.get(prod_slug)
            if pid is None:
                continue
            cur.execute(
                """
                INSERT INTO collection_products (
                    collection_id, product_id, sort_order, is_featured
                )
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (collection_id, product_id) DO NOTHING
                """,
                (col_id, pid, idx, prod_slug in col["featured_slugs"]),
            )

    # 4. Синхронізуємо 6 образів Lookbook та M:N зв'язки lookbook_products
    for lb in SEED_LOOKBOOKS:
        col_id = col_by_slug.get(lb["collection_slug"])
        if col_id is None:
            continue
        cur.execute("SELECT id FROM lookbooks WHERE code = %s", (lb["code"],))
        row = cur.fetchone()
        if row:
            lb_id = row["id"]
        else:
            cur.execute(
                """
                INSERT INTO lookbooks (
                    collection_id, code, title, subtitle, image_url, sort_order
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    col_id,
                    lb["code"],
                    lb["title"],
                    lb["subtitle"],
                    lb["image_url"],
                    lb["sort_order"],
                ),
            )
            lb_id = cur.fetchone()["id"]

        for idx, prod_slug in enumerate(lb["slugs"], start=1):
            pid = prod_by_slug.get(prod_slug)
            if pid is None:
                continue
            cur.execute(
                """
                INSERT INTO lookbook_products (lookbook_id, product_id, sort_order)
                VALUES (%s, %s, %s)
                ON CONFLICT (lookbook_id, product_id) DO NOTHING
                """,
                (lb_id, pid, idx),
            )


def _migrate_static_png_to_webp(cur) -> None:
    """Неруйнівно оновити вбудовані шляхи /static/assets/images/*.png -> .webp."""
    # 1. Оновлюємо URL зображень товарів у product_images
    cur.execute(
        r"""
        UPDATE product_images
        SET url = regexp_replace(url, '\.png$', '.webp')
        WHERE url LIKE '/static/assets/images/%.png'
        """
    )

    # 2. Оновлюємо обкладинки колекцій у collections
    cur.execute(
        r"""
        UPDATE collections
        SET cover_image_url = regexp_replace(cover_image_url, '\.png$', '.webp')
        WHERE cover_image_url LIKE '/static/assets/images/%.png'
        """
    )

    # 3. Оновлюємо кадри образів у lookbooks
    cur.execute(
        r"""
        UPDATE lookbooks
        SET image_url = regexp_replace(image_url, '\.png$', '.webp')
        WHERE image_url LIKE '/static/assets/images/%.png'
        """
    )


def _run_pre_schema_migrations(cur) -> None:
    """Додати нові колонки у вже наявні таблиці перед створенням індексів schema.sql."""
    cur.execute("SELECT to_regclass('public.products') AS tbl")
    if cur.fetchone()["tbl"] is not None:
        cur.execute(
            """
            ALTER TABLE products
            ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'published',
            ADD COLUMN IF NOT EXISTS created_by_user_id BIGINT
                REFERENCES users(id) ON DELETE SET NULL
            """
        )

    cur.execute("SELECT to_regclass('public.product_variants') AS tbl")
    if cur.fetchone()["tbl"] is not None:
        cur.execute(
            """
            ALTER TABLE product_variants
            ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE
            """
        )

    cur.execute("SELECT to_regclass('public.orders') AS tbl")
    if cur.fetchone()["tbl"] is not None:
        cur.execute(
            """
            ALTER TABLE orders
            ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            """
        )

    cur.execute("SELECT to_regclass('public.outbox_events') AS tbl")
    if cur.fetchone()["tbl"] is not None:
        cur.execute(
            """
            ALTER TABLE outbox_events
            ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS last_error TEXT,
            ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ
            """
        )

    cur.execute("SELECT to_regclass('public.promo_codes') AS tbl")
    if cur.fetchone()["tbl"] is not None:
        cur.execute(
            """
            ALTER TABLE promo_codes
            ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE,
            ADD COLUMN IF NOT EXISTS max_uses INTEGER,
            ADD COLUMN IF NOT EXISTS used_count INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS per_user_limit INTEGER
            """
        )
        promo_checks = [
            ("chk_promo_max_uses", "max_uses IS NULL OR max_uses > 0"),
            ("chk_promo_used_count", "used_count >= 0"),
            (
                "chk_promo_per_user_limit",
                "per_user_limit IS NULL OR per_user_limit > 0",
            ),
            ("chk_promo_used_le_max", "max_uses IS NULL OR used_count <= max_uses"),
        ]
        for con_name, expr in promo_checks:
            cur.execute(
                """
                SELECT 1
                FROM pg_constraint
                WHERE conname = %s
                  AND conrelid = 'public.promo_codes'::regclass
                """,
                (con_name,),
            )
            if cur.fetchone() is None:
                cur.execute(
                    f"ALTER TABLE promo_codes ADD CONSTRAINT {con_name} CHECK ({expr})"
                )


def init_db() -> None:
    """Створити або оновити всі 29 таблиць PostgreSQL і синхронізувати CORPUS TERRAE."""
    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    with get_connection() as conn, conn.cursor() as cur:
        # 1. М'яко додаємо колонки для нових індексів і виконуємо DDL із schema.sql
        _run_pre_schema_migrations(cur)
        cur.execute(schema_sql)

        # 2. Зберігаємо 1 Центральний склад і 4 фізичні простори CORPUS TERRAE
        cur.execute("SELECT COUNT(*) AS cnt FROM locations")
        if cur.fetchone()["cnt"] == 0:
            for loc in SEED_LOCATIONS:
                cur.execute(
                    """
                    INSERT INTO locations (code, location_type, name, city, address)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    loc,
                )
        cur.execute("SELECT id, code FROM locations")
        loc_ids = {r["code"]: r["id"] for r in cur.fetchall()}
        wh_id = loc_ids["WH-KYIV-HUB"]
        _run_safe_migrations(cur, wh_id)

        # 3. Зберігаємо 2 постачальників (Китай і Бангладеш) та 5 категорій
        cur.execute("SELECT COUNT(*) AS cnt FROM suppliers")
        if cur.fetchone()["cnt"] == 0:
            for sup in SEED_SUPPLIERS:
                cur.execute(
                    """
                    INSERT INTO suppliers (
                        name, country, city, contact_email, lead_time_days
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    sup,
                )
        cur.execute("SELECT id, country FROM suppliers")
        sup_by_country = {r["country"]: r["id"] for r in cur.fetchall()}

        for slug, name in SEED_CATEGORIES:
            cur.execute(
                """
                INSERT INTO categories (slug, name)
                VALUES (%s, %s)
                ON CONFLICT (slug) DO NOTHING
                """,
                (slug, name),
            )
        cur.execute("SELECT id, slug FROM categories")
        cat_ids = {r["slug"]: r["id"] for r in cur.fetchall()}

        # 4. Синхронізуємо 15 моделей CORPUS TERRAE, їхні SKU, фото та залишки
        _sync_catalog_and_images(cur, cat_ids)

        cur.execute(
            """
            SELECT pv.id, pv.sku
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE p.status = 'published'
            ORDER BY pv.id
            """
        )
        all_variants = cur.fetchall()
        for variant in all_variants:
            for loc_code, qty in DEFAULT_CAPSULE_STOCK.items():
                loc_id = loc_ids.get(loc_code)
                if not loc_id:
                    continue
                cur.execute(
                    """
                    INSERT INTO inventory (location_id, variant_id, stock_qty)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (location_id, variant_id) DO NOTHING
                    """,
                    (loc_id, variant["id"], qty),
                )

        # 5. Заповнюємо стартові закупівлі, переміщення та промокоди CORPUS TERRAE
        _seed_supply_and_transfers(cur, all_variants, loc_ids, sup_by_country, wh_id)

        valid_until = datetime.now(UTC) + timedelta(days=180)
        for code, d_type, d_val, min_total in SEED_PROMO_CODES:
            cur.execute(
                """
                INSERT INTO promo_codes (
                    code, discount_type, discount_value, min_order_total, valid_until
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (code) DO NOTHING
                """,
                (code, d_type, d_val, min_total, valid_until),
            )

        # 6. У development-середовищі додаємо стартовий персонал (у prod — заборонено)
        if not _is_production_env():
            for (
                email,
                raw_pwd,
                last_name,
                first_name,
                middle_name,
                phone,
                role,
                tier,
                staff_loc_code,
            ) in SEED_STAFF_AND_DEMO_USERS:
                loc_id = loc_ids.get(staff_loc_code) if staff_loc_code else None
                full_name = f"{last_name} {first_name}".strip()
                cur.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
                existing_u = cur.fetchone()
                if existing_u is None:
                    cur.execute(
                        """
                        INSERT INTO users (
                            email, password_hash, full_name, last_name, first_name,
                            middle_name, phone, role, customer_tier, location_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            email,
                            hash_password(raw_pwd),
                            full_name,
                            last_name,
                            first_name,
                            middle_name,
                            phone,
                            role,
                            tier,
                            loc_id,
                        ),
                    )
                    uid = cur.fetchone()["id"]
                    if email == "client@corpusterrae.ua":
                        cur.execute(
                            """
                            INSERT INTO addresses (
                                user_id, carrier, city, branch_or_street,
                                recipient_name, recipient_last_name,
                                recipient_first_name, recipient_middle_name,
                                recipient_phone, is_default
                            )
                            VALUES (
                                %s, 'NovaPoshta', 'м. Київ, Київська обл.',
                                'Відділення №15', %s, %s, %s, %s, %s, TRUE
                            )
                            """,
                            (
                                uid,
                                full_name,
                                last_name,
                                first_name,
                                middle_name,
                                phone,
                            ),
                        )
                else:
                    cur.execute(
                        """
                        UPDATE users
                        SET last_name = COALESCE(NULLIF(last_name, ''), %s),
                            first_name = COALESCE(NULLIF(first_name, ''), %s),
                            middle_name = COALESCE(middle_name, %s),
                            location_id = COALESCE(location_id, %s)
                        WHERE id = %s
                        """,
                        (
                            last_name,
                            first_name,
                            middle_name,
                            loc_id,
                            existing_u["id"],
                        ),
                    )

        # 7. Синхронізуємо колекції (M:N), чернетки LOT 005 і 6 образів Lookbook
        cur.execute(
            "SELECT id FROM users WHERE LOWER(email) = %s",
            ("studio.merchandiser@corpusterrae.ua",),
        )
        merch_row = cur.fetchone()
        _sync_collections_and_lookbooks(
            cur,
            cat_ids,
            loc_ids,
            merch_row["id"] if merch_row else None,
        )

        # 8. Неруйнівно переводимо залишкові вбудовані шляхи .png на оптимізовані .webp
        _migrate_static_png_to_webp(cur)

        # 9. Синхронізуємо Домен 2B (шаблони, DAM backfill, картки моделей, фулл-луки)
        from db.seed_creative import seed_creative_domain

        seed_creative_domain(cur)


def restock_demo_gear() -> None:
    """Відновити стартові залишки опублікованих SKU, не ламаючи активний резерв."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо активні локації та опубліковані SKU-варіанти
        cur.execute("SELECT id, code FROM locations")
        loc_ids = {r["code"]: r["id"] for r in cur.fetchall()}
        cur.execute(
            """
            SELECT pv.id
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE p.status = 'published'
            ORDER BY pv.id
            """
        )
        all_variants = cur.fetchall()

        # 2. Оновлюємо stock_qty, завжди зберігаючи stock_qty >= reserved_qty
        for variant in all_variants:
            for loc_code, qty in DEFAULT_CAPSULE_STOCK.items():
                loc_id = loc_ids.get(loc_code)
                if loc_id is None:
                    continue
                cur.execute(
                    """
                    INSERT INTO inventory (
                        location_id, variant_id, stock_qty, reserved_qty
                    )
                    VALUES (%s, %s, %s, 0)
                    ON CONFLICT (location_id, variant_id)
                    DO UPDATE SET stock_qty = GREATEST(
                        EXCLUDED.stock_qty,
                        inventory.reserved_qty
                    )
                    """,
                    (loc_id, variant["id"], qty),
                )
