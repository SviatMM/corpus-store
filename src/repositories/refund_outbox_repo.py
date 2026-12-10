"""Репозиторій автоматичних ретраїв банківського рефанду (2-TX Outbox lease)."""

from collections.abc import Callable

from db.connection import get_connection

BANK_REFUND_RETRY_EVENT_TYPES: tuple[str, ...] = (
    "payment.refund_retry_required",
    "payment.late_webhook_refund_needed",
)


def relay_pending_refund_retries(
    refund_fn: Callable[[str, str], dict],
    *,
    limit: int = 20,
    max_attempts: int = 5,
    lease_seconds: int = 60,
) -> dict:
    """Обробити pending-ретраї рефанду у двох коротких TX (без HTTP під локом)."""
    claimed_jobs: list[dict] = []

    # 1. Коротка TX #1: захоплюємо готові події рефанду під SKIP LOCKED і ставимо lease
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, aggregate_id, event_type, payload_json
            FROM outbox_events
            WHERE status = 'pending'
              AND (next_retry_at IS NULL OR next_retry_at <= NOW())
              AND event_type = ANY(%s)
            ORDER BY created_at ASC, id ASC
            LIMIT %s
            FOR UPDATE SKIP LOCKED
            """,
            (list(BANK_REFUND_RETRY_EVENT_TYPES), limit),
        )
        rows = cur.fetchall()
        if not rows:
            return {
                "claimed": 0,
                "published": 0,
                "failed": 0,
                "dead_lettered": 0,
                "last_error": None,
            }

        claimed_ids = [str(row["id"]) for row in rows]
        for row in rows:
            payload = row.get("payload_json") or {}
            if not isinstance(payload, dict):
                payload = {}
            claimed_jobs.append(
                {
                    "event_id": str(row["id"]),
                    "aggregate_id": int(row["aggregate_id"]),
                    "event_type": str(row["event_type"]),
                    "invoice_id": str(payload.get("invoice_id") or "").strip(),
                    "reason": str(
                        payload.get("reason")
                        or f"Автоповернення коштів (замовлення №{row['aggregate_id']})"
                    ).strip(),
                }
            )

        cur.execute(
            """
            UPDATE outbox_events
            SET next_retry_at = NOW() + make_interval(secs => %s)
            WHERE id = ANY(%s::uuid[])
            """,
            (lease_seconds, claimed_ids),
        )

    # 2. Поза будь-якою транзакцією БД: викликаємо ідемпотентний рефанд у CORPUS BANK
    delivered_ids: list[str] = []
    failed_items: list[tuple[str, str]] = []
    last_error: str | None = None
    for job in claimed_jobs:
        if not job["invoice_id"]:
            err_msg = "У події outbox відсутній ідентифікатор інвойсу (invoice_id)"
            failed_items.append((job["event_id"], err_msg))
            last_error = err_msg
            continue
        try:
            refund_fn(job["invoice_id"], job["reason"])
            delivered_ids.append(job["event_id"])
        except Exception as exc:  # noqa: BLE001
            err_msg = (str(exc).strip() or type(exc).__name__)[:500]
            failed_items.append((job["event_id"], err_msg))
            last_error = err_msg

    # 3. Коротка TX #2: фіксуємо published або інкрементуємо attempts + backoff / DLQ
    dead_lettered = 0
    safe_max_attempts = max(1, min(int(max_attempts), 20))
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        if delivered_ids:
            cur.execute(
                """
                UPDATE outbox_events
                SET status = 'published',
                    published_at = NOW(),
                    last_error = NULL,
                    next_retry_at = NULL
                WHERE id = ANY(%s::uuid[])
                """,
                (delivered_ids,),
            )

        for event_id, err_msg in failed_items:
            cur.execute(
                """
                UPDATE outbox_events
                SET attempts = LEAST(20, attempts + 1),
                    last_error = %s,
                    status = CASE
                        WHEN attempts + 1 >= %s THEN 'failed'
                        ELSE 'pending'
                    END,
                    next_retry_at = CASE
                        WHEN attempts + 1 >= %s THEN NULL
                        ELSE NOW() + make_interval(
                            secs => LEAST(300, 5 * POWER(2, LEAST(attempts, 6))::int)
                        )
                    END
                WHERE id = %s::uuid
                  AND status = 'pending'
                RETURNING status
                """,
                (err_msg, safe_max_attempts, safe_max_attempts, event_id),
            )
            updated = cur.fetchone()
            if updated is not None and updated["status"] == "failed":
                dead_lettered += 1

    return {
        "claimed": len(claimed_jobs),
        "published": len(delivered_ids),
        "failed": len(failed_items),
        "dead_lettered": dead_lettered,
        "last_error": last_error,
    }
