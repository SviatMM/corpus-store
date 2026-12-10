"""Спільні хелпери репозиторію замовлень: серіалізація, блокування та прострочення."""

from core.exceptions import NotFoundError, StoreError
from db.connection import get_connection, money_float, write_outbox
from repositories.audit_repo import record_order_status_change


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

    # 3. Фіксуємо перехід в order_status_history та подію в Transactional Outbox
    record_order_status_change(
        cur,
        order_id=order_id,
        old_status="pending",
        new_status="expired",
        changed_by_user_id=None,
        actor_role="system",
        reason="Термін резервування замовлення (15 хв) вичерпано",
    )
    write_outbox(
        cur,
        "order",
        order_id,
        "order.expired",
        {"order_id": order_id, "reason": "reservation_timeout"},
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
