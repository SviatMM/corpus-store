"""HTTP-маршрут вхідних підписаних HMAC-SHA256 вебхуків від CORPUS BANK."""

from fastapi import APIRouter, Header, Request
from starlette.concurrency import run_in_threadpool

from services import order_service

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


@router.post("/corpus-bank")
async def corpus_bank_webhook_route(
    request: Request,
    x_corpus_bank_signature: str = Header(default="", alias="X-Corpus-Bank-Signature"),
) -> dict:
    """Прийняти підписаний HMAC-вебхук оплати від незалежного сервісу CORPUS BANK."""
    # 1. Читаємо сирі байти тіла для криптографічної перевірки підпису
    raw_body = await request.body()

    # 2. Виносимо синхронну верифікацію HMAC і роботу з PostgreSQL у threadpool
    return await run_in_threadpool(
        order_service.process_bank_webhook,
        raw_body,
        x_corpus_bank_signature,
    )
