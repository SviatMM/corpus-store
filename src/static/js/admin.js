/**
 * CORPUS TERRAE · Role-Based Manager POS & Admin Operations Panel
 * Sub-tabs:
 *   1. ОФОРМИТИ (POS)        — Manager (own store) & Admin (all stores)
 *   2. ЗАМОВЛЕННЯ МАГАЗИНУ   — Manager (own store) & Admin (all + filters)
 *   3. СКЛАД І ПОСТАВКИ      — Manager (transfers to own store only) & Admin (POs, Transfers, Restock, 25/25 DB)
 *   4. КОРИСТУВАЧІ ТА РОЛІ   — Admin ONLY (role incl. merchandiser, store assignment, VIP tier, active status)
 *   5. СТУДІЯ КАТАЛОГУ       — Admin ONLY (full Catalog Studio PIM with Publish Drop & Archive controls)
 * 100% XSS-safe DOM rendering · All API calls strictly authenticated (auth: true).
 */

import { api } from "./api.js?v=20261215a";
import { loadStudioOverview, renderStudioPanel } from "./studio.js?v=20261215a";
import {
  composeFullName,
  el,
  formatCarrierLabel,
  formatDateTime,
  formatOrderStatus,
  formatPaymentProvider,
  formatPaymentStatus,
  formatUAH,
  formatUaPhoneDisplay,
  getAllCatalogVariants,
  getStoreLocations,
  isAdminUser,
  isManagerUser,
  isStaffUser,
  normalizeUaPhoneE164,
  ORDER_STATUS_META,
  registerAuthResetListener,
  showToast,
  state,
} from "./state.js?v=20261215a";

let actions = null;
let customerSearchTimer = null;
let customerController = null;
let customerReqSeq = 0;

function defaultPromoValidUntil() {
  const dt = new Date(Date.now() + 90 * 24 * 60 * 60 * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T23:59`;
}

function createInitialAdminState() {
  return {
    // POS state
    posChannel: "pos", // "pos" | "phone"
    posFulfillment: "pickup", // "pickup" | "delivery"
    posLocationId: null,
    posPaymentMethod: "pos_terminal", // "pos_terminal" | "cod"
    posCarrier: "NovaPoshta",
    posCity: "",
    posBranch: "",
    posPromoCode: "",
    posManagerNote: "",
    posCustomerQuery: "",
    posCustomerResults: [],
    posCustomerLoading: false,
    posSelectedCustomer: null,
    posLastName: "",
    posFirstName: "",
    posMiddleName: "",
    posPhone: "",
    posEmail: "",
    posSkuFilter: "",
    posItems: [], // [{ variant_id, sku, product_name, size, color, unit_price, quantity, max_stock }]
    posBusy: false,
    posError: "",
    posCreatedOrder: null,

    // Orders filter state
    filterStatus: "",
    filterChannel: "",
    filterLocationId: "",
    ordersLoading: false,
    confirmCancelId: null,
    expandedHistoryIds: new Set(),
    orderHistoryById: {},
    orderHistoryLoadingIds: new Set(),

    // Audit logs state
    auditLoading: false,
    auditEntityType: "",
    auditAction: "",
    auditOffset: 0,

    // Analytics state
    analyticsLoading: false,
    analyticsLocationId: "",

    // Promos state
    promosLoading: false,
    promoCreating: false,
    promoDraft: {
      code: "",
      discount_type: "percent",
      discount_value: "10",
      min_order_total: "2000",
      max_uses: "",
      per_user_limit: "",
      valid_until: defaultPromoValidUntil(),
    },

    // Reconciliation state
    reconciliationLoading: false,

    // Users state
    usersLoading: false,
    userSearch: "",
  };
}

let adm = createInitialAdminState();

registerAuthResetListener(() => {
  if (customerController) {
    customerController.abort();
    customerController = null;
  }
  adm = createInitialAdminState();
});

export function initAdmin(appActions) {
  actions = appActions;
}

function getEffectivePosStoreId() {
  const stores = getStoreLocations();
  if (isManagerUser() && state.user?.location_id) {
    return Number(state.user.location_id);
  }
  if (adm.posLocationId && stores.some((s) => Number(s.id) === Number(adm.posLocationId))) {
    return Number(adm.posLocationId);
  }
  return stores[0] ? Number(stores[0].id) : null;
}

function getVariantStockForPos(variant) {
  if (!variant) return 0;
  if (adm.posFulfillment === "delivery") {
    return Number(variant.warehouse_available_qty ?? 0);
  }
  const storeId = getEffectivePosStoreId();
  if (storeId && Array.isArray(variant.locations)) {
    const loc = variant.locations.find((l) => Number(l.location_id) === storeId);
    if (loc) return Number(loc.available_qty ?? 0);
  }
  return 0;
}

export async function loadAdminTabData(subTab = state.activeAdminTab) {
  if (!isStaffUser() || !state.accessToken) return;

  if (subTab === "orders") {
    adm.ordersLoading = true;
    renderActiveStaffBody();
    try {
      const res = await api.adminGetOrders({
        status: adm.filterStatus,
        locationId: isAdminUser() ? adm.filterLocationId : "",
        channel: adm.filterChannel,
      });
      state.adminOrders = res.orders || [];
    } catch (err) {
      showToast(err.message, { type: "error" });
    } finally {
      adm.ordersLoading = false;
      renderActiveStaffBody();
    }
  } else if (subTab === "supply") {
    await actions.refreshAll({
      supply: true,
      dbStats: isAdminUser(),
      catalog: !state.allProducts.length,
      studio: isAdminUser(),
    });
    renderActiveStaffBody();
  } else if (subTab === "analytics") {
    adm.analyticsLoading = true;
    renderActiveStaffBody();
    try {
      const locParam =
        isAdminUser() && adm.analyticsLocationId ? Number(adm.analyticsLocationId) : null;
      state.adminAnalytics = await api.getAdminAnalytics(locParam);
    } catch (err) {
      showToast(err.message, { type: "error" });
    } finally {
      adm.analyticsLoading = false;
      renderActiveStaffBody();
    }
  } else if (subTab === "promos" && isAdminUser()) {
    adm.promosLoading = true;
    renderActiveStaffBody();
    try {
      const res = await api.getAdminPromos();
      state.adminPromos = res.promos || [];
    } catch (err) {
      showToast(err.message, { type: "error" });
    } finally {
      adm.promosLoading = false;
      renderActiveStaffBody();
    }
  } else if (subTab === "reconciliation" && isAdminUser()) {
    adm.reconciliationLoading = true;
    renderActiveStaffBody();
    try {
      state.adminReconciliation = await api.getAdminReconciliation();
    } catch (err) {
      showToast(err.message, { type: "error" });
    } finally {
      adm.reconciliationLoading = false;
      renderActiveStaffBody();
    }
  } else if (subTab === "users" && isAdminUser()) {
    adm.usersLoading = true;
    renderActiveStaffBody();
    try {
      const res = await api.adminGetUsers();
      state.adminUsers = res.users || [];
    } catch (err) {
      showToast(err.message, { type: "error" });
    } finally {
      adm.usersLoading = false;
      renderActiveStaffBody();
    }
  } else if (subTab === "audit" && isAdminUser()) {
    adm.auditLoading = true;
    renderActiveStaffBody();
    try {
      const res = await api.adminGetAuditLogs({
        entity_type: adm.auditEntityType,
        action: adm.auditAction,
        limit: 30,
        offset: adm.auditOffset || 0,
      });
      state.adminAuditLogs = {
        logs: res.logs || [],
        total: Number(res.total ?? 0),
        limit: Number(res.limit ?? 30),
        offset: Number(res.offset ?? 0),
      };
    } catch (err) {
      showToast(err.message, { type: "error" });
    } finally {
      adm.auditLoading = false;
      renderActiveStaffBody();
    }
  } else if (subTab === "studio" && isAdminUser()) {
    await loadStudioOverview();
    renderActiveStaffBody();
  }
}

function renderActiveStaffBody() {
  const body = document.getElementById("staff-subtab-body");
  if (!body) return;

  if (state.activeAdminTab === "pos") {
    renderPosSubtab(body);
  } else if (state.activeAdminTab === "orders") {
    renderAdminOrdersSubtab(body);
  } else if (state.activeAdminTab === "supply") {
    renderStaffSupplySubtab(body);
  } else if (state.activeAdminTab === "analytics") {
    renderAdminAnalyticsSubtab(body);
  } else if (state.activeAdminTab === "promos" && isAdminUser()) {
    renderAdminPromosSubtab(body);
  } else if (state.activeAdminTab === "reconciliation" && isAdminUser()) {
    renderAdminReconciliationSubtab(body);
  } else if (state.activeAdminTab === "users" && isAdminUser()) {
    renderAdminUsersSubtab(body);
  } else if (state.activeAdminTab === "audit" && isAdminUser()) {
    renderAdminAuditSubtab(body);
  } else if (state.activeAdminTab === "studio" && isAdminUser()) {
    renderStudioPanel(body, { standalone: false });
  } else {
    state.activeAdminTab = "pos";
    renderPosSubtab(body);
  }
}

const ADMIN_ONLY_TABS = new Set(["promos", "reconciliation", "users", "audit", "studio"]);

export function renderStaffPanel(container) {
  if (!isStaffUser()) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Доступ лише для персоналу CORPUS TERRAE." }),
      ]),
    );
    return;
  }

  if (!isAdminUser() && ADMIN_ONLY_TABS.has(state.activeAdminTab)) {
    state.activeAdminTab = "pos";
  }

  const roleBadgeText = isAdminUser()
    ? "ADMIN · ПОВНИЙ ДОСТУП"
    : `MANAGER · ${state.user?.location_name || state.user?.location_code || "МАГАЗИН"}`;

  const staffHeader = el("div", { className: "staff-banner" }, [
    el("div", {}, [
      el("span", { className: "staff-role-badge", text: roleBadgeText }),
      el("div", {
        className: "inline-note",
        text: `${state.user?.full_name || state.user?.email}`,
      }),
    ]),
    el("button", {
      className: "text-link",
      text: "Оновити дані",
      attrs: { type: "button" },
      on: {
        click: async () => {
          await actions.refreshAll({ catalog: true, collections: true, lookbooks: true });
          await loadAdminTabData(state.activeAdminTab);
        },
      },
    }),
  ]);

  const tabs = [
    { id: "pos", label: "Оформити (POS)" },
    { id: "orders", label: "Замовлення магазину" },
    { id: "supply", label: "Склад і поставки" },
    { id: "analytics", label: "Аналітика" },
  ];
  if (isAdminUser()) {
    tabs.push(
      { id: "promos", label: "Промокоди" },
      { id: "reconciliation", label: "Звірка з банком" },
      { id: "users", label: "Користувачі та ролі" },
      { id: "audit", label: "Журнал аудиту" },
      { id: "studio", label: "Студія каталогу" },
    );
  }

  const subTabsBar = el(
    "div",
    { className: "staff-subtabs", attrs: { role: "tablist" } },
    tabs.map((tab) =>
      el("button", {
        className: state.activeAdminTab === tab.id ? "staff-subtab is-active" : "staff-subtab",
        text: tab.label,
        attrs: { type: "button", role: "tab", "aria-selected": String(state.activeAdminTab === tab.id) },
        on: {
          click: () => {
            state.activeAdminTab = tab.id;
            renderStaffPanel(container);
            loadAdminTabData(tab.id);
          },
        },
      }),
    ),
  );

  const subBody = el("div", {
    className: "staff-subtab-body",
    attrs: { id: "staff-subtab-body" },
  });

  container.replaceChildren(staffHeader, subTabsBar, subBody);
  renderActiveStaffBody();
}

/* ==========================================================================
   SUB-TAB 1 · ОФОРМИТИ (POS / PHONE ORDER ON BEHALF OF CUSTOMER)
   ========================================================================== */

async function searchCustomersLive(query) {
  const clean = (query || "").trim();
  const seq = ++customerReqSeq;
  if (customerController) customerController.abort();
  customerController = new AbortController();

  if (clean.length < 2) {
    adm.posCustomerResults = [];
    adm.posCustomerLoading = false;
    renderPosCustomerDropdown();
    return;
  }

  adm.posCustomerLoading = true;
  renderPosCustomerDropdown();

  try {
    const res = await api.adminSearchCustomers(clean, { signal: customerController.signal });
    if (seq !== customerReqSeq) return;
    adm.posCustomerResults = res.customers || res.users || [];
  } catch (err) {
    if (err?.name === "AbortError" || seq !== customerReqSeq) return;
    adm.posCustomerResults = [];
  } finally {
    if (seq === customerReqSeq) {
      adm.posCustomerLoading = false;
      renderPosCustomerDropdown();
    }
  }
}

function renderPosCustomerDropdown() {
  const box = document.getElementById("pos-customer-dropdown");
  if (!box) return;

  if (adm.posSelectedCustomer) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }

  if (adm.posCustomerLoading) {
    box.hidden = false;
    box.replaceChildren(
      el("div", { className: "ac-status" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("span", { text: "Пошук клієнта..." }),
      ]),
    );
    return;
  }

  if (!adm.posCustomerResults.length) {
    if (adm.posCustomerQuery.trim().length >= 2) {
      box.hidden = false;
      box.replaceChildren(
        el("div", {
          className: "ac-empty",
          text: "Клієнта не знайдено — заповніть ПІБ і телефон нижче",
        }),
      );
    } else {
      box.hidden = true;
      box.replaceChildren();
    }
    return;
  }

  box.hidden = false;
  box.replaceChildren(
    ...adm.posCustomerResults.slice(0, 12).map((cust) => {
      const displayName =
        composeFullName(cust.last_name, cust.first_name, cust.middle_name) ||
        cust.full_name ||
        cust.email;
      const tierTag = cust.customer_tier === "vip" ? " · VIP" : "";
      return el(
        "button",
        {
          className: "ac-item",
          attrs: { type: "button" },
          on: {
            click: () => {
              adm.posSelectedCustomer = cust;
              adm.posCustomerQuery = "";
              adm.posCustomerResults = [];
              renderActiveStaffBody();
            },
          },
        },
        [
          el("span", { className: "ac-item__main", text: `${displayName}${tierTag}` }),
          el("span", {
            className: "ac-item__sub",
            text: [cust.phone, cust.email].filter(Boolean).join(" · "),
          }),
        ],
      );
    }),
  );
}

function addVariantToPosCart(variant, product, qty) {
  const maxStock = getVariantStockForPos(variant);
  if (maxStock <= 0) {
    showToast("Цього SKU немає в наявності в обраній локації", { type: "error" });
    return;
  }
  const existing = adm.posItems.find((i) => Number(i.variant_id) === Number(variant.id));
  const nextQty = (existing ? existing.quantity : 0) + Math.max(1, qty);
  if (nextQty > maxStock) {
    showToast(`Доступно лише ${maxStock} шт. у вибраній локації`, { type: "error" });
    return;
  }
  if (existing) {
    existing.quantity = nextQty;
    existing.max_stock = maxStock;
  } else {
    adm.posItems.push({
      variant_id: Number(variant.id),
      sku: variant.sku,
      product_name: product.name,
      size: variant.size,
      color: variant.color,
      unit_price: Number(variant.price || 0),
      quantity: Math.max(1, qty),
      max_stock: maxStock,
    });
  }
  adm.posError = "";
  renderActiveStaffBody();
}

async function handlePosSubmit() {
  if (adm.posBusy) return;
  adm.posError = "";

  if (!adm.posItems.length) {
    adm.posError = "Додайте принаймні один товар (SKU) до чека.";
    renderActiveStaffBody();
    return;
  }

  const payload = {
    items: adm.posItems.map((i) => ({
      variant_id: Number(i.variant_id),
      quantity: Number(i.quantity),
    })),
    fulfillment_type: adm.posFulfillment,
    payment_method: adm.posPaymentMethod,
    promo_code: adm.posPromoCode.trim().toUpperCase() || null,
    manager_note: adm.posManagerNote.trim() || null,
    channel: adm.posChannel,
  };

  if (adm.posSelectedCustomer) {
    payload.customer_id = Number(adm.posSelectedCustomer.id);
  } else {
    if (!adm.posLastName.trim() || !adm.posFirstName.trim()) {
      adm.posError = "Оберіть наявного клієнта або вкажіть Прізвище та Ім'я нового клієнта.";
      renderActiveStaffBody();
      return;
    }
    const phoneE164 = normalizeUaPhoneE164(adm.posPhone);
    if (!phoneE164) {
      adm.posError = "Вкажіть коректний номер телефону клієнта (+380 XX XXX XX XX).";
      renderActiveStaffBody();
      return;
    }
    payload.customer_last_name = adm.posLastName.trim();
    payload.customer_first_name = adm.posFirstName.trim();
    payload.customer_middle_name = adm.posMiddleName.trim() || null;
    payload.customer_phone = phoneE164;
    if (adm.posEmail.trim()) {
      payload.customer_email = adm.posEmail.trim();
    }
  }

  if (adm.posFulfillment === "pickup") {
    payload.location_id = getEffectivePosStoreId();
  } else {
    if (!adm.posCity.trim() || !adm.posBranch.trim()) {
      adm.posError = "Вкажіть місто та відділення/адресу для доставки.";
      renderActiveStaffBody();
      return;
    }
    payload.carrier = adm.posCarrier;
    payload.delivery_city = adm.posCity.trim();
    payload.delivery_branch = adm.posBranch.trim();
  }

  adm.posBusy = true;
  renderActiveStaffBody();

  try {
    const res = await api.adminCreateOrder(payload);
    adm.posBusy = false;
    adm.posCreatedOrder = res.order || res;
    adm.posItems = [];
    adm.posPromoCode = "";
    adm.posManagerNote = "";
    adm.posError = "";
    await actions.refreshAll({ catalog: true, dbStats: isAdminUser() });
    showToast(`Замовлення №${adm.posCreatedOrder?.id || ""} успішно оформлено`);
    renderActiveStaffBody();
  } catch (err) {
    adm.posBusy = false;
    adm.posError = err.message || "Помилка оформлення POS-замовлення";
    renderActiveStaffBody();
  }
}

function renderPosSubtab(container) {
  const stores = getStoreLocations();
  const activeStoreId = getEffectivePosStoreId();
  const catalogVariants = getAllCatalogVariants();

  const sections = [];

  // Immediate confirmation banner if a POS order was just created
  if (adm.posCreatedOrder) {
    const ord = adm.posCreatedOrder;
    const ship = ord.shipment || {};
    const receipts = Array.isArray(ord.receipts) ? ord.receipts : ord.receipt ? [ord.receipt] : [];
    const fiscalCode = receipts[0]?.fiscal_code || ord.fiscal_code || null;

    sections.push(
      el("div", { className: "pos-receipt-card" }, [
        el("div", { className: "section-block__head" }, [
          el("span", {
            className: "status-badge status-badge--paid",
            text: `ОФОРМЛЕНО · №${ord.id}`,
          }),
          el("button", {
            className: "text-link",
            text: "Сховати",
            attrs: { type: "button" },
            on: {
              click: () => {
                adm.posCreatedOrder = null;
                renderActiveStaffBody();
              },
            },
          }),
        ]),
        el("div", { className: "pos-receipt-grid" }, [
          el("div", {}, [
            el("div", { className: "micro-label", text: "Статус / Сума" }),
            el("div", {
              className: "tabular",
              text: `${formatOrderStatus(ord.status)} · ${formatUAH(ord.total || 0)}`,
            }),
          ]),
          el("div", {}, [
            el("div", {
              className: "micro-label",
              text: ship.fulfillment_type === "pickup" ? "Код самовивозу" : "ТТН",
            }),
            el("div", {
              className: "order-code tabular",
              text: ship.tracking_number || ord.tracking_number || "Сформовано",
            }),
          ]),
          fiscalCode
            ? el("div", {}, [
                el("div", { className: "micro-label", text: "Фіскальний чек ПРРО" }),
                el("div", { className: "order-code tabular", text: fiscalCode }),
              ])
            : null,
        ]),
      ]),
    );
  }

  // 1. Channel + Fulfillment + Location
  const channelSwitch = el("div", { className: "fulfillment-switch" }, [
    el("button", {
      className:
        adm.posChannel === "pos"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Каса магазину (POS)",
      attrs: { type: "button" },
      on: {
        click: () => {
          adm.posChannel = "pos";
          renderActiveStaffBody();
        },
      },
    }),
    el("button", {
      className:
        adm.posChannel === "phone"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Телефонне замовлення",
      attrs: { type: "button" },
      on: {
        click: () => {
          adm.posChannel = "phone";
          renderActiveStaffBody();
        },
      },
    }),
  ]);

  const fulfillSwitch = el("div", { className: "fulfillment-switch" }, [
    el("button", {
      className:
        adm.posFulfillment === "pickup"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Самовивіз / Видача в залі",
      attrs: { type: "button" },
      on: {
        click: () => {
          adm.posFulfillment = "pickup";
          adm.posItems = [];
          renderActiveStaffBody();
        },
      },
    }),
    el("button", {
      className:
        adm.posFulfillment === "delivery"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Доставка зі складу (Київ-Хаб)",
      attrs: { type: "button" },
      on: {
        click: () => {
          adm.posFulfillment = "delivery";
          adm.posItems = [];
          renderActiveStaffBody();
        },
      },
    }),
  ]);

  const fulfillmentDetails = [];
  if (adm.posFulfillment === "pickup") {
    const storeLocked = isManagerUser() && Boolean(state.user?.location_id);
    const storeSelect = el(
      "select",
      {
        className: "select",
        attrs: { disabled: storeLocked },
        on: {
          change: (e) => {
            adm.posLocationId = Number(e.target.value);
            adm.posItems = [];
            renderActiveStaffBody();
          },
        },
      },
      stores.map((s) =>
        el("option", {
          text: `${s.name} (${s.city})`,
          attrs: { value: s.id, selected: Number(s.id) === Number(activeStoreId) },
        }),
      ),
    );
    fulfillmentDetails.push(
      el("label", { className: "field" }, [
        el("span", {
          className: "field__label",
          text: storeLocked ? "Ваш магазин (закріплено за роллю)" : "Магазин видачі",
        }),
        storeSelect,
      ]),
    );
  } else {
    const carrierSelect = el(
      "select",
      {
        className: "select",
        on: {
          change: (e) => {
            adm.posCarrier = e.target.value;
          },
        },
      },
      [
        ["NovaPoshta", "Нова Пошта · Відділення"],
        ["NovaPoshtaPostomat", "Нова Пошта · Поштомат"],
        ["NovaPoshtaCourier", "Нова Пошта · Кур'єр"],
        ["Ukrposhta", "Укрпошта"],
        ["Meest", "Meest"],
      ].map(([val, lbl]) =>
        el("option", { text: lbl, attrs: { value: val, selected: adm.posCarrier === val } }),
      ),
    );
    fulfillmentDetails.push(
      el("div", { className: "form-grid" }, [
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Перевізник" }),
          carrierSelect,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Місто *" }),
          el("input", {
            className: "input",
            attrs: { type: "text", placeholder: "Львів", value: adm.posCity },
            on: { input: (e) => { adm.posCity = e.target.value; } },
          }),
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Відділення / Адреса *" }),
          el("input", {
            className: "input",
            attrs: { type: "text", placeholder: "Відділення №12", value: adm.posBranch },
            on: { input: (e) => { adm.posBranch = e.target.value; } },
          }),
        ]),
      ]),
    );
  }

  sections.push(
    el("section", { className: "section-block" }, [
      el("div", { className: "section-block__head" }, [
        el("h3", { className: "section-block__title", text: "1. Канал і локація" }),
      ]),
      channelSwitch,
      fulfillSwitch,
      ...fulfillmentDetails,
    ]),
  );

  // 2. Customer Search or New Customer Entry
  const customerChildren = [
    el("div", { className: "section-block__head" }, [
      el("h3", { className: "section-block__title", text: "2. Клієнт" }),
    ]),
  ];

  if (adm.posSelectedCustomer) {
    const c = adm.posSelectedCustomer;
    const label =
      composeFullName(c.last_name, c.first_name, c.middle_name) || c.full_name || c.email;
    customerChildren.push(
      el("div", { className: "selected-pill" }, [
        el("div", {}, [
          el("div", { text: label }),
          el("div", {
            className: "inline-note",
            text: [c.phone, c.email, c.customer_tier === "vip" ? "VIP" : ""].filter(Boolean).join(" · "),
          }),
        ]),
        el("button", {
          className: "selected-pill__clear",
          text: "Змінити",
          attrs: { type: "button" },
          on: {
            click: () => {
              adm.posSelectedCustomer = null;
              renderActiveStaffBody();
            },
          },
        }),
      ]),
    );
  } else {
    const custSearchInput = el("input", {
      className: "input",
      attrs: {
        type: "search",
        placeholder: "Пошук існуючого клієнта за ПІБ, телефоном або email...",
        value: adm.posCustomerQuery,
        autocomplete: "off",
      },
      on: {
        input: (e) => {
          adm.posCustomerQuery = e.target.value;
          window.clearTimeout(customerSearchTimer);
          customerSearchTimer = window.setTimeout(
            () => searchCustomersLive(adm.posCustomerQuery),
            240,
          );
        },
      },
    });

    customerChildren.push(
      el("div", { className: "field ac-wrap" }, [
        el("span", { className: "field__label", text: "Знайти в базі" }),
        custSearchInput,
        el("div", {
          className: "ac-dropdown",
          attrs: { id: "pos-customer-dropdown", hidden: true },
        }),
      ]),
      el("div", { className: "inline-note", text: "Або введіть дані нового / гостьового клієнта:" }),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Прізвище *" }),
          el("input", {
            className: "input",
            attrs: { type: "text", placeholder: "Коваленко", value: adm.posLastName },
            on: { input: (e) => { adm.posLastName = e.target.value; } },
          }),
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Ім'я *" }),
          el("input", {
            className: "input",
            attrs: { type: "text", placeholder: "Андрій", value: adm.posFirstName },
            on: { input: (e) => { adm.posFirstName = e.target.value; } },
          }),
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "По батькові" }),
          el("input", {
            className: "input",
            attrs: { type: "text", placeholder: "Сергійович", value: adm.posMiddleName },
            on: { input: (e) => { adm.posMiddleName = e.target.value; } },
          }),
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Телефон *" }),
          el("input", {
            className: "input tabular",
            attrs: { type: "tel", placeholder: "+380 67 000 00 00", value: adm.posPhone },
            on: {
              input: (e) => {
                const formatted = formatUaPhoneDisplay(e.target.value);
                adm.posPhone = formatted;
                e.target.value = formatted;
              },
            },
          }),
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Email (необов'язково)" }),
          el("input", {
            className: "input",
            attrs: { type: "email", placeholder: "client@email.com", value: adm.posEmail },
            on: { input: (e) => { adm.posEmail = e.target.value; } },
          }),
        ]),
      ]),
    );
  }

  sections.push(el("section", { className: "section-block" }, customerChildren));

  // 3. SKU Picker & POS Bag
  const q = adm.posSkuFilter.trim().toLowerCase();
  const filteredVariants = catalogVariants.filter(({ product, variant }) => {
    if (!q) return true;
    return (
      String(variant.sku).toLowerCase().includes(q) ||
      String(product.name).toLowerCase().includes(q) ||
      String(variant.size).toLowerCase().includes(q)
    );
  });

  const stockLabel = adm.posFulfillment === "delivery" ? "Київ-Хаб" : "У магазині";
  const skuSelect = el(
    "select",
    { className: "select" },
    filteredVariants.map(({ product, variant }) => {
      const avail = getVariantStockForPos(variant);
      return el("option", {
        text: `${variant.sku} · ${product.name} (${variant.size}, ${variant.color}) · ${formatUAH(variant.price)} · ${stockLabel}: ${avail}`,
        attrs: { value: variant.id, disabled: avail <= 0 },
      });
    }),
  );
  const qtyInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 1, max: 20, value: 1 },
  });

  const addSkuBtn = el("button", {
    className: "btn btn--outline btn--sm",
    text: "+ Додати",
    attrs: { type: "button" },
    on: {
      click: () => {
        const chosenId = Number(skuSelect.value);
        const found = catalogVariants.find((e) => Number(e.variant.id) === chosenId);
        if (!found) {
          showToast("Оберіть доступний SKU", { type: "error" });
          return;
        }
        addVariantToPosCart(found.variant, found.product, Number(qtyInput.value || 1));
      },
    },
  });

  const posSubtotal = adm.posItems.reduce(
    (sum, item) => sum + Number(item.unit_price) * Number(item.quantity),
    0,
  );

  const posItemsList = adm.posItems.length
    ? el(
        "div",
        { className: "pos-cart-list" },
        adm.posItems.map((item) =>
          el("div", { className: "pos-cart-row" }, [
            el("div", {}, [
              el("div", { className: "stock-matrix__name", text: item.product_name }),
              el("div", {
                className: "inline-note",
                text: `${item.sku} · ${item.size} · ${item.color} · ${formatUAH(item.unit_price)}`,
              }),
            ]),
            el("div", { className: "pos-cart-row__right" }, [
              el("div", { className: "qty-stepper" }, [
                el("button", {
                  className: "qty-stepper__btn",
                  text: "−",
                  attrs: { type: "button" },
                  on: {
                    click: () => {
                      if (item.quantity <= 1) {
                        adm.posItems = adm.posItems.filter((x) => x.variant_id !== item.variant_id);
                      } else {
                        item.quantity -= 1;
                      }
                      renderActiveStaffBody();
                    },
                  },
                }),
                el("span", { className: "qty-stepper__val tabular", text: item.quantity }),
                el("button", {
                  className: "qty-stepper__btn",
                  text: "+",
                  attrs: { type: "button", disabled: item.quantity >= item.max_stock },
                  on: {
                    click: () => {
                      if (item.quantity < item.max_stock) {
                        item.quantity += 1;
                        renderActiveStaffBody();
                      }
                    },
                  },
                }),
              ]),
              el("span", {
                className: "tabular",
                text: formatUAH(item.unit_price * item.quantity),
              }),
            ]),
          ]),
        ),
      )
    : el("p", { className: "inline-note", text: "Товари ще не додані до чека." });

  sections.push(
    el("section", { className: "section-block" }, [
      el("div", { className: "section-block__head" }, [
        el("h3", { className: "section-block__title", text: "3. Позиції чека (SKU)" }),
        el("span", { className: "micro-label tabular", text: `Сума: ${formatUAH(posSubtotal)}` }),
      ]),
      el("input", {
        className: "input",
        attrs: {
          type: "search",
          placeholder: "Фільтр каталогу за SKU або назвою...",
          value: adm.posSkuFilter,
        },
        on: {
          input: (e) => {
            adm.posSkuFilter = e.target.value;
            // Filter options without losing focus on filter input:
            const nextQ = adm.posSkuFilter.trim().toLowerCase();
            const matches = catalogVariants.filter(({ product, variant }) => {
              if (!nextQ) return true;
              return (
                String(variant.sku).toLowerCase().includes(nextQ) ||
                String(product.name).toLowerCase().includes(nextQ) ||
                String(variant.size).toLowerCase().includes(nextQ)
              );
            });
            skuSelect.replaceChildren(
              ...matches.map(({ product, variant }) => {
                const avail = getVariantStockForPos(variant);
                return el("option", {
                  text: `${variant.sku} · ${product.name} (${variant.size}, ${variant.color}) · ${formatUAH(variant.price)} · ${stockLabel}: ${avail}`,
                  attrs: { value: variant.id, disabled: avail <= 0 },
                });
              }),
            );
          },
        },
      }),
      el("div", { className: "pos-sku-picker-row" }, [skuSelect, qtyInput, addSkuBtn]),
      posItemsList,
    ]),
  );

  // 4. Payment Method, Promo, Manager Note & Submit
  const paySwitch = el("div", { className: "fulfillment-switch" }, [
    el("button", {
      className:
        adm.posPaymentMethod === "pos_terminal"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Термінал у магазині (Оплачено)",
      attrs: { type: "button" },
      on: {
        click: () => {
          adm.posPaymentMethod = "pos_terminal";
          renderActiveStaffBody();
        },
      },
    }),
    el("button", {
      className:
        adm.posPaymentMethod === "cod"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Післяплата (COD)",
      attrs: { type: "button" },
      on: {
        click: () => {
          adm.posPaymentMethod = "cod";
          renderActiveStaffBody();
        },
      },
    }),
  ]);

  sections.push(
    el("section", { className: "section-block" }, [
      el("div", { className: "section-block__head" }, [
        el("h3", { className: "section-block__title", text: "4. Оплата та примітка" }),
      ]),
      paySwitch,
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Промокод (необов'язково)" }),
          el("input", {
            className: "input",
            attrs: { type: "text", placeholder: "CORPUS10", value: adm.posPromoCode },
            on: { input: (e) => { adm.posPromoCode = e.target.value; } },
          }),
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Примітка менеджера" }),
          el("input", {
            className: "input",
            attrs: {
              type: "text",
              placeholder: "Примірка в залі / термінова видача...",
              value: adm.posManagerNote,
            },
            on: { input: (e) => { adm.posManagerNote = e.target.value; } },
          }),
        ]),
      ]),
      adm.posError ? el("div", { className: "bank-error", text: adm.posError }) : null,
      el("button", {
        className: "btn btn--primary btn--full",
        text: adm.posBusy
          ? "Оформлення..."
          : `Оформити замовлення · ${formatUAH(posSubtotal)}`,
        attrs: { type: "button", disabled: adm.posBusy || !adm.posItems.length },
        on: { click: handlePosSubmit },
      }),
    ]),
  );

  container.replaceChildren(...sections);
}

/* ==========================================================================
   SUB-TAB 2 · ЗАМОВЛЕННЯ МАГАЗИНУ (MANAGER OWN STORE / ADMIN ALL)
   ========================================================================== */

async function handleAdminOrderTransition(orderId, { status, mark_paid = false }) {
  try {
    await api.adminUpdateOrderStatus(orderId, { status, mark_paid });
    adm.confirmCancelId = null;
    await actions.refreshAll({ catalog: true, dbStats: isAdminUser() });
    await loadAdminTabData("orders");
    showToast(`Замовлення №${orderId}: ${formatOrderStatus(status)}`);
  } catch (err) {
    showToast(err.message, { type: "error" });
  }
}

function renderAdminOrdersSubtab(container) {
  const statusSelect = el(
    "select",
    {
      className: "select",
      on: {
        change: (e) => {
          adm.filterStatus = e.target.value;
          loadAdminTabData("orders");
        },
      },
    },
    [
      ["", "Усі статуси"],
      ["pending", "Очікує оплати"],
      ["packing", "В обробці"],
      ["paid", "Оплачено"],
      ["shipped", "Відправлено"],
      ["delivered", "Видано / Доставлено"],
      ["cancelled", "Скасовано"],
      ["refunded", "Повернено"],
      ["expired", "Прострочено"],
    ].map(([val, lbl]) =>
      el("option", { text: lbl, attrs: { value: val, selected: adm.filterStatus === val } }),
    ),
  );

  const channelSelect = el(
    "select",
    {
      className: "select",
      on: {
        change: (e) => {
          adm.filterChannel = e.target.value;
          loadAdminTabData("orders");
        },
      },
    },
    [
      ["", "Усі канали"],
      ["web", "WEB"],
      ["pos", "POS"],
      ["phone", "PHONE"],
    ].map(([val, lbl]) =>
      el("option", { text: lbl, attrs: { value: val, selected: adm.filterChannel === val } }),
    ),
  );

  const filterControls = [statusSelect, channelSelect];
  if (isAdminUser()) {
    const locSelect = el(
      "select",
      {
        className: "select",
        on: {
          change: (e) => {
            adm.filterLocationId = e.target.value;
            loadAdminTabData("orders");
          },
        },
      },
      [
        el("option", { text: "Усі локації", attrs: { value: "" } }),
        ...state.locations.map((loc) =>
          el("option", {
            text: `${loc.code} · ${loc.name}`,
            attrs: {
              value: loc.id,
              selected: String(adm.filterLocationId) === String(loc.id),
            },
          }),
        ),
      ],
    );
    filterControls.push(locSelect);
  }

  const filterBar = el("div", { className: "staff-filter-bar" }, filterControls);

  if (adm.ordersLoading) {
    container.replaceChildren(
      filterBar,
      el("div", { className: "empty-state" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("p", { text: "Завантаження замовлень..." }),
      ]),
    );
    return;
  }

  const orders = state.adminOrders || [];
  if (!orders.length) {
    container.replaceChildren(
      filterBar,
      el("div", { className: "empty-state" }, [
        el("p", { text: "Замовлень за вибраними фільтрами не знайдено." }),
      ]),
    );
    return;
  }

  const cards = orders.map((order) => buildAdminOrderCard(order));
  container.replaceChildren(filterBar, ...cards);
}

function buildAdminOrderCard(order) {
  const statusInfo = ORDER_STATUS_META[order.status] || {
    label: formatOrderStatus(order.status),
    cls: "status-badge",
  };
  const channel = String(order.channel || "web").toUpperCase();
  const isPaid =
    order.status === "paid" || order.payment?.status === "succeeded";

  const head = el("div", { className: "order-card__head" }, [
    el("div", {}, [
      el("div", { className: "order-card__title-row" }, [
        el("span", { className: "section-block__title", text: `Замовлення №${order.id}` }),
        el("span", { className: `channel-badge channel-badge--${channel.toLowerCase()}`, text: channel }),
      ]),
      el("div", { className: "inline-note", text: formatDateTime(order.created_at) }),
    ]),
    el("span", { className: statusInfo.cls, text: statusInfo.label }),
  ]);

  const customerName =
    order.customer_name ||
    composeFullName(order.recipient_last_name, order.recipient_first_name, order.recipient_middle_name) ||
    order.customer?.full_name ||
    order.customer_email ||
    "Клієнт";
  const customerPhone = order.customer_phone || order.recipient_phone || order.customer?.phone || "";
  const creatorName = order.created_by_name || order.manager_name || "";

  const metaRows = [
    el("div", {
      text: `Клієнт: ${customerName}${customerPhone ? ` · ${customerPhone}` : ""}`,
    }),
  ];

  if (creatorName) {
    metaRows.push(el("div", { text: `Менеджер: ${creatorName}` }));
  }
  if (order.manager_note) {
    metaRows.push(el("div", { text: `Примітка: ${order.manager_note}` }));
  }
  if (order.shipment) {
    const s = order.shipment;
    const isPickup = s.fulfillment_type === "pickup";
    metaRows.push(
      el("div", {
        text: isPickup
          ? `Самовивіз · ${s.source_location_name || ""}`
          : `Доставка (${formatCarrierLabel(s.carrier)}) · ${s.source_location_name || ""} → ${s.city_and_branch || ""}`,
      }),
    );
    if (s.tracking_number) {
      metaRows.push(
        el("div", {}, [
          isPickup ? "Код самовивозу: " : "ТТН: ",
          el("span", { className: "order-code tabular", text: s.tracking_number }),
        ]),
      );
    }
  }
  if (order.payment) {
    metaRows.push(
      el("div", {
        text: `Оплата: ${formatPaymentProvider(order.payment.provider)} · статус: ${formatPaymentStatus(order.payment.status)}`,
      }),
    );
  }
  if (Array.isArray(order.receipts) && order.receipts.length) {
    for (const rcpt of order.receipts) {
      metaRows.push(
        el("div", {}, [
          rcpt.receipt_type === "return" ? "ПРРО Повернення: " : "ПРРО Чек: ",
          el("span", { className: "order-code tabular", text: rcpt.fiscal_code }),
        ]),
      );
    }
  }

  const lines = el(
    "div",
    { className: "order-lines" },
    (order.items || []).map((item) =>
      el("div", { className: "order-line" }, [
        el("span", {
          text: `${item.product_name} (${item.size_and_color || item.sku || ""}) × ${item.quantity}`,
        }),
        el("span", { className: "tabular", text: formatUAH(item.line_total) }),
      ]),
    ),
  );

  const totalBar = el("div", { className: "totals-row totals-row--grand" }, [
    el("span", { text: order.promo_code ? `Разом (${order.promo_code})` : "Разом" }),
    el("span", { className: "tabular", text: formatUAH(order.total) }),
  ]);

  const cardChildren = [
    head,
    lines,
    el("div", { className: "order-meta-grid" }, metaRows),
    totalBar,
  ];

  // Action buttons for active orders
  const isTerminal = ["delivered", "cancelled", "refunded", "expired"].includes(order.status);
  if (!isTerminal) {
    const btns = [];

    if (order.status === "paid") {
      btns.push(
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "У пакування",
          attrs: { type: "button" },
          on: {
            click: () => handleAdminOrderTransition(order.id, { status: "packing", mark_paid: false }),
          },
        }),
      );
    }

    if (["packing", "paid"].includes(order.status) || (order.status === "pending" && isPaid)) {
      btns.push(
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "Відправлено",
          attrs: { type: "button" },
          on: {
            click: () => handleAdminOrderTransition(order.id, { status: "shipped", mark_paid: false }),
          },
        }),
      );
    }

    if (
      ["packing", "paid", "shipped"].includes(order.status) ||
      (order.status === "pending" && isPaid)
    ) {
      btns.push(
        el("button", {
          className: "btn btn--primary btn--sm",
          text: "Видано / Доставлено",
          attrs: { type: "button" },
          on: {
            click: () =>
              handleAdminOrderTransition(order.id, { status: "delivered", mark_paid: false }),
          },
        }),
      );
    }

    if (!isPaid && ["pending", "packing", "shipped"].includes(order.status)) {
      btns.push(
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "Підтвердити оплату COD + Чек ПРРО",
          attrs: { type: "button" },
          on: {
            click: () =>
              handleAdminOrderTransition(order.id, {
                status: order.status === "shipped" ? "delivered" : "packing",
                mark_paid: true,
              }),
          },
        }),
      );
    }

    if (adm.confirmCancelId === order.id) {
      btns.push(
        el("button", {
          className: "btn btn--danger btn--sm",
          text: "Підтвердити скасування?",
          attrs: { type: "button" },
          on: {
            click: () =>
              handleAdminOrderTransition(order.id, { status: "cancelled", mark_paid: false }),
          },
        }),
        el("button", {
          className: "btn btn--subtle btn--sm",
          text: "Ні",
          attrs: { type: "button" },
          on: {
            click: () => {
              adm.confirmCancelId = null;
              renderActiveStaffBody();
            },
          },
        }),
      );
    } else {
      btns.push(
        el("button", {
          className: "btn btn--danger btn--sm",
          text: "Скасувати",
          attrs: { type: "button" },
          on: {
            click: () => {
              adm.confirmCancelId = order.id;
              renderActiveStaffBody();
            },
          },
        }),
      );
    }

    cardChildren.push(el("div", { className: "order-actions" }, btns));
  }

  const orderIdNum = Number(order.id);
  const isHistoryOpen = adm.expandedHistoryIds.has(orderIdNum);
  const isHistoryLoading = adm.orderHistoryLoadingIds.has(orderIdNum);
  const historyToggleBtn = el("button", {
    className: "btn btn--subtle btn--sm",
    text: isHistoryOpen ? "Сховати історію" : "Історія",
    attrs: { type: "button", "aria-expanded": String(isHistoryOpen) },
    on: {
      click: async () => {
        if (adm.expandedHistoryIds.has(orderIdNum)) {
          adm.expandedHistoryIds.delete(orderIdNum);
          renderActiveStaffBody();
          return;
        }
        adm.expandedHistoryIds.add(orderIdNum);
        if (!adm.orderHistoryById[orderIdNum]) {
          adm.orderHistoryLoadingIds.add(orderIdNum);
          renderActiveStaffBody();
          try {
            const res = await api.adminGetOrderHistory(orderIdNum);
            adm.orderHistoryById[orderIdNum] = res?.history || [];
          } catch (err) {
            showToast(err.message || "Не вдалося завантажити історію статусів", { type: "error" });
            adm.expandedHistoryIds.delete(orderIdNum);
          } finally {
            adm.orderHistoryLoadingIds.delete(orderIdNum);
          }
        }
        renderActiveStaffBody();
      },
    },
  });

  cardChildren.push(el("div", { className: "order-actions" }, [historyToggleBtn]));

  if (isHistoryOpen) {
    if (isHistoryLoading) {
      cardChildren.push(
        el("div", { className: "inline-note", text: "Завантаження історії переходів..." }),
      );
    } else {
      const hist = adm.orderHistoryById[orderIdNum] || [];
      cardChildren.push(
        el(
          "div",
          { className: "track-history-list" },
          hist.length
            ? hist.map((h) => {
                const transition = h.from_status
                  ? `${formatOrderStatus(h.from_status)} → ${formatOrderStatus(h.to_status)}`
                  : formatOrderStatus(h.to_status);
                const actorPart = h.changed_by_email || h.changed_by_role || "система";
                return el("div", { className: "track-history-row" }, [
                  el("span", {
                    text: `${transition} · ${actorPart}${h.note ? ` · ${h.note}` : ""}`,
                  }),
                  el("span", { className: "tabular", text: formatDateTime(h.created_at) }),
                ]);
              })
            : [el("div", { className: "inline-note", text: "Переходів статусів ще не зафіксовано." })],
        ),
      );
    }
  }

  return el("article", { className: "order-card" }, cardChildren);
}

/* ==========================================================================
   SUB-TAB 3 · СКЛАД І ПОСТАВКИ (RBAC: Manager Own Store / Admin Full + DB)
   ========================================================================== */

function renderStaffSupplySubtab(container) {
  const catalogVariants = getAllCatalogVariants();
  const suppliers = state.supply.suppliers || [];
  const stores = getStoreLocations();
  const managerStoreId = isManagerUser() ? Number(state.user?.location_id || 0) : null;
  const sections = [];

  // 1. Purchase Orders (Admin ONLY)
  if (isAdminUser()) {
    // Merge published catalog variants + Studio all_variants (incl. draft/in_review SKUs)
    const poVariantMap = new Map();
    for (const { product, variant } of catalogVariants) {
      poVariantMap.set(Number(variant.id), {
        id: Number(variant.id),
        sku: variant.sku,
        product_name: product.name,
        size: variant.size,
        product_status: product.status || "published",
        warehouse_qty: Number(variant.warehouse_available_qty ?? 0),
      });
    }
    const studioStockByVar = new Map();
    for (const sp of state.studio.products || []) {
      for (const sv of sp.variants || []) {
        studioStockByVar.set(Number(sv.id), Number(sv.warehouse_available_qty ?? 0));
      }
    }
    for (const sv of state.studio.all_variants || []) {
      const vid = Number(sv.id);
      if (!poVariantMap.has(vid)) {
        poVariantMap.set(vid, {
          id: vid,
          sku: sv.sku,
          product_name: sv.product_name,
          size: sv.size,
          product_status: sv.product_status || "draft",
          warehouse_qty: studioStockByVar.get(vid) ?? 0,
        });
      }
    }
    const poVariants = Array.from(poVariantMap.values());

    const supplierSelect = el(
      "select",
      { className: "select" },
      suppliers.map((s) =>
        el("option", {
          text: `${s.country} · ${s.name}`,
          attrs: { value: s.id },
        }),
      ),
    );
    const poVariantSelect = el(
      "select",
      { className: "select" },
      poVariants.map((v) => {
        const statusTag =
          v.product_status && v.product_status !== "published"
            ? ` [${v.product_status.toUpperCase()}]`
            : "";
        return el("option", {
          text: `${v.sku} · ${v.product_name} (${v.size})${statusTag} · Хаб: ${v.warehouse_qty}`,
          attrs: { value: v.id },
        });
      }),
    );
    const poQtyInput = el("input", {
      className: "input tabular",
      attrs: { type: "number", min: 1, max: 500, value: 10, required: true },
    });
    const poCostInput = el("input", {
      className: "input tabular",
      attrs: { type: "number", min: 1, step: "0.5", value: "55.00", required: true },
    });
    const poBtn = el("button", {
      className: "btn btn--primary btn--sm form-full",
      text: "Прийняти партію на Київ-Хаб",
      attrs: { type: "submit" },
    });

    const poForm = el(
      "form",
      {
        className: "form-grid",
        on: {
          submit: async (evt) => {
            evt.preventDefault();
            poBtn.disabled = true;
            try {
              const res = await api.createPurchaseOrder({
                supplier_id: Number(supplierSelect.value),
                variant_id: Number(poVariantSelect.value),
                quantity: Number(poQtyInput.value),
                unit_cost_usd: Number(poCostInput.value),
              });
              if (res.supply) state.supply = res.supply;
              await actions.refreshAll({ catalog: true, cart: true, dbStats: true });
              renderActiveStaffBody();
              showToast(
                `PO #${res.purchase_order?.purchase_order_id}: +${res.purchase_order?.quantity} шт. (${res.purchase_order?.sku})`,
              );
            } catch (err) {
              showToast(err.message, { type: "error" });
              poBtn.disabled = false;
            }
          },
        },
      },
      [
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Постачальник" }),
          supplierSelect,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "SKU-варіант" }),
          poVariantSelect,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Кількість (шт.)" }),
          poQtyInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Закупівля (USD/шт.)" }),
          poCostInput,
        ]),
        poBtn,
      ],
    );

    const poLog = el(
      "div",
      { className: "ops-log" },
      (state.supply.purchase_orders || []).slice(0, 5).map((po) =>
        el("div", { className: "ops-log__row" }, [
          el("span", { text: `PO #${po.id} · ${po.country} → ${po.destination_name}` }),
          el("span", { className: "tabular", text: `$${po.total_cost_usd}` }),
        ]),
      ),
    );

    sections.push(
      el("section", { className: "section-block" }, [
        el("div", { className: "section-block__head" }, [
          el("h3", {
            className: "section-block__title",
            text: "Поставка: Китай / Бангладеш → Київ-Хаб",
          }),
        ]),
        poForm,
        poLog,
      ]),
    );
  }

  // 2. Stock Transfers (Manager: locked to own store | Admin: all 4 stores)
  const storeLocked = Boolean(managerStoreId);
  const storeSelect = el(
    "select",
    {
      className: "select",
      attrs: { disabled: storeLocked },
    },
    stores.map((store) =>
      el("option", {
        text: `${store.name} (${store.city})`,
        attrs: {
          value: store.id,
          selected: managerStoreId ? Number(store.id) === managerStoreId : false,
        },
      }),
    ),
  );
  const trVariantSelect = el(
    "select",
    { className: "select" },
    catalogVariants.map(({ product, variant }) =>
      el("option", {
        text: `${variant.sku} · ${product.name} (${variant.size}) · Хаб: ${variant.warehouse_available_qty}`,
        attrs: { value: variant.id },
      }),
    ),
  );
  const trQtyInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 1, max: 100, value: 2, required: true },
  });
  const trBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: storeLocked ? "Замовити переміщення в мій магазин" : "Перемістити в магазин",
    attrs: { type: "submit" },
  });

  const trForm = el(
    "form",
    {
      className: "form-grid",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          trBtn.disabled = true;
          try {
            const targetLocationId = managerStoreId || Number(storeSelect.value);
            const res = await api.createStockTransfer({
              to_location_id: targetLocationId,
              variant_id: Number(trVariantSelect.value),
              quantity: Number(trQtyInput.value),
            });
            if (res.supply) state.supply = res.supply;
            await actions.refreshAll({ catalog: true, cart: true, dbStats: isAdminUser() });
            renderActiveStaffBody();
            showToast(
              `Переміщено ${res.transfer?.quantity} шт. (${res.transfer?.sku}) → ${res.transfer?.to_location}`,
            );
          } catch (err) {
            showToast(err.message, { type: "error" });
            trBtn.disabled = false;
          }
        },
      },
    },
    [
      el("label", { className: "field form-full" }, [
        el("span", {
          className: "field__label",
          text: storeLocked ? "Ваш магазин (закріплено)" : "Фізичний магазин",
        }),
        storeSelect,
      ]),
      el("label", { className: "field form-full" }, [
        el("span", { className: "field__label", text: "SKU зі складу Київ-Хаб" }),
        trVariantSelect,
      ]),
      el("label", { className: "field form-full" }, [
        el("span", { className: "field__label", text: "Кількість (шт.)" }),
        trQtyInput,
      ]),
      trBtn,
    ],
  );

  const visibleTransfers = managerStoreId
    ? (state.supply.transfers || []).filter(
        (tr) => !tr.to_location_id || Number(tr.to_location_id) === managerStoreId,
      )
    : state.supply.transfers || [];

  const trLog = el(
    "div",
    { className: "ops-log" },
    visibleTransfers.slice(0, 6).map((tr) =>
      el("div", { className: "ops-log__row" }, [
        el("span", { text: `${tr.sku} → ${tr.to_name}` }),
        el("span", { className: "tabular", text: `+${tr.quantity} шт.` }),
      ]),
    ),
  );

  sections.push(
    el("section", { className: "section-block" }, [
      el("div", { className: "section-block__head" }, [
        el("h3", {
          className: "section-block__title",
          text: "Переміщення: Київ-Хаб → Магазини",
        }),
      ]),
      trForm,
      trLog,
    ]),
  );

  // 3. Admin ONLY: Safe Restock & Live Dynamic PostgreSQL Monitor
  if (isAdminUser()) {
    const restockBtn = el("button", {
      className: "btn btn--outline btn--full btn--sm",
      text: "Скинути стартові залишки (Склад + 4 бутики)",
      attrs: { type: "button" },
      on: {
        click: async () => {
          restockBtn.disabled = true;
          try {
            await api.restockDemo();
            await actions.refreshAll({ catalog: true, cart: true, supply: true, dbStats: true });
            renderActiveStaffBody();
            showToast("Стартові залишки по 5 локаціях відновлено");
          } catch (err) {
            showToast(err.message, { type: "error" });
            restockBtn.disabled = false;
          }
        },
      },
    });
    sections.push(el("section", { className: "section-block" }, [restockBtn]));

    const stats = state.dbStats;
    const tableEntries = stats && stats.tables ? Object.entries(stats.tables) : [];
    const totalTables = Number(stats?.total_tables || tableEntries.length || 0);
    const activeTables = tableEntries.length;
    const dbStatsTitle = stats
      ? `PostgreSQL · ${activeTables}/${totalTables} таблиць`
      : "PostgreSQL · завантаження таблиць...";

    const statsGrid = el(
      "div",
      { className: "db-stats-grid" },
      tableEntries.map(([tableName, rowCount]) =>
        el("div", { className: "db-stat-cell" }, [
          el("span", { className: "db-stat-cell__name", text: tableName }),
          el("span", { className: "db-stat-cell__count tabular", text: rowCount }),
        ]),
      ),
    );

    const outboxRows = (stats?.recent_outbox || []).slice(0, 5).map((evt) =>
      el("div", { className: "ops-log__row" }, [
        el("span", { text: `${evt.event_type} (${evt.aggregate_type} #${evt.aggregate_id})` }),
        el("span", { className: "micro-label", text: evt.status }),
      ]),
    );

    sections.push(
      el("section", { className: "section-block" }, [
        el("div", { className: "section-block__head" }, [
          el("h3", {
            className: "section-block__title tabular",
            text: dbStatsTitle,
          }),
          el("button", {
            className: "text-link",
            text: "Оновити",
            attrs: { type: "button" },
            on: {
              click: async () => {
                await actions.refreshAll({ dbStats: true, supply: true });
                renderActiveStaffBody();
                showToast("Стан таблиць PostgreSQL оновлено");
              },
            },
          }),
        ]),
        statsGrid,
        outboxRows.length ? el("div", { className: "ops-log" }, outboxRows) : null,
      ]),
    );
  }

  container.replaceChildren(...sections);
}

/* ==========================================================================
   SUB-TAB 4 · КОРИСТУВАЧІ ТА РОЛІ (ADMIN ONLY)
   ========================================================================== */

function renderAdminUsersSubtab(container) {
  const stores = getStoreLocations();

  const searchInput = el("input", {
    className: "input",
    attrs: {
      type: "search",
      placeholder: "Фільтр користувачів за іменем, email або роллю...",
      value: adm.userSearch,
    },
    on: {
      input: (e) => {
        adm.userSearch = e.target.value;
        renderUserRowsList();
      },
    },
  });

  const listWrap = el("div", {
    className: "admin-users-list",
    attrs: { id: "admin-users-list-slot" },
  });

  function renderUserRowsList() {
    if (adm.usersLoading) {
      listWrap.replaceChildren(
        el("div", { className: "empty-state" }, [
          el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
          el("p", { text: "Завантаження користувачів..." }),
        ]),
      );
      return;
    }

    const q = adm.userSearch.trim().toLowerCase();
    const filtered = (state.adminUsers || []).filter((u) => {
      if (!q) return true;
      const hay = [
        u.full_name,
        u.last_name,
        u.first_name,
        u.email,
        u.phone,
        u.role,
        u.location_name,
        u.customer_tier,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });

    if (!filtered.length) {
      listWrap.replaceChildren(
        el("div", { className: "empty-state" }, [
          el("p", { text: "Користувачів не знайдено." }),
        ]),
      );
      return;
    }

    listWrap.replaceChildren(...filtered.map((u) => buildAdminUserCard(u, stores)));
  }

  container.replaceChildren(
    el("div", { className: "section-block__head" }, [
      el("h3", {
        className: "section-block__title",
        text: `Користувачі та ролі (${(state.adminUsers || []).length})`,
      }),
      el("button", {
        className: "text-link",
        text: "Оновити",
        attrs: { type: "button" },
        on: { click: () => loadAdminTabData("users") },
      }),
    ]),
    searchInput,
    listWrap,
  );

  renderUserRowsList();
}

function buildAdminUserCard(user, stores) {
  let draftRole = user.role || "customer";
  let draftLocationId = user.location_id ? Number(user.location_id) : null;
  let draftTier = user.customer_tier || "standard";
  let draftActive = user.is_active !== false;

  const displayName =
    composeFullName(user.last_name, user.first_name, user.middle_name) ||
    user.full_name ||
    user.email;

  const badges = [];
  if (user.role === "admin") {
    badges.push(el("span", { className: "role-badge role-badge--admin", text: "ADMIN" }));
  } else if (user.role === "manager") {
    const locName = user.location_name || user.location_code || "Магазин";
    badges.push(
      el("span", {
        className: "role-badge role-badge--manager",
        text: `MANAGER · ${locName}`,
      }),
    );
  } else if (user.role === "merchandiser") {
    badges.push(
      el("span", {
        className: "role-badge role-badge--merchandiser",
        text: "MERCHANDISER · СТУДІЯ",
      }),
    );
  } else {
    badges.push(el("span", { className: "role-badge", text: "CUSTOMER" }));
  }

  if (user.customer_tier === "vip") {
    badges.push(el("span", { className: "role-badge role-badge--vip", text: "VIP" }));
  }
  if (user.is_active === false) {
    badges.push(el("span", { className: "role-badge role-badge--blocked", text: "БЛОК" }));
  }

  const storeSelect = el(
    "select",
    {
      className: "select",
      attrs: { disabled: draftRole !== "manager" },
      on: {
        change: (e) => {
          draftLocationId = e.target.value ? Number(e.target.value) : null;
        },
      },
    },
    [
      el("option", { text: "— Без закріплення —", attrs: { value: "" } }),
      ...stores.map((s) =>
        el("option", {
          text: `${s.code} · ${s.city}`,
          attrs: { value: s.id, selected: Number(draftLocationId) === Number(s.id) },
        }),
      ),
    ],
  );

  const roleSelect = el(
    "select",
    {
      className: "select",
      on: {
        change: (e) => {
          draftRole = e.target.value;
          storeSelect.disabled = draftRole !== "manager";
          if (draftRole !== "manager") {
            draftLocationId = null;
            storeSelect.value = "";
          } else if (!draftLocationId && stores[0]) {
            draftLocationId = Number(stores[0].id);
            storeSelect.value = String(stores[0].id);
          }
        },
      },
    },
    [
      ["customer", "Покупець (Customer)"],
      ["manager", "Менеджер (Магазин)"],
      ["merchandiser", "Мерчандайзер (Студія)"],
      ["admin", "Адміністратор (Admin)"],
    ].map(([val, lbl]) =>
      el("option", { text: lbl, attrs: { value: val, selected: draftRole === val } }),
    ),
  );

  const tierSelect = el(
    "select",
    {
      className: "select",
      on: {
        change: (e) => {
          draftTier = e.target.value;
        },
      },
    },
    [
      ["standard", "Standard"],
      ["vip", "VIP"],
    ].map(([val, lbl]) =>
      el("option", { text: lbl, attrs: { value: val, selected: draftTier === val } }),
    ),
  );

  const activeBtn = el("button", {
    className: draftActive ? "btn btn--subtle btn--sm" : "btn btn--danger btn--sm",
    text: draftActive ? "Активний" : "Заблокований",
    attrs: { type: "button" },
    on: {
      click: () => {
        draftActive = !draftActive;
        activeBtn.textContent = draftActive ? "Активний" : "Заблокований";
        activeBtn.className = draftActive ? "btn btn--subtle btn--sm" : "btn btn--danger btn--sm";
      },
    },
  });

  const saveBtn = el("button", {
    className: "btn btn--primary btn--sm",
    text: "Зберегти",
    attrs: { type: "button" },
    on: {
      click: async () => {
        saveBtn.disabled = true;
        try {
          await api.adminUpdateUser(user.id, {
            role: draftRole,
            location_id: draftRole === "manager" ? draftLocationId : null,
            customer_tier: draftTier,
            is_active: draftActive,
          });
          showToast(`Права користувача ${user.email} оновлено`);
          await loadAdminTabData("users");
        } catch (err) {
          showToast(err.message, { type: "error" });
          saveBtn.disabled = false;
        }
      },
    },
  });

  return el("article", { className: "admin-user-card" }, [
    el("div", { className: "admin-user-card__head" }, [
      el("div", {}, [
        el("div", { className: "stock-matrix__name", text: displayName }),
        el("div", {
          className: "inline-note",
          text: [user.email, user.phone].filter(Boolean).join(" · "),
        }),
      ]),
      el("div", { className: "admin-user-card__badges" }, badges),
    ]),
    el("div", { className: "admin-user-card__controls" }, [
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Роль" }),
        roleSelect,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Магазин (для Manager)" }),
        storeSelect,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Рівень" }),
        tierSelect,
      ]),
    ]),
    el("div", { className: "order-actions" }, [activeBtn, saveBtn]),
  ]);
}

/* ==========================================================================
   SUB-TAB 5 · АНАЛІТИКА ПРОДАЖІВ І LOW-STOCK ALERTS (MANAGER + ADMIN)
   ========================================================================== */

function renderAdminAnalyticsSubtab(container) {
  const headerControls = [];
  if (isAdminUser()) {
    headerControls.push(
      el(
        "select",
        {
          className: "select analytics-scope-select",
          on: {
            change: (e) => {
              adm.analyticsLocationId = e.target.value;
              loadAdminTabData("analytics");
            },
          },
        },
        [
          el("option", { text: "Усі локації мережі", attrs: { value: "" } }),
          ...state.locations.map((loc) =>
            el("option", {
              text: `${loc.code} · ${loc.name}`,
              attrs: {
                value: String(loc.id),
                selected: String(adm.analyticsLocationId) === String(loc.id),
              },
            }),
          ),
        ],
      ),
    );
  }
  headerControls.push(
    el("button", {
      className: "text-link",
      text: "Оновити",
      attrs: { type: "button" },
      on: { click: () => loadAdminTabData("analytics") },
    }),
  );

  const headBar = el("div", { className: "section-block__head analytics-head" }, [
    el("div", {}, [
      el("h3", { className: "section-block__title", text: "Аналітика продажів" }),
      el("div", {
        className: "inline-note",
        text: isManagerUser()
          ? `Зріз вашого простору: ${state.user?.location_name || state.user?.location_code || "Магазин"}`
          : "GMV, середній чек, канали, локації та критичні залишки",
      }),
    ]),
    el("div", { className: "analytics-head__controls" }, headerControls),
  ]);

  if (adm.analyticsLoading) {
    container.replaceChildren(
      headBar,
      el("div", { className: "empty-state" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("p", { text: "Обчислення аналітики..." }),
      ]),
    );
    return;
  }

  const data = state.adminAnalytics;
  if (!data || !data.kpi) {
    container.replaceChildren(
      headBar,
      el("div", { className: "empty-state" }, [
        el("p", { text: "Дані аналітики ще не завантажені." }),
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "Завантажити",
          attrs: { type: "button" },
          on: { click: () => loadAdminTabData("analytics") },
        }),
      ]),
    );
    return;
  }

  const kpi = data.kpi;
  const kpiGrid = el("div", { className: "kpi-grid" }, [
    el("div", { className: "kpi-card" }, [
      el("span", { className: "micro-label", text: "GMV (Оплачено)" }),
      el("div", { className: "kpi-card__val tabular", text: formatUAH(kpi.gmv_paid || 0) }),
      el("span", {
        className: "inline-note tabular",
        text: `Усього замовлень: ${kpi.orders_total || 0}`,
      }),
    ]),
    el("div", { className: "kpi-card" }, [
      el("span", { className: "micro-label", text: "Середній чек (AOV)" }),
      el("div", { className: "kpi-card__val tabular", text: formatUAH(kpi.aov || 0) }),
      el("span", { className: "inline-note", text: "По оплачених замовленнях" }),
    ]),
    el("div", { className: "kpi-card" }, [
      el("span", { className: "micro-label", text: "Оплачено" }),
      el("div", {
        className: "kpi-card__val tabular",
        text: `${kpi.orders_paid || 0} / ${kpi.orders_total || 0}`,
      }),
      el("span", { className: "inline-note", text: "Paid · Packing · Shipped · Delivered" }),
    ]),
    el("div", { className: "kpi-card" }, [
      el("span", { className: "micro-label", text: "Повернень %" }),
      el("div", {
        className:
          Number(kpi.refund_rate_pct || 0) > 10
            ? "kpi-card__val kpi-card__val--warn tabular"
            : "kpi-card__val tabular",
        text: `${Number(kpi.refund_rate_pct || 0).toFixed(1)}%`,
      }),
      el("span", {
        className: "inline-note tabular",
        text: `Повернень: ${kpi.orders_refunded || 0}`,
      }),
    ]),
  ]);

  // Channels breakdown (web / pos / phone)
  const channels = Array.isArray(data.by_channel) ? data.by_channel : [];
  const channelSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h4", { className: "section-block__title", text: "Канали продажів" }),
    ]),
    channels.length
      ? el(
          "div",
          { className: "ops-log" },
          channels.map((ch) => {
            const key = String(ch.channel || "web").toLowerCase();
            return el("div", { className: "ops-log__row" }, [
              el("div", { className: "analytics-row__left" }, [
                el("span", {
                  className: `channel-badge channel-badge--${key}`,
                  text: key.toUpperCase(),
                }),
                el("span", { className: "tabular", text: `${ch.orders} зам.` }),
              ]),
              el("span", { className: "order-code tabular", text: formatUAH(ch.revenue || 0) }),
            ]);
          }),
        )
      : el("p", { className: "inline-note", text: "Продажів по каналах ще немає." }),
  ]);

  // Locations breakdown
  const locations = Array.isArray(data.by_location) ? data.by_location : [];
  const locSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h4", { className: "section-block__title", text: "Локації (Склад і простори)" }),
    ]),
    locations.length
      ? el(
          "div",
          { className: "ops-log" },
          locations.map((loc) =>
            el("div", { className: "ops-log__row" }, [
              el("span", { text: `${loc.code} · ${loc.name} (${loc.orders} зам.)` }),
              el("span", { className: "order-code tabular", text: formatUAH(loc.revenue || 0) }),
            ]),
          ),
        )
      : el("p", { className: "inline-note", text: "Дані по локаціях відсутні." }),
  ]);

  // Top-5 Products
  const topProducts = Array.isArray(data.top_products) ? data.top_products : [];
  const topSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h4", { className: "section-block__title", text: "Топ-5 моделей" }),
    ]),
    topProducts.length
      ? el(
          "div",
          { className: "ops-log" },
          topProducts.map((prod, idx) =>
            el("div", { className: "ops-log__row" }, [
              el("span", {
                text: `${String(idx + 1).padStart(2, "0")}. ${prod.name} · ${prod.units_sold} шт.`,
              }),
              el("span", { className: "order-code tabular", text: formatUAH(prod.revenue || 0) }),
            ]),
          ),
        )
      : el("p", { className: "inline-note", text: "Оплачених продажів моделей ще немає." }),
  ]);

  // Low-Stock Alerts (<= 3 шт.)
  const lowAlerts = Array.isArray(data.low_stock_alerts) ? data.low_stock_alerts : [];
  const lowStockSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h4", {
        className: "section-block__title",
        text: `Low-Stock Alerts (<= 3 шт. · ${lowAlerts.length})`,
      }),
    ]),
    lowAlerts.length
      ? el(
          "div",
          { className: "ops-log" },
          lowAlerts.map((item) => {
            const avail = Number(item.available_qty || 0);
            const badgeCls =
              avail <= 0
                ? "status-badge status-badge--refunded"
                : "status-badge status-badge--info";
            return el("div", { className: "ops-log__row analytics-lowstock-row" }, [
              el("div", {}, [
                el("div", { className: "stock-matrix__name", text: item.product_name }),
                el("div", {
                  className: "inline-note tabular",
                  text: `${item.sku} (${item.size} · ${item.color}) · ${item.location_name}`,
                }),
              ]),
              el("span", {
                className: `${badgeCls} tabular`,
                text:
                  item.reserved_qty > 0
                    ? `${avail} шт. (резерв ${item.reserved_qty})`
                    : `${avail} шт.`,
              }),
            ]);
          }),
        )
      : el("p", {
          className: "inline-success",
          text: "Критично низьких залишків (<= 3 шт.) немає.",
        }),
  ]);

  container.replaceChildren(
    headBar,
    kpiGrid,
    channelSection,
    locSection,
    topSection,
    lowStockSection,
  );
}

/* ==========================================================================
   SUB-TAB 6 · ПРОМОКОДИ (ADMIN ONLY)
   ========================================================================== */

function renderAdminPromosSubtab(container) {
  const draft = adm.promoDraft;

  const codeInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "ARCHIVE15",
      value: draft.code,
      minlength: 2,
      maxlength: 40,
      required: true,
    },
    on: { input: (e) => { draft.code = e.target.value.toUpperCase(); } },
  });

  const typeSelect = el(
    "select",
    {
      className: "select",
      on: { change: (e) => { draft.discount_type = e.target.value; } },
    },
    [
      el("option", {
        text: "Відсоток (%)",
        attrs: { value: "percent", selected: draft.discount_type === "percent" },
      }),
      el("option", {
        text: "Фіксована (UAH)",
        attrs: { value: "fixed", selected: draft.discount_type === "fixed" },
      }),
    ],
  );

  const valueInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "number",
      min: "0.01",
      step: "0.01",
      value: draft.discount_value,
      required: true,
    },
    on: { input: (e) => { draft.discount_value = e.target.value; } },
  });

  const minTotalInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "number",
      min: "0",
      step: "1",
      value: draft.min_order_total,
    },
    on: { input: (e) => { draft.min_order_total = e.target.value; } },
  });

  const maxUsesInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "number",
      min: "1",
      step: "1",
      placeholder: "Без ліміту",
      value: draft.max_uses,
    },
    on: { input: (e) => { draft.max_uses = e.target.value; } },
  });

  const perUserInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "number",
      min: "1",
      step: "1",
      placeholder: "Без ліміту",
      value: draft.per_user_limit,
    },
    on: { input: (e) => { draft.per_user_limit = e.target.value; } },
  });

  const validUntilInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "datetime-local",
      value: draft.valid_until || defaultPromoValidUntil(),
      required: true,
    },
    on: { input: (e) => { draft.valid_until = e.target.value; } },
  });

  const createBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: adm.promoCreating ? "Створення..." : "+ Створити промокод",
    attrs: { type: "submit", disabled: adm.promoCreating },
  });

  const createForm = el(
    "form",
    {
      className: "studio-form-card",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          const cleanCode = codeInput.value.trim().toUpperCase();
          const discVal = Number(valueInput.value);
          const minTot = Number(minTotalInput.value || 0);
          const validDate = new Date(validUntilInput.value);

          if (cleanCode.length < 2 || !(discVal > 0) || Number.isNaN(validDate.getTime())) {
            showToast("Заповніть код, коректну знижку та дату завершення дії", { type: "error" });
            return;
          }

          const payload = {
            code: cleanCode,
            discount_type: typeSelect.value,
            discount_value: discVal,
            min_order_total: Math.max(0, minTot),
            valid_until: validDate.toISOString(),
            is_active: true,
            max_uses: maxUsesInput.value.trim() ? Number(maxUsesInput.value) : null,
            per_user_limit: perUserInput.value.trim() ? Number(perUserInput.value) : null,
          };

          adm.promoCreating = true;
          renderActiveStaffBody();
          try {
            const res = await api.createAdminPromo(payload);
            adm.promoDraft = {
              code: "",
              discount_type: "percent",
              discount_value: "10",
              min_order_total: "2000",
              max_uses: "",
              per_user_limit: "",
              valid_until: defaultPromoValidUntil(),
            };
            showToast(res?.message || `Промокод «${cleanCode}» створено`);
            await loadAdminTabData("promos");
          } catch (err) {
            showToast(err.message || "Помилка створення промокоду", { type: "error" });
          } finally {
            adm.promoCreating = false;
            renderActiveStaffBody();
          }
        },
      },
    },
    [
      el("div", { className: "section-block__head" }, [
        el("h4", { className: "section-block__title", text: "Новий промокод" }),
      ]),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Код *" }),
          codeInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Тип знижки *" }),
          typeSelect,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Значення (% або UAH) *" }),
          valueInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Мін. сума (UAH)" }),
          minTotalInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Макс. використань" }),
          maxUsesInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Ліміт на клієнта" }),
          perUserInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Діє до *" }),
          validUntilInput,
        ]),
        createBtn,
      ]),
    ],
  );

  const headBar = el("div", { className: "section-block__head" }, [
    el("h3", {
      className: "section-block__title",
      text: `Промокоди (${(state.adminPromos || []).length})`,
    }),
    el("button", {
      className: "text-link",
      text: "Оновити",
      attrs: { type: "button" },
      on: { click: () => loadAdminTabData("promos") },
    }),
  ]);

  if (adm.promosLoading) {
    container.replaceChildren(
      headBar,
      createForm,
      el("div", { className: "empty-state" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("p", { text: "Завантаження промокодів..." }),
      ]),
    );
    return;
  }

  const promos = state.adminPromos || [];
  const promoList = promos.length
    ? el(
        "div",
        { className: "admin-users-list" },
        promos.map((promo) => {
          const isExpired =
            promo.valid_until && Date.parse(promo.valid_until) < Date.now();
          const discLabel =
            promo.discount_type === "percent"
              ? `−${promo.discount_value}%`
              : `−${formatUAH(promo.discount_value)}`;
          const usageLabel = `${promo.used_count ?? 0} / ${promo.max_uses ?? "∞"}`;
          const perUserLabel = promo.per_user_limit ? `${promo.per_user_limit} / клієнт` : "без ліміту на клієнта";

          const statusCls = !promo.is_active
            ? "status-badge status-badge--muted"
            : isExpired
              ? "status-badge status-badge--refunded"
              : "status-badge status-badge--paid";
          const statusTxt = !promo.is_active
            ? "Вимкнено"
            : isExpired
              ? "Прострочено"
              : "Активний";

          const toggleBtn = el("button", {
            className: promo.is_active ? "btn btn--danger btn--sm" : "btn btn--outline btn--sm",
            text: promo.is_active ? "Вимкнути" : "Активувати",
            attrs: { type: "button" },
            on: {
              click: async () => {
                toggleBtn.disabled = true;
                try {
                  const res = await api.updateAdminPromo(promo.id, {
                    is_active: !promo.is_active,
                  });
                  showToast(res?.message || `Статус промокоду ${promo.code} оновлено`);
                  await loadAdminTabData("promos");
                } catch (err) {
                  showToast(err.message, { type: "error" });
                  toggleBtn.disabled = false;
                }
              },
            },
          });

          return el("article", { className: "admin-user-card" }, [
            el("div", { className: "admin-user-card__head" }, [
              el("div", {}, [
                el("div", { className: "order-card__title-row" }, [
                  el("span", { className: "order-code tabular", text: promo.code }),
                  el("span", { className: "channel-badge", text: discLabel }),
                ]),
                el("div", {
                  className: "inline-note tabular",
                  text: `Від ${formatUAH(promo.min_order_total || 0)} · Використано: ${usageLabel} · ${perUserLabel}`,
                }),
                el("div", {
                  className: "inline-note tabular",
                  text: `Діє до: ${formatDateTime(promo.valid_until)}`,
                }),
              ]),
              el("div", { className: "admin-user-card__badges" }, [
                el("span", { className: statusCls, text: statusTxt }),
              ]),
            ]),
            el("div", { className: "order-actions" }, [toggleBtn]),
          ]);
        }),
      )
    : el("div", { className: "empty-state" }, [
        el("p", { text: "Промокодів у базі ще немає." }),
      ]);

  container.replaceChildren(headBar, createForm, promoList);
}

/* ==========================================================================
   SUB-TAB 7 · ЗВІРКА З БАНКОМ (CORPUS BANK RECONCILIATION · ADMIN ONLY)
   ========================================================================== */

function renderAdminReconciliationSubtab(container) {
  const headBar = el("div", { className: "section-block__head" }, [
    el("div", {}, [
      el("h3", { className: "section-block__title", text: "Звірка з CORPUS BANK" }),
      el("div", {
        className: "inline-note",
        text: "Порівняння платежів store_db ↔ bank_db та повтор невиконаних рефандів (Outbox)",
      }),
    ]),
    el("button", {
      className: "text-link",
      text: "Перевірити зараз",
      attrs: { type: "button" },
      on: { click: () => loadAdminTabData("reconciliation") },
    }),
  ]);

  if (adm.reconciliationLoading) {
    container.replaceChildren(
      headBar,
      el("div", { className: "empty-state" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("p", { text: "Виконуємо звірку з CORPUS BANK..." }),
      ]),
    );
    return;
  }

  const data = state.adminReconciliation;
  if (!data) {
    container.replaceChildren(
      headBar,
      el("div", { className: "empty-state" }, [
        el("p", { text: "Натисніть «Перевірити зараз», щоб запустити звірку." }),
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "Запустити звірку",
          attrs: { type: "button" },
          on: { click: () => loadAdminTabData("reconciliation") },
        }),
      ]),
    );
    return;
  }

  const mismatches = Array.isArray(data.mismatches) ? data.mismatches : [];
  const retries = Array.isArray(data.pending_retries) ? data.pending_retries : [];
  const online = Boolean(data.bank_online);

  const statusCard = el("section", { className: "section-block" }, [
    el("div", { className: "reconcile-banner" }, [
      el("div", {}, [
        el("span", {
          className: online
            ? "status-badge status-badge--paid"
            : "status-badge status-badge--refunded",
          text: online ? "CORPUS BANK · ONLINE" : "CORPUS BANK · OFFLINE",
        }),
        data.bank_error
          ? el("div", { className: "inline-error", text: data.bank_error })
          : null,
      ]),
      data.ledger_checksum != null && data.ledger_checksum !== ""
        ? el("div", { className: "reconcile-checksum" }, [
            el("span", { className: "micro-label", text: "Ledger Checksum" }),
            el("span", { className: "order-code tabular", text: String(data.ledger_checksum) }),
          ])
        : null,
    ]),
    el("div", { className: "kpi-grid kpi-grid--3" }, [
      el("div", { className: "kpi-card" }, [
        el("span", { className: "micro-label", text: "Перевірено" }),
        el("div", { className: "kpi-card__val tabular", text: String(data.checked_count ?? 0) }),
      ]),
      el("div", { className: "kpi-card" }, [
        el("span", { className: "micro-label", text: "Розбіжностей" }),
        el("div", {
          className:
            mismatches.length > 0
              ? "kpi-card__val kpi-card__val--error tabular"
              : "kpi-card__val tabular",
          text: String(mismatches.length),
        }),
      ]),
      el("div", { className: "kpi-card" }, [
        el("span", { className: "micro-label", text: "Черга рефандів" }),
        el("div", {
          className:
            retries.length > 0
              ? "kpi-card__val kpi-card__val--warn tabular"
              : "kpi-card__val tabular",
          text: String(retries.length),
        }),
      ]),
    ]),
  ]);

  const mismatchesSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h4", {
        className: "section-block__title",
        text: `Розбіжності (${mismatches.length})`,
      }),
    ]),
    mismatches.length
      ? el(
          "div",
          { className: "admin-users-list" },
          mismatches.map((m) =>
            el("article", { className: "admin-user-card" }, [
              el("div", { className: "admin-user-card__head" }, [
                el("div", {}, [
                  el("div", {
                    className: "stock-matrix__name",
                    text: `Замовлення №${m.order_id} · ${formatUAH(m.order_total || 0)}`,
                  }),
                  el("div", {
                    className: "inline-note tabular",
                    text: `Інвойс: ${m.invoice_id || "—"} · ${m.customer_email || ""}`,
                  }),
                ]),
                el("span", {
                  className: "status-badge status-badge--refunded",
                  text: m.issue || "mismatch",
                }),
              ]),
              el("div", { className: "inline-error", text: m.reason || "" }),
              el("div", {
                className: "inline-note tabular",
                text: `Store: ${m.store_order_status}/${m.store_payment_status} · Bank: ${m.bank_status || "відсутній"}`,
              }),
            ]),
          ),
        )
      : el("p", {
          className: online ? "inline-success" : "inline-note",
          text: online
            ? "Усі перевірені платежі синхронізовані з CORPUS BANK без розбіжностей."
            : "Розбіжності неможливо перевірити, доки CORPUS BANK офлайн.",
        }),
  ]);

  const retriesSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h4", {
        className: "section-block__title",
        text: `Очікують повторного рефанду (Outbox · ${retries.length})`,
      }),
    ]),
    retries.length
      ? el(
          "div",
          { className: "admin-users-list" },
          retries.map((ev) => {
            const payload = ev.payload || {};
            const retryBtn = el("button", {
              className: "btn btn--primary btn--sm",
              text: "Повторити рефанд",
              attrs: { type: "button" },
              on: {
                click: async () => {
                  retryBtn.disabled = true;
                  retryBtn.textContent = "Виконання...";
                  try {
                    const res = await api.retryReconciliationRefund(ev.id);
                    const amount = res?.bank_refund?.amount;
                    showToast(
                      amount !== undefined
                        ? `Рефанд виконано: ${formatUAH(amount)}`
                        : `Подію рефанду для замовлення №${ev.aggregate_id} виконано`,
                    );
                    await actions.refreshAll({ dbStats: true });
                    await loadAdminTabData("reconciliation");
                  } catch (err) {
                    showToast(err.message || "Не вдалося повторити рефанд", { type: "error" });
                    retryBtn.disabled = false;
                    retryBtn.textContent = "Повторити рефанд";
                  }
                },
              },
            });

            return el("article", { className: "admin-user-card" }, [
              el("div", { className: "admin-user-card__head" }, [
                el("div", {}, [
                  el("div", {
                    className: "stock-matrix__name",
                    text: `Замовлення №${ev.aggregate_id} · ${ev.event_type}`,
                  }),
                  el("div", {
                    className: "inline-note tabular",
                    text: [
                      payload.invoice_id ? `Інвойс: ${payload.invoice_id}` : "",
                      formatDateTime(ev.created_at),
                    ]
                      .filter(Boolean)
                      .join(" · "),
                  }),
                ]),
                el("span", { className: "status-badge status-badge--info", text: ev.status }),
              ]),
              payload.reason ? el("div", { className: "inline-note", text: payload.reason }) : null,
              payload.error
                ? el("div", { className: "inline-error", text: `Попередня помилка: ${payload.error}` })
                : null,
              el("div", { className: "order-actions" }, [retryBtn]),
            ]);
          }),
        )
      : el("p", {
          className: "inline-success",
          text: "Невиконаних банківських рефандів у Transactional Outbox немає.",
        }),
  ]);

  container.replaceChildren(headBar, statusCard, mismatchesSection, retriesSection);
}

/* ==========================================================================
   SUB-TAB 8 · ЖУРНАЛ АУДИТУ (APPEND-ONLY AUDIT LOGS · ADMIN ONLY)
   ========================================================================== */

function formatAuditSummary(val) {
  if (val === null || val === undefined) return "—";
  if (typeof val === "string") return val;
  try {
    const entries = Object.entries(val).slice(0, 4);
    if (!entries.length) return "—";
    return entries.map(([k, v]) => `${k}: ${String(v)}`).join(" · ");
  } catch {
    return String(val);
  }
}

function renderAdminAuditSubtab(container) {
  const headBar = el("div", { className: "section-block__head" }, [
    el("div", {}, [
      el("h3", { className: "section-block__title", text: "Журнал аудиту дій (audit_logs)" }),
      el("div", {
        className: "inline-note",
        text: "Незмінний append-only запис змін цін, ролей, промокодів, поставок та статусів",
      }),
    ]),
    el("button", {
      className: "text-link",
      text: "Оновити",
      attrs: { type: "button" },
      on: { click: () => loadAdminTabData("audit") },
    }),
  ]);

  const entitySelect = el(
    "select",
    {
      className: "select",
      on: {
        change: (e) => {
          adm.auditEntityType = e.target.value;
          adm.auditOffset = 0;
          loadAdminTabData("audit");
        },
      },
    },
    [
      ["", "Усі сутності"],
      ["order", "Замовлення (order)"],
      ["user", "Користувачі (user)"],
      ["product", "Товари (product)"],
      ["product_variant", "Варіанти (product_variant)"],
      ["promo_code", "Промокоди (promo_code)"],
      ["supply", "Склад (supply)"],
    ].map(([val, lbl]) =>
      el("option", { text: lbl, attrs: { value: val, selected: adm.auditEntityType === val } }),
    ),
  );

  const actionSelect = el(
    "select",
    {
      className: "select",
      on: {
        change: (e) => {
          adm.auditAction = e.target.value;
          adm.auditOffset = 0;
          loadAdminTabData("audit");
        },
      },
    },
    [
      ["", "Усі дії"],
      ["order.status_updated", "Зміна статусу замовлення"],
      ["user.password_changed", "Зміна пароля"],
      ["user.role_updated", "Зміна ролі/доступу"],
      ["variant.updated", "Оновлення SKU"],
      ["supply.transfer_created", "Переміщення складу"],
    ].map(([val, lbl]) =>
      el("option", { text: lbl, attrs: { value: val, selected: adm.auditAction === val } }),
    ),
  );

  const filterBar = el("div", { className: "staff-filter-bar" }, [entitySelect, actionSelect]);

  if (adm.auditLoading) {
    container.replaceChildren(
      headBar,
      filterBar,
      el("div", { className: "empty-state" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("p", { text: "Завантаження журналу аудиту..." }),
      ]),
    );
    return;
  }

  const auditData = state.adminAuditLogs || { logs: [], total: 0, limit: 30, offset: 0 };
  const logs = Array.isArray(auditData.logs) ? auditData.logs : [];
  const total = Number(auditData.total || 0);
  const limit = Number(auditData.limit || 30);
  const offset = Number(auditData.offset || 0);

  const listNode = logs.length
    ? el(
        "div",
        { className: "admin-users-list" },
        logs.map((log) =>
          el("article", { className: "admin-user-card" }, [
            el("div", { className: "admin-user-card__head" }, [
              el("div", {}, [
                el("div", { className: "order-card__title-row" }, [
                  el("span", { className: "order-code tabular", text: log.action || "audit" }),
                  el("span", {
                    className: "channel-badge",
                    text: `${log.entity_type || "entity"}#${log.entity_id || "—"}`,
                  }),
                ]),
                el("div", {
                  className: "inline-note tabular",
                  text: `${log.actor_email || log.actor_role || "system"} · ${formatDateTime(log.created_at)}`,
                }),
              ]),
            ]),
            log.old_value || log.new_value
              ? el("div", {
                  className: "inline-note tabular",
                  text: `Було: ${formatAuditSummary(log.old_value)} → Стало: ${formatAuditSummary(log.new_value)}`,
                })
              : null,
          ]),
        ),
      )
    : el("div", { className: "empty-state" }, [
        el("p", { text: "Записів у журналі аудиту за обраними фільтрами не знайдено." }),
      ]);

  const pager =
    total > limit
      ? el("div", { className: "order-actions" }, [
          el("button", {
            className: "btn btn--outline btn--sm",
            text: "Попередня",
            attrs: { type: "button", disabled: offset <= 0 },
            on: {
              click: () => {
                adm.auditOffset = Math.max(0, offset - limit);
                loadAdminTabData("audit");
              },
            },
          }),
          el("span", {
            className: "inline-note tabular",
            text: `${offset + 1}–${Math.min(total, offset + logs.length)} із ${total}`,
          }),
          el("button", {
            className: "btn btn--outline btn--sm",
            text: "Наступна",
            attrs: { type: "button", disabled: offset + limit >= total },
            on: {
              click: () => {
                adm.auditOffset = offset + limit;
                loadAdminTabData("audit");
              },
            },
          }),
        ])
      : null;

  container.replaceChildren(headBar, filterBar, listNode, ...(pager ? [pager] : []));
}
