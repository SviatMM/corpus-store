"""Ідемпотентний генератор демо-даних CORPUS TERRAE (35 клієнтів, ~72 замовлення)."""

import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from core.security import hash_password
from db.connection import get_connection
from db.seed import init_db
from logic.delivery import FREE_DELIVERY_THRESHOLD, STANDARD_DELIVERY_COST

DEMO_PASSWORD = "demo2026"

DEMO_CUSTOMERS = [
    (
        "Шевченко",
        "Тарас",
        "Миколайович",
        "taras.shevchenko.demo@corpusterrae.ua",
        "+380671200001",
        "vip",
    ),
    (
        "Ковальчук",
        "Олена",
        "Вікторівна",
        "olena.kovalchuk.demo@corpusterrae.ua",
        "+380671200002",
        "vip",
    ),
    (
        "Бойко",
        "Дмитро",
        "Олександрович",
        "dmytro.boiko.demo@corpusterrae.ua",
        "+380671200003",
        "standard",
    ),
    (
        "Ткаченко",
        "Ірина",
        "Сергіївна",
        "iryna.tkachenko.demo@corpusterrae.ua",
        "+380671200004",
        "vip",
    ),
    (
        "Кравчук",
        "Назар",
        "Іванович",
        "nazar.kravchuk.demo@corpusterrae.ua",
        "+380671200005",
        "standard",
    ),
    (
        "Олійник",
        "Анастасія",
        "Андріївна",
        "anastasiia.oliinyk.demo@corpusterrae.ua",
        "+380671200006",
        "standard",
    ),
    (
        "Шевчук",
        "Роман",
        "Петрович",
        "roman.shevchuk.demo@corpusterrae.ua",
        "+380671200007",
        "vip",
    ),
    (
        "Поліщук",
        "Марина",
        "Олегівна",
        "maryna.polishchuk.demo@corpusterrae.ua",
        "+380671200008",
        "standard",
    ),
    (
        "Бондаренко",
        "Артем",
        "Володимирович",
        "artem.bondarenko.demo@corpusterrae.ua",
        "+380671200009",
        "standard",
    ),
    (
        "Лисенко",
        "Вікторія",
        "Дмитрівна",
        "viktoriia.lysenko.demo@corpusterrae.ua",
        "+380671200010",
        "vip",
    ),
    (
        "Марченко",
        "Богдан",
        "Юрійович",
        "bohdan.marchenko.demo@corpusterrae.ua",
        "+380671200011",
        "standard",
    ),
    (
        "Руденко",
        "Дарина",
        "Максимівна",
        "daryna.rudenko.demo@corpusterrae.ua",
        "+380671200012",
        "standard",
    ),
    (
        "Мороз",
        "Владислав",
        "Ігорович",
        "vladyslav.moroz.demo@corpusterrae.ua",
        "+380671200013",
        "vip",
    ),
    (
        "Павленко",
        "Катерина",
        "Романівна",
        "kateryna.pavlenko.demo@corpusterrae.ua",
        "+380671200014",
        "standard",
    ),
    (
        "Савченко",
        "Ігор",
        "Васильович",
        "ihor.savchenko.demo@corpusterrae.ua",
        "+380671200015",
        "standard",
    ),
    (
        "Петренко",
        "Наталія",
        "Богданівна",
        "nataliia.petrenko.demo@corpusterrae.ua",
        "+380671200016",
        "standard",
    ),
    (
        "Гаврилюк",
        "Юрій",
        "Степанович",
        "yurii.havryliuk.demo@corpusterrae.ua",
        "+380671200017",
        "vip",
    ),
    (
        "Клименко",
        "Юлія",
        "Олександрівна",
        "yuliia.klymenko.demo@corpusterrae.ua",
        "+380671200018",
        "standard",
    ),
    (
        "Гончаренко",
        "Олексій",
        "Тарасович",
        "oleksii.honcharenko.demo@corpusterrae.ua",
        "+380671200019",
        "standard",
    ),
    (
        "Сидоренко",
        "Аліна",
        "Віталіївна",
        "alina.sydorenko.demo@corpusterrae.ua",
        "+380671200020",
        "standard",
    ),
    (
        "Мазур",
        "Вадим",
        "Сергійович",
        "vadym.mazur.demo@corpusterrae.ua",
        "+380671200021",
        "vip",
    ),
    (
        "Романюк",
        "Христина",
        "Михайлівна",
        "khrystyna.romaniuk.demo@corpusterrae.ua",
        "+380671200022",
        "standard",
    ),
    (
        "Семенюк",
        "Євген",
        "Анатолійович",
        "yevhen.semeniuk.demo@corpusterrae.ua",
        "+380671200023",
        "standard",
    ),
    (
        "Дяченко",
        "Соломія",
        "Ярославівна",
        "solomiia.diachenko.demo@corpusterrae.ua",
        "+380671200024",
        "vip",
    ),
    (
        "Кузьменко",
        "Кирило",
        "Євгенович",
        "kyrylo.kuzmenko.demo@corpusterrae.ua",
        "+380671200025",
        "standard",
    ),
    (
        "Левченко",
        "Ольга",
        "Володимирівна",
        "olha.levchenko.demo@corpusterrae.ua",
        "+380671200026",
        "standard",
    ),
    (
        "Захарченко",
        "Тимур",
        "Русланович",
        "tymur.zakharchenko.demo@corpusterrae.ua",
        "+380671200027",
        "standard",
    ),
    (
        "Костюк",
        "Вероніка",
        "Денисівна",
        "veronika.kostiuk.demo@corpusterrae.ua",
        "+380671200028",
        "standard",
    ),
    (
        "Литвин",
        "Станіслав",
        "Олегович",
        "stanislav.lytvyn.demo@corpusterrae.ua",
        "+380671200029",
        "vip",
    ),
    (
        "Черненко",
        "Марта",
        "Іванівна",
        "marta.chernenko.demo@corpusterrae.ua",
        "+380671200030",
        "standard",
    ),
    (
        "Білоус",
        "Данило",
        "Вікторович",
        "danylo.bilous.demo@corpusterrae.ua",
        "+380671200031",
        "standard",
    ),
    (
        "Федорчук",
        "Ангеліна",
        "Павлівна",
        "anhelina.fedorchuk.demo@corpusterrae.ua",
        "+380671200032",
        "standard",
    ),
    (
        "Гриценко",
        "Микита",
        "Артемович",
        "mykyta.hrytsenko.demo@corpusterrae.ua",
        "+380671200033",
        "standard",
    ),
    (
        "Яковенко",
        "Діана",
        "Олексіївна",
        "diana.yakovenko.demo@corpusterrae.ua",
        "+380671200034",
        "vip",
    ),
    (
        "Волошин",
        "Орест",
        "Любомирович",
        "orest.voloshyn.demo@corpusterrae.ua",
        "+380671200035",
        "standard",
    ),
]

UA_DELIVERY_POINTS = [
    (
        "NovaPoshta",
        "м. Київ, Київська обл.",
        "Відділення №15: вул. Велика Васильківська, 63",
    ),
    ("NovaPoshta", "м. Львів, Львівська обл.", "Відділення №1: вул. Городоцька, 359"),
    (
        "NovaPoshta",
        "м. Одеса, Одеська обл.",
        "Відділення №4: вул. Академіка Корольова, 5",
    ),
    ("NovaPoshta", "м. Харків, Харківська обл.", "Відділення №8: пр-т Науки, 21"),
    (
        "NovaPoshta",
        "м. Дніпро, Дніпропетровська обл.",
        "Відділення №12: пр-т Дмитра Яворницького, 72",
    ),
    (
        "NovaPoshta",
        "м. Івано-Франківськ, Івано-Франківська обл.",
        "Відділення №3: вул. Галицька, 64",
    ),
    ("NovaPoshta", "м. Вінниця, Вінницька обл.", "Відділення №6: вул. Соборна, 42"),
    (
        "NovaPoshtaPostomat",
        "м. Київ, Київська обл.",
        "Поштомат №20418: вул. Січових Стрільців, 37",
    ),
    (
        "NovaPoshtaPostomat",
        "м. Львів, Львівська обл.",
        "Поштомат №11402: пр-т Свободи, 18",
    ),
    ("NovaPoshtaCourier", "м. Київ, Київська обл.", "вул. Рейтарська, буд. 19, кв. 12"),
    ("NovaPoshtaCourier", "м. Львів, Львівська обл.", "вул. Коперника, буд. 14, кв. 7"),
    ("Ukrposhta", "м. Львів, Львівська обл.", "Укрпошта 79000: вул. Словацького, 1"),
    ("Ukrposhta", "м. Полтава, Полтавська обл.", "Укрпошта 36000: вул. Соборності, 33"),
    ("Meest", "м. Київ, Київська обл.", "Meest Пошта №104: вул. Антоновича, 172"),
    ("Meest", "м. Одеса, Одеська обл.", "Meest Пошта №218: вул. Дерибасівська, 12"),
]

ORDER_STATUS_WEIGHTS = [
    ("delivered", 38),
    ("shipped", 12),
    ("packing", 8),
    ("paid", 6),
    ("cancelled", 4),
    ("refunded", 4),
]


def _pick_weighted(rng: random.Random, items: list[tuple[str, int]]) -> str:
    """Обрати значення зі списку за детермінованими вагами."""
    total = sum(weight for _, weight in items)
    cursor = rng.randint(1, total)
    for value, weight in items:
        cursor -= weight
        if cursor <= 0:
            return value
    return items[0][0]


def seed_demo_dataset(target_orders: int = 72) -> dict:
    """Неруйнівно наповнити store_db 35 покупцями й історією ~72 замовлень."""
    # 1. Гарантуємо актуальну 25-табличну схему та базові довідники
    init_db()
    rng = random.Random(42)
    shared_pwd_hash = hash_password(DEMO_PASSWORD)
    created_users = 0
    created_addresses = 0
    created_orders = 0

    with get_connection() as conn, conn.cursor() as cur:
        # 2. Завантажуємо локації, менеджерів просторів, промокоди й опубліковані SKU
        cur.execute("SELECT id, code, name, city, location_type FROM locations")
        locations = cur.fetchall()
        loc_by_code = {loc["code"]: loc for loc in locations}
        wh = loc_by_code["WH-KYIV-HUB"]
        stores = [loc for loc in locations if loc["location_type"] == "store"]

        cur.execute(
            """
            SELECT id, location_id
            FROM users
            WHERE role = 'manager' AND location_id IS NOT NULL
            """
        )
        manager_by_loc = {row["location_id"]: row["id"] for row in cur.fetchall()}

        cur.execute(
            """
            SELECT id, code, discount_type, discount_value, min_order_total
            FROM promo_codes
            WHERE valid_until > now()
            """
        )
        promos = cur.fetchall()

        cur.execute(
            """
            SELECT
                pv.id AS variant_id,
                pv.sku,
                pv.size,
                pv.color,
                pv.price,
                p.name AS product_name
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE p.status = 'published' AND p.is_active = TRUE
            ORDER BY pv.id
            """
        )
        variants = cur.fetchall()

        # 3. Створюємо 35 реалістичних українських покупців + їхні збережені адреси
        demo_user_rows: list[dict] = []
        for idx, (last_n, first_n, mid_n, email, phone, tier) in enumerate(
            DEMO_CUSTOMERS
        ):
            full_name = f"{last_n} {first_n}".strip()
            created_at = datetime.now(UTC) - timedelta(days=rng.randint(15, 75))
            cur.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
            existing = cur.fetchone()
            if existing:
                uid = existing["id"]
            else:
                cur.execute(
                    """
                    INSERT INTO users (
                        email, password_hash, full_name, last_name, first_name,
                        middle_name, phone, role, customer_tier, is_active, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'customer', %s, TRUE, %s)
                    RETURNING id
                    """,
                    (
                        email,
                        shared_pwd_hash,
                        full_name,
                        last_n,
                        first_n,
                        mid_n,
                        phone,
                        tier,
                        created_at,
                    ),
                )
                uid = cur.fetchone()["id"]
                created_users += 1

            cur.execute(
                "SELECT COUNT(*) AS cnt FROM addresses WHERE user_id = %s", (uid,)
            )
            if cur.fetchone()["cnt"] == 0:
                point = UA_DELIVERY_POINTS[idx % len(UA_DELIVERY_POINTS)]
                cur.execute(
                    """
                    INSERT INTO addresses (
                        user_id, carrier, city, branch_or_street, recipient_name,
                        recipient_last_name, recipient_first_name,
                        recipient_middle_name, recipient_phone, is_default
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                    """,
                    (
                        uid,
                        point[0],
                        point[1],
                        point[2],
                        full_name,
                        last_n,
                        first_n,
                        mid_n,
                        phone,
                    ),
                )
                created_addresses += 1

            demo_user_rows.append(
                {
                    "id": uid,
                    "email": email,
                    "full_name": full_name,
                    "last_name": last_n,
                    "first_name": first_n,
                    "middle_name": mid_n,
                    "phone": phone,
                    "point": UA_DELIVERY_POINTS[idx % len(UA_DELIVERY_POINTS)],
                }
            )

        # 4. Генеруємо ~72 історичні замовлення за 45 днів (ідемпотентно)
        for order_idx in range(1, target_orders + 1):
            idem_key = f"demo-seed-order-{order_idx:04d}"
            buyer = demo_user_rows[(order_idx * 7) % len(demo_user_rows)]
            cur.execute(
                """
                SELECT 1 FROM orders
                WHERE idempotency_key = %s
                """,
                (idem_key,),
            )
            if cur.fetchone() is not None:
                continue

            status = _pick_weighted(rng, ORDER_STATUS_WEIGHTS)
            channel_roll = rng.random()
            if channel_roll < 0.68:
                channel = "web"
            elif channel_roll < 0.88:
                channel = "pos"
            else:
                channel = "phone"

            order_time = datetime.now(UTC) - timedelta(
                days=rng.randint(0, 44),
                hours=rng.randint(0, 23),
                minutes=rng.randint(0, 59),
            )

            # Обираємо 1-3 позиції з опублікованого каталогу
            chosen_variants = rng.sample(variants, k=rng.randint(1, 3))
            lines = []
            subtotal = Decimal("0.00")
            for var in chosen_variants:
                qty = 1 if rng.random() < 0.82 else 2
                unit_price = Decimal(str(var["price"]))
                line_total = unit_price * qty
                subtotal += line_total
                lines.append((var, qty, unit_price, line_total))

            # Зрідка застосовуємо релевантний промокод
            promo_id = None
            discount = Decimal("0.00")
            if promos and rng.random() < 0.30:
                eligible = [
                    p for p in promos if subtotal >= Decimal(str(p["min_order_total"]))
                ]
                if eligible:
                    promo = rng.choice(eligible)
                    promo_id = promo["id"]
                    if promo["discount_type"] == "percent":
                        discount = (
                            subtotal
                            * Decimal(str(promo["discount_value"]))
                            / Decimal("100")
                        ).quantize(Decimal("0.01"))
                    else:
                        discount = min(subtotal, Decimal(str(promo["discount_value"])))

            if channel == "pos":
                store = rng.choice(stores)
                fulfillment_type = "pickup"
                source_loc = store
                created_by = manager_by_loc.get(store["id"])
                carrier = "StorePickup"
                delivery_city = store["city"]
                city_and_branch = f"{store['name']} ({store['city']})"
                delivery_cost = Decimal("0.00")
                provider = "pos_terminal"
                manager_note: str | None = f"POS-продаж у {store['name']}"
            else:
                is_pickup = rng.random() < 0.22
                if is_pickup:
                    store = rng.choice(stores)
                    fulfillment_type = "pickup"
                    source_loc = store
                    carrier = "StorePickup"
                    delivery_city = store["city"]
                    city_and_branch = f"{store['name']} ({store['city']})"
                    delivery_cost = Decimal("0.00")
                else:
                    fulfillment_type = "delivery"
                    source_loc = wh
                    carrier, delivery_city, branch = buyer["point"]
                    city_and_branch = f"{delivery_city}, {branch}"
                    delivery_cost = (
                        Decimal("0.00")
                        if (subtotal - discount) >= FREE_DELIVERY_THRESHOLD
                        else STANDARD_DELIVERY_COST
                    )
                created_by = (
                    manager_by_loc.get(rng.choice(stores)["id"])
                    if channel == "phone"
                    else buyer["id"]
                )
                provider = "cod" if rng.random() < 0.28 else "bogus_bank_sandbox"
                manager_note = "Замовлення телефоном" if channel == "phone" else None

            total = subtotal - discount + delivery_cost

            cur.execute(
                """
                INSERT INTO orders (
                    user_id, created_by_user_id, fulfillment_location_id,
                    promo_code_id, channel, manager_note, status,
                    subtotal, discount_amount, delivery_cost, total,
                    idempotency_key, reserved_until, created_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, NULL, %s
                )
                RETURNING id
                """,
                (
                    buyer["id"],
                    created_by,
                    source_loc["id"],
                    promo_id,
                    channel,
                    manager_note,
                    status,
                    subtotal,
                    discount,
                    delivery_cost,
                    total,
                    idem_key,
                    order_time,
                ),
            )
            order_id = cur.fetchone()["id"]

            for var, qty, unit_price, line_total in lines:
                cur.execute(
                    """
                    INSERT INTO order_items (
                        order_id, variant_id, sku_snapshot, product_name,
                        size_and_color, unit_price, quantity, line_total
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        order_id,
                        var["variant_id"],
                        var["sku"],
                        var["product_name"],
                        f"{var['size']} / {var['color']}",
                        unit_price,
                        qty,
                        line_total,
                    ),
                )

            if status == "delivered":
                ship_status = "delivered"
            elif status == "shipped":
                ship_status = "in_transit"
            elif status in ("cancelled", "refunded"):
                ship_status = "cancelled"
            elif fulfillment_type == "pickup" and status in ("packing", "paid"):
                ship_status = "ready_for_pickup"
            else:
                ship_status = "created"

            ttn = (
                f"CT-{source_loc['code']}-{order_id:05d}"
                if fulfillment_type == "pickup"
                else f"204509{order_id:08d}"
            )
            shipped_at = (
                order_time + timedelta(hours=4)
                if ship_status in ("in_transit", "delivered")
                else None
            )

            cur.execute(
                """
                INSERT INTO shipments (
                    order_id, source_location_id, fulfillment_type, carrier,
                    tracking_number, city_and_branch, delivery_city,
                    recipient_last_name, recipient_first_name,
                    recipient_middle_name, recipient_phone, status, shipped_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    order_id,
                    source_loc["id"],
                    fulfillment_type,
                    carrier,
                    ttn,
                    city_and_branch,
                    delivery_city,
                    buyer["last_name"],
                    buyer["first_name"],
                    buyer["middle_name"],
                    buyer["phone"],
                    ship_status,
                    shipped_at,
                ),
            )

            if status in ("paid", "delivered") or (
                status in ("packing", "shipped") and provider != "cod"
            ):
                pay_status = "succeeded"
            elif status == "refunded":
                pay_status = "refunded"
            elif status == "cancelled":
                pay_status = "failed"
            else:
                pay_status = "pending"

            cur.execute(
                """
                INSERT INTO payments (
                    order_id, provider, provider_payment_id, amount,
                    currency, status, created_at
                )
                VALUES (%s, %s, %s, %s, 'UAH', %s, %s)
                RETURNING id
                """,
                (
                    order_id,
                    provider,
                    f"demo-pay-{order_idx:04d}-{uuid.uuid4().hex[:8]}",
                    total,
                    pay_status,
                    order_time + timedelta(minutes=2),
                ),
            )
            pay_id = cur.fetchone()["id"]

            if pay_status in ("succeeded", "refunded"):
                cur.execute(
                    """
                    INSERT INTO fiscal_receipts (
                        order_id, payment_id, receipt_type,
                        fiscal_code, qr_url, status, issued_at
                    )
                    VALUES (%s, %s, 'sell', %s, %s, 'issued', %s)
                    ON CONFLICT (order_id, receipt_type) DO NOTHING
                    """,
                    (
                        order_id,
                        pay_id,
                        f"PRRO-DEMO-SELL-{order_id:06d}",
                        f"https://cabinet.tax.gov.ua/cashregs/check?id=CTD{order_id:06d}",
                        order_time + timedelta(minutes=3),
                    ),
                )
            if pay_status == "refunded":
                cur.execute(
                    """
                    INSERT INTO fiscal_receipts (
                        order_id, payment_id, receipt_type,
                        fiscal_code, qr_url, status, issued_at
                    )
                    VALUES (%s, %s, 'return', %s, %s, 'issued', %s)
                    ON CONFLICT (order_id, receipt_type) DO NOTHING
                    """,
                    (
                        order_id,
                        pay_id,
                        f"PRRO-DEMO-RET-{order_id:06d}",
                        f"https://cabinet.tax.gov.ua/cashregs/check?id=CTR{order_id:06d}",
                        order_time + timedelta(hours=18),
                    ),
                )

            outbox_status = (
                "published" if status in ("delivered", "shipped") else "pending"
            )
            cur.execute(
                """
                INSERT INTO outbox_events (
                    id, aggregate_type, aggregate_id, event_type,
                    payload_json, status, created_at
                )
                VALUES (%s, 'order', %s, %s, %s::jsonb, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    order_id,
                    f"order.{status}",
                    json.dumps(
                        {
                            "order_id": order_id,
                            "channel": channel,
                            "status": status,
                            "total": float(total),
                        },
                        ensure_ascii=False,
                    ),
                    outbox_status,
                    order_time + timedelta(minutes=4),
                ),
            )
            created_orders += 1

    # 5. Повертаємо підсумок доданих демо-записів
    return {
        "created_users": created_users,
        "created_addresses": created_addresses,
        "created_orders": created_orders,
    }


if __name__ == "__main__":
    summary = seed_demo_dataset()
    print(
        "CORPUS TERRAE demo dataset ready: "
        f"+{summary['created_users']} users, "
        f"+{summary['created_addresses']} addresses, "
        f"+{summary['created_orders']} orders."
    )
