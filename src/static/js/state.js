/**
 * CORPUS TERRAE · Shared Application State, Formatters & XSS-Safe DOM Helpers
 * Pure DOM node construction via createElement and textContent exclusively.
 */

const STORAGE_KEYS = {
  accessToken: "ct_access_token",
  refreshToken: "ct_refresh_token",
  user: "ct_user",
  viewDensity: "ct_view_density",
  fulfillmentType: "ct_fulfillment_type",
  pickupLocationId: "ct_pickup_location_id",
  promoCode: "ct_promo_code",
  loggedOutManually: "ct_logged_out_manually",
  guestCart: "ct_guest_cart",
  recentSlugs: "ct_recent_slugs",
};

export const SLUG_IMAGE_MAP = {
  "terroni-shell-anorak": "/static/assets/images/ct-terroni-shell.webp",
  "scoria-cargo-pants": "/static/assets/images/ct-scoria-cargo.webp",
  "cruda-stripe-oversuit": "/static/assets/images/ct-cruda-suit.webp",
  "stratum-rib-hood": "/static/assets/images/ct-stratum-hood.webp",
  "cenere-down-parka": "/static/assets/images/ct-cenere-parka.webp",
  "radix-35l-pack": "/static/assets/images/ct-radix-pack.webp",
  "specimen-reflect-shell": "/static/assets/images/ct-specimen-shell.webp",
  "nightwalk-tech-pants": "/static/assets/images/ct-nightwalk-pants.webp",
  "oxidized-knit-longsleeve": "/static/assets/images/ct-oxidized-knit.webp",
  "basalt-wide-zip-denim": "/static/assets/images/ct-basalt-denim.webp",
  "terra-messenger-bag": "/static/assets/images/ct-terra-bag.webp",
  "solum-lug-boots": "/static/assets/images/ct-solum-boots.webp",
  "raw-rib-tank": "/static/assets/images/ct-raw-tank.webp",
  "archivio-tailored-coat": "/static/assets/images/ct-archivio-coat.webp",
  "pinstripe-wide-trousers": "/static/assets/images/ct-pinstripe-trousers.webp",
  "obsidian-storm-poncho": "/static/assets/images/ct-obsidian-poncho.webp",
  "feldspar-ripstop-shorts": "/static/assets/images/ct-feldspar-shorts.webp",
  "light-tech-mesh-top": "/static/assets/images/ct-light-tech-mesh.webp",
  "trail-crew-socks": "/static/assets/images/ct-trail-crew-socks.webp",
  "calce-light-shell": "/static/assets/images/ct-calce-light-shell.webp",
  "alabaster-ripstop-pants": "/static/assets/images/ct-alabaster-ripstop.webp",
  "nivis-light-hood": "/static/assets/images/ct-nivis-light-hood.webp",
  "trail-tactile-gloves": "/static/assets/images/ct-trail-tactile-gloves.webp",
  "solum-trail-low": "/static/assets/images/ct-solum-trail-low.webp",
  "merino-core-260-top": "/static/assets/images/ct-merino-core-top.webp",
  "merino-core-260-legging": "/static/assets/images/ct-merino-core-legging.webp",
  "summit-merino-socks": "/static/assets/images/ct-summit-merino-socks.webp",
  "polartec-pyro-fleece": "/static/assets/images/ct-polartec-pyro.webp",
  "bivouac-primaloft-pants": "/static/assets/images/ct-bivouac-primaloft.webp",
  "couloir-3l-pro-shell": "/static/assets/images/ct-couloir-3l-pro.webp",
  "magma-800-down-jacket": "/static/assets/images/ct-magma-800-down.webp",
  "ridge-ribbed-beanie": "/static/assets/images/ct-ridge-beanie.webp",
  "talus-3l-mittens": "/static/assets/images/ct-talus-3l-mittens.webp",
  "glacier-vibram-boots": "/static/assets/images/ct-glacier-vibram.webp",
  "piste-3l-bib": "/static/assets/images/ct-piste-3l-bib.webp",
  "vertex-alpine-helmet": "/static/assets/images/ct-vertex-alpine.webp",
  "sutura-frost-goggles": "/static/assets/images/ct-sutura-frost-goggles.webp",
  "ridge-28l-ski-pack": "/static/assets/images/ct-ridge-28l-pack.webp",
};

export const ORDER_STATUS_META = {
  pending: { label: "Очікує оплати", cls: "status-badge" },
  packing: { label: "В обробці", cls: "status-badge status-badge--info" },
  paid: { label: "Оплачено", cls: "status-badge status-badge--paid" },
  shipped: { label: "Відправлено", cls: "status-badge status-badge--info" },
  delivered: { label: "Видано / Доставлено", cls: "status-badge status-badge--paid" },
  cancelled: { label: "Скасовано", cls: "status-badge status-badge--cancelled" },
  refunded: { label: "Повернено", cls: "status-badge status-badge--refunded" },
  expired: { label: "Прострочено", cls: "status-badge status-badge--muted" },
};

const PAYMENT_STATUS_LABELS = {
  succeeded: "Оплачено",
  pending: "Очікує оплати",
  failed: "Відхилено",
  refunded: "Повернено",
};

const PAYMENT_PROVIDER_LABELS = {
  cod: "Оплата при отриманні",
  pos_terminal: "POS-термінал",
  corpus_bank: "CORPUS BANK (онлайн-картка)",
  bogus_bank_sandbox: "Онлайн-оплата карткою",
};

export const PRODUCT_STATUS_META = {
  draft: { label: "Чернетка", cls: "pim-badge pim-badge--draft" },
  in_review: { label: "На перевірці", cls: "pim-badge pim-badge--review" },
  published: { label: "Опубліковано", cls: "pim-badge pim-badge--published" },
  archived: { label: "Архів", cls: "pim-badge pim-badge--archived" },
};

const CARRIER_LABELS = {
  NovaPoshta: "Нова Пошта · Відділення",
  NovaPoshtaPostomat: "Нова Пошта · Поштомат",
  NovaPoshtaCourier: "Нова Пошта · Кур'єр",
  Ukrposhta: "Укрпошта",
  Meest: "Meest",
  Pickup: "Самовивіз",
};

const authResetListeners = new Set();

export function registerAuthResetListener(fn) {
  if (typeof fn === "function") {
    authResetListeners.add(fn);
  }
}

function readStorage(key, fallback = null) {
  try {
    const val = localStorage.getItem(key);
    return val !== null ? val : fallback;
  } catch {
    return fallback;
  }
}

function readJsonStorage(key, fallback = null) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function writeStorage(key, value) {
  try {
    if (value === null || value === undefined || value === "") {
      localStorage.removeItem(key);
    } else {
      localStorage.setItem(key, String(value));
    }
  } catch {
    // Ignore storage quota errors in restricted browsing contexts.
  }
}

export const state = {
  accessToken: readStorage(STORAGE_KEYS.accessToken, ""),
  refreshToken: readStorage(STORAGE_KEYS.refreshToken, ""),
  user: readJsonStorage(STORAGE_KEYS.user, null),
  addresses: [],
  selectedAddressId: null,

  locations: [],
  categories: [],
  collections: [],
  lookbooks: [],
  allProducts: [],
  catalogTotal: 0,
  products: [],
  activeCategory: "Усі",
  activeCollection: "Усі",
  sortBy: "default",
  viewDensity: Number(readStorage(STORAGE_KEYS.viewDensity, "6")) === 4 ? 4 : 6,
  facets: {
    sizes: [],
    colors: [],
    min_price: 0,
    max_price: 0,
    locations: [],
  },
  catalogFilters: {
    size: "",
    color: "",
    min_price: "",
    max_price: "",
    in_stock: false,
    location_id: "",
    sort: "default",
    page: 1,
    limit: 12,
  },
  pagination: {
    total: 0,
    page: 1,
    total_pages: 1,
  },
  wishlistIds: new Set(),
  wishlistItems: [],
  backInStockVariantIds: new Set(),
  backInStockSubscriptions: [],
  supportTickets: [],
  supportNotifications: [],

  cart: {
    items: [],
    subtotal: 0,
    discount_amount: 0,
    delivery_cost: 0,
    total: 0,
    fulfillment_type: readStorage(STORAGE_KEYS.fulfillmentType, "delivery"),
    pickup_location_id: Number(readStorage(STORAGE_KEYS.pickupLocationId, "0")) || null,
    promo_code: null,
    promo_error: null,
  },
  promoInput: readStorage(STORAGE_KEYS.promoCode, ""),

  orders: [],
  supply: {
    suppliers: [],
    purchase_orders: [],
    transfers: [],
  },
  dbStats: null,
  adminOrders: [],
  adminUsers: [],
  adminPromos: [],
  adminReconciliation: null,
  adminAnalytics: null,
  adminAuditLogs: {
    logs: [],
    total: 0,
    limit: 30,
    offset: 0,
  },
  activeAdminTab: "pos", // 'pos' | 'orders' | 'supply' | 'analytics' | 'promos' | 'reconciliation' | 'users' | 'audit' | 'studio'
  studio: {
    collections: [],
    products: [],
    categories: [],
    lookbooks: [],
    all_variants: [],
  },

  activeOverlay: null, // 'search' | 'product' | 'look' | 'cart' | 'account' | 'checkout' | null
  overlayStack: [],
  activeLookId: null,
  activeLookSubjectId: null,
  activeAccountTab: "orders", // 'orders' | 'wishlist' | 'profile' | 'staff' | 'studio'
  authMode: "login", // 'login' | 'register'
  activeProductId: null,
  activeVariantId: null,
  searchQuery: "",
  publicConfig: {
    bankPublicUrl: "",
    crmPublicUrl: "",
    storePublicUrl: "",
  },
  assetVersion: "20261215a",
};

export function isAdminUser(user = state.user) {
  return Boolean(user && user.role === "admin");
}

export function isManagerUser(user = state.user) {
  return Boolean(user && user.role === "manager");
}

export function isMerchandiserUser(user = state.user) {
  return Boolean(user && user.role === "merchandiser");
}

export function isStaffUser(user = state.user) {
  return isAdminUser(user) || isManagerUser(user);
}

export function isCatalogEditorUser(user = state.user) {
  return isAdminUser(user) || isMerchandiserUser(user);
}

export function hasBackofficeAccess(user = state.user) {
  return isAdminUser(user) || isManagerUser(user) || isMerchandiserUser(user);
}

export function saveAuthSession({ access_token, refresh_token, user, addresses }) {
  if (access_token !== undefined) state.accessToken = access_token || "";
  if (refresh_token !== undefined) state.refreshToken = refresh_token || "";
  if (user !== undefined) state.user = user || null;
  if (Array.isArray(addresses)) {
    state.addresses = addresses;
    const def = addresses.find((a) => a.is_default) || addresses[0];
    state.selectedAddressId = def ? def.id : null;
  }
  writeStorage(STORAGE_KEYS.accessToken, state.accessToken);
  writeStorage(STORAGE_KEYS.refreshToken, state.refreshToken);
  writeStorage(STORAGE_KEYS.user, state.user ? JSON.stringify(state.user) : "");
  writeStorage(STORAGE_KEYS.loggedOutManually, "");
}

export function clearAuthSession({ manual = false } = {}) {
  state.accessToken = "";
  state.refreshToken = "";
  state.user = null;
  state.addresses = [];
  state.selectedAddressId = null;
  state.orders = [];
  state.wishlistIds = new Set();
  state.wishlistItems = [];
  state.backInStockVariantIds = new Set();
  state.backInStockSubscriptions = [];
  state.supportTickets = [];
  state.supportNotifications = [];
  state.supply = { suppliers: [], purchase_orders: [], transfers: [] };
  state.dbStats = null;
  state.adminOrders = [];
  state.adminUsers = [];
  state.adminPromos = [];
  state.adminReconciliation = null;
  state.adminAnalytics = null;
  state.adminAuditLogs = { logs: [], total: 0, limit: 30, offset: 0 };
  state.activeAdminTab = "pos";
  state.studio = {
    collections: [],
    products: [],
    categories: [],
    lookbooks: [],
    all_variants: [],
  };
  if (state.activeAccountTab === "staff" || state.activeAccountTab === "studio") {
    state.activeAccountTab = "profile";
  }
  state.cart = {
    ...state.cart,
    items: [],
    subtotal: 0,
    discount_amount: 0,
    delivery_cost: 0,
    total: 0,
    promo_code: null,
    promo_error: null,
  };
  writeStorage(STORAGE_KEYS.accessToken, "");
  writeStorage(STORAGE_KEYS.refreshToken, "");
  writeStorage(STORAGE_KEYS.user, "");
  if (manual) {
    writeStorage(STORAGE_KEYS.loggedOutManually, "1");
  }
  for (const listener of authResetListeners) {
    try {
      listener();
    } catch {
      // Never block logout on listener failure.
    }
  }
}

export function wasLoggedOutManually() {
  return readStorage(STORAGE_KEYS.loggedOutManually, "") === "1";
}

export function persistViewDensity(density) {
  state.viewDensity = density === 4 ? 4 : 6;
  writeStorage(STORAGE_KEYS.viewDensity, state.viewDensity);
}

export function readGuestCart() {
  const raw = readJsonStorage(STORAGE_KEYS.guestCart, []);
  return Array.isArray(raw) ? raw : [];
}

export function writeGuestCart(items) {
  writeStorage(STORAGE_KEYS.guestCart, JSON.stringify(items || []));
}

export function clearGuestCart() {
  writeStorage(STORAGE_KEYS.guestCart, "");
}

export function readRecentSlugs() {
  const raw = readJsonStorage(STORAGE_KEYS.recentSlugs, []);
  if (!Array.isArray(raw)) return [];
  return raw
    .map((s) => String(s || "").trim())
    .filter(Boolean)
    .slice(0, 6);
}

export function recordRecentSlug(slug) {
  const clean = String(slug || "").trim();
  if (!clean) return readRecentSlugs();
  const next = [clean, ...readRecentSlugs().filter((item) => item !== clean)].slice(0, 6);
  writeStorage(STORAGE_KEYS.recentSlugs, JSON.stringify(next));
  return next;
}

export function clearRecentSlugs() {
  writeStorage(STORAGE_KEYS.recentSlugs, "");
}

export async function copyShareUrl(url, toastMessage = "Посилання скопійовано") {
  const cleanUrl = String(url || "").trim();
  if (!cleanUrl) return false;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(cleanUrl);
      showToast(toastMessage);
      return true;
    }
  } catch {
    // Fallback below if clipboard permission is unavailable
  }
  try {
    const tmp = document.createElement("textarea");
    tmp.value = cleanUrl;
    tmp.setAttribute("readonly", "");
    tmp.style.position = "fixed";
    tmp.style.opacity = "0";
    document.body.appendChild(tmp);
    tmp.select();
    document.execCommand("copy");
    tmp.remove();
    showToast(toastMessage);
    return true;
  } catch {
    showToast("Не вдалося скопіювати посилання", { type: "error" });
    return false;
  }
}

export function persistFulfillment(type, pickupLocationId) {
  state.cart.fulfillment_type = type === "pickup" ? "pickup" : "delivery";
  state.cart.pickup_location_id = pickupLocationId || null;
  writeStorage(STORAGE_KEYS.fulfillmentType, state.cart.fulfillment_type);
  writeStorage(STORAGE_KEYS.pickupLocationId, state.cart.pickup_location_id || "");
}

export function persistPromoInput(code) {
  state.promoInput = (code || "").trim().toUpperCase();
  writeStorage(STORAGE_KEYS.promoCode, state.promoInput);
}

export function getStoreLocations() {
  return state.locations.filter((loc) => loc.location_type === "store");
}

export function getWarehouseLocation() {
  return state.locations.find((loc) => loc.location_type === "warehouse") || null;
}

export function ensureDefaultPickupLocation() {
  const stores = getStoreLocations();
  if (!stores.length) return null;
  const exists = stores.some((s) => s.id === state.cart.pickup_location_id);
  if (!exists) {
    state.cart.pickup_location_id = stores[0].id;
    writeStorage(STORAGE_KEYS.pickupLocationId, stores[0].id);
  }
  return state.cart.pickup_location_id;
}

function isLocalMediaPath(url) {
  return typeof url === "string" && url.startsWith("/") && !url.startsWith("//");
}

export function withAssetVersion(url) {
  if (typeof url !== "string") return "";
  const clean = url.trim();
  if (!clean.startsWith("/static/assets/images/") || clean.includes("?")) {
    return clean;
  }
  const ver = String(state.assetVersion || "20261215a").trim();
  return ver ? `${clean}?v=${encodeURIComponent(ver)}` : clean;
}

export function resolveProductImage(product) {
  if (!product) return withAssetVersion("/static/assets/images/ct-terroni-shell.webp");
  if (isLocalMediaPath(product.primary_image)) {
    return withAssetVersion(product.primary_image);
  }
  if (isLocalMediaPath(product.image_url)) {
    return withAssetVersion(product.image_url);
  }
  if (Array.isArray(product.images)) {
    const primary = product.images.find((img) => img.is_primary && isLocalMediaPath(img.url));
    if (primary) return withAssetVersion(primary.url);
    const anyStatic = product.images.find((img) => isLocalMediaPath(img.url));
    if (anyStatic) return withAssetVersion(anyStatic.url);
  }
  if (product.slug && SLUG_IMAGE_MAP[product.slug]) {
    return withAssetVersion(SLUG_IMAGE_MAP[product.slug]);
  }
  return withAssetVersion("/static/assets/images/ct-terroni-shell.webp");
}

export function isSafeHttpUrl(url) {
  return typeof url === "string" && /^https?:\/\//i.test(url.trim());
}

export function getBankPublicUrl() {
  const configured = (state.publicConfig?.bankPublicUrl || "").trim().replace(/\/+$/, "");
  if (configured && isSafeHttpUrl(configured)) return configured;
  const proto = window.location.protocol === "https:" ? "https:" : "http:";
  const host = window.location.hostname || "localhost";
  return `${proto}//${host}:8101`;
}

export function getCrmPublicUrl() {
  const configured = (state.publicConfig?.crmPublicUrl || "").trim().replace(/\/+$/, "");
  if (configured && isSafeHttpUrl(configured)) return configured;
  const proto = window.location.protocol === "https:" ? "https:" : "http:";
  const host = window.location.hostname || "localhost";
  return `${proto}//${host}:8102`;
}

export function findProductById(productId) {
  const numId = Number(productId);
  return (
    state.allProducts.find((p) => Number(p.id) === numId) ||
    state.products.find((p) => Number(p.id) === numId) ||
    state.wishlistItems.find((p) => Number(p.id) === numId) ||
    null
  );
}

export function findProductBySlug(slug) {
  const clean = String(slug || "").trim().toLowerCase();
  if (!clean) return null;
  return (
    state.allProducts.find((p) => String(p.slug || "").toLowerCase() === clean) ||
    state.products.find((p) => String(p.slug || "").toLowerCase() === clean) ||
    state.wishlistItems.find((p) => String(p.slug || "").toLowerCase() === clean) ||
    null
  );
}

export function getAllCatalogVariants() {
  const list = [];
  for (const product of state.allProducts) {
    for (const variant of product.variants || []) {
      list.push({ product, variant });
    }
  }
  return list;
}

export function formatQuickAddLabel(variant, allVariants) {
  const sameSizeCount = (allVariants || []).filter((v) => v.size === variant.size).length;
  if (sameSizeCount > 1) {
    if (String(variant.size).toLowerCase() === "one size") {
      return variant.color || variant.size;
    }
    return `${variant.size} · ${variant.color}`;
  }
  return variant.size;
}

export function formatCarrierLabel(carrier) {
  if (!carrier) return "Доставка";
  return CARRIER_LABELS[carrier] || carrier;
}

export function formatOrderStatus(status) {
  if (!status) return "";
  return ORDER_STATUS_META[status]?.label || status;
}

export function formatPaymentStatus(status) {
  if (!status) return "—";
  return PAYMENT_STATUS_LABELS[status] || status;
}

export function formatPaymentProvider(provider) {
  if (!provider) return "Онлайн-оплата карткою";
  return PAYMENT_PROVIDER_LABELS[provider] || "Онлайн-оплата карткою";
}

export function splitUserName(user) {
  if (!user) return { lastName: "", firstName: "", middleName: "" };
  if (user.last_name || user.first_name) {
    return {
      lastName: (user.last_name || "").trim(),
      firstName: (user.first_name || "").trim(),
      middleName: (user.middle_name || "").trim(),
    };
  }
  const parts = String(user.full_name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length >= 3) {
    return { lastName: parts[0], firstName: parts[1], middleName: parts.slice(2).join(" ") };
  }
  if (parts.length === 2) {
    return { lastName: parts[0], firstName: parts[1], middleName: "" };
  }
  return { lastName: "", firstName: parts[0] || "", middleName: "" };
}

export function composeFullName(lastName, firstName, middleName = "") {
  return [lastName, firstName, middleName]
    .map((s) => String(s || "").trim())
    .filter(Boolean)
    .join(" ");
}

/**
 * Extract pure Ukrainian mobile digits (returns '380XXXXXXXXX' or partial '380...').
 */
export function extractUaPhoneDigits(raw) {
  const digits = String(raw || "").replace(/\D/g, "");
  if (!digits) return "";
  if (digits.startsWith("380")) return digits.slice(0, 12);
  if (digits.startsWith("80") && digits.length >= 10) return `3${digits}`.slice(0, 12);
  if (digits.startsWith("0")) return `38${digits}`.slice(0, 12);
  if (digits.length <= 9) return `380${digits}`.slice(0, 12);
  return digits.slice(0, 12);
}

/**
 * Format Ukrainian phone cleanly as '+380 XX XXX XX XX' while allowing smooth backspace.
 */
export function formatUaPhoneDisplay(raw) {
  const trimmed = String(raw || "").trim();
  if (!trimmed) return "";
  const rawDigits = trimmed.replace(/\D/g, "");
  if (!rawDigits) return trimmed === "+" ? "+" : "";
  if (rawDigits.length <= 3 && "380".startsWith(rawDigits)) {
    return trimmed.startsWith("+") ? `+${rawDigits}` : rawDigits;
  }
  const digits = extractUaPhoneDigits(trimmed);
  if (!digits) return "";
  const rest = digits.startsWith("380") ? digits.slice(3) : digits;
  const p1 = rest.slice(0, 2);
  const p2 = rest.slice(2, 5);
  const p3 = rest.slice(5, 7);
  const p4 = rest.slice(7, 9);
  let out = "+380";
  if (p1) out += ` ${p1}`;
  if (p2) out += ` ${p2}`;
  if (p3) out += ` ${p3}`;
  if (p4) out += ` ${p4}`;
  return out;
}

export function normalizeUaPhoneE164(raw) {
  const digits = extractUaPhoneDigits(raw);
  return digits.length === 12 && digits.startsWith("380") ? `+${digits}` : "";
}

export function isValidUaPhone(raw) {
  return Boolean(normalizeUaPhoneE164(raw));
}

export function formatUAH(amount) {
  const num = Number(amount || 0);
  const rounded = Math.round(num);
  return `${rounded.toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ")} UAH`;
}

export function formatWeight(grams) {
  if (!grams) return "";
  return `${grams} г`;
}

export function formatDateTime(isoString) {
  if (!isoString) return "";
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return "";
  return dt.toLocaleString("uk-UA", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function pluralizePositions(count) {
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 === 1 && mod100 !== 11) return `${count} позиція`;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${count} позиції`;
  return `${count} позицій`;
}

/**
 * Safe DOM element builder using createElement and textContent exclusively.
 */
export function el(tag, options = {}, children = []) {
  const node = document.createElement(tag);
  if (options.className) node.className = options.className;
  if (options.text !== undefined && options.text !== null) {
    node.textContent = String(options.text);
  }
  if (options.attrs) {
    for (const [k, v] of Object.entries(options.attrs)) {
      if (v === false || v === null || v === undefined) continue;
      if (v === true) {
        node.setAttribute(k, "");
      } else {
        node.setAttribute(k, String(v));
      }
    }
  }
  if (options.dataset) {
    for (const [k, v] of Object.entries(options.dataset)) {
      if (v !== undefined && v !== null) node.dataset[k] = String(v);
    }
  }
  if (options.on) {
    for (const [evt, handler] of Object.entries(options.on)) {
      if (typeof handler === "function") {
        node.addEventListener(evt, handler);
      }
    }
  }
  const items = Array.isArray(children) ? children : [children];
  for (const child of items) {
    if (child === null || child === undefined || child === false) continue;
    if (typeof child === "string" || typeof child === "number") {
      node.appendChild(document.createTextNode(String(child)));
    } else {
      node.appendChild(child);
    }
  }
  return node;
}

/**
 * Show a sharp editorial toast notification.
 */
export function showToast(message, options = {}) {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;

  const { type = "default", actionLabel = "", onAction = null, duration = 3600 } = options;
  const toast = el("div", {
    className: type === "error" ? "toast toast--error" : "toast",
  });
  toast.appendChild(el("span", { text: message }));

  if (actionLabel && typeof onAction === "function") {
    const actionBtn = el("button", {
      className: "toast__action",
      text: actionLabel,
      attrs: { type: "button" },
      on: {
        click: () => {
          toast.remove();
          onAction();
        },
      },
    });
    toast.appendChild(actionBtn);
  }

  stack.appendChild(toast);
  window.setTimeout(() => {
    toast.remove();
  }, duration);
}
