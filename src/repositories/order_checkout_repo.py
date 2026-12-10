"""Репозиторій життєвого циклу замовлень: ACID checkout, резерви й скасування."""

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
from repositories.audit_repo import record_order_status_change
from repositories.order_common import (
    _compose_branch_with_house,
    _load_delivery_address,
    _load_full_order_by_idempotency,
    _release_promo_usage_in_tx,
    _resolve_source_location,
    format_order_header,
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
            record_order_status_change(
                cur,
                order_id=order_id,
                old_status="pending",
                new_status="expired",
                changed_by_user_id=None,
                actor_role="system",
                reason="Автоматичне звільнення простроченого 15-хв резерву",
            )
            write_outbox(
                cur,
                "order",
                order_id,
                "order.expired",
                {"order_id": order_id, "reason": "reservation_timeout"},
            )

    return len(expired_order_ids)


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

            # 4. Блокуємо inventory в ORDER BY variant_id FOR UPDATE і звіряємо залишки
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

            # 5. Рахуємо підсумок, блокуємо промокод FOR UPDATE й перевіряємо ліміти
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

            # 6. Валідуємо адресу й отримувача ДО списання/резервування inventory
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

            # 7. Нормалізуємо роздільне ПІБ і телефон (запит -> адреса -> профіль)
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

            # 8. Зберігаємо нову структуровану адресу покупця, якщо введено вручну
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

            # 9. Оновлюємо inventory: для COD одразу списуємо, для онлайн — резерв 15 хв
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

            # 10. Зберігаємо заголовок замовлення та фіксовані позиції order_items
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

            record_order_status_change(
                cur,
                order_id=order["id"],
                old_status=None,
                new_status=initial_status,
                changed_by_user_id=user_id,
                actor_role="customer",
                reason=(
                    "Оформлення замовлення з післяплатою (COD)"
                    if is_cod
                    else "Оформлення онлайн-замовлення (резерв 15 хв)"
                ),
            )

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

            # 11. Зберігаємо shipments (з ПІБ і ref-кодами) та платіжний намір payments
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

            # 12. Публікуємо подію order.created в outbox_events та очищуємо кошик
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

        # 5. Записуємо історію статусу та подію скасування в outbox_events
        record_order_status_change(
            cur,
            order_id=order_id,
            old_status=order["status"],
            new_status=new_status,
            changed_by_user_id=user_id,
            actor_role="customer",
            reason="Скасування замовлення покупцем",
        )
        write_outbox(
            cur,
            "order",
            order_id,
            f"order.{new_status}",
            {"order_id": order_id, "was_paid": was_paid},
        )
        return updated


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


repeat_order = repeat_order_to_cart
