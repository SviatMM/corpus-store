"""Фоновий Outbox Relay воркер: CRM-події та автоматичні ретраї рефандів банку."""

import logging
import os
import signal
import time
from pathlib import Path

from core.logging_setup import configure_store_logging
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


def _error_batch_stats(exc: Exception) -> dict:
    """Сформувати безпечний підсумок батчу при транзитному збої віддаленого сервісу."""
    err_msg = (str(exc).strip() or type(exc).__name__)[:500]
    return {
        "claimed": 0,
        "published": 0,
        "failed": 1,
        "dead_lettered": 0,
        "last_error": err_msg,
    }


def drain_once(*, crm_limit: int = 50, refund_limit: int = 20) -> dict:
    """Виконати 1 батч CRM Outbox і 1 батч Bank Refund Retry без підйому 500."""
    # 1. Проганяємо батч CRM Outbox із захистом від транзитних мережевих помилок
    try:
        crm_stats = relay_once(limit=crm_limit)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[OUTBOX-DRAIN] Збій CRM Outbox батчу: %s", exc)
        crm_stats = _error_batch_stats(exc)

    # 2. Проганяємо батч ретраїв банківського рефанду ізольовано від CRM
    try:
        refund_stats = process_pending_refund_retries(limit=refund_limit)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[OUTBOX-DRAIN] Збій Bank Refund Retry батчу: %s", exc)
        refund_stats = _error_batch_stats(exc)

    # 3. Повертаємо типізований агрегований підсумок для cron / внутрішнього тригера
    return {
        "ok": crm_stats["failed"] == 0 and refund_stats["failed"] == 0,
        "crm_outbox": crm_stats,
        "refund_retries": refund_stats,
    }


def should_inline_flush() -> bool:
    """Перевірити, чи активовано inline-дренаж Outbox після запитів (Vercel)."""
    if os.getenv("VERCEL", "").strip() == "1":
        return True
    raw = os.getenv("OUTBOX_INLINE_FLUSH", "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def flush_crm_outbox_best_effort(*, limit: int = 20) -> None:
    """Неблокуюче прогнати батч CRM Outbox у BackgroundTasks без впливу на запит."""
    # 1. Намагаємося миттєво доставити свіжі події у CORPUS CRM без прокидання винятків
    try:
        stats = relay_once(limit=limit)
        if stats["failed"] > 0:
            logger.warning(
                "[OUTBOX-INLINE] Частковий збій доставки CRM (%s)",
                stats["last_error"],
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("[OUTBOX-INLINE] Транзитний збій inline-дренажу CRM: %s", exc)


def main() -> None:
    """Запустити безперервний цикл Outbox Relay (CRM + ретраї рефандів банку)."""
    configure_store_logging()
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
