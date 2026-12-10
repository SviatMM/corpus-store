"""Репозиторій постачальників (Китай/Бангладеш), закупівель і переміщень."""

from decimal import Decimal

from core.exceptions import ConflictError, NotFoundError, StoreError
from db.connection import get_connection, money_float, write_outbox
from logic.supply import calculate_purchase_order_cost, validate_stock_transfer
from repositories.audit_repo import record_audit_log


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

        # 2. Завантажуємо останні 10 закупівель на Центральний склад
        cur.execute(
            """
            SELECT po.id, s.name AS supplier_name, s.country,
                   l.name AS destination_name, po.status,
                   po.total_cost_usd, po.currency, po.received_at,
                   po.created_by_user_id, u.full_name AS created_by_name,
                   COUNT(poi.id) AS items_count
            FROM purchase_orders po
            JOIN suppliers s ON s.id = po.supplier_id
            JOIN locations l ON l.id = po.destination_location_id
            LEFT JOIN users u ON u.id = po.created_by_user_id
            LEFT JOIN purchase_order_items poi ON poi.purchase_order_id = po.id
            GROUP BY po.id, s.name, s.country, l.name, u.full_name
            ORDER BY po.id DESC
            LIMIT 10
            """
        )
        purchase_orders = []
        for row in cur.fetchall():
            row["total_cost_usd"] = money_float(row["total_cost_usd"])
            row["received_at"] = (
                row["received_at"].isoformat() if row["received_at"] else None
            )
            purchase_orders.append(row)

        # 3. Завантажуємо останні 10 переміщень зі Складу у фізичні магазини
        cur.execute(
            """
            SELECT st.id, lf.name AS from_name, lt.name AS to_name, lt.city AS to_city,
                   lt.id AS to_location_id, pv.sku, p.name AS product_name,
                   pv.size, st.quantity, st.status, st.received_at,
                   st.created_by_user_id, u.full_name AS created_by_name
            FROM stock_transfers st
            JOIN locations lf ON lf.id = st.from_location_id
            JOIN locations lt ON lt.id = st.to_location_id
            JOIN product_variants pv ON pv.id = st.variant_id
            JOIN products p ON p.id = pv.product_id
            LEFT JOIN users u ON u.id = st.created_by_user_id
            ORDER BY st.id DESC
            LIMIT 10
            """
        )
        transfers = []
        for row in cur.fetchall():
            row["received_at"] = (
                row["received_at"].isoformat() if row["received_at"] else None
            )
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
    created_by_user_id: int | None = None,
    actor_role: str | None = None,
) -> dict:
    """Атомарно прийняти партію товару від постачальника на Центральний склад."""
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
            SELECT id, name FROM locations
            WHERE location_type = 'warehouse' AND is_active = TRUE
            ORDER BY id LIMIT 1
            """
        )
        warehouse = cur.fetchone()
        if warehouse is None:
            raise NotFoundError("Центральний склад не налаштовано")

        cur.execute(
            """
            SELECT pv.id, pv.sku, pv.size, p.name
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE pv.id = %s
            """,
            (variant_id,),
        )
        variant = cur.fetchone()
        if variant is None:
            raise NotFoundError("Варіант SKU не знайдено")

        # 2. Зберігаємо purchase_orders (з аудитом created_by_user_id) і позиції
        cur.execute(
            """
            INSERT INTO purchase_orders (
                supplier_id, destination_location_id, created_by_user_id,
                status, total_cost_usd, currency, received_at
            )
            VALUES (%s, %s, %s, 'received', %s, 'USD', now())
            RETURNING id, total_cost_usd, received_at
            """,
            (supplier_id, warehouse["id"], created_by_user_id, total_cost),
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
            (po["id"], variant_id, quantity, quantity, Decimal(str(unit_cost_usd))),
        )

        # 3. Оновлюємо залишок Центрального складу в таблиці inventory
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
        inv = cur.fetchone()

        # 4. Фіксуємо аудит приймання партії та подію supply.received у outbox_events
        record_audit_log(
            cur,
            actor_user_id=created_by_user_id,
            actor_role=actor_role,
            action="supply.receive",
            entity_type="purchase_order",
            entity_id=po["id"],
            before_state=None,
            after_state={
                "supplier_id": supplier_id,
                "variant_id": variant_id,
                "sku": variant["sku"],
                "quantity": quantity,
                "total_cost_usd": total_cost,
                "new_warehouse_stock": inv["stock_qty"],
            },
        )
        write_outbox(
            cur,
            "purchase_order",
            po["id"],
            "supply.received",
            {
                "supplier": supplier["name"],
                "country": supplier["country"],
                "sku": variant["sku"],
                "quantity": quantity,
                "total_cost_usd": money_float(total_cost),
                "created_by_user_id": created_by_user_id,
            },
        )

        return {
            "purchase_order_id": po["id"],
            "supplier_name": supplier["name"],
            "country": supplier["country"],
            "destination": warehouse["name"],
            "sku": variant["sku"],
            "product_name": variant["name"],
            "quantity": quantity,
            "total_cost_usd": money_float(total_cost),
            "new_warehouse_stock": inv["stock_qty"],
            "created_by_user_id": created_by_user_id,
        }


def transfer_stock_to_store(
    to_location_id: int,
    variant_id: int,
    quantity: int,
    *,
    created_by_user_id: int | None = None,
    actor_role: str | None = None,
) -> dict:
    """Атомарно перемістити товар із Центрального складу у фізичний простір."""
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
            "SELECT id, sku FROM product_variants WHERE id = %s",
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
        available = (
            max(0, src_inv["stock_qty"] - src_inv["reserved_qty"]) if src_inv else 0
        )
        try:
            validate_stock_transfer(warehouse, store, available, quantity)
        except ValueError as err:
            if quantity > available:
                raise ConflictError(str(err)) from err
            raise StoreError(str(err)) from err

        # 3. Оновлюємо залишки обох локацій (списання зі складу -> прихід у магазин)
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
        cur.execute(
            """
            INSERT INTO stock_transfers (
                from_location_id, to_location_id, variant_id,
                created_by_user_id, quantity, status, received_at
            )
            VALUES (%s, %s, %s, %s, %s, 'received', now())
            RETURNING id
            """,
            (warehouse["id"], store["id"], variant_id, created_by_user_id, quantity),
        )
        transfer_id = cur.fetchone()["id"]
        sku = variant["sku"]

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
                "warehouse_stock_after": new_wh_qty,
                "store_stock_after": new_store_qty,
            },
        )
        write_outbox(
            cur,
            "stock_transfer",
            transfer_id,
            "stock.transferred",
            {
                "from": warehouse["name"],
                "to": store["name"],
                "sku": sku,
                "quantity": quantity,
                "created_by_user_id": created_by_user_id,
            },
        )

        return {
            "transfer_id": transfer_id,
            "from_location": warehouse["name"],
            "to_location": store["name"],
            "sku": sku,
            "quantity": quantity,
            "warehouse_stock_after": new_wh_qty,
            "store_stock_after": new_store_qty,
            "created_by_user_id": created_by_user_id,
        }
