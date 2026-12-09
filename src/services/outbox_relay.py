"""Фоновий Transactional Outbox Relay воркер: store_db.outbox_events → CORPUS CRM."""

import logging
import os
import signal
import time

from repositories import crm_outbox_repo
from services import crm_client

logger = logging.getLogger("corpus.outbox_relay")
_STOP_REQUESTED = False


def _handle_stop_signal(_signum: int, _frame: object) -> None:
    """Коректно зупинити цикл Outbox Relay при отриманні SIGTERM / SIGINT."""
    global _STOP_REQUESTED
    _STOP_REQUESTED = True


def relay_once(*, limit: int = 50) -> dict:
    """Прогнати один атомарний батч pending-подій Outbox у CORPUS CRM."""
    return crm_outbox_repo.relay_pending_crm_events(
        crm_client.dispatch_outbox_event,
        limit=limit,
    )


def main() -> None:
    """Запустити безперервний цикл Outbox Relay із backoff та graceful shutdown."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        datefmt="%H:%M:%S",
    )
    signal.signal(signal.SIGTERM, _handle_stop_signal)
    signal.signal(signal.SIGINT, _handle_stop_signal)

    poll_interval = float(os.getenv("OUTBOX_POLL_INTERVAL", "3.0"))
    backoff = poll_interval
    logger.info("CORPUS Outbox Relay запущено (інтервал %.1f с)...", poll_interval)

    while not _STOP_REQUESTED:
        try:
            stats = relay_once(limit=50)
            if stats["published"] > 0:
                logger.info(
                    "[OUTBOX-RELAY] Доставлено %s/%s подій у CORPUS CRM",
                    stats["published"],
                    stats["claimed"],
                )
            if stats["failed"] > 0:
                logger.warning(
                    "[OUTBOX-RELAY] Помилка доставки (%s), пауза %.1f с",
                    stats["last_error"],
                    backoff,
                )
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
            else:
                backoff = poll_interval
                if stats["claimed"] < 50:
                    time.sleep(poll_interval)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[OUTBOX-RELAY] Збій циклу опитування: %s", exc)
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 30.0)

    logger.info("CORPUS Outbox Relay коректно зупинено.")


if __name__ == "__main__":
    main()
