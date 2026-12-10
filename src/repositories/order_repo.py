"""Репозиторій замовлень (ACID checkout, резерви, PSP-оплата, ПРРО, ТТН, відміна)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg

from core.exceptions import ConflictError, NotFoundError, StoreError
from db.connection import get_connection, money_float, write_outbox
from logic.auth import normalize_pib
from logic.cart import calculate_subtotal
from logic.fulfillment import get_fulfillment_strategy
from logic.payment import (
    build_fiscal_receipt,
    build_sandbox_payment,
    generate_pickup_code,
    generate_ttn,
)
from logic.promo import calculate_discount


def format_order_header(row: dict, duplicate: bool = False) -> dict:
    """Відформатувати рядок таблиці orders у чистий JSON-словник."""
    reserved_until = row.get("reserved_until")
    return {
        "id": row["id"],
        "status": row["status"],
        "channel": row.get("channel") or "web",
        "fulfillment_location_id": row.get("fulfillment_location_id"),
        "manager_note": row.get("manager_note"),
        "subtotal": money_float(row["subtotal"]),
        "discount_amount": money_float(row["discount_amount"]),
        "delivery_cost": money_float(row["delivery_cost"]),
        "total": money_float(row["total"]),
        "idempotency_key": row["idempotency_key"],
        "reserved_until": reserved_until.isoformat() if reserved_until else None,
        "created_at": row["created_at"].isoformat(),
        "duplicate": duplicate,
    }


def _release_promo_usage_in_tx(cur, promo_code_ids: list[int | None]) -> None:
    """Атомарно зменшити promo_codes.used_count для скасованих/прострочених pending."""
    counts: dict[int, int] = {}
    for raw_pid in promo_code_ids:
        if raw_pid is not None:
            pid = int(raw_pid)
            counts[pid] = counts.get(pid, 0) + 1
    if not counts:
        return

    # 1. Блокуємо рядки promo_codes в ORDER BY id FOR UPDATE (захист від Deadlock)
    sorted_ids = sorted(counts.keys())
    cur.execute(
        """
        SELECT id
        FROM promo_codes
        WHERE id = ANY(%s)
        ORDER BY id
        FOR UPDATE
        """,
        (sorted_ids,),
    )
    for pid in sorted_ids:
        cur.execute(
            """
            UPDATE promo_codes
            SET used_count = GREATEST(0, used_count - %s)
            WHERE id = %s
            """,
            (counts[pid], pid),
        )


def release_expired_reservations() -> int:
    """Атомарно зняти прострочені 15-хв резерви pending-замовлень без Deadlock."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо прострочені pending-замовлення без очікування чужих транзакцій
        cur.execute(
            """
            SELECT o.id, s.source_location_id, o.promo_code_id
            FROM orders o
            JOIN shipments s ON s.order_id = o.id
            WHERE o.status = 'pending'
              AND o.reserved_until IS NOT NULL
              AND o.reserved_until < now()
            ORDER BY o.id
            FOR UPDATE OF o SKIP LOCKED
            """
        )
        expired_rows = cur.fetchall()
        if not expired_rows:
            return 0

        expired_order_ids = [row["id"] for row in expired_rows]
        loc_by_order = {row["id"]: row["source_location_id"] for row in expired_rows}
        expired_promo_ids = [row["promo_code_id"] for row in expired_rows]

        # 2. Збираємо всі пари (location_id, variant_id) і блокуємо одним запитом
        cur.execute(
            """
            SELECT order_id, variant_id, quantity
            FROM order_items
            WHERE order_id = ANY(%s)
            ORDER BY order_id, variant_id
            """,
            (expired_order_ids,),
        )
        qty_by_inv_key: dict[tuple[int, int], int] = {}
        for item in cur.fetchall():
            inv_key = (loc_by_order[item["order_id"]], item["variant_id"])
            qty_by_inv_key[inv_key] = qty_by_inv_key.get(inv_key, 0) + item["quantity"]

        if qty_by_inv_key:
            sorted_keys = sorted(qty_by_inv_key.keys())
            lock_loc_ids = [loc_id for loc_id, _ in sorted_keys]
            lock_var_ids = [var_id for _, var_id in sorted_keys]
            cur.execute(
                """
                SELECT inv.location_id, inv.variant_id
                FROM inventory inv
                JOIN UNNEST(%s::bigint[], %s::bigint[]) AS req(location_id, variant_id)
                  ON inv.location_id = req.location_id
                 AND inv.variant_id = req.variant_id
                ORDER BY inv.location_id, inv.variant_id
                FOR UPDATE OF inv
                """,
                (lock_loc_ids, lock_var_ids),
            )
            for loc_id, var_id in sorted_keys:
                cur.execute(
                    """
                    UPDATE inventory
                    SET reserved_qty = GREATEST(0, reserved_qty - %s)
                    WHERE location_id = %s AND variant_id = %s
                    """,
                    (qty_by_inv_key[(loc_id, var_id)], loc_id, var_id),
                )

        # 3. Повертаємо лічильники promo_codes.used_count для прострочених pending
        _release_promo_usage_in_tx(cur, expired_promo_ids)

        # 4. Переводимо прострочені замовлення, доставки та платежі у стан expired
        cur.execute(
            """
            UPDATE orders
            SET status = 'expired', reserved_until = NULL
            WHERE id = ANY(%s)
            """,
            (expired_order_ids,),
        )
        cur.execute(
            "UPDATE shipments SET status = 'cancelled' WHERE order_id = ANY(%s)",
            (expired_order_ids,),
        )
        cur.execute(
            """
            UPDATE payments
            SET status = 'failed'
            WHERE order_id = ANY(%s) AND status = 'pending'
            """,
            (expired_order_ids,),
        )
        for order_id in expired_order_ids:
            write_outbox(
                cur,
                "order",
                order_id,
                "order.expired",
                {"order_id": order_id, "reason": "reservation_timeout"},
            )

    return len(expired_order_ids)


def _attach_order_relations(cur, orders_by_id: dict[int, dict]) -> None:
    """Пакетно прикріпити order_items, shipments, payments і fiscal_receipts."""
    if not orders_by_id:
        return

    order_ids = list(orders_by_id.keys())

    # 1. Завантажуємо позиції order_items одним запитом
    cur.execute(
        """
        SELECT order_id, variant_id, sku_snapshot, product_name, size_and_color,
               unit_price, quantity, line_total
        FROM order_items
        WHERE order_id = ANY(%s)
        ORDER BY id
        """,
        (order_ids,),
    )
    for item in cur.fetchall():
        orders_by_id[item["order_id"]]["items"].append(
            {
                "variant_id": item["variant_id"],
                "sku_snapshot": item["sku_snapshot"],
                "product_name": item["product_name"],
                "size_and_color": item["size_and_color"],
                "unit_price": money_float(item["unit_price"]),
                "quantity": item["quantity"],
                "line_total": money_float(item["line_total"]),
            }
        )

    # 2. Завантажуємо відправлення shipments разом із ref-полями й ПІБ отримувача
    cur.execute(
        """
        SELECT s.order_id, s.source_location_id, s.fulfillment_type, s.carrier,
               s.tracking_number, s.city_and_branch, s.delivery_city,
               s.city_ref, s.warehouse_ref, s.street_ref,
               s.recipient_last_name, s.recipient_first_name,
               s.recipient_middle_name, s.recipient_phone,
               s.status, s.shipped_at,
               l.name AS source_location_name, l.city AS source_city
        FROM shipments s
        JOIN locations l ON l.id = s.source_location_id
        WHERE s.order_id = ANY(%s)
        """,
        (order_ids,),
    )
    for ship in cur.fetchall():
        orders_by_id[ship["order_id"]]["shipment"] = {
            "source_location_id": ship["source_location_id"],
            "fulfillment_type": ship["fulfillment_type"],
            "carrier": ship["carrier"],
            "tracking_number": ship["tracking_number"],
            "city_and_branch": ship["city_and_branch"],
            "delivery_city": ship["delivery_city"],
            "city_ref": ship["city_ref"],
            "warehouse_ref": ship["warehouse_ref"],
            "street_ref": ship["street_ref"],
            "recipient_last_name": ship["recipient_last_name"],
            "recipient_first_name": ship["recipient_first_name"],
            "recipient_middle_name": ship["recipient_middle_name"],
            "recipient_phone": ship["recipient_phone"],
            "status": ship["status"],
            "shipped_at": ship["shipped_at"].isoformat()
            if ship["shipped_at"]
            else None,
            "source_location_name": ship["source_location_name"],
            "source_city": ship["source_city"],
        }

    # 3. Завантажуємо платежі payments і фіскальні чеки fiscal_receipts пакетно
    cur.execute(
        """
        SELECT order_id, provider, provider_payment_id, amount, currency, status
        FROM payments
        WHERE order_id = ANY(%s)
        ORDER BY id DESC
        """,
        (order_ids,),
    )
    for pay in cur.fetchall():
        if orders_by_id[pay["order_id"]]["payment"] is None:
            orders_by_id[pay["order_id"]]["payment"] = {
                "provider": pay["provider"],
                "provider_payment_id": pay["provider_payment_id"],
                "amount": money_float(pay["amount"]),
                "currency": pay["currency"],
                "status": pay["status"],
            }

    cur.execute(
        """
        SELECT order_id, receipt_type, fiscal_code, qr_url, status, issued_at
        FROM fiscal_receipts
        WHERE order_id = ANY(%s)
        ORDER BY id
        """,
        (order_ids,),
    )
    for rcpt in cur.fetchall():
        orders_by_id[rcpt["order_id"]]["receipts"].append(
            {
                "receipt_type": rcpt["receipt_type"],
                "fiscal_code": rcpt["fiscal_code"],
                "qr_url": rcpt["qr_url"],
                "status": rcpt["status"],
                "issued_at": rcpt["issued_at"].isoformat(),
            }
        )


def _load_full_order_by_idempotency(
    cur,
    user_id: int,
    idem_key: str,
    duplicate: bool = True,
) -> dict | None:
    """Завантажити повний JSON замовлення за (user_id, idempotency_key)."""
    cur.execute(
        """
        SELECT o.id, o.status, o.channel, o.fulfillment_location_id, o.manager_note,
               o.subtotal, o.discount_amount, o.delivery_cost,
               o.total, o.idempotency_key, o.reserved_until, o.created_at,
               pc.code AS promo_code
        FROM orders o
        LEFT JOIN promo_codes pc ON pc.id = o.promo_code_id
        WHERE o.user_id = %s AND o.idempotency_key = %s
        """,
        (user_id, idem_key),
    )
    row = cur.fetchone()
    if row is None:
        return None
    formatted = format_order_header(row, duplicate=duplicate)
    formatted["promo_code"] = row["promo_code"]
    formatted["items"] = []
    formatted["shipment"] = None
    formatted["payment"] = None
    formatted["receipts"] = []
    _attach_order_relations(cur, {formatted["id"]: formatted})
    return formatted


def _resolve_source_location(
    cur,
    mode: str,
    pickup_location_id: int | None,
) -> dict:
    """Визначити локацію виконання замовлення: Центральний склад або магазин."""
    # 1. Для самовивозу перевіряємо ID і наявність активного фізичного магазину
    if mode == "pickup":
        if not pickup_location_id:
            raise StoreError("Оберіть фізичний магазин для самовивозу")
        cur.execute(
            """
            SELECT id, code, location_type, name, city, address
            FROM locations
            WHERE id = %s AND location_type = 'store' AND is_active = TRUE
            """,
            (pickup_location_id,),
        )
        source_loc = cur.fetchone()
        if source_loc is None:
            raise NotFoundError("Обраний магазин самовивозу не знайдено")
        return source_loc

    # 2. Для доставки Новою Поштою знаходимо активний Центральний склад
    cur.execute(
        """
        SELECT id, code, location_type, name, city, address
        FROM locations
        WHERE location_type = 'warehouse' AND is_active = TRUE
        ORDER BY id LIMIT 1
        """
    )
    source_loc = cur.fetchone()
    if source_loc is None:
        raise NotFoundError("Центральний склад не знайдено")
    return source_loc


def _load_delivery_address(
    cur,
    user_id: int,
    address_id: int | None,
) -> dict | None:
    """Завантажити обрану або основну збережену адресу доставки покупця."""
    if address_id:
        cur.execute(
            """
            SELECT carrier, city, city_ref, branch_or_street, warehouse_ref,
                   street_ref, building, apartment, recipient_name,
                   recipient_last_name, recipient_first_name,
                   recipient_middle_name, recipient_phone
            FROM addresses WHERE id = %s AND user_id = %s
            """,
            (address_id, user_id),
        )
        found = cur.fetchone()
        if found is None:
            raise NotFoundError("Обрану адресу доставки не знайдено")
        return found

    cur.execute(
        """
        SELECT carrier, city, city_ref, branch_or_street, warehouse_ref,
               street_ref, building, apartment, recipient_name,
               recipient_last_name, recipient_first_name,
               recipient_middle_name, recipient_phone
        FROM addresses WHERE user_id = %s
        ORDER BY is_default DESC, id DESC LIMIT 1
        """,
        (user_id,),
    )
    return cur.fetchone()


def _compose_branch_with_house(
    branch: str,
    building: str | None,
    apartment: str | None,
) -> str:
    """Доповнити вулицю кур'єрської доставки номером будинку та квартири."""
    clean_branch = branch.strip()
    clean_bldg = (building or "").strip()
    clean_apt = (apartment or "").strip()
    if clean_bldg and f"буд. {clean_bldg}" not in clean_branch:
        clean_branch = f"{clean_branch}, буд. {clean_bldg}"
    if clean_apt and f"кв. {clean_apt}" not in clean_branch:
        clean_branch = f"{clean_branch}, кв. {clean_apt}"
    return clean_branch


def checkout_order(
    user_id: int,
    promo_code: str | None = None,
    address_id: int | None = None,
    idempotency_key: str | None = None,
    provider: str = "bogus_bank_sandbox",
    payment_method: str = "online_card",
    fulfillment_type: str = "delivery",
    pickup_location_id: int | None = None,
    carrier: str | None = None,
    delivery_city: str | None = None,
    delivery_branch: str | None = None,
    recipient_name: str | None = None,
    *,
    city_ref: str | None = None,
    warehouse_ref: str | None = None,
    street_ref: str | None = None,
    building: str | None = None,
    apartment: str | None = None,
    recipient_last_name: str | None = None,
    recipient_first_name: str | None = None,
    recipient_middle_name: str | None = None,
    recipient_phone: str | None = None,
    save_address: bool = True,
) -> dict:
    """ACID-оформлення: звільнення прострочених резервів + резерв/COD + ПІБ."""
    idem_key = (idempotency_key or "").strip() or f"ord-{user_id}-{uuid.uuid4().hex}"
    strategy = get_fulfillment_strategy(fulfillment_type)
    mode = strategy.mode
    is_cod = payment_method == "cod" or provider == "cod"

    # 0. Звільняємо прострочені резерви перед перевіркою залишків
    release_expired_reservations()

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Перевіряємо ідемпотентність: дубль повертає повний JSON замовлення
            existing = _load_full_order_by_idempotency(
                cur, user_id, idem_key, duplicate=True
            )
            if existing is not None:
                return existing

            # 2. Блокуємо рядки кошика користувача FOR UPDATE проти гонки чекауту
            cur.execute(
                """
                SELECT c.id
                FROM cart_items c
                WHERE c.user_id = %s
                ORDER BY c.id
                FOR UPDATE
                """,
                (user_id,),
            )
            locked_cart_rows = cur.fetchall()
            if not locked_cart_rows:
                existing_after_wait = _load_full_order_by_idempotency(
                    cur, user_id, idem_key, duplicate=True
                )
                if existing_after_wait is not None:
                    return existing_after_wait
                raise StoreError("Кошик порожній — додайте речі перед оформленням")

            # 3. Завантажуємо профіль покупця, точку виконання і позиції кошика
            cur.execute(
                """
                SELECT id, full_name, last_name, first_name, middle_name, phone
                FROM users WHERE id = %s
                """,
                (user_id,),
            )
            buyer = cur.fetchone() or {}

            source_loc = _resolve_source_location(cur, mode, pickup_location_id)
            cur.execute(
                """
                SELECT pv.id AS variant_id, pv.sku, pv.size, pv.color, pv.price,
                       pv.is_active AS variant_is_active,
                       p.name, p.is_active, c.quantity
                FROM cart_items c
                JOIN product_variants pv ON pv.id = c.variant_id
                JOIN products p ON p.id = pv.product_id
                WHERE c.user_id = %s AND p.status = 'published'
                ORDER BY pv.id
                """,
                (user_id,),
            )
            items_to_buy = cur.fetchall()
            if not items_to_buy:
                raise StoreError("Кошик порожній — додайте речі перед оформленням")

            for item in items_to_buy:
                if not item["is_active"] or not item["variant_is_active"]:
                    raise StoreError(
                        f"Товар «{item['name']}» ({item['size']}) "
                        "наразі недоступний для замовлення"
                    )

            # 3. Блокуємо inventory в ORDER BY variant_id FOR UPDATE і звіряємо залишки
            variant_ids = [item["variant_id"] for item in items_to_buy]
            cur.execute(
                """
                SELECT variant_id, stock_qty, reserved_qty
                FROM inventory
                WHERE location_id = %s AND variant_id = ANY(%s)
                ORDER BY variant_id
                FOR UPDATE
                """,
                (source_loc["id"], variant_ids),
            )
            inv_by_var = {row["variant_id"]: row for row in cur.fetchall()}

            for item in items_to_buy:
                inv = inv_by_var.get(item["variant_id"])
                available = (inv["stock_qty"] - inv["reserved_qty"]) if inv else 0
                if item["quantity"] > available:
                    raise ConflictError(
                        f"У «{source_loc['name']}» доступно лише {available} шт. "
                        f"«{item['name']}» ({item['size']})"
                    )

            # 4. Рахуємо підсумок, блокуємо промокод FOR UPDATE й перевіряємо ліміти
            subtotal = calculate_subtotal(items_to_buy)
            promo_row = None
            user_promo_uses = 0
            if promo_code and promo_code.strip():
                cur.execute(
                    """
                    SELECT id, code, discount_type, discount_value,
                           min_order_total, valid_until,
                           is_active, max_uses, used_count, per_user_limit
                    FROM promo_codes
                    WHERE UPPER(code) = UPPER(%s)
                    FOR UPDATE
                    """,
                    (promo_code.strip(),),
                )
                promo_row = cur.fetchone()
                if promo_row is None:
                    raise StoreError(f"Промокод «{promo_code.strip()}» не знайдено")

                cur.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM orders
                    WHERE user_id = %s
                      AND promo_code_id = %s
                      AND status NOT IN ('cancelled', 'expired')
                    """,
                    (user_id, promo_row["id"]),
                )
                user_promo_uses = int(cur.fetchone()["cnt"])

            try:
                discount = calculate_discount(
                    subtotal,
                    promo_row,
                    user_used_count=user_promo_uses,
                )
            except ValueError as err:
                raise StoreError(str(err)) from err

            if promo_row is not None:
                cur.execute(
                    """
                    UPDATE promo_codes
                    SET used_count = used_count + 1
                    WHERE id = %s
                      AND (max_uses IS NULL OR used_count < max_uses)
                    RETURNING used_count
                    """,
                    (promo_row["id"],),
                )
                if cur.fetchone() is None:
                    raise ConflictError("Ліміт використань промокоду вичерпано.")

            delivery_cost = strategy.calculate_cost(subtotal - discount)
            total = (subtotal - discount + delivery_cost).quantize(Decimal("0.01"))

            # 5. Валідуємо адресу й отримувача ДО списання/резервування inventory
            addr = None
            resolved_city: str | None = source_loc["city"]
            resolved_city_ref = (city_ref or "").strip() or None
            resolved_wh_ref = (warehouse_ref or "").strip() or None
            resolved_street_ref = (street_ref or "").strip() or None

            if mode == "delivery":
                clean_city = (delivery_city or "").strip()
                clean_branch = _compose_branch_with_house(
                    delivery_branch or "", building, apartment
                )
                clean_carrier = (carrier or "").strip() or "NovaPoshta"
                if clean_city and clean_branch:
                    addr = {
                        "carrier": clean_carrier,
                        "city": clean_city,
                        "branch_or_street": clean_branch,
                        "city_ref": resolved_city_ref,
                        "warehouse_ref": resolved_wh_ref,
                        "street_ref": resolved_street_ref,
                    }
                    resolved_city = clean_city
                else:
                    addr = _load_delivery_address(cur, user_id, address_id)
                    if addr is not None:
                        resolved_city = addr["city"]
                        resolved_city_ref = resolved_city_ref or addr.get("city_ref")
                        resolved_wh_ref = resolved_wh_ref or addr.get("warehouse_ref")
                        resolved_street_ref = resolved_street_ref or addr.get(
                            "street_ref"
                        )

            resolved_carrier, city_branch = strategy.build_shipment_meta(
                source_loc, addr
            )

            # 6. Нормалізуємо роздільне ПІБ і телефон (запит -> адреса -> профіль)
            has_req_pib = bool(
                (recipient_last_name or "").strip()
                or (recipient_first_name or "").strip()
                or (recipient_name or "").strip()
            )
            if has_req_pib:
                rec_ln, rec_fn, rec_mn, rec_full = normalize_pib(
                    last_name=recipient_last_name,
                    first_name=recipient_first_name,
                    middle_name=recipient_middle_name,
                    full_name=recipient_name,
                    default_first_name="Отримувач",
                )
            elif addr and (
                (addr.get("recipient_last_name") or "").strip()
                or (addr.get("recipient_first_name") or "").strip()
                or (addr.get("recipient_name") or "").strip()
            ):
                rec_ln, rec_fn, rec_mn, rec_full = normalize_pib(
                    last_name=addr.get("recipient_last_name"),
                    first_name=addr.get("recipient_first_name"),
                    middle_name=addr.get("recipient_middle_name"),
                    full_name=addr.get("recipient_name"),
                    default_first_name="Отримувач",
                )
            else:
                rec_ln, rec_fn, rec_mn, rec_full = normalize_pib(
                    last_name=buyer.get("last_name"),
                    first_name=buyer.get("first_name"),
                    middle_name=buyer.get("middle_name"),
                    full_name=buyer.get("full_name"),
                    default_first_name="Отримувач",
                )

            rec_phone = (
                (recipient_phone or "").strip()
                or ((addr or {}).get("recipient_phone") or "").strip()
                or (buyer.get("phone") or "").strip()
            )

            # 7. Зберігаємо нову структуровану адресу покупця, якщо введено вручну
            if (
                mode == "delivery"
                and save_address
                and (delivery_city or "").strip()
                and (delivery_branch or "").strip()
            ):
                clean_city = (delivery_city or "").strip()
                clean_branch = _compose_branch_with_house(
                    delivery_branch or "", building, apartment
                )
                cur.execute(
                    """
                    SELECT id FROM addresses
                    WHERE user_id = %s AND carrier = %s
                      AND city = %s AND branch_or_street = %s
                    LIMIT 1
                    """,
                    (user_id, resolved_carrier, clean_city, clean_branch),
                )
                if cur.fetchone() is None:
                    cur.execute(
                        """
                        INSERT INTO addresses (
                            user_id, carrier, city, city_ref, branch_or_street,
                            warehouse_ref, street_ref, building, apartment,
                            recipient_name, recipient_last_name,
                            recipient_first_name, recipient_middle_name,
                            recipient_phone, is_default
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, FALSE
                        )
                        """,
                        (
                            user_id,
                            resolved_carrier,
                            clean_city,
                            resolved_city_ref,
                            clean_branch,
                            resolved_wh_ref,
                            resolved_street_ref,
                            (building or "").strip() or None,
                            (apartment or "").strip() or None,
                            rec_full,
                            rec_ln,
                            rec_fn,
                            rec_mn,
                            rec_phone,
                        ),
                    )

            # 8. Оновлюємо inventory: для COD одразу списуємо, для онлайн — резерв 15 хв
            for item in items_to_buy:
                if is_cod:
                    cur.execute(
                        """
                        UPDATE inventory
                        SET stock_qty = stock_qty - %s
                        WHERE location_id = %s AND variant_id = %s
                        """,
                        (item["quantity"], source_loc["id"], item["variant_id"]),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE inventory
                        SET reserved_qty = reserved_qty + %s
                        WHERE location_id = %s AND variant_id = %s
                        """,
                        (item["quantity"], source_loc["id"], item["variant_id"]),
                    )

            # 9. Зберігаємо заголовок замовлення та фіксовані позиції order_items
            reserved_until = (
                None if is_cod else datetime.now(UTC) + timedelta(minutes=15)
            )
            initial_status = "packing" if is_cod else "pending"
            cur.execute(
                """
                INSERT INTO orders (
                    user_id, created_by_user_id, fulfillment_location_id,
                    promo_code_id, channel, status, subtotal, discount_amount,
                    delivery_cost, total, idempotency_key, reserved_until
                )
                VALUES (%s, %s, %s, %s, 'web', %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, status, channel, fulfillment_location_id, manager_note,
                          subtotal, discount_amount, delivery_cost,
                          total, idempotency_key, reserved_until, created_at
                """,
                (
                    user_id,
                    user_id,
                    source_loc["id"],
                    promo_row["id"] if promo_row else None,
                    initial_status,
                    subtotal,
                    discount,
                    delivery_cost,
                    total,
                    idem_key,
                    reserved_until,
                ),
            )
            order = cur.fetchone()

            saved_items = []
            for item in items_to_buy:
                unit_price = Decimal(str(item["price"]))
                line_total = (unit_price * item["quantity"]).quantize(Decimal("0.01"))
                size_and_color = f"{item['size']} · {item['color']}"
                cur.execute(
                    """
                    INSERT INTO order_items (
                        order_id, variant_id, sku_snapshot, product_name,
                        size_and_color, unit_price, quantity, line_total
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        order["id"],
                        item["variant_id"],
                        item["sku"],
                        item["name"],
                        size_and_color,
                        unit_price,
                        item["quantity"],
                        line_total,
                    ),
                )
                saved_items.append(
                    {
                        "variant_id": item["variant_id"],
                        "sku_snapshot": item["sku"],
                        "product_name": item["name"],
                        "size_and_color": size_and_color,
                        "unit_price": money_float(unit_price),
                        "quantity": item["quantity"],
                        "line_total": money_float(line_total),
                    }
                )

            # 10. Зберігаємо shipments (з ПІБ і ref-кодами) та платіжний намір payments
            tracking_no = None
            ship_status = "created"
            if is_cod:
                if mode == "pickup":
                    tracking_no = generate_pickup_code(source_loc["code"], order["id"])
                    ship_status = "ready_for_pickup"
                else:
                    tracking_no = generate_ttn(resolved_carrier)
                    ship_status = "created"

            cur.execute(
                """
                INSERT INTO shipments (
                    order_id, source_location_id, fulfillment_type, carrier,
                    tracking_number, city_and_branch, delivery_city,
                    city_ref, warehouse_ref, street_ref,
                    recipient_last_name, recipient_first_name,
                    recipient_middle_name, recipient_phone, status
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING id, source_location_id, fulfillment_type, carrier,
                          tracking_number, city_and_branch, delivery_city,
                          city_ref, warehouse_ref, street_ref,
                          recipient_last_name, recipient_first_name,
                          recipient_middle_name, recipient_phone, status
                """,
                (
                    order["id"],
                    source_loc["id"],
                    mode,
                    resolved_carrier,
                    tracking_no,
                    city_branch,
                    resolved_city,
                    resolved_city_ref,
                    resolved_wh_ref,
                    resolved_street_ref,
                    rec_ln,
                    rec_fn,
                    rec_mn,
                    rec_phone,
                    ship_status,
                ),
            )
            shipment = cur.fetchone()
            shipment["source_location_name"] = source_loc["name"]

            pay_provider = "cod" if is_cod else provider
            pay_meta = build_sandbox_payment(order["id"], total, provider=pay_provider)
            cur.execute(
                """
                INSERT INTO payments (
                    order_id, provider, provider_payment_id, amount, currency, status
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, provider, provider_payment_id, amount, currency, status
                """,
                (
                    pay_meta["order_id"],
                    pay_meta["provider"],
                    pay_meta["provider_payment_id"],
                    pay_meta["amount"],
                    pay_meta["currency"],
                    pay_meta["status"],
                ),
            )
            payment = cur.fetchone()
            payment["amount"] = money_float(payment["amount"])

            # 11. Публікуємо подію order.created в outbox_events та очищуємо кошик
            event_id = write_outbox(
                cur,
                "order",
                order["id"],
                "order.created",
                {
                    "order_id": order["id"],
                    "channel": "web",
                    "fulfillment_type": mode,
                    "source_location": source_loc["name"],
                    "total": money_float(total),
                },
            )
            cur.execute("DELETE FROM cart_items WHERE user_id = %s", (user_id,))

            result = format_order_header(order)
            result["promo_code"] = promo_row["code"] if promo_row else None
            result["items"] = saved_items
            result["shipment"] = shipment
            result["payment"] = payment
            result["receipts"] = []
            result["outbox_event_id"] = event_id
            return result
    except psycopg.errors.UniqueViolation as err:
        with get_connection() as conn, conn.cursor() as cur:
            dup = _load_full_order_by_idempotency(
                cur, user_id, idem_key, duplicate=True
            )
            if dup is not None:
                return dup
        raise ConflictError("Конфлікт унікальності при оформленні замовлення") from err


def _expire_locked_order_in_tx(
    cur,
    order_id: int,
    *,
    promo_code_id: int | None = None,
) -> None:
    """Перевести заблоковане прострочене замовлення в expired і звільнити резерв."""
    # 1. Звільняємо зарезервовані залишки на локації відправлення під FOR UPDATE
    resolved_promo_id = promo_code_id
    if resolved_promo_id is None:
        cur.execute(
            "SELECT promo_code_id FROM orders WHERE id = %s",
            (order_id,),
        )
        ord_row = cur.fetchone()
        if ord_row is not None:
            resolved_promo_id = ord_row["promo_code_id"]

    cur.execute(
        "SELECT source_location_id FROM shipments WHERE order_id = %s",
        (order_id,),
    )
    ship_row = cur.fetchone()
    if ship_row:
        cur.execute(
            """
            SELECT variant_id, quantity
            FROM order_items
            WHERE order_id = %s
            ORDER BY variant_id
            """,
            (order_id,),
        )
        items = cur.fetchall()
        variant_ids = [item["variant_id"] for item in items]
        if variant_ids:
            cur.execute(
                """
                SELECT variant_id
                FROM inventory
                WHERE location_id = %s AND variant_id = ANY(%s)
                ORDER BY variant_id
                FOR UPDATE
                """,
                (ship_row["source_location_id"], variant_ids),
            )
            for item in items:
                cur.execute(
                    """
                    UPDATE inventory
                    SET reserved_qty = GREATEST(0, reserved_qty - %s)
                    WHERE location_id = %s AND variant_id = %s
                    """,
                    (
                        item["quantity"],
                        ship_row["source_location_id"],
                        item["variant_id"],
                    ),
                )

    # 2. Повертаємо лічильник промокоду та переводимо замовлення у стан expired
    _release_promo_usage_in_tx(cur, [resolved_promo_id])
    cur.execute(
        "UPDATE orders SET status = 'expired', reserved_until = NULL WHERE id = %s",
        (order_id,),
    )
    cur.execute(
        "UPDATE shipments SET status = 'cancelled' WHERE order_id = %s",
        (order_id,),
    )
    cur.execute(
        """
        UPDATE payments SET status = 'failed'
        WHERE order_id = %s AND status = 'pending'
        """,
        (order_id,),
    )
    write_outbox(
        cur,
        "order",
        order_id,
        "order.expired",
        {"order_id": order_id, "reason": "reservation_timeout"},
    )


def pay_order_sandbox(
    user_id: int,
    order_id: int,
    outcome: str = "approve",
    test_scenario: str | None = None,
) -> dict:
    """Оплата (Bogus Bank PSP): перевірка резерву + FOR UPDATE + ПРРО/ТТН."""
    expired_triggered = False
    declined_triggered = False

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо замовлення FOR UPDATE для обох сценаріїв (approve і decline)
        cur.execute(
            """
            SELECT id, status, total, reserved_until, promo_code_id
            FROM orders
            WHERE id = %s AND user_id = %s
            FOR UPDATE
            """,
            (order_id, user_id),
        )
        order = cur.fetchone()
        if order is None:
            raise NotFoundError(
                "Замовлення не знайдено або воно належить іншому покупцю"
            )
        if order["status"] != "pending":
            raise ConflictError(
                f"Оплата неможлива: поточний статус «{order['status']}»"
            )

        cur.execute(
            """
            SELECT id, provider, status
            FROM payments
            WHERE order_id = %s
            ORDER BY id DESC
            LIMIT 1
            FOR UPDATE
            """,
            (order_id,),
        )
        existing_payment = cur.fetchone()
        if existing_payment is None:
            raise ConflictError("Для замовлення не знайдено платіжного наміру")
        if existing_payment["provider"] == "corpus_bank":
            raise ConflictError(
                "Це замовлення оплачується через платіжний шлюз CORPUS BANK, "
                "а не через тестову заглушку."
            )
        if existing_payment["provider"] not in (
            "bogus_bank_sandbox",
            "monobank_sandbox",
            "liqpay_sandbox",
            "stripe_sandbox",
        ):
            raise ConflictError(
                "Тестова онлайн-оплата недоступна для способу оплати "
                f"«{existing_payment['provider']}»."
            )

        # 2. Перевіряємо термін резерву (15 хв): якщо минув — фіксуємо expired
        if order["reserved_until"] is not None and order[
            "reserved_until"
        ] < datetime.now(UTC):
            _expire_locked_order_in_tx(
                cur, order_id, promo_code_id=order["promo_code_id"]
            )
            expired_triggered = True
        elif outcome == "decline":
            # 3. Для decline фіксуємо невдалу спробу оплати й подію в outbox_events
            cur.execute(
                """
                UPDATE payments SET status = 'failed'
                WHERE id = %s
                RETURNING id
                """,
                (existing_payment["id"],),
            )
            pay_row = cur.fetchone()
            if pay_row:
                write_outbox(
                    cur,
                    "payment",
                    pay_row["id"],
                    "payment.failed",
                    {
                        "order_id": order_id,
                        "reason": "bogus_bank_declined",
                        "test_scenario": test_scenario,
                    },
                )
            declined_triggered = True
        else:
            # 4. Блокуємо inventory в ORDER BY variant_id FOR UPDATE і списуємо резерв
            cur.execute(
                """
                SELECT s.source_location_id, s.fulfillment_type, s.carrier,
                       l.code AS location_code, l.name AS location_name
                FROM shipments s
                JOIN locations l ON l.id = s.source_location_id
                WHERE s.order_id = %s
                """,
                (order_id,),
            )
            ship_meta = cur.fetchone()

            cur.execute(
                """
                SELECT variant_id, quantity
                FROM order_items
                WHERE order_id = %s
                ORDER BY variant_id
                """,
                (order_id,),
            )
            order_items = cur.fetchall()
            variant_ids = [row["variant_id"] for row in order_items]
            if variant_ids:
                cur.execute(
                    """
                    SELECT variant_id
                    FROM inventory
                    WHERE location_id = %s AND variant_id = ANY(%s)
                    ORDER BY variant_id
                    FOR UPDATE
                    """,
                    (ship_meta["source_location_id"], variant_ids),
                )
            for row in order_items:
                cur.execute(
                    """
                    UPDATE inventory
                    SET stock_qty = stock_qty - %s,
                        reserved_qty = GREATEST(0, reserved_qty - %s)
                    WHERE location_id = %s AND variant_id = %s
                    """,
                    (
                        row["quantity"],
                        row["quantity"],
                        ship_meta["source_location_id"],
                        row["variant_id"],
                    ),
                )

            # 5. Оновлюємо payments, orders та shipments (ТТН або код самовивозу)
            cur.execute(
                """
                UPDATE payments
                SET status = 'succeeded'
                WHERE id = %s
                RETURNING id, provider, provider_payment_id, amount, currency, status
                """,
                (existing_payment["id"],),
            )
            payment = cur.fetchone()
            payment["amount"] = money_float(payment["amount"])

            cur.execute(
                """
                UPDATE orders
                SET status = 'paid', reserved_until = NULL
                WHERE id = %s
                """,
                (order_id,),
            )

            strategy = get_fulfillment_strategy(ship_meta["fulfillment_type"])
            tracking, ship_status = strategy.issue_dispatch(
                ship_meta["location_code"], ship_meta["carrier"], order_id
            )
            cur.execute(
                """
                UPDATE shipments
                SET tracking_number = %s, status = %s, shipped_at = now()
                WHERE order_id = %s
                RETURNING fulfillment_type, carrier, tracking_number,
                          city_and_branch, status
                """,
                (tracking, ship_status, order_id),
            )
            shipment = cur.fetchone()
            shipment["source_location_name"] = ship_meta["location_name"]

            # 6. Зберігаємо фіскальний чек ПРРО ідемпотентно через ON CONFLICT
            rcpt = build_fiscal_receipt(order_id, payment["id"], receipt_type="sell")
            cur.execute(
                """
                INSERT INTO fiscal_receipts (
                    order_id, payment_id, receipt_type, fiscal_code, qr_url, status
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (order_id, receipt_type) DO NOTHING
                RETURNING id, receipt_type, fiscal_code, qr_url, status, issued_at
                """,
                (
                    rcpt["order_id"],
                    rcpt["payment_id"],
                    rcpt["receipt_type"],
                    rcpt["fiscal_code"],
                    rcpt["qr_url"],
                    rcpt["status"],
                ),
            )
            receipt = cur.fetchone()
            if receipt is None:
                cur.execute(
                    """
                    SELECT id, receipt_type, fiscal_code, qr_url, status, issued_at
                    FROM fiscal_receipts
                    WHERE order_id = %s AND receipt_type = 'sell'
                    """,
                    (order_id,),
                )
                receipt = cur.fetchone()
            receipt["issued_at"] = receipt["issued_at"].isoformat()

            # 7. Публікуємо події оплати (із test_scenario) та фіскалізації в outbox
            write_outbox(
                cur,
                "payment",
                payment["id"],
                "payment.succeeded",
                {
                    "order_id": order_id,
                    "source_location": ship_meta["location_name"],
                    "tracking_number": tracking,
                    "test_scenario": test_scenario,
                },
            )
            write_outbox(
                cur,
                "receipt",
                receipt["id"],
                "receipt.issued",
                {"order_id": order_id, "fiscal_code": receipt["fiscal_code"]},
            )

            result = {
                "order_id": order_id,
                "status": "paid",
                "payment": payment,
                "shipment": shipment,
                "receipt": receipt,
            }

    if expired_triggered:
        raise ConflictError(
            "Термін резерву замовлення (15 хв) минув. Оформіть замовлення повторно."
        )
    if declined_triggered:
        raise StoreError(
            "Bogus Bank відхилив оплату (тестовий код 2: відмова банку-емітента). "
            "Використайте код 1 для підтвердження або оберіть оплату при отриманні.",
            status_code=402,
        )

    release_expired_reservations()
    return result


def cancel_order(user_id: int, order_id: int) -> dict:
    """Скасувати замовлення покупця до відправлення і повернути залишок у inventory."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Перевіряємо власника і статус замовлення під блокуванням FOR UPDATE
        cur.execute(
            """
            SELECT id, status, total, promo_code_id
            FROM orders
            WHERE id = %s AND user_id = %s
            FOR UPDATE
            """,
            (order_id, user_id),
        )
        order = cur.fetchone()
        if order is None:
            raise NotFoundError(
                "Замовлення не знайдено або воно належить іншому покупцю"
            )
        if order["status"] in ("shipped", "delivered"):
            raise ConflictError(
                "Замовлення вже відправлено або доставлено — скасування неможливе"
            )
        if order["status"] not in ("pending", "paid", "packing"):
            raise ConflictError("Це замовлення вже скасоване або повернене")

        cur.execute(
            "SELECT source_location_id, status FROM shipments WHERE order_id = %s",
            (order_id,),
        )
        shipment = cur.fetchone()
        if shipment["status"] == "delivered" or (
            order["status"] == "packing" and shipment["status"] == "in_transit"
        ):
            raise ConflictError(
                "Замовлення вже передано в доставку або доставлено — "
                "скасування неможливе"
            )

        cur.execute(
            """
            SELECT id, provider, provider_payment_id, status
            FROM payments
            WHERE order_id = %s
            ORDER BY id DESC
            LIMIT 1
            FOR UPDATE
            """,
            (order_id,),
        )
        payment = cur.fetchone()

        source_loc_id = shipment["source_location_id"]
        was_paid = order["status"] == "paid" or (
            payment is not None and payment["status"] == "succeeded"
        )
        stock_was_deducted = order["status"] in ("paid", "packing")

        # 2. Блокуємо inventory в ORDER BY variant_id FOR UPDATE і відновлюємо залишки
        cur.execute(
            """
            SELECT variant_id, quantity
            FROM order_items
            WHERE order_id = %s
            ORDER BY variant_id
            """,
            (order_id,),
        )
        items = cur.fetchall()
        variant_ids = [row["variant_id"] for row in items]
        if variant_ids:
            cur.execute(
                """
                SELECT variant_id
                FROM inventory
                WHERE location_id = %s AND variant_id = ANY(%s)
                ORDER BY variant_id
                FOR UPDATE
                """,
                (source_loc_id, variant_ids),
            )
        for row in items:
            if stock_was_deducted:
                cur.execute(
                    """
                    UPDATE inventory
                    SET stock_qty = stock_qty + %s
                    WHERE location_id = %s AND variant_id = %s
                    """,
                    (row["quantity"], source_loc_id, row["variant_id"]),
                )
            else:
                cur.execute(
                    """
                    UPDATE inventory
                    SET reserved_qty = GREATEST(0, reserved_qty - %s)
                    WHERE location_id = %s AND variant_id = %s
                    """,
                    (row["quantity"], source_loc_id, row["variant_id"]),
                )

        # 3. Для неоплаченого замовлення повертаємо лічильник promo_codes.used_count
        if not was_paid and order["promo_code_id"] is not None:
            _release_promo_usage_in_tx(cur, [order["promo_code_id"]])

        # 4. Оновлюємо статуси orders, shipments, payments і видаємо чек повернення
        new_status = "refunded" if was_paid else "cancelled"
        cur.execute(
            """
            UPDATE orders
            SET status = %s, reserved_until = NULL
            WHERE id = %s
            RETURNING id, status, total
            """,
            (new_status, order_id),
        )
        updated = cur.fetchone()
        updated["total"] = money_float(updated["total"])

        cur.execute(
            "UPDATE shipments SET status = 'cancelled' WHERE order_id = %s",
            (order_id,),
        )

        if was_paid and payment is not None:
            cur.execute(
                """
                UPDATE payments SET status = 'refunded'
                WHERE id = %s
                RETURNING id, provider, provider_payment_id
                """,
                (payment["id"],),
            )
            pay_row = cur.fetchone()
            if pay_row:
                updated["payment_provider"] = pay_row["provider"]
                updated["provider_payment_id"] = pay_row["provider_payment_id"]
                ret = build_fiscal_receipt(
                    order_id, pay_row["id"], receipt_type="return"
                )
                cur.execute(
                    """
                    INSERT INTO fiscal_receipts (
                        order_id, payment_id, receipt_type,
                        fiscal_code, qr_url, status
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (order_id, receipt_type) DO NOTHING
                    """,
                    (
                        ret["order_id"],
                        ret["payment_id"],
                        ret["receipt_type"],
                        ret["fiscal_code"],
                        ret["qr_url"],
                        ret["status"],
                    ),
                )
        elif payment is not None:
            cur.execute(
                "UPDATE payments SET status = 'failed' WHERE id = %s",
                (payment["id"],),
            )

        # 4. Публікуємо подію скасування в outbox_events і повертаємо оновлений статус
        write_outbox(
            cur,
            "order",
            order_id,
            f"order.{new_status}",
            {"order_id": order_id, "was_paid": was_paid},
        )
        return updated


def get_order_for_bank_session(user_id: int, order_id: int) -> dict:
    """Перевірити власника і статус pending перед створенням інвойсу в CORPUS BANK."""
    release_expired_reservations()
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT o.id, o.status, o.total, o.reserved_until,
                   p.provider, p.provider_payment_id
            FROM orders o
            LEFT JOIN payments p ON p.order_id = o.id
            WHERE o.id = %s AND o.user_id = %s
            ORDER BY p.id DESC
            LIMIT 1
            """,
            (order_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFoundError(
                "Замовлення не знайдено або воно належить іншому покупцю"
            )
        if row["status"] != "pending":
            raise ConflictError(
                f"Оплата в банку неможлива: статус замовлення «{row['status']}»"
            )
        return {
            "id": row["id"],
            "total": Decimal(str(row["total"])),
            "provider": row["provider"],
            "provider_payment_id": row["provider_payment_id"],
        }


def attach_bank_invoice(order_id: int, invoice_id: str) -> None:
    """Прив'язати UUID-інвойсу CORPUS BANK лише до pending-замовлення й платежу."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо замовлення FOR UPDATE і перевіряємо, що воно досі pending
        cur.execute(
            """
            SELECT status
            FROM orders
            WHERE id = %s
            FOR UPDATE
            """,
            (order_id,),
        )
        order = cur.fetchone()
        if order is None:
            raise NotFoundError("Замовлення не знайдено")
        if order["status"] != "pending":
            raise ConflictError(
                f"Неможливо прив'язати інвойс: статус замовлення «{order['status']}»"
            )

        # 2. Оновлюємо платіж із суворим захистом статусу pending в orders і payments
        cur.execute(
            """
            UPDATE payments p
            SET provider = 'corpus_bank',
                provider_payment_id = %s,
                status = 'pending'
            FROM orders o
            WHERE p.order_id = o.id
              AND o.id = %s
              AND o.status = 'pending'
              AND p.status = 'pending'
            RETURNING p.id
            """,
            (invoice_id, order_id),
        )
        if cur.fetchone() is None:
            raise ConflictError(
                "Неможливо прив'язати інвойс: платіж уже не перебуває у статусі pending"
            )


def record_refund_retry_outbox(
    *,
    order_id: int,
    invoice_id: str,
    reason: str,
    error: str,
) -> str:
    """Зберегти подію payment.refund_retry_required в outbox_events при збої рефанду."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Додаємо задачу повторного банківського повернення в Transactional Outbox
        return write_outbox(
            cur,
            "order",
            order_id,
            "payment.refund_retry_required",
            {
                "order_id": order_id,
                "invoice_id": invoice_id,
                "reason": reason,
                "error": error,
            },
        )


def settle_order_from_bank_webhook(
    *,
    order_id: int,
    invoice_id: str,
    event_type: str,
    amount: Decimal | None = None,
    bank_receipt_code: str | None = None,
    reason: str | None = None,
) -> dict:
    """Обробити підписаний HMAC-вебхук CORPUS BANK у єдиній ACID-транзакції."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо замовлення FOR UPDATE і відсіюємо незнайомі типи подій
        cur.execute(
            """
            SELECT id, status, total, reserved_until, promo_code_id
            FROM orders
            WHERE id = %s
            FOR UPDATE
            """,
            (order_id,),
        )
        order = cur.fetchone()
        if order is None:
            raise NotFoundError(f"Замовлення №{order_id} не знайдено для вебхука")

        if event_type not in ("invoice.paid", "invoice.declined"):
            return {"ok": True, "ignored_event": event_type}

        # 2. Блокуємо платіж FOR UPDATE і звіряємо invoice_id та суму вебхука
        cur.execute(
            """
            SELECT id, provider, provider_payment_id, status
            FROM payments
            WHERE order_id = %s
            ORDER BY id DESC
            LIMIT 1
            FOR UPDATE
            """,
            (order_id,),
        )
        payment_row = cur.fetchone()

        attached_id = (
            (payment_row["provider_payment_id"] or "").strip() if payment_row else ""
        )
        if (
            payment_row is not None
            and attached_id
            and not attached_id.startswith("PSP-")
            and attached_id != invoice_id
        ):
            raise ConflictError(
                "Ідентифікатор інвойсу у вебхуку не збігається "
                "з прив'язаним платежем замовлення"
            )

        if amount is not None:
            received_amount = Decimal(str(amount))
            if not received_amount.is_finite():
                raise StoreError("Некоректна сума у вебхуку CORPUS BANK")
            expected_total = Decimal(str(order["total"]))
            if abs(received_amount - expected_total) > Decimal("0.01"):
                raise StoreError(
                    f"Сума у вебхуку ({received_amount}) не збігається "
                    f"із сумою замовлення ({expected_total})"
                )

        if event_type == "invoice.declined":
            if order["status"] == "pending":
                if payment_row is not None and payment_row["status"] == "failed":
                    return {
                        "ok": True,
                        "order_id": order_id,
                        "status": order["status"],
                        "already_failed": True,
                    }
                if payment_row is not None:
                    cur.execute(
                        """
                        UPDATE payments
                        SET status = 'failed', provider = 'corpus_bank',
                            provider_payment_id = %s
                        WHERE id = %s
                        RETURNING id
                        """,
                        (invoice_id, payment_row["id"]),
                    )
                    updated_pay = cur.fetchone()
                    if updated_pay:
                        write_outbox(
                            cur,
                            "payment",
                            updated_pay["id"],
                            "payment.failed",
                            {
                                "order_id": order_id,
                                "provider": "corpus_bank",
                                "invoice_id": invoice_id,
                                "reason": reason or "declined_by_bank",
                            },
                        )
            return {"ok": True, "order_id": order_id, "status": order["status"]}

        if order["status"] == "paid":
            return {"ok": True, "order_id": order_id, "already_paid": True}
        if order["status"] in ("expired", "cancelled"):
            late_reason = (
                "order_cancelled_before_webhook"
                if order["status"] == "cancelled"
                else "order_expired_before_webhook"
            )
            write_outbox(
                cur,
                "order",
                order_id,
                "payment.late_webhook_refund_needed",
                {
                    "order_id": order_id,
                    "invoice_id": invoice_id,
                    "bank_receipt_code": bank_receipt_code,
                    "reason": late_reason,
                },
            )
            return {
                "ok": True,
                "order_id": order_id,
                "skipped_status": order["status"],
                "refund_needed": True,
                "invoice_id": invoice_id,
            }
        if order["status"] != "pending":
            return {"ok": True, "order_id": order_id, "skipped_status": order["status"]}

        if order["reserved_until"] is not None and order[
            "reserved_until"
        ] < datetime.now(UTC):
            _expire_locked_order_in_tx(
                cur, order_id, promo_code_id=order["promo_code_id"]
            )
            write_outbox(
                cur,
                "order",
                order_id,
                "payment.late_webhook_refund_needed",
                {
                    "order_id": order_id,
                    "invoice_id": invoice_id,
                    "bank_receipt_code": bank_receipt_code,
                    "reason": "order_reservation_expired_before_webhook",
                },
            )
            return {
                "ok": True,
                "order_id": order_id,
                "skipped_status": "expired",
                "refund_needed": True,
                "invoice_id": invoice_id,
            }

        if payment_row is None:
            raise ConflictError(
                f"Для замовлення №{order_id} не знайдено платіжного запису"
            )

        # 3. Списуємо залишок і резерв локації (ORDER BY variant_id FOR UPDATE)
        cur.execute(
            """
            SELECT s.source_location_id, s.fulfillment_type, s.carrier,
                   l.code AS location_code, l.name AS location_name
            FROM shipments s
            JOIN locations l ON l.id = s.source_location_id
            WHERE s.order_id = %s
            """,
            (order_id,),
        )
        ship_meta = cur.fetchone()
        if ship_meta is None:
            raise ConflictError(
                f"Для замовлення №{order_id} не знайдено запису доставки"
            )

        cur.execute(
            """
            SELECT variant_id, quantity
            FROM order_items
            WHERE order_id = %s
            ORDER BY variant_id
            """,
            (order_id,),
        )
        order_items = cur.fetchall()
        variant_ids = [row["variant_id"] for row in order_items]
        if variant_ids:
            cur.execute(
                """
                SELECT variant_id
                FROM inventory
                WHERE location_id = %s AND variant_id = ANY(%s)
                ORDER BY variant_id
                FOR UPDATE
                """,
                (ship_meta["source_location_id"], variant_ids),
            )
        for row in order_items:
            cur.execute(
                """
                UPDATE inventory
                SET stock_qty = stock_qty - %s,
                    reserved_qty = GREATEST(0, reserved_qty - %s)
                WHERE location_id = %s AND variant_id = %s
                """,
                (
                    row["quantity"],
                    row["quantity"],
                    ship_meta["source_location_id"],
                    row["variant_id"],
                ),
            )

        # 4. Оновлюємо payments, orders, shipments (ТТН / код самовивозу)
        cur.execute(
            """
            UPDATE payments
            SET status = 'succeeded',
                provider = 'corpus_bank',
                provider_payment_id = %s
            WHERE id = %s
            RETURNING id, provider, provider_payment_id, amount, currency, status
            """,
            (invoice_id, payment_row["id"]),
        )
        payment = cur.fetchone()
        if payment is None:
            raise ConflictError(
                f"Не вдалося оновити платіжний запис замовлення №{order_id}"
            )

        cur.execute(
            "UPDATE orders SET status = 'paid', reserved_until = NULL WHERE id = %s",
            (order_id,),
        )

        strategy = get_fulfillment_strategy(ship_meta["fulfillment_type"])
        tracking, ship_status = strategy.issue_dispatch(
            ship_meta["location_code"], ship_meta["carrier"], order_id
        )
        cur.execute(
            """
            UPDATE shipments
            SET tracking_number = %s, status = %s, shipped_at = now()
            WHERE order_id = %s
            """,
            (tracking, ship_status, order_id),
        )

        # 5. Видаємо фіскальний чек ПРРО і фіксуємо події в outbox_events
        rcpt = build_fiscal_receipt(order_id, payment["id"], receipt_type="sell")
        cur.execute(
            """
            INSERT INTO fiscal_receipts (
                order_id, payment_id, receipt_type, fiscal_code, qr_url, status
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (order_id, receipt_type) DO NOTHING
            RETURNING id, fiscal_code
            """,
            (
                rcpt["order_id"],
                rcpt["payment_id"],
                rcpt["receipt_type"],
                rcpt["fiscal_code"],
                rcpt["qr_url"],
                rcpt["status"],
            ),
        )
        receipt = cur.fetchone()
        if receipt is None:
            cur.execute(
                """
                SELECT id, fiscal_code
                FROM fiscal_receipts
                WHERE order_id = %s AND receipt_type = 'sell'
                """,
                (order_id,),
            )
            receipt = cur.fetchone()

        write_outbox(
            cur,
            "payment",
            payment["id"],
            "payment.succeeded",
            {
                "order_id": order_id,
                "provider": "corpus_bank",
                "invoice_id": invoice_id,
                "bank_receipt_code": bank_receipt_code,
                "tracking_number": tracking,
            },
        )
        write_outbox(
            cur,
            "receipt",
            receipt["id"],
            "receipt.issued",
            {
                "order_id": order_id,
                "fiscal_code": receipt["fiscal_code"],
                "bank_receipt_code": bank_receipt_code,
            },
        )
        return {
            "ok": True,
            "order_id": order_id,
            "status": "paid",
            "tracking_number": tracking,
            "fiscal_code": receipt["fiscal_code"],
        }


def load_user_orders(user_id: int, limit: int = 15) -> list[dict]:
    """Завантажити історію замовлень із ТТН, оплатою та ПРРО (без N+1)."""
    # 1. Звільняємо прострочені резерви перед відображенням історії
    release_expired_reservations()

    with get_connection() as conn, conn.cursor() as cur:
        # 2. Завантажуємо заголовки останніх замовлень покупця
        cur.execute(
            """
            SELECT o.id, o.status, o.channel, o.fulfillment_location_id,
                   o.manager_note, o.subtotal, o.discount_amount, o.delivery_cost,
                   o.total, o.idempotency_key, o.reserved_until, o.created_at,
                   pc.code AS promo_code
            FROM orders o
            LEFT JOIN promo_codes pc ON pc.id = o.promo_code_id
            WHERE o.user_id = %s
            ORDER BY o.id DESC
            LIMIT %s
            """,
            (user_id, limit),
        )
        rows = cur.fetchall()
        if not rows:
            return []

        orders = []
        orders_by_id: dict[int, dict] = {}
        for row in rows:
            formatted = format_order_header(row)
            formatted["promo_code"] = row["promo_code"]
            formatted["items"] = []
            formatted["shipment"] = None
            formatted["payment"] = None
            formatted["receipts"] = []
            orders.append(formatted)
            orders_by_id[formatted["id"]] = formatted

        # 3. Пакетно приєднуємо позиції, доставку, платежі та чеки ПРРО
        _attach_order_relations(cur, orders_by_id)
        return orders


def repeat_order_to_cart(user_id: int, order_id: int) -> dict:
    """Повторити власне замовлення: додати доступні позиції в cart_items (IDOR-safe)."""
    # 1. Звільняємо прострочені резерви перед перевіркою доступності залишків
    release_expired_reservations()

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 2. Перевіряємо існування замовлення і що воно належить поточному покупцю
        cur.execute(
            """
            SELECT id
            FROM orders
            WHERE id = %s AND user_id = %s
            """,
            (order_id, user_id),
        )
        if cur.fetchone() is None:
            raise NotFoundError(
                "Замовлення не знайдено або воно належить іншому покупцю"
            )

        # 3. Завантажуємо позиції замовлення з актуальним статусом і вільним залишком
        cur.execute(
            """
            SELECT oi.variant_id,
                   oi.sku_snapshot,
                   oi.product_name,
                   oi.size_and_color,
                   oi.quantity,
                   pv.id AS live_variant_id,
                   pv.is_active AS variant_is_active,
                   p.is_active AS product_is_active,
                   p.status AS product_status,
                   COALESCE(stock.free_qty, 0) AS free_qty
            FROM order_items oi
            LEFT JOIN product_variants pv ON pv.id = oi.variant_id
            LEFT JOIN products p ON p.id = pv.product_id
            LEFT JOIN (
                SELECT inv.variant_id,
                       SUM(GREATEST(0, inv.stock_qty - inv.reserved_qty)) AS free_qty
                FROM inventory inv
                JOIN locations l ON l.id = inv.location_id AND l.is_active = TRUE
                GROUP BY inv.variant_id
            ) stock ON stock.variant_id = pv.id
            WHERE oi.order_id = %s
            ORDER BY oi.id
            """,
            (order_id,),
        )
        items = cur.fetchall()

        # 4. Додаємо доступні SKU до cart_items і збираємо причини пропуску недоступних
        added_count = 0
        skipped: list[dict] = []
        for item in items:
            if item["live_variant_id"] is None:
                skipped.append(
                    {
                        "variant_id": item["variant_id"],
                        "sku": item["sku_snapshot"],
                        "product_name": item["product_name"],
                        "reason": "SKU-варіант більше недоступний у каталозі",
                    }
                )
                continue

            if (
                not item["product_is_active"]
                or not item["variant_is_active"]
                or item["product_status"] != "published"
            ):
                skipped.append(
                    {
                        "variant_id": item["variant_id"],
                        "sku": item["sku_snapshot"],
                        "product_name": item["product_name"],
                        "reason": "Товар наразі не опублікований або деактивований",
                    }
                )
                continue

            free_qty = int(item["free_qty"])
            if free_qty <= 0:
                skipped.append(
                    {
                        "variant_id": item["variant_id"],
                        "sku": item["sku_snapshot"],
                        "product_name": item["product_name"],
                        "reason": "Немає вільного залишку на складі та у просторах",
                    }
                )
                continue

            qty_to_add = min(int(item["quantity"]), free_qty, 50)
            cur.execute(
                """
                INSERT INTO cart_items (user_id, variant_id, quantity, updated_at)
                VALUES (%s, %s, %s, now())
                ON CONFLICT (user_id, variant_id)
                DO UPDATE SET
                    quantity = LEAST(50, cart_items.quantity + EXCLUDED.quantity),
                    updated_at = now()
                """,
                (user_id, item["variant_id"], qty_to_add),
            )
            added_count += 1

        # 5. Повертаємо підсумок доданих і пропущених позицій замовлення
        return {
            "added_count": added_count,
            "skipped": skipped,
            "order_id": order_id,
        }
