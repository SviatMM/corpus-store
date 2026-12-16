/**
 * CORPUS TERRAE · Fetch API Client
 * Communicates with FastAPI same-origin endpoints using JWT Bearer auth,
 * automatic single-retry refresh on 401, AbortSignal support, and full RBAC API.
 */

import { clearAuthSession, saveAuthSession, showToast, state } from "./state.js?v=20261215a";

const NO_REFRESH_PATHS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
]);

let refreshPromise = null;
let sessionExpiredHandler = null;

export function setSessionExpiredHandler(fn) {
  sessionExpiredHandler = typeof fn === "function" ? fn : null;
}

async function performTokenRefresh() {
  if (!state.refreshToken) return false;
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      const res = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: state.refreshToken }),
      });
      if (!res.ok) return false;
      const data = await res.json().catch(() => null);
      if (!data || !data.access_token) return false;
      saveAuthSession({
        access_token: data.access_token,
        refresh_token: data.refresh_token || state.refreshToken,
        user: data.user || state.user,
      });
      return true;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

function handleExpiredSession() {
  const hadSession = Boolean(state.accessToken || state.refreshToken || state.user);
  clearAuthSession({ manual: false });
  if (hadSession) {
    showToast("Сесію завершено. Увійдіть повторно.", { type: "error" });
  }
  if (sessionExpiredHandler) {
    sessionExpiredHandler();
  }
}

async function request(path, options = {}) {
  const {
    method = "GET",
    body = null,
    auth = false,
    signal = undefined,
    _retried = false,
  } = options;
  const headers = {};

  if (body !== null) {
    headers["Content-Type"] = "application/json";
  }
  if (auth && state.accessToken) {
    headers.Authorization = `Bearer ${state.accessToken}`;
  }

  const res = await fetch(path, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : undefined,
    signal,
  });

  if (res.status === 401 && auth && !_retried && !NO_REFRESH_PATHS.has(path)) {
    const refreshed = await performTokenRefresh();
    if (refreshed) {
      return request(path, { ...options, _retried: true });
    }
    handleExpiredSession();
  }

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    const detail =
      (data && typeof data.detail === "string" && data.detail) ||
      (data && Array.isArray(data.detail) && data.detail[0]?.msg) ||
      `Помилка запиту (${res.status})`;
    const err = new Error(detail);
    err.status = res.status;
    err.payload = data;
    throw err;
  }

  return data;
}

export const api = {
  // --- Public Runtime Config & Health ---
  getPublicConfig() {
    return request("/api/v1/config");
  },

  // --- Auth & Addresses ---
  login(email, password) {
    return request("/api/v1/auth/login", {
      method: "POST",
      body: { email, password },
    });
  },

  register({
    email,
    password,
    last_name,
    first_name,
    middle_name = null,
    phone = null,
  }) {
    return request("/api/v1/auth/register", {
      method: "POST",
      body: {
        email,
        password,
        last_name,
        first_name,
        middle_name: middle_name || null,
        phone: phone || null,
      },
    });
  },

  refresh(refreshToken) {
    return request("/api/v1/auth/refresh", {
      method: "POST",
      body: { refresh_token: refreshToken },
    });
  },

  me() {
    return request("/api/v1/auth/me", { auth: true });
  },

  updateProfile(payload) {
    return request("/api/v1/auth/me", {
      method: "PATCH",
      auth: true,
      body: payload,
    });
  },

  changePassword({ current_password, new_password }) {
    return request("/api/v1/auth/change-password", {
      method: "POST",
      auth: true,
      body: { current_password, new_password },
    });
  },

  logout(refreshToken) {
    return request("/api/v1/auth/logout", {
      method: "POST",
      auth: Boolean(state.accessToken),
      body: { refresh_token: refreshToken || null },
    });
  },

  getAddresses() {
    return request("/api/v1/addresses", { auth: true });
  },

  addAddress({ carrier, city, branch_or_street, recipient_name, recipient_phone = null }) {
    const body = { carrier, city, branch_or_street, recipient_name };
    if (recipient_phone) body.recipient_phone = recipient_phone;
    return request("/api/v1/addresses", {
      method: "POST",
      auth: true,
      body,
    });
  },

  deleteAddress(addressId) {
    return request(`/api/v1/addresses/${encodeURIComponent(addressId)}`, {
      method: "DELETE",
      auth: true,
    });
  },

  setDefaultAddress(addressId) {
    return request(`/api/v1/addresses/${encodeURIComponent(addressId)}/default`, {
      method: "PATCH",
      auth: true,
    });
  },

  // --- Locations, Categories, Collections, Lookbooks & Catalog ---
  getLocations() {
    return request("/api/v1/locations");
  },

  getCategories() {
    return request("/api/v1/categories");
  },

  getCollections() {
    return request("/api/v1/collections");
  },

  getLookbooks() {
    return request("/api/v1/lookbooks");
  },

  getProducts(paramsObj = {}, { signal } = {}) {
    const {
      q = "",
      category = "Усі",
      collection = "",
      size = "",
      color = "",
      min_price = "",
      max_price = "",
      in_stock = false,
      location_id = "",
      sort = "default",
      page = null,
      limit = null,
    } = paramsObj || {};

    const params = new URLSearchParams();
    if (q) params.set("q", String(q));
    if (category) params.set("category", String(category));
    if (collection && collection !== "Усі") params.set("collection", String(collection));
    if (size) params.set("size", String(size));
    if (color) params.set("color", String(color));
    if (min_price !== "" && min_price !== null && min_price !== undefined) {
      params.set("min_price", String(min_price));
    }
    if (max_price !== "" && max_price !== null && max_price !== undefined) {
      params.set("max_price", String(max_price));
    }
    if (in_stock) params.set("in_stock", "true");
    if (location_id !== "" && location_id !== null && location_id !== undefined) {
      params.set("location_id", String(location_id));
    }
    if (sort) params.set("sort", String(sort));
    if (page !== null && page !== undefined && Number(page) > 0) {
      params.set("page", String(page));
    }
    if (limit !== null && limit !== undefined && Number(limit) > 0) {
      params.set("limit", String(limit));
    }

    return request(`/api/v1/products?${params.toString()}`, {
      signal: signal || paramsObj?.signal,
    });
  },

  getProductDetail(slug) {
    return request(`/api/v1/products/${encodeURIComponent(slug)}`);
  },

  // --- Wishlist ---
  getWishlist() {
    return request("/api/v1/wishlist", { auth: true });
  },

  addWishlist(productId) {
    return request(`/api/v1/wishlist/${encodeURIComponent(productId)}`, {
      method: "POST",
      auth: true,
    });
  },

  removeWishlist(productId) {
    return request(`/api/v1/wishlist/${encodeURIComponent(productId)}`, {
      method: "DELETE",
      auth: true,
    });
  },

  // --- Cart ---
  validatePromo(code, subtotal) {
    return request("/api/v1/cart/validate-promo", {
      method: "POST",
      auth: Boolean(state.accessToken),
      body: { code, subtotal },
    });
  },

  getCart({ promoCode = "", fulfillmentType = "delivery", pickupLocationId = null } = {}) {
    const params = new URLSearchParams();
    if (promoCode) params.set("promo_code", promoCode);
    params.set("fulfillment_type", fulfillmentType);
    if (fulfillmentType === "pickup" && pickupLocationId) {
      params.set("pickup_location_id", String(pickupLocationId));
    }
    return request(`/api/v1/cart?${params.toString()}`, { auth: true });
  },

  upsertCartItem({ variant_id, quantity, location_id = null, mode = "set" }) {
    return request("/api/v1/cart/items", {
      method: "POST",
      auth: true,
      body: { variant_id, quantity, location_id, mode },
    });
  },

  deleteCartItem(variantId) {
    return request(`/api/v1/cart/items/${encodeURIComponent(variantId)}`, {
      method: "DELETE",
      auth: true,
    });
  },

  // --- Live Ukrainian Shipping (Nova Poshta + Ukrposhta + Meest) ---
  searchCities(q = "", { signal } = {}) {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    return request(`/api/v1/shipping/cities?${params.toString()}`, { signal });
  },

  searchWarehouses({ city = "", cityRef = "", carrier = "NovaPoshta", q = "", signal } = {}) {
    const params = new URLSearchParams();
    if (city) params.set("city", city);
    if (cityRef) params.set("city_ref", cityRef);
    if (carrier) params.set("carrier", carrier);
    if (q) params.set("q", q);
    return request(`/api/v1/shipping/warehouses?${params.toString()}`, { signal });
  },

  searchStreets({ settlementRef = "", city = "", q = "", signal } = {}) {
    const params = new URLSearchParams();
    if (settlementRef) params.set("settlement_ref", settlementRef);
    if (city) params.set("city", city);
    if (q) params.set("q", q);
    return request(`/api/v1/shipping/streets?${params.toString()}`, { signal });
  },

  // --- Orders ---
  createOrder({
    promo_code = null,
    address_id = null,
    idempotency_key,
    provider = "bogus_bank_sandbox",
    payment_method = "online_card",
    fulfillment_type = "delivery",
    pickup_location_id = null,
    carrier = null,
    delivery_city = null,
    city_ref = null,
    delivery_branch = null,
    warehouse_ref = null,
    street_ref = null,
    building = null,
    apartment = null,
    recipient_last_name = null,
    recipient_first_name = null,
    recipient_middle_name = null,
    recipient_phone = null,
  }) {
    return request("/api/v1/orders", {
      method: "POST",
      auth: true,
      body: {
        promo_code: promo_code || null,
        address_id: address_id || null,
        idempotency_key,
        provider,
        payment_method,
        fulfillment_type,
        pickup_location_id: fulfillment_type === "pickup" ? pickup_location_id : null,
        carrier,
        delivery_city,
        city_ref: city_ref || null,
        delivery_branch,
        warehouse_ref: warehouse_ref || null,
        street_ref: street_ref || null,
        building: building || null,
        apartment: apartment || null,
        recipient_last_name,
        recipient_first_name,
        recipient_middle_name: recipient_middle_name || null,
        recipient_phone,
      },
    });
  },

  getOrders() {
    return request("/api/v1/orders", { auth: true });
  },

  createBankSession(orderId) {
    return request(`/api/v1/orders/${encodeURIComponent(orderId)}/bank-session`, {
      method: "POST",
      auth: true,
    });
  },

  payOrder(orderId, payload = null) {
    return request(`/api/v1/orders/${encodeURIComponent(orderId)}/pay`, {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  cancelOrder(orderId) {
    return request(`/api/v1/orders/${encodeURIComponent(orderId)}/cancel`, {
      method: "POST",
      auth: true,
    });
  },

  repeatOrder(orderId) {
    return request(`/api/v1/orders/${encodeURIComponent(orderId)}/repeat`, {
      method: "POST",
      auth: true,
    });
  },

  trackOrder({ order_id, contact }) {
    return request("/api/v1/orders/track", {
      method: "POST",
      body: { order_id: Number(order_id), contact: String(contact || "").trim() },
    });
  },

  // --- RBAC Staff / Admin Endpoints (ALL require auth: true) ---
  getSupply() {
    return request("/api/v1/supply", { auth: true });
  },

  createPurchaseOrder({ supplier_id, variant_id, quantity, unit_cost_usd }) {
    return request("/api/v1/supply/purchase-orders", {
      method: "POST",
      auth: true,
      body: { supplier_id, variant_id, quantity, unit_cost_usd },
    });
  },

  createStockTransfer({ to_location_id, variant_id, quantity }) {
    return request("/api/v1/supply/transfers", {
      method: "POST",
      auth: true,
      body: { to_location_id, variant_id, quantity },
    });
  },

  getDbStats() {
    return request("/api/v1/db/stats", { auth: true });
  },

  restockDemo() {
    return request("/api/v1/demo/restock", { method: "POST", auth: true });
  },

  adminGetOrders({ status = "", locationId = "", channel = "" } = {}) {
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (locationId) params.set("location_id", String(locationId));
    if (channel) params.set("channel", channel);
    const qs = params.toString();
    return request(`/api/v1/admin/orders${qs ? `?${qs}` : ""}`, { auth: true });
  },

  adminCreateOrder(payload) {
    return request("/api/v1/admin/orders", {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  adminUpdateOrderStatus(orderId, { status, mark_paid = false }) {
    return request(`/api/v1/admin/orders/${encodeURIComponent(orderId)}/status`, {
      method: "PATCH",
      auth: true,
      body: { status, mark_paid: Boolean(mark_paid) },
    });
  },

  adminGetOrderHistory(orderId) {
    return request(`/api/v1/admin/orders/${encodeURIComponent(orderId)}/history`, {
      auth: true,
    });
  },

  adminGetAuditLogs({ entity_type = "", action = "", limit = 30, offset = 0 } = {}) {
    const params = new URLSearchParams();
    if (entity_type) params.set("entity_type", String(entity_type));
    if (action) params.set("action", String(action));
    if (limit) params.set("limit", String(limit));
    if (offset) params.set("offset", String(offset));
    const qs = params.toString();
    return request(`/api/v1/admin/audit-logs${qs ? `?${qs}` : ""}`, { auth: true });
  },

  adminSearchCustomers(q = "", { signal } = {}) {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    return request(`/api/v1/admin/customers?${params.toString()}`, {
      auth: true,
      signal,
    });
  },

  adminGetUsers() {
    return request("/api/v1/admin/users", { auth: true });
  },

  adminUpdateUser(userId, patch) {
    return request(`/api/v1/admin/users/${encodeURIComponent(userId)}`, {
      method: "PATCH",
      auth: true,
      body: patch,
    });
  },

  getAdminPromos() {
    return request("/api/v1/admin/promos", { auth: true });
  },

  createAdminPromo(payload) {
    return request("/api/v1/admin/promos", {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  updateAdminPromo(promoId, payload) {
    return request(`/api/v1/admin/promos/${encodeURIComponent(promoId)}`, {
      method: "PATCH",
      auth: true,
      body: payload,
    });
  },

  getAdminReconciliation() {
    return request("/api/v1/admin/reconciliation", { auth: true });
  },

  retryReconciliationRefund(eventId) {
    return request(
      `/api/v1/admin/reconciliation/${encodeURIComponent(eventId)}/retry-refund`,
      {
        method: "POST",
        auth: true,
      },
    );
  },

  getAdminAnalytics(locationId = null) {
    const params = new URLSearchParams();
    if (locationId !== null && locationId !== undefined && locationId !== "") {
      params.set("location_id", String(locationId));
    }
    const qs = params.toString();
    return request(`/api/v1/admin/analytics${qs ? `?${qs}` : ""}`, { auth: true });
  },

  // --- Catalog Studio (PIM) Endpoints (merchandiser / admin, ALL auth: true) ---
  studioGetOverview() {
    return request("/api/v1/studio/overview", { auth: true });
  },

  studioCreateCollection(payload) {
    return request("/api/v1/studio/collections", {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  studioUpdateCollection(id, payload) {
    return request(`/api/v1/studio/collections/${encodeURIComponent(id)}`, {
      method: "PATCH",
      auth: true,
      body: payload,
    });
  },

  studioPublishCollection(id, publishProducts = true) {
    return request(`/api/v1/studio/collections/${encodeURIComponent(id)}/publish`, {
      method: "POST",
      auth: true,
      body: { publish_products: Boolean(publishProducts) },
    });
  },

  studioCreateProduct(payload) {
    return request("/api/v1/studio/products", {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  studioUpdateProduct(id, payload) {
    return request(`/api/v1/studio/products/${encodeURIComponent(id)}`, {
      method: "PATCH",
      auth: true,
      body: payload,
    });
  },

  studioAddVariant(productId, payload) {
    return request(`/api/v1/studio/products/${encodeURIComponent(productId)}/variants`, {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  studioAddImage(productId, payload) {
    return request(`/api/v1/studio/products/${encodeURIComponent(productId)}/images`, {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  studioUploadMedia({ filename, content_type, data_base64 }) {
    return request("/api/v1/studio/media/upload", {
      method: "POST",
      auth: true,
      body: { filename, content_type, data_base64 },
    });
  },

  updateStudioVariant(variantId, payload) {
    return request(`/api/v1/studio/variants/${encodeURIComponent(variantId)}`, {
      method: "PATCH",
      auth: true,
      body: payload,
    });
  },

  createStudioLookbook(payload) {
    return request("/api/v1/studio/lookbooks", {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  updateStudioLookbook(lookbookId, payload) {
    return request(`/api/v1/studio/lookbooks/${encodeURIComponent(lookbookId)}`, {
      method: "PATCH",
      auth: true,
      body: payload,
    });
  },

  getBackInStock() {
    return request("/api/v1/back-in-stock", { auth: true });
  },

  subscribeBackInStock(variantId) {
    return request("/api/v1/back-in-stock", {
      method: "POST",
      auth: true,
      body: { variant_id: Number(variantId) },
    });
  },

  unsubscribeBackInStock(variantId) {
    return request(`/api/v1/back-in-stock/${encodeURIComponent(variantId)}`, {
      method: "DELETE",
      auth: true,
    });
  },

  getSupportTickets() {
    return request("/api/v1/support/tickets", { auth: true });
  },

  createSupportTicket(payload) {
    return request("/api/v1/support/tickets", {
      method: "POST",
      auth: true,
      body: payload,
    });
  },

  replySupportTicket(ticketId, body) {
    return request(`/api/v1/support/tickets/${encodeURIComponent(ticketId)}/messages`, {
      method: "POST",
      auth: true,
      body: { body },
    });
  },

  getSupportNotifications() {
    return request("/api/v1/support/notifications", { auth: true });
  },

  crmBackfill() {
    return request("/api/v1/admin/crm/backfill", { method: "POST", auth: true });
  },

  crmSyncOutbox() {
    return request("/api/v1/admin/crm/sync-outbox", { method: "POST", auth: true });
  },
};
