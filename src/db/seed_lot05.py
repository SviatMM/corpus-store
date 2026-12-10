"""Ідемпотентний неруйнівний сідер колекції LOT 005 · BASALT і сцен Lookbook 07–09."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from db.connection import get_connection
from db.seed import DEFAULT_CAPSULE_STOCK

STATIC_ROOT = Path(__file__).resolve().parents[1] / "static"

LOT05_COLLECTION: dict[str, Any] = {
    "code": "LOT-005",
    "slug": "lot-005-basalt",
    "title": "LOT 005 · BASALT",
    "subtitle": "Зимово-гірський технічний дроп і пошаровий Lookbook",
    "season": "AW26/27",
    "description": (
        "Інтерактивний високогірний і міжсезонний дроп CORPUS TERRAE: "
        "базові шари Merino 260, фліс Polartec Pyro, мембрана Couloir 3L Pro, "
        "експедиційний пуховик Magma 800FP та спорядження для альпінізму й фрірайду."
    ),
    "cover_image_url": "/static/assets/images/look-08-heli-camp.webp",
    "status": "published",
    "sort_order": 3,
    "featured_slugs": {
        "calce-light-shell",
        "couloir-3l-pro-shell",
        "magma-800-down-jacket",
        "piste-3l-bib",
    },
}

LOT05_PRODUCTS: list[dict[str, Any]] = [
    # --- Сцена 07 · EQUUS NIGHT (легкий міжсезонний технічний образ) ---
    {
        "category_slug": "knitwear",
        "slug": "light-tech-mesh-top",
        "name": "Лонгслів Light Tech Mesh Top",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · BASE",
        "description": (
            "Легкий дихаючий лонгслів із мікросітчастої технічної пряжі з плоскими "
            "швами для активного міжсезонного нашарування."
        ),
        "image": "/static/assets/images/ct-oxidized-knit.webp",
        "variants": [
            ("CT-L5-MESH-S", "S", "Chalk / Bone", 210, Decimal("4200.00")),
            ("CT-L5-MESH-M", "M", "Chalk / Bone", 225, Decimal("4200.00")),
            ("CT-L5-MESH-L", "L", "Chalk / Bone", 240, Decimal("4200.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "trail-crew-socks",
        "name": "Шкарпетки Trail Crew Socks",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · TRAIL",
        "description": (
            "Міжсезонні технічні шкарпетки середньої висоти із зональною "
            "компресією стопи та посиленим носком."
        ),
        "image": "/static/assets/images/ct-summit-merino-socks.webp",
        "variants": [
            ("CT-L5-TSCK-SM", "S/M", "Bone / Ash", 75, Decimal("950.00")),
            ("CT-L5-TSCK-LXL", "L/XL", "Bone / Ash", 85, Decimal("950.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "calce-light-shell",
        "name": "Вітрівка-анорак Calce Light Shell",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · RIPSTOP",
        "description": (
            "Невагомий міжсезонний анорак із крейдяно-білого мікроріпстопу "
            "з вологовідштовхувальним покриттям DWR та утяжками по низу."
        ),
        "image": "/static/assets/images/ct-calce-light-shell.webp",
        "variants": [
            ("CT-L5-CALC-S", "S", "Chalk White", 340, Decimal("12800.00")),
            ("CT-L5-CALC-M", "M", "Chalk White", 365, Decimal("12800.00")),
            ("CT-L5-CALC-L", "L", "Chalk White", 390, Decimal("12800.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "alabaster-ripstop-pants",
        "name": "Легкі технічні штани Alabaster Ripstop",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · RIPSTOP",
        "description": (
            "Легкі артикульовані штани відтінку Ice Ash із міцного ріпстопу, "
            "потайною вентиляцією на стегнах і фіксаторами щиколотки."
        ),
        "image": "/static/assets/images/ct-alabaster-ripstop.webp",
        "variants": [
            ("CT-L5-ALAB-S", "S", "Ice Ash", 350, Decimal("9600.00")),
            ("CT-L5-ALAB-M", "M", "Ice Ash", 375, Decimal("9600.00")),
            ("CT-L5-ALAB-L", "L", "Ice Ash", 400, Decimal("9600.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "nivis-light-hood",
        "name": "Легкий каптур-гейтор Nivis Light Hood",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · SHELL",
        "description": (
            "Анатомічний знімний каптур-гейтор із матового вітрозахисного "
            "ріпстопу з мікрорегулюванням посадки по потилиці."
        ),
        "image": "/static/assets/images/ct-nivis-light-hood.webp",
        "variants": [
            ("CT-L5-NIVS-OS", "One Size", "Chalk White", 95, Decimal("2600.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "trail-tactile-gloves",
        "name": "Тонкі рукавиці Trail Tactile Gloves",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · TACTILE",
        "description": (
            "Тонкі еластичні вітрозахисні рукавиці із силіконовим протектором "
            "долоні та чутливими сенсорними накладками."
        ),
        "image": "/static/assets/images/ct-stratum-hood.webp",
        "variants": [
            ("CT-L5-TGLV-S", "S", "Basalt Black", 80, Decimal("2900.00")),
            ("CT-L5-TGLV-M", "M", "Basalt Black", 85, Decimal("2900.00")),
            ("CT-L5-TGLV-L", "L", "Basalt Black", 90, Decimal("2900.00")),
        ],
    },
    {
        "category_slug": "footwear",
        "slug": "solum-trail-low",
        "name": "Трейлові черевики Solum Trail Low",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · TRAIL",
        "description": (
            "Низькі трейлові черевики з балістичного ріпстопу та посиленим "
            "рантом для кам'янистих маршрутів і вологої ґрунтівки."
        ),
        "image": "/static/assets/images/ct-solum-boots.webp",
        "variants": [
            ("CT-L5-STRL-38", "38", "Bone / Basalt", 780, Decimal("13900.00")),
            ("CT-L5-STRL-39", "39", "Bone / Basalt", 810, Decimal("13900.00")),
            ("CT-L5-STRL-40", "40", "Bone / Basalt", 840, Decimal("13900.00")),
            ("CT-L5-STRL-41", "41", "Bone / Basalt", 870, Decimal("13900.00")),
        ],
    },
    # --- Сцена 08 · HELI CAMP та Сцена 09 · COULOIR MIST (зимово-гірський дроп) ---
    {
        "category_slug": "knitwear",
        "slug": "merino-core-260-top",
        "name": "Термокофта Merino Core 260 Top",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · MERINO 260",
        "description": (
            "Щільна базова термокофта зі 100% вовни мериносу 260 г/м² з високим "
            "коміром-стійкою та плоскими антифрикційними швами."
        ),
        "image": "/static/assets/images/ct-merino-core-top.webp",
        "variants": [
            ("CT-L5-MTOP-S", "S", "Basalt Black", 290, Decimal("4800.00")),
            ("CT-L5-MTOP-M", "M", "Basalt Black", 315, Decimal("4800.00")),
            ("CT-L5-MTOP-L", "L", "Basalt Black", 340, Decimal("4800.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "merino-core-260-legging",
        "name": "Термоштани Merino Core 260 Legging",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · MERINO 260",
        "description": (
            "Базові термоштани з вовни мериносу 260 г/м² з анатомічною ластовицею "
            "для багатошарового гірського екіпірування."
        ),
        "image": "/static/assets/images/ct-merino-core-legging.webp",
        "variants": [
            ("CT-L5-MLEG-S", "S", "Basalt Black", 250, Decimal("4400.00")),
            ("CT-L5-MLEG-M", "M", "Basalt Black", 270, Decimal("4400.00")),
            ("CT-L5-MLEG-L", "L", "Basalt Black", 290, Decimal("4400.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "summit-merino-socks",
        "name": "Термошкарпетки Summit Merino Socks",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · MERINO",
        "description": (
            "Високі експедиційні термошкарпетки з мериносу з махровим захистом "
            "гомілки та амортизацією під жорсткі черевики."
        ),
        "image": "/static/assets/images/ct-summit-merino-socks.webp",
        "variants": [
            ("CT-L5-SSCK-SM", "S/M", "Basalt / Rust", 110, Decimal("1200.00")),
            ("CT-L5-SSCK-LXL", "L/XL", "Basalt / Rust", 125, Decimal("1200.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "polartec-pyro-fleece",
        "name": "Фліс-куртка Polartec Pyro",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · POLARTEC",
        "description": (
            "Високоворсовий технічний фліс Polartec Thermal Pro з нейлоновими "
            "накладками на плечах і нагрудною кишенею на блискавці YKK."
        ),
        "image": "/static/assets/images/ct-polartec-pyro.webp",
        "variants": [
            ("CT-L5-PYRO-AR-M", "M", "Ash / Rust", 460, Decimal("7800.00")),
            ("CT-L5-PYRO-AR-L", "L", "Ash / Rust", 495, Decimal("7800.00")),
            ("CT-L5-PYRO-MA-M", "M", "Moss / Ash", 460, Decimal("7800.00")),
            ("CT-L5-PYRO-MA-L", "L", "Moss / Ash", 495, Decimal("7800.00")),
        ],
    },
    {
        "category_slug": "trousers",
        "slug": "bivouac-primaloft-pants",
        "name": "Утеплені штани-самоскиди Bivouac Primaloft",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · PRIMALOFT",
        "description": (
            "Бівуачні утеплені штани-самоскиди з утеплювачем PrimaLoft Gold "
            "та повними бічними блискавками для вдягання без зняття черевиків."
        ),
        "image": "/static/assets/images/ct-bivouac-primaloft.webp",
        "variants": [
            ("CT-L5-BIVP-S", "S", "Obsidian", 540, Decimal("10400.00")),
            ("CT-L5-BIVP-M", "M", "Obsidian", 580, Decimal("10400.00")),
            ("CT-L5-BIVP-L", "L", "Obsidian", 620, Decimal("10400.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "couloir-3l-pro-shell",
        "name": "Куртка-хардшелл Couloir 3L Pro",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · 3L 28K",
        "description": (
            "Штурмова гірська 3L-мембрана 28 000 мм із проклеєними швами, "
            "капюшоном під шолом і водозахисними блискавками AquaGuard."
        ),
        "image": "/static/assets/images/ct-couloir-3l-pro.webp",
        "variants": [
            ("CT-L5-COUL-CB-M", "M", "Charcoal / Basalt", 640, Decimal("19800.00")),
            ("CT-L5-COUL-CB-L", "L", "Charcoal / Basalt", 680, Decimal("19800.00")),
            ("CT-L5-COUL-MO-M", "M", "Moss Olive", 640, Decimal("19800.00")),
            ("CT-L5-COUL-MO-L", "L", "Moss Olive", 680, Decimal("19800.00")),
        ],
    },
    {
        "category_slug": "outerwear",
        "slug": "magma-800-down-jacket",
        "name": "Експедиційний пуховик Magma 800 Down",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · 800FP",
        "description": (
            "Теплий табірний пуховик із гідрофобним пухом 800FP та об'ємним "
            "кроєм для вдягання поверх 3L-мембрани за температури до -25°C."
        ),
        "image": "/static/assets/images/ct-magma-800-down.webp",
        "variants": [
            ("CT-L5-MAGM-S", "S", "Basalt / Charcoal", 790, Decimal("23500.00")),
            ("CT-L5-MAGM-M", "M", "Basalt / Charcoal", 840, Decimal("23500.00")),
            ("CT-L5-MAGM-L", "L", "Basalt / Charcoal", 890, Decimal("23500.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "ridge-ribbed-beanie",
        "name": "Шапка-біні Ridge Ribbed Beanie",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · MERINO",
        "description": (
            "Щільна двошарова шапка-біні грубої в'язки з мериносової вовни "
            "з відворотом та сліпим штампом SUTURA."
        ),
        "image": "/static/assets/images/ct-stratum-hood.webp",
        "variants": [
            ("CT-L5-BEAN-OS", "One Size", "Charcoal", 130, Decimal("2400.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "talus-3l-mittens",
        "name": "Рукавиці-краги Talus 3L Mittens",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · 3L MITT",
        "description": (
            "Експедиційні рукавиці-краги з тришарової мембрани, шкіряною "
            "долонею та утеплювачем PrimaLoft для високого холоду."
        ),
        "image": "/static/assets/images/ct-bivouac-shell.webp",
        "variants": [
            ("CT-L5-MITT-M", "M", "Basalt Black", 240, Decimal("4200.00")),
            ("CT-L5-MITT-L", "L", "Basalt Black", 260, Decimal("4200.00")),
        ],
    },
    {
        "category_slug": "footwear",
        "slug": "glacier-vibram-boots",
        "name": "Зимові черевики Glacier Vibram",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · VIBRAM",
        "description": (
            "Високі утеплені гірські черевики з мембраною, захисним гумовим "
            "рантом і морозостійкою підошвою Vibram Arctic Grip."
        ),
        "image": "/static/assets/images/ct-solum-boots.webp",
        "variants": [
            ("CT-L5-GLAC-41", "41", "Basalt Black", 1380, Decimal("17900.00")),
            ("CT-L5-GLAC-42", "42", "Basalt Black", 1430, Decimal("17900.00")),
            ("CT-L5-GLAC-43", "43", "Basalt Black", 1480, Decimal("17900.00")),
            ("CT-L5-GLAC-44", "44", "Basalt Black", 1540, Decimal("17900.00")),
        ],
    },
    # --- Додаткові 4 моделі Сцени 09 · COULOIR MIST (фрірайд у кулуарі) ---
    {
        "category_slug": "trousers",
        "slug": "piste-3l-bib",
        "name": "Напівкомбінезон Piste 3L Bib",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · 3L BIB",
        "description": (
            "Фрірайдний 3L-напівкомбінезон із посиленням Cordura від кантів, "
            "високим нагрудником під лавинний біпер та снігозахисними гетрами."
        ),
        "image": "/static/assets/images/ct-piste-3l-bib.webp",
        "variants": [
            ("CT-L5-PIST-S", "S", "Basalt / Moss Olive", 690, Decimal("14600.00")),
            ("CT-L5-PIST-M", "M", "Basalt / Moss Olive", 730, Decimal("14600.00")),
            ("CT-L5-PIST-L", "L", "Basalt / Moss Olive", 770, Decimal("14600.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "vertex-alpine-helmet",
        "name": "Фрірайд-шолом Vertex Alpine",
        "brand": "CORPUS TERRAE",
        "safety_cert": "CE EN 1077 · MIPS",
        "description": (
            "Полегшений гірськолижний та альпіністський шолом із матовим "
            "композитним корпусом і регульованою вентиляцією."
        ),
        "image": "/static/assets/images/ct-stratum-hood.webp",
        "variants": [
            ("CT-L5-HELM-SM", "S/M", "Basalt Matte", 430, Decimal("6400.00")),
            ("CT-L5-HELM-LXL", "L/XL", "Basalt Matte", 470, Decimal("6400.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "sutura-frost-goggles",
        "name": "Маска-ґоґли Sutura Frost Goggles",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · UV400",
        "description": (
            "Безрамкова фрірайд-маска з циліндричною антизапотіваючою лінзою "
            "Smoked Mirror та магнітною системою швидкої заміни."
        ),
        "image": "/static/assets/images/ct-specimen-shell.webp",
        "variants": [
            ("CT-L5-GOGL-OS", "One Size", "Smoked Mirror", 190, Decimal("5900.00")),
        ],
    },
    {
        "category_slug": "accessories",
        "slug": "ridge-28l-ski-pack",
        "name": "Лавинний рюкзак Ridge 28L Ski/Board",
        "brand": "CORPUS TERRAE",
        "safety_cert": "LOT 005 · CORDURA",
        "description": (
            "Гірський рюкзак 28L з окремим відсіком під лопату й щуп, "
            "діагональним кріпленням лиж і вертикальним кріпленням сноуборду."
        ),
        "image": "/static/assets/images/ct-radix-pack.webp",
        "variants": [
            ("CT-L5-PACK-28", "28L", "Basalt Black", 1120, Decimal("11200.00")),
        ],
    },
]

LOT05_LOOKBOOKS: list[dict[str, Any]] = [
    {
        "code": "look-07",
        "title": "EQUUS NIGHT",
        "subtitle": "Calce Light Shell · Alabaster Ripstop · Nivis Hood",
        "image_url": "/static/assets/images/look-07-equus-night.webp",
        "sort_order": 7,
        "subjects": [
            {
                "code": "EQUUS-RIDER-01",
                "title": "Вершниця вночі · Міжсезонний тех-комплект",
                "portrait_image_url": (
                    "/static/assets/images/subject-01-equus-full.webp"
                ),
                "hotspot_x": Decimal("59.00"),
                "hotspot_y": Decimal("48.00"),
                "zoom_scale": Decimal("1.45"),
                "sort_order": 1,
                "items": [
                    (
                        "light-tech-mesh-top",
                        "base",
                        1,
                        "Дихаючий базовий лонгслів під легкий анорак",
                    ),
                    (
                        "trail-crew-socks",
                        "base",
                        2,
                        "Трекінгові шкарпетки середньої посадки",
                    ),
                    (
                        "calce-light-shell",
                        "shell",
                        3,
                        "Тонкий незимовий ріпстоп-анорак із захистом від вітру",
                    ),
                    (
                        "alabaster-ripstop-pants",
                        "shell",
                        4,
                        "Легкі технічні штани вільного крою з ріпстопу",
                    ),
                    (
                        "nivis-light-hood",
                        "accessories",
                        5,
                        "Знімний легкий каптур-гейтор у тон анорака",
                    ),
                    (
                        "trail-tactile-gloves",
                        "accessories",
                        6,
                        "Тонкі тактильні рукавиці для прохолодної ночі",
                    ),
                    (
                        "solum-trail-low",
                        "footwear",
                        7,
                        "Низькі трейлові черевики з чіпким протектором",
                    ),
                ],
            }
        ],
    },
    {
        "code": "look-08",
        "title": "HELI CAMP",
        "subtitle": "Magma 800 Down · Couloir 3L Pro · Bivouac Primaloft",
        "image_url": "/static/assets/images/look-08-heli-camp.webp",
        "sort_order": 8,
        "subjects": [
            {
                "code": "CAMP-ALPINIST-01",
                "title": "Альпініст біля кострища · -20°C",
                "portrait_image_url": "/static/assets/images/subject-02-camp-full.webp",
                "hotspot_x": Decimal("63.00"),
                "hotspot_y": Decimal("65.00"),
                "zoom_scale": Decimal("1.45"),
                "sort_order": 1,
                "items": [
                    (
                        "merino-core-260-top",
                        "base",
                        1,
                        "Щільна мериносова термокофта 260 г/м²",
                    ),
                    (
                        "merino-core-260-legging",
                        "base",
                        2,
                        "Нижній шар під утеплені штани-самоскиди",
                    ),
                    (
                        "summit-merino-socks",
                        "base",
                        3,
                        "Високі термошкарпетки з мериносу для холодного табору",
                    ),
                    (
                        "polartec-pyro-fleece",
                        "mid",
                        4,
                        "Теплий дихаючий флісовий середній шар",
                    ),
                    (
                        "bivouac-primaloft-pants",
                        "mid",
                        5,
                        "Утеплені штани-самоскиди з бічними блискавками",
                    ),
                    (
                        "couloir-3l-pro-shell",
                        "shell",
                        6,
                        "Тришарова штурмова мембрана під табірний пуховик",
                    ),
                    (
                        "magma-800-down-jacket",
                        "insulation",
                        7,
                        "Експедиційний пуховик 800FP поверх мембрани в таборі",
                    ),
                    (
                        "ridge-ribbed-beanie",
                        "accessories",
                        8,
                        "Щільна вовняна біні в рубчик",
                    ),
                    (
                        "talus-3l-mittens",
                        "accessories",
                        9,
                        "Утеплені штурмові рукавиці-краги 3L",
                    ),
                    (
                        "glacier-vibram-boots",
                        "footwear",
                        10,
                        "Утеплені зимові черевики на підошві Vibram",
                    ),
                ],
            }
        ],
    },
    {
        "code": "look-09",
        "title": "COULOIR MIST",
        "subtitle": "Couloir 3L Pro · Piste 3L Bib · Ridge 28L",
        "image_url": "/static/assets/images/look-09-couloir-mist.webp",
        "sort_order": 9,
        "subjects": [
            {
                "code": "COULOIR-RIDER-01",
                "title": "Фрірайдер у кулуарі · Alpine Kit",
                "portrait_image_url": (
                    "/static/assets/images/subject-03-couloir-full.webp"
                ),
                "hotspot_x": Decimal("43.00"),
                "hotspot_y": Decimal("75.00"),
                "zoom_scale": Decimal("1.50"),
                "sort_order": 1,
                "items": [
                    (
                        "merino-core-260-top",
                        "base",
                        1,
                        "Перший теплозберігаючий шар із мериносу 260 г/м²",
                    ),
                    (
                        "merino-core-260-legging",
                        "base",
                        2,
                        "Нижній термошар під мембранний напівкомбінезон",
                    ),
                    (
                        "summit-merino-socks",
                        "base",
                        3,
                        "Гірськолижні термошкарпетки з посиленою гомілкою",
                    ),
                    (
                        "polartec-pyro-fleece",
                        "mid",
                        4,
                        "Утеплюючий фліс у відтінку Moss / Ash",
                    ),
                    (
                        "couloir-3l-pro-shell",
                        "shell",
                        5,
                        "Штурмова 3L-мембрана у кольорі Moss Olive",
                    ),
                    (
                        "piste-3l-bib",
                        "shell",
                        6,
                        "Захисний 3L напівкомбінезон зі снігозахисними гетрами",
                    ),
                    (
                        "vertex-alpine-helmet",
                        "accessories",
                        7,
                        "Полегшений гірський фрірайд-шолом",
                    ),
                    (
                        "sutura-frost-goggles",
                        "accessories",
                        8,
                        "Гірськолижна маска із дзеркальною лінзою Smoked Mirror",
                    ),
                    (
                        "ridge-28l-ski-pack",
                        "accessories",
                        9,
                        "Лавинний рюкзак 28L із кріпленням лиж і сноуборду",
                    ),
                    (
                        "talus-3l-mittens",
                        "accessories",
                        10,
                        "Мембранні рукавиці-краги для холодного спуску",
                    ),
                    (
                        "glacier-vibram-boots",
                        "footwear",
                        11,
                        "Жорсткі зимові черевики з протектором Vibram",
                    ),
                ],
            }
        ],
    },
]


def _verify_static_webp_assets() -> None:
    """Перевірити, що кожен .webp файл із сіду LOT 005 реально існує на диску."""
    # 1. Збираємо всі URL-адреси зображень колекції, товарів, сцен і портретів
    urls: list[str] = [LOT05_COLLECTION["cover_image_url"]]
    urls.extend(item["image"] for item in LOT05_PRODUCTS)
    for lb in LOT05_LOOKBOOKS:
        urls.append(lb["image_url"])
        for subj in lb["subjects"]:
            urls.append(subj["portrait_image_url"])

    # 2. Гарантуємо формат .webp і фізичну наявність файлу в src/static/ (нуль 404)
    for url in sorted(set(urls)):
        if not url.startswith("/static/") or not url.endswith(".webp"):
            raise ValueError(f"Некоректний шлях або формат зображення LOT 005: {url}")
        rel_path = url.removeprefix("/static/")
        full_path = (STATIC_ROOT / rel_path).resolve()
        if not full_path.is_relative_to(STATIC_ROOT.resolve()):
            raise ValueError(f"Небезпечний шлях зображення за межами static: {url}")
        if not full_path.is_file():
            raise FileNotFoundError(
                f"Файл зображення LOT 005 відсутній на диску: {full_path}"
            )


def seed_lot05() -> dict[str, int]:
    """Неруйнівно опублікувати LOT-005 і заселити товари, залишки та Lookbook 07–09."""
    # 1. Перевіряємо наявність усіх .webp файлів на диску до відкриття транзакції
    _verify_static_webp_assets()

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 2. Завантажуємо довідники категорій, локацій і автора колекції
        cur.execute("SELECT id, slug FROM categories")
        cat_ids = {row["slug"]: int(row["id"]) for row in cur.fetchall()}

        cur.execute("SELECT id, code FROM locations")
        loc_ids = {row["code"]: int(row["id"]) for row in cur.fetchall()}

        cur.execute(
            "SELECT id FROM users WHERE LOWER(email) = %s",
            ("studio.merchandiser@corpusterrae.ua",),
        )
        merch_row = cur.fetchone()
        creator_id = int(merch_row["id"]) if merch_row else None

        # 3. Неруйнівно публікуємо колекцію LOT-005 (без втрати існуючих чернеток)
        cur.execute(
            """
            INSERT INTO collections (
                code, slug, title, subtitle, season, description,
                cover_image_url, status, release_at, sort_order, created_by_user_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (code) DO UPDATE SET
                title = EXCLUDED.title,
                subtitle = EXCLUDED.subtitle,
                season = EXCLUDED.season,
                description = EXCLUDED.description,
                cover_image_url = EXCLUDED.cover_image_url,
                status = 'published',
                release_at = COALESCE(collections.release_at, EXCLUDED.release_at)
            RETURNING id
            """,
            (
                LOT05_COLLECTION["code"],
                LOT05_COLLECTION["slug"],
                LOT05_COLLECTION["title"],
                LOT05_COLLECTION["subtitle"],
                LOT05_COLLECTION["season"],
                LOT05_COLLECTION["description"],
                LOT05_COLLECTION["cover_image_url"],
                LOT05_COLLECTION["status"],
                datetime.now(UTC),
                LOT05_COLLECTION["sort_order"],
                creator_id,
            ),
        )
        collection_id = int(cur.fetchone()["id"])

        # 4. Ідемпотентно створюємо/оновлюємо товари LOT 005, SKU, фото та inventory
        prod_by_slug: dict[str, int] = {}
        variants_upserted = 0
        for sort_idx, item in enumerate(LOT05_PRODUCTS, start=1):
            cur.execute(
                """
                INSERT INTO products (
                    category_id, slug, name, brand, description,
                    safety_cert, status, created_by_user_id, is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'published', %s, TRUE)
                ON CONFLICT (slug) DO UPDATE SET
                    category_id = EXCLUDED.category_id,
                    name = EXCLUDED.name,
                    brand = EXCLUDED.brand,
                    description = EXCLUDED.description,
                    safety_cert = EXCLUDED.safety_cert,
                    status = 'published',
                    is_active = TRUE
                RETURNING id
                """,
                (
                    cat_ids[item["category_slug"]],
                    item["slug"],
                    item["name"],
                    item["brand"],
                    item["description"],
                    item["safety_cert"],
                    creator_id,
                ),
            )
            prod_id = int(cur.fetchone()["id"])
            prod_by_slug[item["slug"]] = prod_id

            cur.execute(
                """
                INSERT INTO collection_products (
                    collection_id, product_id, sort_order, is_featured
                )
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (collection_id, product_id) DO UPDATE SET
                    sort_order = EXCLUDED.sort_order,
                    is_featured = EXCLUDED.is_featured
                """,
                (
                    collection_id,
                    prod_id,
                    sort_idx,
                    item["slug"] in LOT05_COLLECTION["featured_slugs"],
                ),
            )

            for var_idx, (sku, size, color, weight, price) in enumerate(
                item["variants"]
            ):
                cur.execute(
                    """
                    INSERT INTO product_variants (
                        product_id, sku, size, color, weight_grams, price, is_active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                    ON CONFLICT (sku) DO UPDATE SET
                        product_id = EXCLUDED.product_id,
                        size = EXCLUDED.size,
                        color = EXCLUDED.color,
                        weight_grams = EXCLUDED.weight_grams,
                        price = EXCLUDED.price,
                        is_active = TRUE
                    RETURNING id
                    """,
                    (prod_id, sku, size, color, weight, price),
                )
                var_id = int(cur.fetchone()["id"])
                variants_upserted += 1

                for loc_code, stock_qty in DEFAULT_CAPSULE_STOCK.items():
                    loc_id = loc_ids.get(loc_code)
                    if loc_id is None:
                        continue
                    cur.execute(
                        """
                        INSERT INTO inventory (
                            location_id, variant_id, stock_qty, reserved_qty
                        )
                        VALUES (%s, %s, %s, 0)
                        ON CONFLICT (location_id, variant_id) DO UPDATE SET
                            stock_qty = GREATEST(
                                inventory.stock_qty,
                                EXCLUDED.stock_qty,
                                inventory.reserved_qty
                            )
                        """,
                        (loc_id, var_id, stock_qty),
                    )

                cur.execute(
                    """
                    UPDATE product_images
                    SET url = %s, sort_order = %s, is_primary = %s
                    WHERE product_id = %s AND variant_id = %s
                    """,
                    (item["image"], var_idx, var_idx == 0, prod_id, var_id),
                )
                if cur.rowcount == 0:
                    cur.execute(
                        """
                        INSERT INTO product_images (
                            product_id, variant_id, url, sort_order, is_primary
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (prod_id, var_id, item["image"], var_idx, var_idx == 0),
                    )

        # 5. Ідемпотентно синхронізуємо 3 сцени Lookbook 07–09, персонажів та шари
        subjects_upserted = 0
        items_upserted = 0
        for lb in LOT05_LOOKBOOKS:
            cur.execute(
                """
                INSERT INTO lookbooks (
                    collection_id, code, title, subtitle, image_url,
                    sort_order, is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                ON CONFLICT (code) DO UPDATE SET
                    collection_id = EXCLUDED.collection_id,
                    title = EXCLUDED.title,
                    subtitle = EXCLUDED.subtitle,
                    image_url = EXCLUDED.image_url,
                    sort_order = EXCLUDED.sort_order,
                    is_active = TRUE
                RETURNING id
                """,
                (
                    collection_id,
                    lb["code"],
                    lb["title"],
                    lb["subtitle"],
                    lb["image_url"],
                    lb["sort_order"],
                ),
            )
            lb_id = int(cur.fetchone()["id"])

            scene_product_ids: list[int] = []
            for subj in lb["subjects"]:
                cur.execute(
                    """
                    INSERT INTO lookbook_subjects (
                        lookbook_id, code, title, portrait_image_url,
                        hotspot_x, hotspot_y, zoom_scale, sort_order
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (lookbook_id, code) DO UPDATE SET
                        title = EXCLUDED.title,
                        portrait_image_url = EXCLUDED.portrait_image_url,
                        hotspot_x = EXCLUDED.hotspot_x,
                        hotspot_y = EXCLUDED.hotspot_y,
                        zoom_scale = EXCLUDED.zoom_scale,
                        sort_order = EXCLUDED.sort_order
                    RETURNING id
                    """,
                    (
                        lb_id,
                        subj["code"],
                        subj["title"],
                        subj["portrait_image_url"],
                        subj["hotspot_x"],
                        subj["hotspot_y"],
                        subj["zoom_scale"],
                        subj["sort_order"],
                    ),
                )
                subject_id = int(cur.fetchone()["id"])
                subjects_upserted += 1

                for prod_slug, layer_group, layer_order, layer_note in subj["items"]:
                    prod_id = prod_by_slug[prod_slug]
                    if prod_id not in scene_product_ids:
                        scene_product_ids.append(prod_id)
                    cur.execute(
                        """
                        INSERT INTO lookbook_subject_items (
                            subject_id, product_id, layer_group,
                            layer_order, layer_note
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (subject_id, product_id) DO UPDATE SET
                            layer_group = EXCLUDED.layer_group,
                            layer_order = EXCLUDED.layer_order,
                            layer_note = EXCLUDED.layer_note
                        """,
                        (subject_id, prod_id, layer_group, layer_order, layer_note),
                    )
                    items_upserted += 1

            for lp_idx, prod_id in enumerate(scene_product_ids, start=1):
                cur.execute(
                    """
                    INSERT INTO lookbook_products (lookbook_id, product_id, sort_order)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (lookbook_id, product_id) DO UPDATE SET
                        sort_order = EXCLUDED.sort_order
                    """,
                    (lb_id, prod_id, lp_idx),
                )

    # 6. Повертаємо зведення операції для CLI-звіту та перевірок
    return {
        "products": len(prod_by_slug),
        "variants": variants_upserted,
        "lookbooks": len(LOT05_LOOKBOOKS),
        "subjects": subjects_upserted,
        "subject_items": items_upserted,
    }


def main() -> None:
    """Точка входу CLI для ідемпотентного запуску сідера LOT 005 · BASALT."""
    summary = seed_lot05()
    print(
        "OK: LOT 005 · BASALT синхронізовано — "
        f"товарів: {summary['products']}, "
        f"варіантів: {summary['variants']}, "
        f"сцен Lookbook: {summary['lookbooks']}, "
        f"персонажів: {summary['subjects']}, "
        f"шарів: {summary['subject_items']}."
    )


if __name__ == "__main__":
    main()
