"""Фоновий Outbox Relay воркер: CRM-події та автоматичні ретраї рефандів банку."""

import logging
import os
import signal
import time
from pathlib import Path

from repositories import crm_outbox_repo, refund_outbox_repo
from services import bank_client, crm_client

logger = logging.getLogger("corpus.outbox_relay")
DEFAULT_HEARTBEAT_PATH = "/tmp/corpus-outbox-relay.heartbeat"
_STOP_REQUESTED = False


def _handle_stop_signal(_signum: int, _frame: object) -> None:
    """Коректно зупинити цикл Outbox Relay при отриманні SIGTERM / SIGINT."""
    global _STOP_REQUESTED
    _STOP_REQUESTED = True


def write_heartbeat(path: str | Path | None = None) -> Path:
    """Записати свіжий UNIX-timestamp у heartbeat-файл для Docker healthcheck."""
    # 1. Визначаємо шлях файлу пульсу воркера з аргументу або змінної середовища
    target = Path(
        path
        if path is not None
        else os.getenv("OUTBOX_HEARTBEAT_PATH", DEFAULT_HEARTBEAT_PATH)
    )

    # 2. Записуємо поточний UNIX-час, щоб healthcheck міг перевірити активність циклу
    target.write_text(f"{time.time():.3f}\n", encoding="utf-8")
    return target


def relay_once(*, limit: int = 50) -> dict:
    """Прогнати один атомарний батч pending-подій Outbox у CORPUS CRM."""
    return crm_outbox_repo.relay_pending_crm_events(
        crm_client.dispatch_outbox_event,
        limit=limit,
    )


def process_pending_refund_retries(
    *,
    limit: int = 20,
    max_attempts: int = 5,
    lease_seconds: int = 60,
) -> dict:
    """Прогнати один батч автоматичних ретраїв банківського рефанду (2-TX lease)."""
    # 1. Виконуємо 2-TX ретрай подій payment.refund_retry_required / late_webhook
    return refund_outbox_repo.relay_pending_refund_retries(
        lambda invoice_id, reason: bank_client.refund_bank_invoice(
            invoice_id=invoice_id,
            reason=reason,
        ),
        limit=limit,
        max_attempts=max_attempts,
        lease_seconds=lease_seconds,
    )


def main() -> None:
    """Запустити безперервний цикл Outbox Relay (CRM + ретраї рефандів банку)."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        datefmt="%H:%M:%S",
    )
    signal.signal(signal.SIGTERM, _handle_stop_signal)
    signal.signal(signal.SIGINT, _handle_stop_signal)

    poll_interval = float(os.getenv("OUTBOX_POLL_INTERVAL", "3.0"))
    backoff = poll_interval
    write_heartbeat()
    logger.info("CORPUS Outbox Relay запущено (інтервал %.1f с)...", poll_interval)

    while not _STOP_REQUESTED:
        try:
            # 1. Доставляємо CRM-події (ізольовані від черги банківських рефандів)
            stats = relay_once(limit=50)
            # 2. Окремо обробляємо чергу автоматичних ретраїв банківського рефанду
            refund_stats = process_pending_refund_retries(limit=20)
            write_heartbeat()

            if stats["published"] > 0:
                logger.info(
                    "[OUTBOX-RELAY] Доставлено %s/%s подій у CORPUS CRM",
                    stats["published"],
                    stats["claimed"],
                )
            if refund_stats["published"] > 0:
                logger.info(
                    "[REFUND-RETRY] Виконано %s/%s авто-рефандів у CORPUS BANK",
                    refund_stats["published"],
                    refund_stats["claimed"],
                )

            had_failure = stats["failed"] > 0 or refund_stats["failed"] > 0
            if had_failure:
                err_text = stats["last_error"] or refund_stats["last_error"]
                logger.warning(
                    "[OUTBOX-RELAY] Помилка доставки (%s), пауза %.1f с",
                    err_text,
                    backoff,
                )
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
            else:
                backoff = poll_interval
                if stats["claimed"] < 50 and refund_stats["claimed"] < 20:
                    time.sleep(poll_interval)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[OUTBOX-RELAY] Збій циклу опитування: %s", exc)
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 30.0)

    logger.info("CORPUS Outbox Relay коректно зупинено.")


if __name__ == "__main__":
    main()
