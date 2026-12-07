-- Фізична схема БД незалежного фінтех-сервісу CORPUS BANK (PostgreSQL 18 · 3NF)
-- 6 таблиць: merchants, accounts, cards, invoices, ledger_entries (подвійна бухгалтерія), webhook_deliveries
-- Defense in Depth: CHECK-обмеження синхронізовані з Pydantic DTO bank_api.py

CREATE TABLE IF NOT EXISTS accounts (
    id BIGSERIAL PRIMARY KEY,
    account_number TEXT UNIQUE NOT NULL
        CONSTRAINT chk_bank_accounts_number CHECK (
            char_length(account_number) BETWEEN 10 AND 34
        ),
    owner_email TEXT NOT NULL
        CONSTRAINT chk_bank_accounts_email CHECK (
            char_length(owner_email) BETWEEN 5 AND 254
            AND position('@' IN owner_email) > 1
        ),
    owner_name TEXT NOT NULL
        CONSTRAINT chk_bank_accounts_name CHECK (
            btrim(owner_name) <> '' AND char_length(owner_name) <= 120
        ),
    account_type TEXT NOT NULL
        CHECK (account_type IN ('customer', 'merchant', 'treasury')),
    currency TEXT NOT NULL DEFAULT 'UAH'
        CONSTRAINT chk_bank_accounts_currency CHECK (currency IN ('UAH', 'USD', 'EUR')),
    balance NUMERIC(14, 2) NOT NULL DEFAULT 0.00
        CHECK (account_type = 'treasury' OR balance >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS merchants (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL
        CONSTRAINT chk_bank_merchants_code CHECK (
            btrim(code) <> '' AND char_length(code) <= 40
        ),
    name TEXT NOT NULL
        CONSTRAINT chk_bank_merchants_name CHECK (
            btrim(name) <> '' AND char_length(name) <= 160
        ),
    api_key TEXT UNIQUE NOT NULL
        CONSTRAINT chk_bank_merchants_key CHECK (char_length(api_key) BETWEEN 16 AND 256),
    webhook_secret TEXT NOT NULL
        CONSTRAINT chk_bank_merchants_secret CHECK (
            char_length(webhook_secret) BETWEEN 16 AND 256
        ),
    webhook_url TEXT NOT NULL
        CONSTRAINT chk_bank_merchants_url CHECK (
            char_length(webhook_url) <= 500 AND webhook_url LIKE 'http%'
        ),
    settlement_account_id BIGINT NOT NULL REFERENCES accounts(id),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cards (
    id BIGSERIAL PRIMARY KEY,
    account_id BIGINT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    card_label TEXT NOT NULL
        CONSTRAINT chk_bank_cards_label CHECK (
            btrim(card_label) <> '' AND char_length(card_label) <= 100
        ),
    brand TEXT NOT NULL CHECK (brand IN ('VISA', 'MASTERCARD')),
    last4 TEXT NOT NULL
        CONSTRAINT chk_bank_cards_last4 CHECK (last4 ~ '^[0-9]{4}$'),
    exp_month INTEGER NOT NULL CHECK (exp_month BETWEEN 1 AND 12),
    exp_year INTEGER NOT NULL CHECK (exp_year BETWEEN 2025 AND 2040),
    is_frozen BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (account_id, last4)
);

CREATE TABLE IF NOT EXISTS invoices (
    id UUID PRIMARY KEY,
    merchant_id BIGINT NOT NULL REFERENCES merchants(id),
    external_order_id TEXT NOT NULL
        CONSTRAINT chk_bank_invoices_ext_id CHECK (
            btrim(external_order_id) <> '' AND char_length(external_order_id) <= 80
        ),
    idempotency_key TEXT UNIQUE NOT NULL
        CONSTRAINT chk_bank_invoices_idem CHECK (
            char_length(idempotency_key) BETWEEN 4 AND 120
        ),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL DEFAULT 'UAH'
        CONSTRAINT chk_bank_invoices_currency CHECK (currency IN ('UAH', 'USD', 'EUR')),
    description TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_bank_invoices_desc CHECK (char_length(description) <= 300),
    customer_email TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_bank_invoices_email CHECK (char_length(customer_email) <= 254),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'paid', 'declined', 'refunded', 'expired')),
    payer_account_id BIGINT REFERENCES accounts(id),
    payer_card_id BIGINT REFERENCES cards(id),
    return_url TEXT NOT NULL DEFAULT 'http://127.0.0.1:8000'
        CONSTRAINT chk_bank_invoices_return_url CHECK (
            char_length(return_url) <= 500 AND return_url LIKE 'http%'
        ),
    bank_receipt_code TEXT UNIQUE
        CONSTRAINT chk_bank_invoices_receipt CHECK (
            bank_receipt_code IS NULL OR char_length(bank_receipt_code) <= 60
        ),
    decline_reason TEXT
        CONSTRAINT chk_bank_invoices_decline CHECK (
            decline_reason IS NULL OR char_length(decline_reason) <= 300
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    paid_at TIMESTAMPTZ,
    refunded_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id BIGSERIAL PRIMARY KEY,
    tx_group_id UUID NOT NULL,
    account_id BIGINT NOT NULL REFERENCES accounts(id),
    invoice_id UUID REFERENCES invoices(id) ON DELETE SET NULL,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('debit', 'credit')),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    signed_amount NUMERIC(12, 2) NOT NULL,
    balance_after NUMERIC(14, 2) NOT NULL,
    description TEXT NOT NULL
        CONSTRAINT chk_bank_ledger_desc CHECK (
            btrim(description) <> '' AND char_length(description) <= 400
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        (entry_type = 'debit' AND signed_amount = -amount)
        OR (entry_type = 'credit' AND signed_amount = amount)
    )
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id BIGSERIAL PRIMARY KEY,
    invoice_id UUID NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL
        CONSTRAINT chk_bank_webhooks_event CHECK (
            btrim(event_type) <> '' AND char_length(event_type) <= 80
        ),
    target_url TEXT NOT NULL
        CONSTRAINT chk_bank_webhooks_url CHECK (
            char_length(target_url) <= 500 AND target_url LIKE 'http%'
        ),
    signature TEXT NOT NULL
        CONSTRAINT chk_bank_webhooks_sig CHECK (char_length(signature) BETWEEN 10 AND 160),
    http_status INTEGER,
    attempts INTEGER NOT NULL DEFAULT 1 CHECK (attempts > 0 AND attempts <= 10),
    response_body TEXT NOT NULL DEFAULT ''
        CONSTRAINT chk_bank_webhooks_resp CHECK (char_length(response_body) <= 1000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_bank_accounts_email ON accounts (LOWER(owner_email));
CREATE INDEX IF NOT EXISTS idx_bank_cards_account ON cards (account_id);
CREATE INDEX IF NOT EXISTS idx_bank_invoices_merchant_order
    ON invoices (merchant_id, external_order_id);
CREATE INDEX IF NOT EXISTS idx_bank_invoices_status ON invoices (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_bank_ledger_account_created
    ON ledger_entries (account_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_bank_ledger_tx_group ON ledger_entries (tx_group_id);
CREATE INDEX IF NOT EXISTS idx_bank_webhooks_invoice ON webhook_deliveries (invoice_id, id DESC);
