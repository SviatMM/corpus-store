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

import { api } from "./api.js";
import { loadStudioOverview, renderStudioPanel } from "./studio.js";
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
} from "./state.js";

let actions = null;
let customerSearchTimer = null;
let customerController = null;
let customerReqSeq = 0;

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
    });
    renderActiveStaffBody();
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
  } else if (state.activeAdminTab === "users" && isAdminUser()) {
    renderAdminUsersSubtab(body);
  } else if (state.activeAdminTab === "studio" && isAdminUser()) {
    renderStudioPanel(body, { standalone: false });
  } else {
    state.activeAdminTab = "pos";
    renderPosSubtab(body);
  }
}

export function renderStaffPanel(container) {
  if (!isStaffUser()) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Доступ лише для персоналу CORPUS TERRAE." }),
      ]),
    );
    return;
  }

  if (!isAdminUser() && (state.activeAdminTab === "users" || state.activeAdminTab === "studio")) {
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
  ];
  if (isAdminUser()) {
    tabs.push(
      { id: "users", label: "Користувачі та ролі" },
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
      catalogVariants.map(({ product, variant }) =>
        el("option", {
          text: `${variant.sku} · ${product.name} (${variant.size}) · Хаб: ${variant.warehouse_available_qty}`,
          attrs: { value: variant.id },
        }),
      ),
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

  // 3. Admin ONLY: Safe Restock & Live Dynamic PostgreSQL Monitor (25/25)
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
    const totalTables = Number(stats?.total_tables || tableEntries.length || 25);
    const activeTables = tableEntries.length || totalTables;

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
            text: `PostgreSQL · ${activeTables}/${totalTables} таблиць`,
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
