"""Репозиторій постачальників (Китай/Бангладеш), закупівель і переміщень."""

from datetime import datetime
from decimal import Decimal

from core.exceptions import ConflictError, NotFoundError, StoreError
from db.connection import get_connection, money_float, write_outbox
from logic.supply import calculate_purchase_order_cost, validate_stock_transfer
from repositories.audit_repo import record_audit_log


def _iso(value: datetime | None) -> str | None:
    """Перетворити datetime у ISO-рядок для JSON-контракту."""
    return value.isoformat() if value else None


def list_supply_overview() -> dict:
    """Завантажити постачальників, останні закупівлі та переміщення Склад -> Магазин."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо активних постачальників Китаю й Бангладешу
        cur.execute(
            """
            SELECT id, name, country, city, contact_email, lead_time_days
            FROM suppliers
            WHERE is_active = TRUE
            ORDER BY id
            """
        )
        suppliers = cur.fetchall()

        # 2. Завантажуємо останні 20 закупівель на Центральний склад
        cur.execute(
            """
            SELECT po.id, s.name AS supplier_name, s.country,
                   l.name AS destination_name, po.status,
                   po.total_cost_usd, po.currency, po.ordered_at,
                   po.expected_arrival_at, po.received_at, po.notes,
                   po.created_by_user_id, u.full_name AS created_by_name,
                   COUNT(poi.id) AS items_count,
                   COALESCE(SUM(poi.quantity_ordered), 0) AS total_units
            FROM purchase_orders po
            JOIN suppliers s ON s.id = po.supplier_id
            JOIN locations l ON l.id = po.destination_location_id
            LEFT JOIN users u ON u.id = po.created_by_user_id
            LEFT JOIN purchase_order_items poi ON poi.purchase_order_id = po.id
            GROUP BY po.id, s.name, s.country, l.name, u.full_name
            ORDER BY po.id DESC
            LIMIT 20
            """
        )
        purchase_orders = []
        for row in cur.fetchall():
            row["total_cost_usd"] = money_float(row["total_cost_usd"])
            row["ordered_at"] = _iso(row["ordered_at"])
            row["expected_arrival_at"] = _iso(row["expected_arrival_at"])
            row["received_at"] = _iso(row["received_at"])
            purchase_orders.append(row)

        # 3. Завантажуємо останні 20 переміщень зі Складу у фізичні магазини
        cur.execute(
            """
            SELECT st.id, lf.name AS from_name, lt.name AS to_name, lt.city AS to_city,
                   lt.id AS to_location_id, pv.sku, p.name AS product_name,
                   pv.size, pv.color, st.quantity, st.status,
                   st.created_at, st.expected_arrival_at, st.received_at, st.notes,
                   st.created_by_user_id, u.full_name AS created_by_name,
                   GREATEST(
                       (SELECT COUNT(*) FROM stock_transfer_items sti
                        WHERE sti.transfer_id = st.id),
                       CASE WHEN st.variant_id IS NOT NULL THEN 1 ELSE 0 END
                   ) AS items_count
            FROM stock_transfers st
            JOIN locations lf ON lf.id = st.from_location_id
            JOIN locations lt ON lt.id = st.to_location_id
            LEFT JOIN product_variants pv ON pv.id = st.variant_id
            LEFT JOIN products p ON p.id = pv.product_id
            LEFT JOIN users u ON u.id = st.created_by_user_id
            ORDER BY st.id DESC
            LIMIT 20
            """
        )
        transfers = []
        for row in cur.fetchall():
            row["created_at"] = _iso(row["created_at"])
            row["expected_arrival_at"] = _iso(row["expected_arrival_at"])
            row["received_at"] = _iso(row["received_at"])
            transfers.append(row)

        return {
            "suppliers": suppliers,
            "purchase_orders": purchase_orders,
            "transfers": transfers,
        }


def receive_purchase_order(
    supplier_id: int,
    variant_id: int,
    quantity: int,
    unit_cost_usd: Decimal | float,
    *,
    status: str = "received",
    expected_arrival_at: datetime | None = None,
    notes: str = "",
    created_by_user_id: int | None = None,
    actor_role: str | None = None,
) -> dict:
    """Атомарно створити або прийняти партію товару від постачальника на Склад."""
    try:
        total_cost = calculate_purchase_order_cost(quantity, unit_cost_usd)
    except ValueError as err:
        raise StoreError(str(err)) from err

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Перевіряємо існування постачальника, Центрального складу та SKU
        cur.execute(
            "SELECT id, name, country FROM suppliers WHERE id = %s",
            (supplier_id,),
        )
        supplier = cur.fetchone()
        if supplier is None:
            raise NotFoundError("Постачальника не знайдено")

        cur.execute(
            """
            SELECT id, name, city FROM locations
            WHERE location_type = 'warehouse' AND is_active = TRUE
            ORDER BY id LIMIT 1
            """
        )
        warehouse = cur.fetchone()
        if warehouse is None:
            raise NotFoundError("Центральний склад не налаштовано")

        cur.execute(
            """
            SELECT pv.id, pv.sku, pv.size, pv.color, p.name
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE pv.id = %s
            """,
            (variant_id,),
        )
        variant = cur.fetchone()
        if variant is None:
            raise NotFoundError("Варіант SKU не знайдено")

        is_received = status == "received"
        clean_notes = notes.strip()

        # 2. Зберігаємо purchase_orders (з аудитом created_by_user_id) і позиції
        cur.execute(
            """
            INSERT INTO purchase_orders (
                supplier_id, destination_location_id, created_by_user_id,
                status, total_cost_usd, currency, expected_arrival_at,
                received_at, notes
            )
            VALUES (
                %s, %s, %s, %s, %s, 'USD', %s,
                CASE WHEN %s = 'received' THEN now() ELSE NULL END,
                %s
            )
            RETURNING id, status, total_cost_usd, ordered_at,
                      expected_arrival_at, received_at
            """,
            (
                supplier_id,
                warehouse["id"],
                created_by_user_id,
                status,
                total_cost,
                expected_arrival_at,
                status,
                clean_notes,
            ),
        )
        po = cur.fetchone()

        cur.execute(
            """
            INSERT INTO purchase_order_items (
                purchase_order_id, variant_id,
                quantity_ordered, quantity_received, unit_cost_usd
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                po["id"],
                variant_id,
                quantity,
                quantity if is_received else 0,
                Decimal(str(unit_cost_usd)),
            ),
        )

        # 3. Якщо поставка одразу прийнята — оновлюємо залишок Центрального складу
        new_wh_stock: int | None = None
        if is_received:
            cur.execute(
                """
                INSERT INTO inventory (location_id, variant_id, stock_qty, reserved_qty)
                VALUES (%s, %s, %s, 0)
                ON CONFLICT (location_id, variant_id)
                DO UPDATE SET stock_qty = inventory.stock_qty + EXCLUDED.stock_qty
                RETURNING stock_qty, reserved_qty
                """,
                (warehouse["id"], variant_id, quantity),
            )
            new_wh_stock = cur.fetchone()["stock_qty"]

        # 4. Фіксуємо аудит та подію в outbox_events із повним знімком поставки для CRM
        event_type = "supply.received" if is_received else "supply.created"
        record_audit_log(
            cur,
            actor_user_id=created_by_user_id,
            actor_role=actor_role,
            action="supply.receive" if is_received else "supply.create",
            entity_type="purchase_order",
            entity_id=po["id"],
            before_state=None,
            after_state={
                "supplier_id": supplier_id,
                "variant_id": variant_id,
                "sku": variant["sku"],
                "quantity": quantity,
                "status": status,
                "total_cost_usd": total_cost,
                "new_warehouse_stock": new_wh_stock,
            },
        )
        write_outbox(
            cur,
            "purchase_order",
            po["id"],
            event_type,
            {
                "shipment_kind": "purchase_order",
                "external_id": po["id"],
                "reference_code": f"PO-{po['id']:04d}",
                "status": po["status"],
                "supplier": supplier["name"],
                "origin_name": supplier["name"],
                "origin_country": supplier["country"],
                "destination_name": warehouse["name"],
                "destination_city": warehouse["city"],
                "sku": variant["sku"],
                "quantity": quantity,
                "total_units": quantity,
                "total_cost_usd": str(total_cost),
                "currency": "USD",
                "notes": clean_notes,
                "ordered_at": _iso(po["ordered_at"]),
                "expected_arrival_at": _iso(po["expected_arrival_at"]),
                "received_at": _iso(po["received_at"]),
                "items_summary": [
                    {
                        "sku": variant["sku"],
                        "product_name": variant["name"],
                        "size": variant["size"],
                        "color": variant["color"],
                        "quantity": quantity,
                        "unit_cost_usd": str(Decimal(str(unit_cost_usd))),
                    }
                ],
                "created_by_user_id": created_by_user_id,
            },
        )

        return {
            "purchase_order_id": po["id"],
            "status": po["status"],
            "supplier_name": supplier["name"],
            "country": supplier["country"],
            "destination": warehouse["name"],
            "sku": variant["sku"],
            "product_name": variant["name"],
            "quantity": quantity,
            "total_cost_usd": money_float(total_cost),
            "new_warehouse_stock": new_wh_stock,
            "expected_arrival_at": _iso(po["expected_arrival_at"]),
            "received_at": _iso(po["received_at"]),
            "notes": clean_notes,
            "created_by_user_id": created_by_user_id,
        }


def update_purchase_order_status(
    po_id: int,
    new_status: str,
    *,
    expected_arrival_at: datetime | None = None,
    notes: str | None = None,
    actor_user_id: int | None = None,
    actor_role: str | None = None,
) -> dict:
    """Змінити етап поставки (draft/ordered/in_transit -> received/cancelled)."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо запис purchase_orders для виключення гонки станів
        cur.execute(
            """
            SELECT po.id, po.supplier_id, po.destination_location_id, po.status,
                   po.total_cost_usd, po.currency, po.ordered_at,
                   po.expected_arrival_at, po.received_at, po.notes,
                   s.name AS supplier_name, s.country AS supplier_country,
                   l.name AS destination_name, l.city AS destination_city
            FROM purchase_orders po
            JOIN suppliers s ON s.id = po.supplier_id
            JOIN locations l ON l.id = po.destination_location_id
            WHERE po.id = %s
            FOR UPDATE OF po
            """,
            (po_id,),
        )
        po = cur.fetchone()
        if po is None:
            raise NotFoundError("Поставку (Purchase Order) не знайдено")

        old_status = po["status"]
        if old_status in ("received", "cancelled") and old_status != new_status:
            raise ConflictError(
                f"Поставка у фінальному статусі '{old_status}' не може змінити етап"
            )

        # 2. Завантажуємо позиції поставки
        cur.execute(
            """
            SELECT poi.id, poi.variant_id, poi.quantity_ordered,
                   poi.quantity_received, poi.unit_cost_usd,
                   pv.sku, pv.size, pv.color, p.name AS product_name
            FROM purchase_order_items poi
            JOIN product_variants pv ON pv.id = poi.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE poi.purchase_order_id = %s
            ORDER BY poi.id ASC
            """,
            (po_id,),
        )
        items = cur.fetchall()

        # 3. При переході в 'received' оприбутковуємо залишки в inventory
        if new_status == "received" and old_status != "received":
            for item in items:
                delta = int(item["quantity_ordered"]) - int(item["quantity_received"])
                if delta > 0:
                    cur.execute(
                        """
                        INSERT INTO inventory (
                            location_id, variant_id, stock_qty, reserved_qty
                        )
                        VALUES (%s, %s, %s, 0)
                        ON CONFLICT (location_id, variant_id)
                        DO UPDATE SET
                            stock_qty = inventory.stock_qty + EXCLUDED.stock_qty
                        """,
                        (po["destination_location_id"], item["variant_id"], delta),
                    )
                cur.execute(
                    """
                    UPDATE purchase_order_items
                    SET quantity_received = quantity_ordered
                    WHERE id = %s
                    """,
                    (item["id"],),
                )

        # 4. Оновлюємо статус, ETA та нотатку в purchase_orders
        next_eta = (
            expected_arrival_at
            if expected_arrival_at is not None
            else po["expected_arrival_at"]
        )
        next_notes = notes.strip() if notes is not None else po["notes"]
        cur.execute(
            """
            UPDATE purchase_orders
            SET status = %s,
                expected_arrival_at = %s,
                notes = %s,
                received_at = CASE
                    WHEN %s = 'received' AND received_at IS NULL THEN now()
                    ELSE received_at
                END
            WHERE id = %s
            RETURNING status, expected_arrival_at, received_at, notes
            """,
            (new_status, next_eta, next_notes, new_status, po_id),
        )
        updated = cur.fetchone()

        total_units = sum(int(i["quantity_ordered"]) for i in items)
        items_summary = [
            {
                "sku": i["sku"],
                "product_name": i["product_name"],
                "size": i["size"],
                "color": i["color"],
                "quantity": int(i["quantity_ordered"]),
                "unit_cost_usd": str(i["unit_cost_usd"]),
            }
            for i in items
        ]
        first_sku = items[0]["sku"] if items else None
        event_type = (
            "supply.received"
            if new_status == "received" and old_status != "received"
            else "supply.status_updated"
        )
        record_audit_log(
            cur,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="supply.status_update",
            entity_type="purchase_order",
            entity_id=po_id,
            before_state={"status": old_status},
            after_state={"status": updated["status"], "notes": updated["notes"]},
        )
        write_outbox(
            cur,
            "purchase_order",
            po_id,
            event_type,
            {
                "shipment_kind": "purchase_order",
                "external_id": po_id,
                "reference_code": f"PO-{po_id:04d}",
                "status": updated["status"],
                "supplier": po["supplier_name"],
                "origin_name": po["supplier_name"],
                "origin_country": po["supplier_country"],
                "destination_name": po["destination_name"],
                "destination_city": po["destination_city"],
                "sku": first_sku,
                "quantity": total_units,
                "total_units": total_units,
                "total_cost_usd": str(po["total_cost_usd"]),
                "currency": po["currency"],
                "notes": updated["notes"],
                "ordered_at": _iso(po["ordered_at"]),
                "expected_arrival_at": _iso(updated["expected_arrival_at"]),
                "received_at": _iso(updated["received_at"]),
                "items_summary": items_summary,
                "created_by_user_id": actor_user_id,
            },
        )
        return {
            "purchase_order_id": po_id,
            "status": updated["status"],
            "expected_arrival_at": _iso(updated["expected_arrival_at"]),
            "received_at": _iso(updated["received_at"]),
            "notes": updated["notes"],
        }


def transfer_stock_to_store(
    to_location_id: int,
    variant_id: int,
    quantity: int,
    *,
    status: str = "received",
    expected_arrival_at: datetime | None = None,
    notes: str = "",
    created_by_user_id: int | None = None,
    actor_role: str | None = None,
) -> dict:
    """Атомарно створити або виконати переміщення Склад -> фізичний простір."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Завантажуємо склад відправлення, локацію призначення та перевіряємо SKU
        cur.execute(
            """
            SELECT id, code, name, city, location_type FROM locations
            WHERE location_type = 'warehouse' AND is_active = TRUE
            ORDER BY id LIMIT 1
            """
        )
        warehouse = cur.fetchone()
        cur.execute(
            """
            SELECT id, code, name, city, location_type
            FROM locations WHERE id = %s AND is_active = TRUE
            """,
            (to_location_id,),
        )
        store = cur.fetchone()
        if warehouse is None or store is None:
            raise NotFoundError("Склад або обраний магазин не знайдено")
        if store["location_type"] != "store":
            raise StoreError("Переміщення дозволено лише у фізичний простір (store)")

        cur.execute(
            """
            SELECT pv.id, pv.sku, pv.size, pv.color, p.name AS product_name
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE pv.id = %s
            """,
            (variant_id,),
        )
        variant = cur.fetchone()
        if variant is None:
            raise NotFoundError("Варіант SKU не знайдено")

        # 2. Блокуємо обидва рядки inventory в ORDER BY location_id, variant_id
        cur.execute(
            """
            SELECT location_id, variant_id, stock_qty, reserved_qty
            FROM inventory
            WHERE variant_id = %s AND location_id = ANY(%s)
            ORDER BY location_id, variant_id
            FOR UPDATE
            """,
            (variant_id, [warehouse["id"], store["id"]]),
        )
        inv_by_loc = {row["location_id"]: row for row in cur.fetchall()}
        src_inv = inv_by_loc.get(warehouse["id"])
        dst_inv = inv_by_loc.get(store["id"])
        available = (
            max(0, src_inv["stock_qty"] - src_inv["reserved_qty"]) if src_inv else 0
        )
        try:
            validate_stock_transfer(warehouse, store, available, quantity)
        except ValueError as err:
            if quantity > available:
                raise ConflictError(str(err)) from err
            raise StoreError(str(err)) from err

        # 3. Оновлюємо залишки залежно від статусу погрузки
        new_wh_qty = src_inv["stock_qty"] if src_inv else 0
        new_store_qty = dst_inv["stock_qty"] if dst_inv else 0
        if status in ("in_transit", "received"):
            cur.execute(
                """
                UPDATE inventory
                SET stock_qty = stock_qty - %s
                WHERE location_id = %s AND variant_id = %s
                RETURNING stock_qty
                """,
                (quantity, warehouse["id"], variant_id),
            )
            new_wh_qty = cur.fetchone()["stock_qty"]

        if status == "received":
            cur.execute(
                """
                INSERT INTO inventory (location_id, variant_id, stock_qty, reserved_qty)
                VALUES (%s, %s, %s, 0)
                ON CONFLICT (location_id, variant_id)
                DO UPDATE SET stock_qty = inventory.stock_qty + EXCLUDED.stock_qty
                RETURNING stock_qty
                """,
                (store["id"], variant_id, quantity),
            )
            new_store_qty = cur.fetchone()["stock_qty"]

        # 4. Зберігаємо накладну у stock_transfers з аудитом created_by_user_id
        clean_notes = notes.strip()
        cur.execute(
            """
            INSERT INTO stock_transfers (
                from_location_id, to_location_id, variant_id,
                created_by_user_id, quantity, status,
                expected_arrival_at, received_at, notes
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s,
                CASE WHEN %s = 'received' THEN now() ELSE NULL END,
                %s
            )
            RETURNING id, status, created_at, expected_arrival_at, received_at
            """,
            (
                warehouse["id"],
                store["id"],
                variant_id,
                created_by_user_id,
                quantity,
                status,
                expected_arrival_at,
                status,
                clean_notes,
            ),
        )
        tr = cur.fetchone()
        transfer_id = tr["id"]
        cur.execute(
            """
            INSERT INTO stock_transfer_items (transfer_id, variant_id, quantity)
            VALUES (%s, %s, %s)
            ON CONFLICT (transfer_id, variant_id)
            DO UPDATE SET quantity = stock_transfer_items.quantity + EXCLUDED.quantity
            """,
            (transfer_id, variant_id, quantity),
        )
        sku = variant["sku"]
        event_type = (
            "stock.transferred" if status == "received" else "stock.transfer_created"
        )

        record_audit_log(
            cur,
            actor_user_id=created_by_user_id,
            actor_role=actor_role,
            action="supply.transfer",
            entity_type="stock_transfer",
            entity_id=transfer_id,
            before_state={
                "warehouse_stock": src_inv["stock_qty"] if src_inv else 0,
            },
            after_state={
                "from_location_id": warehouse["id"],
                "to_location_id": store["id"],
                "variant_id": variant_id,
                "sku": sku,
                "quantity": quantity,
                "status": tr["status"],
                "warehouse_stock_after": new_wh_qty,
                "store_stock_after": new_store_qty,
            },
        )
        write_outbox(
            cur,
            "stock_transfer",
            transfer_id,
            event_type,
            {
                "shipment_kind": "stock_transfer",
                "external_id": transfer_id,
                "reference_code": f"TR-{transfer_id:04d}",
                "status": tr["status"],
                "from": warehouse["name"],
                "to": store["name"],
                "origin_name": warehouse["name"],
                "origin_country": warehouse["city"],
                "destination_name": store["name"],
                "destination_city": store["city"],
                "sku": sku,
                "quantity": quantity,
                "total_units": quantity,
                "total_cost_usd": "0.00",
                "currency": "UAH",
                "notes": clean_notes,
                "ordered_at": _iso(tr["created_at"]),
                "expected_arrival_at": _iso(tr["expected_arrival_at"]),
                "received_at": _iso(tr["received_at"]),
                "items_summary": [
                    {
                        "sku": sku,
                        "product_name": variant["product_name"],
                        "size": variant["size"],
                        "color": variant["color"],
                        "quantity": quantity,
                        "unit_cost_usd": None,
                    }
                ],
                "created_by_user_id": created_by_user_id,
            },
        )

        return {
            "transfer_id": transfer_id,
            "status": tr["status"],
            "from_location": warehouse["name"],
            "to_location": store["name"],
            "sku": sku,
            "quantity": quantity,
            "warehouse_stock_after": new_wh_qty,
            "store_stock_after": new_store_qty,
            "expected_arrival_at": _iso(tr["expected_arrival_at"]),
            "received_at": _iso(tr["received_at"]),
            "notes": clean_notes,
            "created_by_user_id": created_by_user_id,
        }


def update_stock_transfer_status(
    transfer_id: int,
    new_status: str,
    *,
    expected_arrival_at: datetime | None = None,
    notes: str | None = None,
    actor_user_id: int | None = None,
    actor_role: str | None = None,
) -> dict:
    """Змінити етап погрузки Склад -> Магазин із коректним рухом залишків."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо накладну переміщення
        cur.execute(
            """
            SELECT st.id, st.from_location_id, st.to_location_id, st.variant_id,
                   st.quantity, st.status, st.created_at,
                   st.expected_arrival_at, st.received_at, st.notes,
                   lf.name AS from_name, lf.city AS from_city,
                   lt.name AS to_name, lt.city AS to_city,
                   pv.sku, pv.size, pv.color, p.name AS product_name
            FROM stock_transfers st
            JOIN locations lf ON lf.id = st.from_location_id
            JOIN locations lt ON lt.id = st.to_location_id
            JOIN product_variants pv ON pv.id = st.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE st.id = %s
            FOR UPDATE OF st
            """,
            (transfer_id,),
        )
        tr = cur.fetchone()
        if tr is None:
            raise NotFoundError("Накладну переміщення не знайдено")

        old_status = tr["status"]
        if old_status in ("received", "cancelled") and old_status != new_status:
            raise ConflictError(
                f"Переміщення у фінальному статусі '{old_status}' не може змінити етап"
            )

        qty = int(tr["quantity"])
        # 2. Блокуємо рядки inventory обох локацій в детермінованому порядку
        cur.execute(
            """
            SELECT location_id, variant_id, stock_qty, reserved_qty
            FROM inventory
            WHERE variant_id = %s AND location_id = ANY(%s)
            ORDER BY location_id, variant_id
            FOR UPDATE
            """,
            (tr["variant_id"], [tr["from_location_id"], tr["to_location_id"]]),
        )
        inv_by_loc = {row["location_id"]: row for row in cur.fetchall()}
        src_inv = inv_by_loc.get(tr["from_location_id"])

        # 3. Застосовуємо дельту по залишках залежно від переходу статусів
        if old_status == "created" and new_status in ("in_transit", "received"):
            available = (
                max(0, src_inv["stock_qty"] - src_inv["reserved_qty"]) if src_inv else 0
            )
            if qty > available:
                raise ConflictError(
                    f"Недостатньо вільного залишку на складі ({available} < {qty})"
                )
            cur.execute(
                """
                UPDATE inventory
                SET stock_qty = stock_qty - %s
                WHERE location_id = %s AND variant_id = %s
                """,
                (qty, tr["from_location_id"], tr["variant_id"]),
            )

        if old_status in ("created", "in_transit") and new_status == "received":
            cur.execute(
                """
                INSERT INTO inventory (location_id, variant_id, stock_qty, reserved_qty)
                VALUES (%s, %s, %s, 0)
                ON CONFLICT (location_id, variant_id)
                DO UPDATE SET stock_qty = inventory.stock_qty + EXCLUDED.stock_qty
                """,
                (tr["to_location_id"], tr["variant_id"], qty),
            )
        elif old_status == "in_transit" and new_status == "cancelled":
            cur.execute(
                """
                INSERT INTO inventory (location_id, variant_id, stock_qty, reserved_qty)
                VALUES (%s, %s, %s, 0)
                ON CONFLICT (location_id, variant_id)
                DO UPDATE SET stock_qty = inventory.stock_qty + EXCLUDED.stock_qty
                """,
                (tr["from_location_id"], tr["variant_id"], qty),
            )

        # 4. Оновлюємо статус, ETA, нотатку та пишемо подію у Outbox
        next_eta = (
            expected_arrival_at
            if expected_arrival_at is not None
            else tr["expected_arrival_at"]
        )
        next_notes = notes.strip() if notes is not None else tr["notes"]
        cur.execute(
            """
            UPDATE stock_transfers
            SET status = %s,
                expected_arrival_at = %s,
                notes = %s,
                received_at = CASE
                    WHEN %s = 'received' AND received_at IS NULL THEN now()
                    ELSE received_at
                END
            WHERE id = %s
            RETURNING status, expected_arrival_at, received_at, notes
            """,
            (new_status, next_eta, next_notes, new_status, transfer_id),
        )
        updated = cur.fetchone()
        event_type = (
            "stock.transferred"
            if new_status == "received" and old_status != "received"
            else "stock.transfer_updated"
        )
        record_audit_log(
            cur,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="supply.transfer_status_update",
            entity_type="stock_transfer",
            entity_id=transfer_id,
            before_state={"status": old_status},
            after_state={"status": updated["status"], "notes": updated["notes"]},
        )
        write_outbox(
            cur,
            "stock_transfer",
            transfer_id,
            event_type,
            {
                "shipment_kind": "stock_transfer",
                "external_id": transfer_id,
                "reference_code": f"TR-{transfer_id:04d}",
                "status": updated["status"],
                "from": tr["from_name"],
                "to": tr["to_name"],
                "origin_name": tr["from_name"],
                "origin_country": tr["from_city"],
                "destination_name": tr["to_name"],
                "destination_city": tr["to_city"],
                "sku": tr["sku"],
                "quantity": qty,
                "total_units": qty,
                "total_cost_usd": "0.00",
                "currency": "UAH",
                "notes": updated["notes"],
                "ordered_at": _iso(tr["created_at"]),
                "expected_arrival_at": _iso(updated["expected_arrival_at"]),
                "received_at": _iso(updated["received_at"]),
                "items_summary": [
                    {
                        "sku": tr["sku"],
                        "product_name": tr["product_name"],
                        "size": tr["size"],
                        "color": tr["color"],
                        "quantity": qty,
                        "unit_cost_usd": None,
                    }
                ],
                "created_by_user_id": actor_user_id,
            },
        )
        return {
            "transfer_id": transfer_id,
            "status": updated["status"],
            "expected_arrival_at": _iso(updated["expected_arrival_at"]),
            "received_at": _iso(updated["received_at"]),
            "notes": updated["notes"],
        }
