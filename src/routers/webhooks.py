"""HTTP-маршрути вхідних підписаних HMAC-SHA256 вебхуків (CORPUS BANK, CORPUS CRM)."""

from fastapi import APIRouter, BackgroundTasks, Header, Request
from starlette.concurrency import run_in_threadpool

from schemas.responses import BankWebhookResponse, CrmWebhookResponse
from services import crm_bridge_service, order_service, outbox_relay

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


@router.post(
    "/corpus-bank",
    response_model=BankWebhookResponse,
    response_model_exclude_unset=True,
)
async def corpus_bank_webhook_route(
    request: Request,
    background_tasks: BackgroundTasks,
    x_corpus_bank_signature: str = Header(default="", alias="X-Corpus-Bank-Signature"),
    x_corpus_bank_timestamp: str = Header(default="", alias="X-Corpus-Bank-Timestamp"),
) -> dict:
    """Прийняти підписаний Timestamp-HMAC вебхук оплати від сервісу CORPUS BANK."""
    # 1. Читаємо сирі байти тіла для криптографічної перевірки Timestamp-HMAC
    raw_body = await request.body()

    # 2. Виносимо синхронну верифікацію підпису й роботу з PostgreSQL у threadpool
    result = await run_in_threadpool(
        order_service.process_bank_webhook,
        raw_body,
        x_corpus_bank_signature,
        x_corpus_bank_timestamp,
    )

    # 3. У serverless-режимі запускаємо неблокуючий inline-дренаж подій у CRM
    if outbox_relay.should_inline_flush():
        background_tasks.add_task(outbox_relay.flush_crm_outbox_best_effort)
    return result


@router.post(
    "/corpus-crm",
    response_model=CrmWebhookResponse,
    response_model_exclude_unset=True,
)
async def corpus_crm_webhook_route(
    request: Request,
    x_corpus_crm_timestamp: str = Header(default="", alias="X-Corpus-Crm-Timestamp"),
    x_corpus_crm_signature: str = Header(default="", alias="X-Corpus-Crm-Signature"),
) -> dict:
    """Прийняти підписаний Timestamp-HMAC вебхук авто-VIP від CORPUS CRM."""
    # 1. Читаємо сирі байти тіла для перевірки Timestamp-bound HMAC-SHA256
    raw_body = await request.body()

    # 2. Виносимо перевірку підпису та оновлення customer_tier у threadpool
    return await run_in_threadpool(
        crm_bridge_service.process_crm_webhook,
        raw_body,
        x_corpus_crm_timestamp,
        x_corpus_crm_signature,
    )
