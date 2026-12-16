"""Репозиторій бек-офісу: POS-замовлення, статуси, пошук клієнтів і ролі."""

import secrets
import uuid
from decimal import Decimal

from core.exceptions import ConflictError, ForbiddenError, NotFoundError, StoreError
from core.security import hash_password
from db.connection import escape_ilike, get_connection, money_float, write_outbox
from logic.auth import normalize_pib, validate_email_format
from logic.cart import calculate_subtotal
from logic.fulfillment import get_fulfillment_strategy
from logic.payment import (
    build_fiscal_receipt,
    build_sandbox_payment,
    generate_pickup_code,
    generate_ttn,
)
from logic.promo import calculate_discount
from repositories.audit_repo import record_audit_log, record_order_status_change
from repositories.order_repo import (
    _attach_order_relations,
    _release_promo_usage_in_tx,
    _resolve_source_location,
    format_order_header,
    release_expired_reservations,
)
from repositories.user_repo import format_public_user
from schemas.admin import PosOrderRequest

_TERMINAL_ORDER_STATUSES = frozenset({"delivered", "cancelled", "refunded", "expired"})
_ALLOWED_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"packing", "cancelled"}),
    "paid": frozenset({"packing", "shipped", "delivered", "cancelled"}),
    "packing": frozenset({"shipped", "delivered", "cancelled"}),
    "shipped": frozenset({"delivered", "cancelled"}),
}

_ADMIN_ORDER_SELECT = """
    SELECT o.id, o.user_id, o.created_by_user_id, o.fulfillment_location_id,
           o.channel, o.status, o.subtotal, o.discount_amount, o.delivery_cost,
           o.total, o.idempotency_key, o.reserved_until, o.manager_note,
           o.created_at, pc.code AS promo_code,
           cu.email AS customer_email, cu.full_name AS customer_name,
           cu.phone AS customer_phone, cu.customer_tier,
           cb.full_name AS created_by_name,
           COALESCE(fl.name, sl.name) AS fulfillment_location_name
    FROM orders o
    JOIN users cu ON cu.id = o.user_id
    LEFT JOIN users cb ON cb.id = o.created_by_user_id
    LEFT JOIN promo_codes pc ON pc.id = o.promo_code_id
    LEFT JOIN shipments s ON s.order_id = o.id
    LEFT JOIN locations fl ON fl.id = o.fulfillment_location_id
    LEFT JOIN locations sl ON sl.id = s.source_location_id
"""


def _format_admin_order_row(row: dict) -> dict:
    """Перетворити рядок бек-офісу замовлень у збагачений JSON-словник."""
    formatted = format_order_header(row)
    formatted["promo_code"] = row["promo_code"]
    formatted["customer_id"] = row["user_id"]
    formatted["customer_email"] = row["customer_email"]
    formatted["customer_name"] = row["customer_name"]
    formatted["customer_phone"] = row["customer_phone"]
    formatted["customer_tier"] = row["customer_tier"]
    formatted["created_by_user_id"] = row["created_by_user_id"]
    formatted["created_by_name"] = row["created_by_name"]
    formatted["fulfillment_location_name"] = row["fulfillment_location_name"]
    formatted["items"] = []
    formatted["shipment"] = None
    formatted["payment"] = None
    formatted["receipts"] = []
    return formatted


def _load_admin_order_by_id(cur, order_id: int) -> dict:
    """Завантажити повну картку одного замовлення бек-офісу з усіма зв'язками."""
    cur.execute(f"{_ADMIN_ORDER_SELECT} WHERE o.id = %s", (order_id,))
    row = cur.fetchone()
    if row is None:
        raise NotFoundError("Замовлення не знайдено")
    formatted = _format_admin_order_row(row)
    _attach_order_relations(cur, {formatted["id"]: formatted})
    return formatted


def list_admin_orders(
    *,
    status: str | None = None,
    location_id: int | None = None,
    channel: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Завантажити замовлення для менеджера чи адміна без N+1 із фільтрами."""
    # 1. Звільняємо прострочені резерви перед відображенням списку
    release_expired_reservations()

    with get_connection() as conn, conn.cursor() as cur:
        # 2. Будуємо параметризований WHERE за статусом, локацією і каналом
        conditions: list[str] = []
        params: list = []

        if status and status.strip():
            conditions.append("o.status = %s")
            params.append(status.strip())
        if location_id is not None:
            conditions.append(
                "(o.fulfillment_location_id = %s OR s.source_location_id = %s)"
            )
            params.extend([location_id, location_id])
        if channel and channel.strip():
            conditions.append("o.channel = %s")
            params.append(channel.strip())

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        params.append(limit)

        cur.execute(
            f"""
            {_ADMIN_ORDER_SELECT}
            {where_sql}
            ORDER BY o.id DESC
            LIMIT %s
            """,
            params,
        )
        rows = cur.fetchall()
        if not rows:
            return []

        # 3. Пакетно приєднуємо позиції, доставку, платежі та чеки ПРРО
        orders: list[dict] = []
        orders_by_id: dict[int, dict] = {}
        for row in rows:
            formatted = _format_admin_order_row(row)
            orders.append(formatted)
            orders_by_id[formatted["id"]] = formatted

        _attach_order_relations(cur, orders_by_id)
        return orders


def _resolve_or_create_pos_customer(cur, req: PosOrderRequest) -> dict:
    """Знайти існуючого клієнта або створити гостьовий профіль для POS-продажу."""
    # 1. Якщо передано customer_id — шукаємо конкретного користувача в users
    if req.customer_id is not None:
        cur.execute(
            """
            SELECT id, email, full_name, last_name, first_name, middle_name, phone
            FROM users WHERE id = %s
            """,
            (req.customer_id,),
        )
        found = cur.fetchone()
        if found is None:
            raise NotFoundError("Обраного клієнта не знайдено")
        return found

    # 2. Визначаємо нормалізований email (введений або синтезований із телефону)
    clean_phone = (req.customer_phone or "").strip() or None
    if req.customer_email and req.customer_email.strip():
        try:
            target_email = validate_email_format(req.customer_email)
        except ValueError as err:
            raise StoreError(str(err)) from err
    else:
        digits = "".join(ch for ch in (clean_phone or "") if ch.isdigit())
        if digits:
            target_email = f"pos.{digits}@guest.corpusterrae.ua"
        else:
            target_email = f"pos.guest.{secrets.token_hex(4)}@guest.corpusterrae.ua"

    cur.execute(
        """
        SELECT id, email, full_name, last_name, first_name, middle_name, phone
        FROM users WHERE LOWER(email) = %s
        """,
        (target_email,),
    )
    existing = cur.fetchone()
    if existing is not None:
        return existing

    # 3. Створюємо нового клієнта з роздільним ПІБ і криптостійким паролем
    ln, fn, mn, canonical_full = normalize_pib(
        last_name=req.customer_last_name,
        first_name=req.customer_first_name,
        middle_name=req.customer_middle_name,
        default_first_name="Гість",
    )
    cur.execute(
        """
        INSERT INTO users (
            email, password_hash, full_name, last_name, first_name,
            middle_name, phone, role
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'customer')
        RETURNING id, email, full_name, last_name, first_name, middle_name, phone
        """,
        (
            target_email,
            hash_password(secrets.token_urlsafe(18)),
            canonical_full,
            ln,
            fn,
            mn,
            clean_phone,
        ),
    )
    return cur.fetchone()


def create_pos_order(
    staff_user: dict,
    req: PosOrderRequest,
    effective_location_id: int | None,
) -> dict:
    """Атомарно оформити POS- або телефонне замовлення від імені клієнта."""
    release_expired_reservations()

    # 1. Агрегуємо дублікати variant_id у запиті для стабільного порядку блокування
    qty_by_variant: dict[int, int] = {}
    for item in req.items:
        qty_by_variant[item.variant_id] = (
            qty_by_variant.get(item.variant_id, 0) + item.quantity
        )
    variant_ids = sorted(qty_by_variant.keys())

    strategy = get_fulfillment_strategy(req.fulfillment_type)
    mode = strategy.mode
    is_pos_terminal = req.payment_method == "pos_terminal"

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 2. Визначаємо точку виконання, клієнта та перевіряємо активність усіх SKU
        source_loc = _resolve_source_location(cur, mode, effective_location_id)
        customer = _resolve_or_create_pos_customer(cur, req)

        cur.execute(
            """
            SELECT pv.id AS variant_id, pv.sku, pv.size, pv.color, pv.price,
                   pv.is_active AS variant_is_active,
                   p.name, p.is_active, p.status
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE pv.id = ANY(%s)
            ORDER BY pv.id
            """,
            (variant_ids,),
        )
        variants = cur.fetchall()
        if len(variants) != len(variant_ids):
            raise NotFoundError("Один або кілька SKU-варіантів не знайдено")

        items_to_buy = []
        for var in variants:
            if (
                not var["is_active"]
                or not var["variant_is_active"]
                or var["status"] != "published"
            ):
                raise StoreError(
                    f"Товар «{var['name']}» ({var['size']}) "
                    "наразі недоступний для продажу"
                )
            row_item = dict(var)
            row_item["quantity"] = qty_by_variant[var["variant_id"]]
            items_to_buy.append(row_item)

        # 3. Блокуємо inventory в ORDER BY variant_id FOR UPDATE і перевіряємо залишки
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

        for buy_item in items_to_buy:
            inv = inv_by_var.get(buy_item["variant_id"])
            available = (inv["stock_qty"] - inv["reserved_qty"]) if inv else 0
            if buy_item["quantity"] > available:
                raise ConflictError(
                    f"У «{source_loc['name']}» доступно лише {available} шт. "
                    f"«{buy_item['name']}» ({buy_item['size']})"
                )

        # 4. Перевіряємо адресу доставки й рахуємо суму, промокод та доставку
        addr = None
        resolved_city = source_loc["city"]
        if mode == "delivery":
            clean_city = (req.delivery_city or "").strip()
            clean_branch = (req.delivery_branch or "").strip()
            clean_carrier = (req.carrier or "NovaPoshta").strip()
            addr = {
                "carrier": clean_carrier,
                "city": clean_city,
                "branch_or_street": clean_branch,
            }
            resolved_city = clean_city or source_loc["city"]

        resolved_carrier, city_branch = strategy.build_shipment_meta(source_loc, addr)

        subtotal = calculate_subtotal(items_to_buy)
        promo_row = None
        user_promo_uses = 0
        if req.promo_code and req.promo_code.strip():
            cur.execute(
                """
                SELECT id, code, discount_type, discount_value,
                       min_order_total, valid_until,
                       is_active, max_uses, used_count, per_user_limit
                FROM promo_codes
                WHERE UPPER(code) = UPPER(%s)
                FOR UPDATE
                """,
                (req.promo_code.strip(),),
            )
            promo_row = cur.fetchone()
            if promo_row is None:
                raise StoreError(f"Промокод «{req.promo_code.strip()}» не знайдено")

            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM orders
                WHERE user_id = %s
                  AND promo_code_id = %s
                  AND status NOT IN ('cancelled', 'expired')
                """,
                (customer["id"], promo_row["id"]),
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

        # 5. Списуємо залишок у inventory та зберігаємо orders + order_items
        for buy_item in items_to_buy:
            cur.execute(
                """
                UPDATE inventory
                SET stock_qty = stock_qty - %s
                WHERE location_id = %s AND variant_id = %s
                """,
                (buy_item["quantity"], source_loc["id"], buy_item["variant_id"]),
            )

        order_status = "paid" if is_pos_terminal else "packing"
        idem_key = f"pos-{staff_user['id']}-{uuid.uuid4().hex}"
        cur.execute(
            """
            INSERT INTO orders (
                user_id, created_by_user_id, fulfillment_location_id,
                promo_code_id, channel, status, subtotal, discount_amount,
                delivery_cost, total, idempotency_key, reserved_until, manager_note
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s)
            RETURNING id
            """,
            (
                customer["id"],
                staff_user["id"],
                source_loc["id"],
                promo_row["id"] if promo_row else None,
                req.channel,
                order_status,
                subtotal,
                discount,
                delivery_cost,
                total,
                idem_key,
                (req.manager_note or "").strip() or None,
            ),
        )
        order_id = cur.fetchone()["id"]

        record_order_status_change(
            cur,
            order_id=order_id,
            old_status=None,
            new_status=order_status,
            changed_by_user_id=staff_user["id"],
            actor_role=staff_user.get("role"),
            reason=(
                f"Оформлення замовлення персоналом ({req.channel}/{req.payment_method})"
            ),
        )
        record_audit_log(
            cur,
            actor_user_id=staff_user["id"],
            actor_role=staff_user.get("role"),
            action="order.pos_create",
            entity_type="order",
            entity_id=order_id,
            before_state=None,
            after_state={
                "status": order_status,
                "channel": req.channel,
                "payment_method": req.payment_method,
                "total": total,
                "location_id": source_loc["id"],
            },
        )

        for buy_item in items_to_buy:
            unit_price = Decimal(str(buy_item["price"]))
            line_total = (unit_price * buy_item["quantity"]).quantize(Decimal("0.01"))
            size_and_color = f"{buy_item['size']} · {buy_item['color']}"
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
                    buy_item["variant_id"],
                    buy_item["sku"],
                    buy_item["name"],
                    size_and_color,
                    unit_price,
                    buy_item["quantity"],
                    line_total,
                ),
            )

        # 6. Зберігаємо shipments (з роздільним ПІБ і телефоном) та payments
        rec_ln, rec_fn, rec_mn, _ = normalize_pib(
            last_name=req.customer_last_name or customer.get("last_name"),
            first_name=req.customer_first_name or customer.get("first_name"),
            middle_name=req.customer_middle_name or customer.get("middle_name"),
            full_name=customer.get("full_name"),
            default_first_name="Отримувач",
        )
        rec_phone = (req.customer_phone or "").strip() or (
            customer.get("phone") or ""
        ).strip()

        if is_pos_terminal:
            tracking_no, ship_status = strategy.issue_dispatch(
                source_loc["code"], resolved_carrier, order_id
            )
            shipped_now = True
        else:
            shipped_now = False
            if mode == "pickup":
                tracking_no = generate_pickup_code(source_loc["code"], order_id)
                ship_status = "ready_for_pickup"
            else:
                tracking_no = generate_ttn(resolved_carrier)
                ship_status = "created"

        cur.execute(
            """
            INSERT INTO shipments (
                order_id, source_location_id, fulfillment_type, carrier,
                tracking_number, city_and_branch, delivery_city,
                recipient_last_name, recipient_first_name,
                recipient_middle_name, recipient_phone, status, shipped_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                CASE WHEN %s THEN now() ELSE NULL END
            )
            """,
            (
                order_id,
                source_loc["id"],
                mode,
                resolved_carrier,
                tracking_no,
                city_branch,
                resolved_city,
                rec_ln,
                rec_fn,
                rec_mn,
                rec_phone,
                ship_status,
                shipped_now,
            ),
        )

        pay_meta = build_sandbox_payment(order_id, total, provider=req.payment_method)
        pay_status = "succeeded" if is_pos_terminal else "pending"
        cur.execute(
            """
            INSERT INTO payments (
                order_id, provider, provider_payment_id, amount, currency, status
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                pay_meta["order_id"],
                pay_meta["provider"],
                pay_meta["provider_payment_id"],
                pay_meta["amount"],
                pay_meta["currency"],
                pay_status,
            ),
        )
        payment_id = cur.fetchone()["id"]

        # 7. Для POS-терміналу одразу видаємо чек ПРРО і пишемо події в outbox
        if pay_status == "succeeded":
            write_outbox(
                cur,
                "payment",
                payment_id,
                "payment.succeeded",
                {
                    "order_id": order_id,
                    "amount": str(total),
                    "provider": req.payment_method,
                    "channel": req.channel,
                },
            )
            rcpt = build_fiscal_receipt(order_id, payment_id, receipt_type="sell")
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
            issued_rcpt = cur.fetchone()
            if issued_rcpt:
                write_outbox(
                    cur,
                    "receipt",
                    issued_rcpt["id"],
                    "receipt.issued",
                    {"order_id": order_id, "fiscal_code": issued_rcpt["fiscal_code"]},
                )

        write_outbox(
            cur,
            "order",
            order_id,
            "order.pos_created",
            {
                "order_id": order_id,
                "channel": req.channel,
                "payment_method": req.payment_method,
                "staff_user_id": staff_user["id"],
                "source_location": source_loc["name"],
                "total": money_float(total),
            },
        )

        return _load_admin_order_by_id(cur, order_id)


def update_order_status(
    order_id: int,
    actor: dict,
    new_status: str,
    mark_paid: bool = False,
) -> dict:
    """Оновити статус замовлення менеджером або адміном із перевіркою локації."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо замовлення FOR UPDATE і перевіряємо RBAC-область менеджера
        cur.execute(
            """
            SELECT o.id, o.status, o.fulfillment_location_id, o.promo_code_id,
                   s.source_location_id, s.fulfillment_type, s.carrier,
                   s.tracking_number, l.code AS location_code
            FROM orders o
            JOIN shipments s ON s.order_id = o.id
            JOIN locations l ON l.id = s.source_location_id
            WHERE o.id = %s
            FOR UPDATE OF o
            """,
            (order_id,),
        )
        order = cur.fetchone()
        if order is None:
            raise NotFoundError("Замовлення не знайдено")

        if actor.get("role") == "manager":
            order_loc_id = (
                order["fulfillment_location_id"] or order["source_location_id"]
            )
            if order_loc_id != actor.get("location_id"):
                raise ForbiddenError(
                    "Менеджер може змінювати статуси замовлень лише свого простору"
                )

        current_status = order["status"]
        if current_status in _TERMINAL_ORDER_STATUSES:
            raise ConflictError(
                f"Замовлення у фінальному статусі «{current_status}» не змінюється"
            )

        allowed_next = _ALLOWED_STATUS_TRANSITIONS.get(current_status, frozenset())
        if new_status not in allowed_next:
            raise ConflictError(
                "Недопустимий перехід статусу замовлення: "
                f"«{current_status}» -> «{new_status}»"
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

        # 2. Сценарій скасування: повертаємо залишок під ORDER BY variant_id FOR UPDATE
        if new_status == "cancelled":
            was_paid = current_status == "paid" or (
                payment is not None and payment["status"] == "succeeded"
            )
            stock_was_deducted = current_status in ("paid", "packing", "shipped")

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
                    (order["source_location_id"], variant_ids),
                )
            for row in items:
                if stock_was_deducted:
                    cur.execute(
                        """
                        UPDATE inventory
                        SET stock_qty = stock_qty + %s
                        WHERE location_id = %s AND variant_id = %s
                        """,
                        (
                            row["quantity"],
                            order["source_location_id"],
                            row["variant_id"],
                        ),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE inventory
                        SET reserved_qty = GREATEST(0, reserved_qty - %s)
                        WHERE location_id = %s AND variant_id = %s
                        """,
                        (
                            row["quantity"],
                            order["source_location_id"],
                            row["variant_id"],
                        ),
                    )

            if not was_paid and order["promo_code_id"] is not None:
                _release_promo_usage_in_tx(cur, [order["promo_code_id"]])

            final_status = "refunded" if was_paid else "cancelled"
            cur.execute(
                """
                UPDATE orders
                SET status = %s, reserved_until = NULL
                WHERE id = %s
                """,
                (final_status, order_id),
            )
            cur.execute(
                "UPDATE shipments SET status = 'cancelled' WHERE order_id = %s",
                (order_id,),
            )
            if payment:
                cur.execute(
                    "UPDATE payments SET status = %s WHERE id = %s",
                    ("refunded" if was_paid else "failed", payment["id"]),
                )
                if was_paid:
                    ret = build_fiscal_receipt(
                        order_id, payment["id"], receipt_type="return"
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
            record_order_status_change(
                cur,
                order_id=order_id,
                old_status=current_status,
                new_status=final_status,
                changed_by_user_id=actor["id"],
                actor_role=actor.get("role"),
                reason="Скасування замовлення персоналом",
            )
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="order.status_update",
                entity_type="order",
                entity_id=order_id,
                before_state={"status": current_status},
                after_state={"status": final_status, "was_paid": was_paid},
            )
            write_outbox(
                cur,
                "order",
                order_id,
                f"order.{final_status}",
                {"order_id": order_id, "actor_user_id": actor["id"]},
            )
            return _load_admin_order_by_id(cur, order_id)

        # 3. Якщо замовлення ще в резерві pending — вимагаємо оплату або COD і списуємо
        should_mark_paid = mark_paid or (
            new_status == "delivered"
            and payment is not None
            and payment["status"] == "pending"
        )
        if (
            should_mark_paid
            and payment is not None
            and payment["provider"] == "corpus_bank"
            and payment["status"] != "succeeded"
        ):
            raise ConflictError(
                "Оплату через CORPUS BANK неможливо підтвердити вручну — "
                "дочекайтеся підписаного банківського вебхука"
            )
        if current_status == "pending":
            is_cod = payment is not None and payment["provider"] == "cod"
            if not mark_paid and not is_cod:
                raise ConflictError(
                    "Неоплачене замовлення не можна перевести в комплектацію "
                    "без позначки mark_paid=true"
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
            items = cur.fetchall()
            variant_ids = [row["variant_id"] for row in items]
            if variant_ids:
                cur.execute(
                    """
                    SELECT variant_id, stock_qty
                    FROM inventory
                    WHERE location_id = %s AND variant_id = ANY(%s)
                    ORDER BY variant_id
                    FOR UPDATE
                    """,
                    (order["source_location_id"], variant_ids),
                )
                inv_by_var = {row["variant_id"]: row for row in cur.fetchall()}
                for row in items:
                    inv = inv_by_var.get(row["variant_id"])
                    if inv is None or inv["stock_qty"] < row["quantity"]:
                        raise ConflictError(
                            "Недостатньо залишку на локації "
                            "для переведення замовлення в комплектацію"
                        )
            for row in items:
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
                        order["source_location_id"],
                        row["variant_id"],
                    ),
                )

        # 4. Оновлюємо статус замовлення, відправлення, оплату й ПРРО-чек ідемпотентно
        cur.execute(
            "UPDATE orders SET status = %s, reserved_until = NULL WHERE id = %s",
            (new_status, order_id),
        )

        tracking_no = order["tracking_number"]
        if new_status == "packing":
            ship_status = (
                "ready_for_pickup"
                if order["fulfillment_type"] == "pickup"
                else "created"
            )
        elif new_status == "shipped":
            ship_status = "in_transit"
            if not tracking_no:
                if order["fulfillment_type"] == "pickup":
                    tracking_no = generate_pickup_code(order["location_code"], order_id)
                else:
                    tracking_no = generate_ttn(order["carrier"])
        else:
            ship_status = "delivered"

        cur.execute(
            """
            UPDATE shipments
            SET status = %s,
                tracking_number = COALESCE(tracking_number, %s),
                shipped_at = CASE
                    WHEN %s IN ('in_transit', 'delivered')
                    THEN COALESCE(shipped_at, now())
                    ELSE shipped_at
                END
            WHERE order_id = %s
            """,
            (ship_status, tracking_no, ship_status, order_id),
        )

        newly_marked_paid = False
        if (
            should_mark_paid
            and payment is not None
            and payment["status"] != "succeeded"
        ):
            cur.execute(
                """
                UPDATE payments
                SET status = 'succeeded'
                WHERE id = %s AND status <> 'succeeded'
                RETURNING id
                """,
                (payment["id"],),
            )
            if cur.fetchone() is not None:
                newly_marked_paid = True
                rcpt = build_fiscal_receipt(
                    order_id, payment["id"], receipt_type="sell"
                )
                cur.execute(
                    """
                    INSERT INTO fiscal_receipts (
                        order_id, payment_id, receipt_type, fiscal_code, qr_url, status
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (order_id, receipt_type) DO NOTHING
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

        record_order_status_change(
            cur,
            order_id=order_id,
            old_status=current_status,
            new_status=new_status,
            changed_by_user_id=actor["id"],
            actor_role=actor.get("role"),
            reason=(
                "Оновлення статусу персоналом із підтвердженням оплати"
                if newly_marked_paid
                else "Оновлення статусу замовлення персоналом"
            ),
        )
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="order.status_update",
            entity_type="order",
            entity_id=order_id,
            before_state={"status": current_status},
            after_state={"status": new_status, "mark_paid": newly_marked_paid},
        )
        write_outbox(
            cur,
            "order",
            order_id,
            "order.status_updated",
            {
                "order_id": order_id,
                "status": new_status,
                "mark_paid": newly_marked_paid,
                "actor_user_id": actor["id"],
            },
        )
        return _load_admin_order_by_id(cur, order_id)


def search_customers(
    query: str = "",
    limit: int = 30,
    *,
    actor: dict | None = None,
    location_id: int | None = None,
) -> list[dict]:
    """Шукати покупців за email, ПІБ або телефоном із RBAC-областю менеджера."""
    clean_q = (query or "").strip()
    effective_location_id = location_id
    if (
        effective_location_id is None
        and actor is not None
        and actor.get("role") == "manager"
        and actor.get("location_id") is not None
    ):
        effective_location_id = actor["location_id"]

    with get_connection() as conn, conn.cursor() as cur:
        # 1. Будуємо запит пошуку клієнтів із підрахунком кількості замовлень
        params: list = []
        where_extra_parts: list[str] = []
        if clean_q:
            pattern = f"%{escape_ilike(clean_q)}%"
            where_extra_parts.append(
                r"""
                AND (
                    u.email ILIKE %s ESCAPE '\'
                    OR u.full_name ILIKE %s ESCAPE '\'
                    OR u.last_name ILIKE %s ESCAPE '\'
                    OR u.first_name ILIKE %s ESCAPE '\'
                    OR COALESCE(u.phone, '') ILIKE %s ESCAPE '\'
                )
                """
            )
            params.extend([pattern] * 5)
        if effective_location_id is not None:
            where_extra_parts.append(
                """
                AND EXISTS (
                    SELECT 1
                    FROM orders loc_o
                    LEFT JOIN shipments loc_s ON loc_s.order_id = loc_o.id
                    WHERE loc_o.user_id = u.id
                      AND (
                          loc_o.fulfillment_location_id = %s
                          OR loc_s.source_location_id = %s
                      )
                )
                """
            )
            params.extend([effective_location_id, effective_location_id])
        params.append(limit)
        where_extra = "\n".join(where_extra_parts)

        cur.execute(
            f"""
            SELECT u.id, u.email, u.full_name, u.last_name, u.first_name,
                   u.middle_name, u.phone, u.customer_tier,
                   COUNT(o.id) AS orders_count
            FROM users u
            LEFT JOIN orders o ON o.user_id = u.id
            WHERE u.role = 'customer' {where_extra}
            GROUP BY u.id
            ORDER BY orders_count DESC, u.id DESC
            LIMIT %s
            """,
            params,
        )
        return cur.fetchall()


def list_all_users() -> list[dict]:
    """Завантажити всіх користувачів із ролями, локаціями, рівнем і замовленнями."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.full_name, u.last_name, u.first_name,
                   u.middle_name, u.phone, u.role, u.customer_tier,
                   u.location_id, l.code AS location_code, l.name AS location_name,
                   u.is_active, u.created_at,
                   COUNT(o.id) AS orders_count
            FROM users u
            LEFT JOIN locations l ON l.id = u.location_id
            LEFT JOIN orders o ON o.user_id = u.id
            GROUP BY u.id, l.code, l.name
            ORDER BY CASE u.role
                WHEN 'admin' THEN 0
                WHEN 'merchandiser' THEN 1
                WHEN 'creative_producer' THEN 2
                WHEN 'manager' THEN 3
                WHEN 'model' THEN 4
                ELSE 5
            END, u.id
            """
        )
        users = []
        for row in cur.fetchall():
            item = format_public_user(row)
            item["created_at"] = row["created_at"].isoformat()
            item["orders_count"] = int(row["orders_count"])
            users.append(item)
        return users


def update_user_admin(
    user_id: int,
    *,
    role: str | None = None,
    location_id: int | None = None,
    update_location: bool = False,
    customer_tier: str | None = None,
    is_active: bool | None = None,
    actor: dict | None = None,
) -> dict:
    """Оновити роль, закріплений простір, VIP-статус або активність користувача."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Завантажуємо поточний стан користувача під блокуванням FOR UPDATE
        cur.execute(
            """
            SELECT id, role, location_id, customer_tier, is_active
            FROM users WHERE id = %s FOR UPDATE
            """,
            (user_id,),
        )
        target = cur.fetchone()
        if target is None:
            raise NotFoundError("Користувача не знайдено")

        # 2. Визначаємо нові значення полів і перевіряємо бізнес-узгодженість
        new_role = role if role is not None else target["role"]
        new_loc_id = location_id if update_location else target["location_id"]
        if new_role != "manager":
            new_loc_id = None
        new_tier = (
            customer_tier if customer_tier is not None else target["customer_tier"]
        )
        new_active = is_active if is_active is not None else target["is_active"]

        if new_loc_id is not None:
            cur.execute(
                """
                SELECT id, location_type FROM locations
                WHERE id = %s AND is_active = TRUE
                """,
                (new_loc_id,),
            )
            loc = cur.fetchone()
            if loc is None:
                raise NotFoundError("Обрану локацію не знайдено")
            if new_role == "manager" and loc["location_type"] != "store":
                raise StoreError("Менеджера можна закріпити лише за фізичним простором")

        if new_role == "manager" and new_loc_id is None:
            raise StoreError("Для ролі manager потрібно вказати простір (location_id)")

        # 3. Оновлюємо запис у users; при деактивації відкликаємо всі refresh-токени
        cur.execute(
            """
            UPDATE users
            SET role = %s,
                location_id = %s,
                customer_tier = %s,
                is_active = %s
            WHERE id = %s
            """,
            (new_role, new_loc_id, new_tier, new_active, user_id),
        )
        if not new_active:
            cur.execute(
                """
                UPDATE refresh_tokens
                SET revoked_at = now()
                WHERE user_id = %s AND revoked_at IS NULL
                """,
                (user_id,),
            )

        record_audit_log(
            cur,
            actor_user_id=actor["id"] if actor else None,
            actor_role=actor.get("role") if actor else None,
            action="user.update",
            entity_type="user",
            entity_id=user_id,
            before_state={
                "role": target["role"],
                "location_id": target["location_id"],
                "customer_tier": target["customer_tier"],
                "is_active": bool(target["is_active"]),
            },
            after_state={
                "role": new_role,
                "location_id": new_loc_id,
                "customer_tier": new_tier,
                "is_active": bool(new_active),
            },
        )

        # 4. Завантажуємо й повертаємо свіжий публічний профіль користувача
        cur.execute(
            """
            SELECT u.id, u.email, u.full_name, u.last_name, u.first_name,
                   u.middle_name, u.phone, u.role, u.customer_tier,
                   u.location_id, l.code AS location_code, l.name AS location_name,
                   u.is_active
            FROM users u
            LEFT JOIN locations l ON l.id = u.location_id
            WHERE u.id = %s
            """,
            (user_id,),
        )
        return format_public_user(cur.fetchone())


def get_store_bank_payments(limit: int = 50) -> list[dict]:
    """Завантажити останні платежі CORPUS BANK у store_db разом із замовленнями."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Вибираємо платежі провайдера corpus_bank із сумою, статусом і email
        cur.execute(
            """
            SELECT p.id AS payment_id,
                   o.id AS order_id,
                   o.status AS order_status,
                   o.total AS order_total,
                   p.status AS payment_status,
                   p.provider_payment_id,
                   p.amount AS payment_amount,
                   u.email AS customer_email,
                   p.created_at
            FROM payments p
            JOIN orders o ON o.id = p.order_id
            JOIN users u ON u.id = o.user_id
            WHERE p.provider = 'corpus_bank'
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT %s
            """,
            (limit,),
        )
        return [
            {
                "payment_id": row["payment_id"],
                "order_id": row["order_id"],
                "order_status": row["order_status"],
                "order_total": money_float(row["order_total"]),
                "payment_status": row["payment_status"],
                "provider_payment_id": row["provider_payment_id"],
                "payment_amount": money_float(row["payment_amount"]),
                "customer_email": row["customer_email"],
                "created_at": row["created_at"].isoformat(),
            }
            for row in cur.fetchall()
        ]


def list_pending_refund_outbox(limit: int = 30) -> list[dict]:
    """Повернути невиконані outbox-події повторного банківського повернення."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо pending-задачі рефанду, відсортовані від найсвіжіших
        cur.execute(
            """
            SELECT id, aggregate_type, aggregate_id, event_type,
                   payload_json, status, created_at
            FROM outbox_events
            WHERE status = 'pending'
              AND event_type IN (
                  'payment.refund_retry_required',
                  'payment.late_webhook_refund_needed'
              )
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        return [
            {
                "id": str(row["id"]),
                "aggregate_type": row["aggregate_type"],
                "aggregate_id": row["aggregate_id"],
                "event_type": row["event_type"],
                "payload": row["payload_json"],
                "status": row["status"],
                "created_at": row["created_at"].isoformat(),
            }
            for row in cur.fetchall()
        ]


def get_outbox_event(event_id: str) -> dict | None:
    """Знайти одну подію в outbox_events за UUID-ідентифікатором."""
    # 1. Валідуємо формат UUID перед запитом у PostgreSQL
    try:
        parsed_id = str(uuid.UUID(str(event_id)))
    except ValueError:
        return None

    # 2. Завантажуємо запис події разом із JSONB-пейлоадом
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, aggregate_type, aggregate_id, event_type,
                   payload_json, status, created_at
            FROM outbox_events
            WHERE id = %s::uuid
            """,
            (parsed_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return {
            "id": str(row["id"]),
            "aggregate_type": row["aggregate_type"],
            "aggregate_id": row["aggregate_id"],
            "event_type": row["event_type"],
            "payload": row["payload_json"],
            "status": row["status"],
            "created_at": row["created_at"].isoformat(),
        }


def mark_outbox_event_published(event_id: str) -> bool:
    """Позначити подію outbox_events як published після успішного рефанду."""
    # 1. Валідуємо формат UUID перед оновленням запису
    try:
        parsed_id = str(uuid.UUID(str(event_id)))
    except ValueError:
        return False

    # 2. Оновлюємо статус події на published у транзакції
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            UPDATE outbox_events
            SET status = 'published'
            WHERE id = %s::uuid
            RETURNING id
            """,
            (parsed_id,),
        )
        return cur.fetchone() is not None


def get_sales_analytics(location_id: int | None = None) -> dict:
    """Порахувати KPI продажів, канали, локації, топ-5 товарів і low-stock alerts."""
    # 1. Звільняємо прострочені резерви перед підрахунком аналітики та залишків
    release_expired_reservations()

    with get_connection() as conn, conn.cursor() as cur:
        loc_filter_sql = (
            "WHERE COALESCE(o.fulfillment_location_id, s.source_location_id) = %s"
            if location_id is not None
            else ""
        )
        loc_params = (location_id,) if location_id is not None else ()

        # 2. Рахуємо ключові KPI (GMV, замовлення, середній чек AOV і відсоток рефандів)
        cur.execute(
            f"""
            SELECT COALESCE(
                       SUM(
                           CASE
                               WHEN o.status IN (
                                   'paid', 'packing', 'shipped', 'delivered'
                               )
                               THEN o.total
                               ELSE 0
                           END
                       ),
                       0
                   ) AS gmv_paid,
                   COUNT(*) AS orders_total,
                   COUNT(*) FILTER (
                       WHERE o.status IN ('paid', 'packing', 'shipped', 'delivered')
                   ) AS orders_paid,
                   COUNT(*) FILTER (WHERE o.status = 'refunded') AS orders_refunded
            FROM orders o
            LEFT JOIN shipments s ON s.order_id = o.id
            {loc_filter_sql}
            """,
            loc_params,
        )
        kpi_row = cur.fetchone()
        gmv_paid_dec = Decimal(str(kpi_row["gmv_paid"])).quantize(Decimal("0.01"))
        orders_total = int(kpi_row["orders_total"])
        orders_paid = int(kpi_row["orders_paid"])
        orders_refunded = int(kpi_row["orders_refunded"])

        aov_dec = (
            (gmv_paid_dec / Decimal(orders_paid)).quantize(Decimal("0.01"))
            if orders_paid > 0
            else Decimal("0.00")
        )
        refund_rate_dec = (
            (
                Decimal(orders_refunded) * Decimal("100") / Decimal(orders_total)
            ).quantize(Decimal("0.01"))
            if orders_total > 0
            else Decimal("0.00")
        )
        kpi = {
            "gmv_paid": money_float(gmv_paid_dec),
            "orders_total": orders_total,
            "orders_paid": orders_paid,
            "orders_refunded": orders_refunded,
            "aov": money_float(aov_dec),
            "refund_rate_pct": money_float(refund_rate_dec),
        }

        # 3. Агрегуємо продажі за каналами (web, pos, phone)
        cur.execute(
            f"""
            SELECT o.channel,
                   COUNT(*) AS orders,
                   COALESCE(
                       SUM(
                           CASE
                               WHEN o.status IN (
                                   'paid', 'packing', 'shipped', 'delivered'
                               )
                               THEN o.total
                               ELSE 0
                           END
                       ),
                       0
                   ) AS revenue
            FROM orders o
            LEFT JOIN shipments s ON s.order_id = o.id
            {loc_filter_sql}
            GROUP BY o.channel
            ORDER BY revenue DESC, orders DESC, o.channel
            """,
            loc_params,
        )
        by_channel = [
            {
                "channel": row["channel"],
                "orders": int(row["orders"]),
                "revenue": money_float(row["revenue"]),
            }
            for row in cur.fetchall()
        ]

        # 4. Агрегуємо продажі за активними локаціями (склад і 4 простори)
        loc_where_extra = "AND l.id = %s" if location_id is not None else ""
        cur.execute(
            f"""
            WITH scoped_orders AS (
                SELECT o.id,
                       o.status,
                       o.total,
                       COALESCE(o.fulfillment_location_id, s.source_location_id)
                           AS loc_id
                FROM orders o
                LEFT JOIN shipments s ON s.order_id = o.id
            )
            SELECT l.id AS location_id,
                   l.code,
                   l.name,
                   COUNT(so.id) AS orders,
                   COALESCE(
                       SUM(
                           CASE
                               WHEN so.status IN (
                                   'paid', 'packing', 'shipped', 'delivered'
                               )
                               THEN so.total
                               ELSE 0
                           END
                       ),
                       0
                   ) AS revenue
            FROM locations l
            LEFT JOIN scoped_orders so ON so.loc_id = l.id
            WHERE l.is_active = TRUE
              {loc_where_extra}
            GROUP BY l.id, l.code, l.name
            ORDER BY revenue DESC, l.id
            """,
            loc_params,
        )
        by_location = [
            {
                "location_id": row["location_id"],
                "code": row["code"],
                "name": row["name"],
                "orders": int(row["orders"]),
                "revenue": money_float(row["revenue"]),
            }
            for row in cur.fetchall()
        ]

        # 5. Обираємо топ-5 моделей за проданими одиницями та виторгом
        top_loc_extra = (
            "AND COALESCE(o.fulfillment_location_id, s.source_location_id) = %s"
            if location_id is not None
            else ""
        )
        cur.execute(
            f"""
            SELECT p.id AS product_id,
                   p.slug,
                   p.name,
                   COALESCE(SUM(oi.quantity), 0) AS units_sold,
                   COALESCE(SUM(oi.line_total), 0) AS revenue
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            LEFT JOIN shipments s ON s.order_id = o.id
            JOIN product_variants pv ON pv.id = oi.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE o.status IN ('paid', 'packing', 'shipped', 'delivered')
              {top_loc_extra}
            GROUP BY p.id, p.slug, p.name
            ORDER BY units_sold DESC, revenue DESC, p.id
            LIMIT 5
            """,
            loc_params,
        )
        top_products = [
            {
                "product_id": row["product_id"],
                "slug": row["slug"],
                "name": row["name"],
                "units_sold": int(row["units_sold"]),
                "revenue": money_float(row["revenue"]),
            }
            for row in cur.fetchall()
        ]

        # 6. Збираємо топ-20 попереджень про критичний залишок (<= 3 шт.)
        inv_loc_extra = "AND i.location_id = %s" if location_id is not None else ""
        cur.execute(
            f"""
            SELECT i.location_id,
                   l.code AS location_code,
                   l.name AS location_name,
                   pv.id AS variant_id,
                   pv.sku,
                   pv.size,
                   pv.color,
                   p.id AS product_id,
                   p.name AS product_name,
                   i.stock_qty,
                   i.reserved_qty,
                   GREATEST(0, i.stock_qty - i.reserved_qty) AS available_qty
            FROM inventory i
            JOIN locations l ON l.id = i.location_id
            JOIN product_variants pv ON pv.id = i.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE p.status = 'published'
              AND p.is_active = TRUE
              AND pv.is_active = TRUE
              AND l.is_active = TRUE
              AND (i.stock_qty - i.reserved_qty) <= 3
              {inv_loc_extra}
            ORDER BY (i.stock_qty - i.reserved_qty) ASC, i.location_id, pv.id
            LIMIT 20
            """,
            loc_params,
        )
        low_stock_alerts = [
            {
                "location_id": row["location_id"],
                "location_code": row["location_code"],
                "location_name": row["location_name"],
                "variant_id": row["variant_id"],
                "sku": row["sku"],
                "size": row["size"],
                "color": row["color"],
                "product_id": row["product_id"],
                "product_name": row["product_name"],
                "stock_qty": int(row["stock_qty"]),
                "reserved_qty": int(row["reserved_qty"]),
                "available_qty": int(row["available_qty"]),
            }
            for row in cur.fetchall()
        ]

        return {
            "kpi": kpi,
            "by_channel": by_channel,
            "by_location": by_location,
            "top_products": top_products,
            "low_stock_alerts": low_stock_alerts,
        }
