# CORPUS BANK Microservice Rules (`bank_service/AGENTS.md`)

> Ці правила автоматично діють для незалежного фінтех-сервісу **CORPUS BANK** (`bank_service/`, окремий контейнер `:8001` та окрема БД `bank_db :5434`).

## 1. Сувора ізоляція мікросервісу (Database-per-Service)
- **НУЛЬ імпортів із `../src/`** і **НУЛЬ підключень до `store_db`** — `bank_service/` має бути повністю автономним сервісом.
- Єдиний контракт взаємодії з магазином: REST API (`X-Merchant-Key` + `Idempotency-Key`) та підписані **HMAC-SHA256 Webhooks** (`X-Corpus-Signature: sha256=...`).

## 2. Фінансові інваріанти (Double-Entry Ledger & Concurrency)
- **Гроші:** виключно `Decimal` із округленням до `0.01`; жодних `float`.
- **Закон подвійного запису:** кожна фінансова операція (`pay`, `refund`, `topup`) створює збалансовану пару записів у `ledger_entries` з одним `tx_group_id`, для якої `SUM(signed_amount) == Decimal("0.00")`.
- **Захист від Race Condition і Deadlock:** перед зміною балансу рахунків у `accounts` завжди блокувати обидва рахунки одним запитом `SELECT ... FROM accounts WHERE id = ANY(%s) ORDER BY id FOR UPDATE`.
- **Ідемпотентність:** повторний запит з тим самим `idempotency_key` повертає існуючий інвойс, а не списує гроші двічі.

## 3. Криптографія, PCI DSS і UI-безпека
- Порівняння API-ключів та HMAC-підписів — виключно `hmac.compare_digest()` (`bank_service/src/crypto.py`).
- **PCI DSS SAQ-A:** ніколи не зберігати й не логувати повний номер картки (PAN) чи CVV — лише `brand`, `last4`, `exp_month`, `exp_year`.
- Кожна спроба доставки вебхуку логується в `webhook_deliveries` (із таймаутом на HTTP-запит і retry).
- У `bank_service/src/static/bank.js` — **НУЛЬ `.innerHTML`** (тільки `textContent` / `createElement`).

## 4. Перевірка після змін
- `uv run ruff format --check bank_service`
- `uv run ruff check bank_service`
- `node --check bank_service/src/static/bank.js`
- `PYTHONPATH=src uv run pytest -v`
