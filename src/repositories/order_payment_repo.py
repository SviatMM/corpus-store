"""Репозиторій оплат замовлень: Bogus Bank Sandbox, прив'язка інвойсу й HMAC-вебхук."""

from datetime import UTC, datetime
from decimal import Decimal

from core.exceptions import ConflictError, NotFoundError, StoreError
from db.connection import get_connection, money_float, write_outbox
from logic.fulfillment import get_fulfillment_strategy
from logic.payment import build_fiscal_receipt
from repositories.audit_repo import record_order_status_change
from repositories.order_checkout_repo import release_expired_reservations
from repositories.order_common import _expire_locked_order_in_tx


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

            record_order_status_change(
                cur,
                order_id=order_id,
                old_status="pending",
                new_status="paid",
                changed_by_user_id=user_id,
                actor_role="customer",
                reason=f"Онлайн-оплата підтверджена ({existing_payment['provider']})",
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

        # 4. Оновлюємо payments, orders, історію статусу та shipments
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
        record_order_status_change(
            cur,
            order_id=order_id,
            old_status="pending",
            new_status="paid",
            changed_by_user_id=None,
            actor_role="system",
            reason=f"Підтвердження оплати вебхуком CORPUS BANK (invoice {invoice_id})",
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
