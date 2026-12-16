"""Типізовані Pydantic-схеми відповідей (response_model) для OpenAPI CORPUS STORE."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Схема стану здоров'я API та підключення PostgreSQL."""

    status: str
    db: str


class PublicConfigResponse(BaseModel):
    """Схема публічних URL-адрес суміжних сервісів і версії статики для вітрини."""

    bank_public_url: str
    crm_public_url: str
    store_public_url: str
    asset_version: str = ""


class PublicUserOut(BaseModel):
    """Публічний профіль користувача без секретних полів."""

    id: int
    email: str
    full_name: str
    last_name: str = ""
    first_name: str = ""
    middle_name: str | None = None
    phone: str | None = None
    role: str
    customer_tier: str = "standard"
    location_id: int | None = None
    location_code: str | None = None
    location_name: str | None = None
    is_active: bool = True


class AdminUserListItemOut(PublicUserOut):
    """Розширена картка користувача для панелі адміністратора."""

    created_at: str
    orders_count: int


class AddressOut(BaseModel):
    """Збережена структурована адреса доставки або відділення покупця."""

    id: int
    carrier: str
    city: str
    city_ref: str | None = None
    branch_or_street: str
    warehouse_ref: str | None = None
    street_ref: str | None = None
    building: str | None = None
    apartment: str | None = None
    recipient_name: str
    recipient_last_name: str = ""
    recipient_first_name: str = ""
    recipient_middle_name: str | None = None
    recipient_phone: str = ""
    is_default: bool = False


class AuthSessionResponse(BaseModel):
    """Відповідь входу або реєстрації з парою JWT + Refresh та профілем."""

    access_token: str
    refresh_token: str
    user: PublicUserOut
    addresses: list[AddressOut] = Field(default_factory=list)


class RefreshResponse(BaseModel):
    """Відповідь ротації Refresh-токена зі свіжим access JWT."""

    access_token: str
    refresh_token: str
    user: PublicUserOut


class ProfileResponse(BaseModel):
    """Відповідь профілю поточного користувача разом зі збереженими адресами."""

    user: PublicUserOut
    addresses: list[AddressOut] = Field(default_factory=list)


class LogoutResponse(BaseModel):
    """Підтвердження виходу та відкликання токенів сесії."""

    status: str
    refresh_revoked: bool
    access_revoked: bool


class ChangePasswordResponse(BaseModel):
    """Підтвердження успішної зміни пароля поточного користувача."""

    ok: bool = True


class AddressListResponse(BaseModel):
    """Перелік збережених адрес доставки поточного покупця."""

    addresses: list[AddressOut] = Field(default_factory=list)


class AddressMutationResponse(BaseModel):
    """Відповідь створення або призначення основної адреси доставки."""

    address: AddressOut
    addresses: list[AddressOut] = Field(default_factory=list)


class AddressDeleteResponse(BaseModel):
    """Відповідь видалення власної адреси доставки."""

    deleted_id: int
    addresses: list[AddressOut] = Field(default_factory=list)


class CartItemOut(BaseModel):
    """Позиція кошика покупця з актуальною ціною та доступним залишком."""

    variant_id: int
    product_id: int
    product_slug: str
    sku: str
    name: str
    product_name: str
    brand: str
    size: str
    color: str
    weight_grams: int
    price: float
    unit_price: float
    line_total: float
    stock_qty: int
    reserved_qty: int
    available_qty: int
    primary_image: str | None = None
    quantity: int


class CartSnapshotResponse(BaseModel):
    """Повний знімок кошика з підсумками, знижкою та доставкою."""

    items: list[CartItemOut] = Field(default_factory=list)
    subtotal: float
    discount_amount: float
    delivery_cost: float
    total: float
    fulfillment_type: str
    pickup_location_id: int | None = None
    promo_code: str | None = None
    promo_error: str | None = None


class PromoValidateResponse(BaseModel):
    """Результат публічної валідації промокоду для кошика."""

    valid: bool
    code: str
    discount_amount: float
    error: str | None = None
    discount_type: str | None = None
    discount_value: float | None = None
    min_order_total: float | None = None


class PromoOut(BaseModel):
    """Картка промокоду з лімітами та лічильником використань."""

    id: int
    code: str
    discount_type: str
    discount_value: float
    min_order_total: float
    valid_until: str
    is_active: bool
    max_uses: int | None = None
    used_count: int
    per_user_limit: int | None = None


class PromoListResponse(BaseModel):
    """Перелік усіх промокодів для панелі адміністратора."""

    promos: list[PromoOut] = Field(default_factory=list)


class PromoMutationResponse(BaseModel):
    """Відповідь створення або оновлення промокоду адміністратором."""

    promo: PromoOut
    message: str


class WishlistResponse(BaseModel):
    """Перелік обраних моделей покупця та їхніх ID."""

    items: list[dict[str, Any]] = Field(default_factory=list)
    product_ids: list[int] = Field(default_factory=list)


class WishlistToggleResponse(BaseModel):
    """Підтвердження додавання або видалення моделі з wishlist."""

    saved: bool
    product_id: int
    product_ids: list[int] = Field(default_factory=list)


class OrderItemOut(BaseModel):
    """Зафіксована позиція замовлення (snapshot SKU і ціни)."""

    variant_id: int | None = None
    sku_snapshot: str
    product_name: str
    size_and_color: str
    unit_price: float
    quantity: int
    line_total: float


class OrderShipmentOut(BaseModel):
    """Інформація про відправлення або самовивіз замовлення."""

    model_config = ConfigDict(extra="allow")

    id: int | None = None
    source_location_id: int | None = None
    fulfillment_type: str
    carrier: str
    tracking_number: str | None = None
    city_and_branch: str
    delivery_city: str | None = None
    city_ref: str | None = None
    warehouse_ref: str | None = None
    street_ref: str | None = None
    recipient_last_name: str | None = None
    recipient_first_name: str | None = None
    recipient_middle_name: str | None = None
    recipient_phone: str | None = None
    status: str
    shipped_at: str | None = None
    source_location_name: str | None = None
    source_city: str | None = None


class OrderPaymentOut(BaseModel):
    """Платіжний запис замовлення (CORPUS BANK, sandbox, COD або POS)."""

    model_config = ConfigDict(extra="allow")

    id: int | None = None
    provider: str
    provider_payment_id: str | None = None
    amount: float
    currency: str
    status: str


class FiscalReceiptOut(BaseModel):
    """Фіскальний чек ПРРО (продаж або повернення)."""

    model_config = ConfigDict(extra="allow")

    id: int | None = None
    receipt_type: str
    fiscal_code: str
    qr_url: str
    status: str
    issued_at: str


class OrderOut(BaseModel):
    """Повна картка замовлення покупця з позиціями, доставкою та оплатою."""

    id: int
    status: str
    channel: str
    fulfillment_location_id: int | None = None
    manager_note: str | None = None
    subtotal: float
    discount_amount: float
    delivery_cost: float
    total: float
    idempotency_key: str
    reserved_until: str | None = None
    created_at: str
    duplicate: bool = False
    promo_code: str | None = None
    items: list[OrderItemOut] = Field(default_factory=list)
    shipment: OrderShipmentOut | None = None
    payment: OrderPaymentOut | None = None
    receipts: list[FiscalReceiptOut] = Field(default_factory=list)
    outbox_event_id: str | None = None


class CheckoutOrderResponse(BaseModel):
    """Відповідь оформлення замовлення разом з оновленим станом кошика."""

    message: str
    order: OrderOut
    cart: CartSnapshotResponse


class OrderListResponse(BaseModel):
    """Історія замовлень поточного автентифікованого покупця."""

    orders: list[OrderOut] = Field(default_factory=list)


class BankSessionResponse(BaseModel):
    """Параметри платіжної сесії у незалежному сервісі CORPUS BANK."""

    order_id: int
    invoice_id: str
    amount: float | str
    status: str
    payment_url: str
    bank_dashboard_url: str


class SandboxPayDetailOut(BaseModel):
    """Результат тестової оплати замовлення через Bogus Bank Sandbox."""

    order_id: int
    status: str
    payment: OrderPaymentOut
    shipment: OrderShipmentOut
    receipt: FiscalReceiptOut


class PayOrderResponse(BaseModel):
    """Відповідь тестової оплати з деталями платежу й оновленим списком замовлень."""

    paid: SandboxPayDetailOut
    orders: list[OrderOut] = Field(default_factory=list)


class CancelledOrderSummaryOut(BaseModel):
    """Короткий підсумок скасованого або поверненого замовлення."""

    id: int
    status: str
    total: float
    payment_provider: str | None = None
    provider_payment_id: str | None = None


class CancelOrderResponse(BaseModel):
    """Відповідь скасування власного замовлення покупцем."""

    order: CancelledOrderSummaryOut
    bank_refund: dict[str, Any] | None = None
    orders: list[OrderOut] = Field(default_factory=list)
    bank_refund_status: str | None = None


class SkippedRepeatItemOut(BaseModel):
    """Позиція замовлення, пропущена під час повтору через недоступність."""

    variant_id: int | None = None
    sku: str
    product_name: str
    reason: str


class RepeatOrderResponse(BaseModel):
    """Результат повтору замовлення з переліком доданих/пропущених SKU і кошиком."""

    added_count: int
    skipped: list[SkippedRepeatItemOut] = Field(default_factory=list)
    order_id: int
    cart: CartSnapshotResponse


class OrderTrackItemOut(BaseModel):
    """Безпечна позиція замовлення для публічного відстеження без PII."""

    name: str
    size: str
    qty: int
    price: float


class OrderTrackHistoryItemOut(BaseModel):
    """Безпечний запис історії статусів замовлення без даних персоналу."""

    from_status: str | None = None
    to_status: str
    created_at: str


class OrderTrackResponse(BaseModel):
    """Публічний зріз статусу замовлення для гостьового відстеження без PII."""

    order_id: int
    status: str
    created_at: str
    fulfillment_type: str | None = None
    carrier: str | None = None
    tracking_number: str | None = None
    delivery_city: str | None = None
    items: list[OrderTrackItemOut] = Field(default_factory=list)
    total: float
    status_history: list[OrderTrackHistoryItemOut] = Field(default_factory=list)


class AdminOrderOut(OrderOut):
    """Збагачена картка замовлення для панелі менеджера й адміністратора."""

    customer_id: int
    customer_email: str
    customer_name: str
    customer_phone: str | None = None
    customer_tier: str
    created_by_user_id: int | None = None
    created_by_name: str | None = None
    fulfillment_location_name: str | None = None


class AdminOrderListResponse(BaseModel):
    """Список замовлень бек-офісу з областю видимості менеджера."""

    orders: list[AdminOrderOut] = Field(default_factory=list)
    scope_location_id: int | None = None


class AdminPosOrderResponse(BaseModel):
    """Відповідь оформлення POS- або телефонного замовлення персоналом."""

    message: str
    order: AdminOrderOut


class AdminOrderStatusResponse(BaseModel):
    """Відповідь оновлення статусу замовлення персоналом (із рефандом за потреби)."""

    message: str
    order: AdminOrderOut
    bank_refund: dict[str, Any] | None = None
    bank_refund_status: str | None = None


class OrderStatusHistoryItemOut(BaseModel):
    """Окремий запис переходу статусу замовлення в order_status_history."""

    id: int
    order_id: int
    from_status: str | None = None
    to_status: str
    changed_by_user_id: int | None = None
    changed_by_email: str | None = None
    changed_by_name: str | None = None
    changed_by_role: str | None = None
    reason: str | None = None
    created_at: str


class OrderStatusHistoryResponse(BaseModel):
    """Хронологічна історія змін статусів одного замовлення."""

    order_id: int
    history: list[OrderStatusHistoryItemOut] = Field(default_factory=list)


class AuditLogItemOut(BaseModel):
    """Запис журналу дій персоналу з таблиці audit_logs."""

    id: int
    actor_user_id: int | None = None
    actor_email: str | None = None
    actor_name: str | None = None
    actor_role: str | None = None
    action: str
    entity_type: str
    entity_id: int | None = None
    old_values: dict[str, Any] | None = None
    new_values: dict[str, Any] | None = None
    ip_address: str | None = None
    request_id: str | None = None
    created_at: str


class AuditLogsResponse(BaseModel):
    """Пагінований журнал аудиту дій персоналу (лише адміністратор)."""

    logs: list[AuditLogItemOut] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class AdminCustomerItemOut(BaseModel):
    """Коротка картка клієнта для пошуку в POS-панелі."""

    id: int
    email: str
    full_name: str
    last_name: str = ""
    first_name: str = ""
    middle_name: str | None = None
    phone: str | None = None
    customer_tier: str = "standard"
    orders_count: int


class AdminCustomersResponse(BaseModel):
    """Результат пошуку покупців для оформлення POS-замовлення."""

    customers: list[AdminCustomerItemOut] = Field(default_factory=list)


class AdminUsersResponse(BaseModel):
    """Список усіх користувачів і персоналу для панелі адміністратора."""

    users: list[AdminUserListItemOut] = Field(default_factory=list)


class AdminUserUpdateResponse(BaseModel):
    """Відповідь оновлення ролі, локації, VIP-рівня або активності користувача."""

    user: PublicUserOut


class BankReconciliationResponse(BaseModel):
    """Результат звірки платежів між store_db та CORPUS BANK."""

    bank_online: bool
    bank_error: str | None = None
    ledger_checksum: float | int | str | None = None
    checked_count: int
    mismatches: list[dict[str, Any]] = Field(default_factory=list)
    pending_retries: list[dict[str, Any]] = Field(default_factory=list)


class RetryRefundResponse(BaseModel):
    """Результат ручного повторного рефанду за подією Transactional Outbox."""

    ok: bool
    event_id: str
    bank_refund: dict[str, Any]


class SalesAnalyticsResponse(BaseModel):
    """KPI продажів, канали, локації, топ-5 товарів та low-stock alerts."""

    kpi: dict[str, Any]
    by_channel: list[dict[str, Any]] = Field(default_factory=list)
    by_location: list[dict[str, Any]] = Field(default_factory=list)
    top_products: list[dict[str, Any]] = Field(default_factory=list)
    low_stock_alerts: list[dict[str, Any]] = Field(default_factory=list)
    scope_location_id: int | None = None


class BankWebhookResponse(BaseModel):
    """Відповідь обробки підписаного HMAC-вебхука CORPUS BANK."""

    model_config = ConfigDict(extra="allow")

    ok: bool
    order_id: int | None = None
    status: str | None = None
    tracking_number: str | None = None
    fiscal_code: str | None = None
    already_paid: bool | None = None
    already_failed: bool | None = None
    skipped_status: str | None = None
    refund_needed: bool | None = None
    invoice_id: str | None = None
    ignored_event: str | None = None
    bank_refund: dict[str, Any] | None = None
    bank_refund_status: str | None = None


class CrmWebhookResponse(BaseModel):
    """Відповідь обробки підписаного Timestamp-HMAC вебхука CORPUS CRM."""

    model_config = ConfigDict(extra="allow")

    ok: bool
    event_type: str | None = None
    ignored: bool | None = None
    upgraded: bool | None = None
    duplicate: bool | None = None
    user_id: int | None = None
    customer_tier: str | None = None


class OutboxBatchStatsOut(BaseModel):
    """Статистика одного обмеженого батчу доставки Transactional Outbox."""

    model_config = ConfigDict(extra="forbid")

    claimed: int
    published: int
    failed: int
    dead_lettered: int
    last_error: str | None = None


class OutboxDrainResponse(BaseModel):
    """Результат одного запуску дренажу CRM Outbox і Bank Refund Retry."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    crm_outbox: OutboxBatchStatsOut
    refund_retries: OutboxBatchStatsOut
