/**
 * CORPUS TERRAE · Checkout 2.0 (Full-Screen Funnel + Live Ukraine Shipping + Test Gateway)
 * - Surgical slot updates (ZERO focus loss while typing or clicking)
 * - Split Ukrainian ПІБ + formatted +380 phone validation
 * - Saved Addresses quick-picker + compact segmented carrier tabs (NP/Ukrposhta/Meest/Pickup)
 * - Live Search 2.0: Cities, Branches/Postomats, Courier Streets with AbortController + seq guards
 * - Returning customer inline login (additive cart merge + review before ordering)
 * - Stable idempotency_key across retries + clean Step 2 test payment with COD fallback on 402
 * - 100% XSS-safe DOM construction & PCI DSS SAQ-A compliant
 */

import { api } from "./api.js?v=20261215a";
import { refreshCart, syncGuestCartToServer } from "./cart.js?v=20261215a";
import {
  composeFullName,
  el,
  ensureDefaultPickupLocation,
  findProductById,
  formatCarrierLabel,
  formatUAH,
  formatUaPhoneDisplay,
  getAllCatalogVariants,
  getBankPublicUrl,
  getStoreLocations,
  isAdminUser,
  isValidUaPhone,
  normalizeUaPhoneE164,
  persistFulfillment,
  persistPromoInput,
  registerAuthResetListener,
  resolveProductImage,
  saveAuthSession,
  showToast,
  splitUserName,
  state,
} from "./state.js?v=20261215a";

const PRIMARY_CARRIERS = [
  { id: "NovaPoshtaGroup", label: "Нова Пошта", defaultCarrier: "NovaPoshta" },
  { id: "Ukrposhta", label: "Укрпошта", defaultCarrier: "Ukrposhta" },
  { id: "Meest", label: "Meest", defaultCarrier: "Meest" },
  { id: "Pickup", label: "Самовивіз · 0 UAH", defaultCarrier: "Pickup" },
];

const NP_SUBMODES = [
  { id: "NovaPoshta", label: "Відділення" },
  { id: "NovaPoshtaPostomat", label: "Поштомат" },
  { id: "NovaPoshtaCourier", label: "Кур'єр" },
];

let actions = null;
let cityTimer = null;
let branchTimer = null;
let streetTimer = null;
let cityController = null;
let branchController = null;
let streetController = null;
let cityReqSeq = 0;
let branchReqSeq = 0;
let streetReqSeq = 0;
let globalOutsideBound = false;

function createInitialCheckoutState() {
  return {
    step: "form", // "form" | "bank" | "confirmed"
    authTab: "register", // "register" | "login" (guest only)
    loginBusy: false,
    loginError: "",

    lastName: "",
    firstName: "",
    middleName: "",
    phone: "",
    email: "",
    password: "",

    selectedSavedAddressId: null,
    carrier: "NovaPoshta",
    cityQuery: "",
    selectedCity: null, // { ref, delivery_city_ref, name, label, area, warehouses_count }
    cityResults: [],
    cityLoading: false,
    citySearched: false,
    cityDropdownOpen: false,

    branchQuery: "",
    selectedBranch: "",
    selectedWarehouseRef: null,
    branchResults: [],
    branchLoading: false,
    branchSearched: false,
    branchDropdownOpen: false,

    streetQuery: "",
    selectedStreet: "",
    selectedStreetRef: null,
    streetResults: [],
    streetLoading: false,
    streetSearched: false,
    streetDropdownOpen: false,
    building: "",
    apartment: "",

    paymentMethod: "online_card", // "online_card" | "cod"
    submitting: false,
    formError: "",
    mobileSummaryExpanded: false,

    idempotencyKey: null,
    idempotencySig: "",
    lastOrderDraft: null,
    lastOrderItems: [],

    pendingOrder: null,
    confirmedOrder: null,
    confirmedPaid: null,

    // Client-only test gateway state (never sent to backend; PCI DSS SAQ-A)
    bankCode: "1",
    bankExpiry: "12/29",
    bankHolder: "",
    bankCvc: "111",
    bank3dsActive: false,
    bank3dsCode: "",
    bankError: "",
    bankDeclined: false,
    bankBusy: false,
    bankSession: null,
    bankWaitingExternal: false,
    switchingToCod: false,
  };
}

let co = createInitialCheckoutState();

function abortLiveRequests() {
  window.clearTimeout(cityTimer);
  window.clearTimeout(branchTimer);
  window.clearTimeout(streetTimer);
  if (cityController) {
    cityController.abort();
    cityController = null;
  }
  if (branchController) {
    branchController.abort();
    branchController = null;
  }
  if (streetController) {
    streetController.abort();
    streetController = null;
  }
}

export function resetCheckoutState() {
  abortLiveRequests();
  stopBankPolling();
  co = createInitialCheckoutState();
}

registerAuthResetListener(resetCheckoutState);

export function closeActiveCheckoutDropdown() {
  let closed = false;
  if (co.cityDropdownOpen) {
    co.cityDropdownOpen = false;
    renderCityDropdown();
    closed = true;
  }
  if (co.branchDropdownOpen) {
    co.branchDropdownOpen = false;
    renderBranchDropdown();
    closed = true;
  }
  if (co.streetDropdownOpen) {
    co.streetDropdownOpen = false;
    renderStreetDropdown();
    closed = true;
  }
  return closed;
}

export function initCheckout(appActions) {
  actions = appActions;

  document.getElementById("btn-close-checkout")?.addEventListener("click", () => {
    stopBankPolling();
    actions.closeAllOverlays();
  });

  document.getElementById("btn-checkout-back")?.addEventListener("click", () => {
    stopBankPolling();
    if (co.step === "bank") {
      actions.openAccount("orders");
    } else {
      actions.openCart();
    }
  });

  if (!globalOutsideBound) {
    globalOutsideBound = true;
    document.addEventListener("mousedown", (evt) => {
      if (state.activeOverlay !== "checkout") return;
      if (!evt.target.closest(".ac-wrap")) {
        closeActiveCheckoutDropdown();
      }
    });
  }
}

function prefillFromUser() {
  if (!state.user) return;
  const parts = splitUserName(state.user);
  if (!co.lastName && parts.lastName) co.lastName = parts.lastName;
  if (!co.firstName && parts.firstName) co.firstName = parts.firstName;
  if (!co.middleName && parts.middleName) co.middleName = parts.middleName;
  if (!co.phone && state.user.phone) co.phone = formatUaPhoneDisplay(state.user.phone);
  if (!co.email && state.user.email) co.email = state.user.email;
  const fullName = composeFullName(co.lastName, co.firstName, co.middleName) || state.user.full_name;
  if (!co.bankHolder && fullName) co.bankHolder = fullName.toUpperCase();
}

export function openCheckoutFlow({ resumeOrder = null } = {}) {
  co.formError = "";
  co.loginError = "";
  co.bankError = "";
  co.bankDeclined = false;
  co.bank3dsActive = false;
  co.bank3dsCode = "";
  co.submitting = false;
  co.bankBusy = false;
  co.switchingToCod = false;
  co.cityDropdownOpen = false;
  co.branchDropdownOpen = false;
  co.streetDropdownOpen = false;

  prefillFromUser();

  if (resumeOrder) {
    co.pendingOrder = resumeOrder;
    co.step = "bank";
  } else {
    co.step = "form";
    co.pendingOrder = null;
    co.confirmedOrder = null;
    co.confirmedPaid = null;
    if (state.cart.fulfillment_type === "pickup") {
      co.carrier = "Pickup";
    } else if (co.carrier === "Pickup") {
      co.carrier = "NovaPoshta";
    }
  }

  renderCheckout();
}

function updateTopBar() {
  const s1 = document.getElementById("co-step-1");
  const s2 = document.getElementById("co-step-2");
  const s3 = document.getElementById("co-step-3");
  const backBtn = document.getElementById("btn-checkout-back");

  if (s1 && s2 && s3) {
    s1.className = co.step === "form" ? "checkout-step is-active" : "checkout-step is-done";
    s2.className =
      co.step === "bank"
        ? "checkout-step is-active"
        : co.step === "confirmed"
          ? "checkout-step is-done"
          : "checkout-step";
    s3.className = co.step === "confirmed" ? "checkout-step is-active" : "checkout-step";
  }

  if (backBtn) {
    if (co.step === "confirmed") {
      backBtn.hidden = true;
    } else if (co.step === "bank") {
      backBtn.hidden = false;
      backBtn.textContent = "← До замовлень";
    } else {
      backBtn.hidden = false;
      backBtn.textContent = "← До кошика";
    }
  }
}

function getCartPricing() {
  const items = state.cart.items || [];
  const subtotal = Number(state.cart.subtotal || 0);
  const discount = Number(state.cart.discount_amount || 0);
  const deliveryCost = items.length ? Number(state.cart.delivery_cost || 0) : 0;
  const total = items.length
    ? Number(state.cart.total || Math.max(0, subtotal - discount) + deliveryCost)
    : 0;
  return { items, subtotal, discount, deliveryCost, total };
}

function getStoreStockForVariant(variantId, locationId) {
  const entry = getAllCatalogVariants().find((e) => Number(e.variant.id) === Number(variantId));
  if (!entry || !Array.isArray(entry.variant.locations)) return null;
  const loc = entry.variant.locations.find((l) => Number(l.location_id) === Number(locationId));
  return loc ? Number(loc.available_qty ?? 0) : 0;
}

function checkStoreReadiness(storeId) {
  const items = state.cart.items || [];
  if (!items.length) return { ok: true, missingCount: 0 };
  let missingCount = 0;
  for (const item of items) {
    const qtyInStore = getStoreStockForVariant(item.variant_id, storeId);
    if (qtyInStore !== null && qtyInStore < Number(item.quantity || 1)) {
      missingCount += 1;
    }
  }
  return { ok: missingCount === 0, missingCount };
}

function getStableIdempotencyKey() {
  const items = (state.cart.items || []).map((i) => `${i.variant_id}:${i.quantity}`).sort();
  const sig = JSON.stringify({
    items,
    carrier: co.carrier,
    pickup: state.cart.pickup_location_id,
    city: co.selectedCity?.label || "",
    branch: co.selectedBranch || co.branchQuery || co.selectedStreet || co.streetQuery || "",
    building: co.building,
    promo: state.cart.promo_code || "",
    payment: co.paymentMethod,
  });
  if (!co.idempotencyKey || co.idempotencySig !== sig) {
    co.idempotencySig = sig;
    co.idempotencyKey = `ct-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  }
  return co.idempotencyKey;
}

/* ==========================================================================
   LIVE SEARCH 2.0 (Cities, Warehouses/Postomats, Courier Streets)
   ========================================================================== */

async function fetchCitiesLive(query) {
  const clean = (query || "").trim();
  const seq = ++cityReqSeq;

  if (cityController) cityController.abort();
  cityController = new AbortController();

  co.cityLoading = true;
  co.cityDropdownOpen = true;
  renderCityDropdown();

  try {
    const res = await api.searchCities(clean, { signal: cityController.signal });
    if (seq !== cityReqSeq) return;
    co.cityResults = res.cities || [];
    co.citySearched = true;
  } catch (err) {
    if (err?.name === "AbortError" || seq !== cityReqSeq) return;
    co.cityResults = [];
    co.citySearched = true;
  } finally {
    if (seq === cityReqSeq) {
      co.cityLoading = false;
      renderCityDropdown();
    }
  }
}

async function fetchWarehousesLive() {
  if (!co.selectedCity || co.carrier === "NovaPoshtaCourier" || co.carrier === "Pickup") {
    co.branchResults = [];
    co.branchLoading = false;
    co.branchDropdownOpen = false;
    renderBranchDropdown();
    return;
  }

  const seq = ++branchReqSeq;
  if (branchController) branchController.abort();
  branchController = new AbortController();

  co.branchLoading = true;
  co.branchDropdownOpen = true;
  renderBranchDropdown();

  try {
    const res = await api.searchWarehouses({
      city: co.selectedCity.name || co.selectedCity.label,
      cityRef: co.selectedCity.delivery_city_ref || "",
      carrier: co.carrier,
      q: co.branchQuery.trim(),
      signal: branchController.signal,
    });
    if (seq !== branchReqSeq) return;
    co.branchResults = res.warehouses || [];
    co.branchSearched = true;
  } catch (err) {
    if (err?.name === "AbortError" || seq !== branchReqSeq) return;
    co.branchResults = [];
    co.branchSearched = true;
  } finally {
    if (seq === branchReqSeq) {
      co.branchLoading = false;
      renderBranchDropdown();
    }
  }
}

async function fetchStreetsLive(query) {
  if (!co.selectedCity || co.carrier !== "NovaPoshtaCourier") {
    co.streetResults = [];
    co.streetLoading = false;
    co.streetDropdownOpen = false;
    renderStreetDropdown();
    return;
  }

  const clean = (query || "").trim();
  if (clean.length < 2) {
    co.streetResults = [];
    co.streetLoading = false;
    co.streetSearched = false;
    co.streetDropdownOpen = false;
    renderStreetDropdown();
    return;
  }

  const seq = ++streetReqSeq;
  if (streetController) streetController.abort();
  streetController = new AbortController();

  co.streetLoading = true;
  co.streetDropdownOpen = true;
  renderStreetDropdown();

  try {
    const res = await api.searchStreets({
      settlementRef: co.selectedCity.ref || co.selectedCity.delivery_city_ref || "",
      city: co.selectedCity.name || co.selectedCity.label,
      q: clean,
      signal: streetController.signal,
    });
    if (seq !== streetReqSeq) return;
    co.streetResults = res.streets || [];
    co.streetSearched = true;
  } catch (err) {
    if (err?.name === "AbortError" || seq !== streetReqSeq) return;
    co.streetResults = [];
    co.streetSearched = true;
  } finally {
    if (seq === streetReqSeq) {
      co.streetLoading = false;
      renderStreetDropdown();
    }
  }
}

function renderCityDropdown() {
  const box = document.getElementById("co-city-dropdown");
  if (!box) return;

  if (co.selectedCity || !co.cityDropdownOpen) {
    box.replaceChildren();
    box.hidden = true;
    return;
  }

  if (co.cityLoading) {
    box.hidden = false;
    box.replaceChildren(
      el("div", { className: "ac-status" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("span", { text: "Пошук населеного пункту..." }),
      ]),
    );
    return;
  }

  if (co.cityQuery.trim().length === 1) {
    box.hidden = false;
    box.replaceChildren(
      el("div", { className: "ac-empty", text: "Введіть ще принаймні 1 символ для пошуку..." }),
    );
    return;
  }

  if (!co.cityResults.length) {
    if (!co.citySearched) {
      box.hidden = true;
      box.replaceChildren();
      return;
    }
    box.hidden = false;
    box.replaceChildren(
      el("div", { className: "ac-empty", text: "Населений пункт не знайдено" }),
    );
    return;
  }

  const isNP = co.carrier.startsWith("NovaPoshta");
  box.hidden = false;
  box.replaceChildren(
    ...co.cityResults.slice(0, 25).map((city) => {
      const subParts = [];
      if (city.area && !String(city.label || "").includes(city.area)) {
        subParts.push(city.area);
      }
      if (isNP && Number(city.warehouses_count || 0) > 0) {
        subParts.push(`Відділень НП: ${city.warehouses_count}`);
      }
      return el(
        "button",
        {
          className: "ac-item",
          attrs: { type: "button", role: "option" },
          on: {
            click: () => {
              co.selectedCity = city;
              co.cityQuery = city.label || city.name;
              co.cityResults = [];
              co.cityDropdownOpen = false;
              co.selectedSavedAddressId = null;
              co.selectedBranch = "";
              co.selectedWarehouseRef = null;
              co.branchQuery = "";
              co.branchResults = [];
              co.branchSearched = false;
              co.selectedStreet = "";
              co.selectedStreetRef = null;
              co.streetQuery = "";
              co.streetResults = [];
              co.streetSearched = false;
              renderSavedAddressesSlot();
              renderDeliveryDynamicSlot();
              if (co.carrier !== "NovaPoshtaCourier" && co.carrier !== "Pickup") {
                fetchWarehousesLive();
              }
            },
          },
        },
        [
          el("span", { className: "ac-item__main", text: city.label || city.name }),
          subParts.length
            ? el("span", { className: "ac-item__sub", text: subParts.join(" · ") })
            : null,
        ],
      );
    }),
  );
}

function renderBranchDropdown() {
  const box = document.getElementById("co-branch-dropdown");
  if (!box) return;

  if (!co.selectedCity || co.selectedBranch || !co.branchDropdownOpen) {
    box.replaceChildren();
    box.hidden = true;
    return;
  }

  if (co.branchLoading) {
    const loadLabel =
      co.carrier === "NovaPoshtaPostomat"
        ? "Завантаження поштоматів..."
        : "Завантаження відділень...";
    box.hidden = false;
    box.replaceChildren(
      el("div", { className: "ac-status" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("span", { text: loadLabel }),
      ]),
    );
    return;
  }

  if (!co.branchResults.length) {
    const emptyText =
      co.carrier === "Ukrposhta" || co.carrier === "Meest"
        ? "Не знайдено автоматично — введіть номер відділення або індекс вище"
        : co.carrier === "NovaPoshtaPostomat"
          ? "Поштоматів за цим запитом не знайдено — уточніть номер або вулицю"
          : "Відділень за цим запитом не знайдено — уточніть номер або вулицю";
    box.hidden = false;
    box.replaceChildren(el("div", { className: "ac-empty", text: emptyText }));
    return;
  }

  const countLabel =
    co.carrier === "NovaPoshtaPostomat"
      ? `Знайдено поштоматів: ${co.branchResults.length}`
      : `Знайдено відділень (${formatCarrierLabel(co.carrier).split(" · ")[0]}): ${co.branchResults.length}`;

  box.hidden = false;
  box.replaceChildren(
    el("div", { className: "ac-count tabular", text: countLabel }),
    ...co.branchResults.slice(0, 40).map((wh) =>
      el(
        "button",
        {
          className: "ac-item",
          attrs: { type: "button", role: "option" },
          on: {
            click: () => {
              co.selectedBranch = wh.description;
              co.selectedWarehouseRef = wh.ref || null;
              co.branchQuery = wh.description;
              co.branchDropdownOpen = false;
              co.selectedSavedAddressId = null;
              renderSavedAddressesSlot();
              renderDeliveryDynamicSlot();
            },
          },
        },
        [
          el("span", { className: "ac-item__main", text: wh.description }),
          wh.short_address && wh.short_address !== wh.description
            ? el("span", { className: "ac-item__sub", text: wh.short_address })
            : null,
        ],
      ),
    ),
  );
}

function renderStreetDropdown() {
  const box = document.getElementById("co-street-dropdown");
  if (!box) return;

  if (!co.selectedCity || co.selectedStreet || !co.streetDropdownOpen) {
    box.replaceChildren();
    box.hidden = true;
    return;
  }

  if (co.streetLoading) {
    box.hidden = false;
    box.replaceChildren(
      el("div", { className: "ac-status" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("span", { text: "Пошук вулиці..." }),
      ]),
    );
    return;
  }

  if (!co.streetResults.length) {
    if (!co.streetSearched) {
      box.hidden = true;
      box.replaceChildren();
      return;
    }
    box.hidden = false;
    box.replaceChildren(
      el("div", {
        className: "ac-empty",
        text: "Вулицю не знайдено — введіть назву вручну в полі вище",
      }),
    );
    return;
  }

  box.hidden = false;
  box.replaceChildren(
    ...co.streetResults.slice(0, 25).map((st) => {
      const label = st.present || `${st.street_type ? `${st.street_type} ` : ""}${st.name || ""}`.trim();
      return el(
        "button",
        {
          className: "ac-item",
          attrs: { type: "button", role: "option" },
          on: {
            click: () => {
              co.selectedStreet = label;
              co.selectedStreetRef = st.ref || null;
              co.streetQuery = label;
              co.streetDropdownOpen = false;
              renderDeliveryDynamicSlot();
              document.getElementById("co-building-input")?.focus();
            },
          },
        },
        [el("span", { className: "ac-item__main", text: label })],
      );
    }),
  );
}

/* ==========================================================================
   RETURNING CUSTOMER INLINE LOGIN & REGISTRATION HANDLERS
   ========================================================================== */

async function handleReturningCustomerLogin() {
  if (co.loginBusy) return;
  co.loginError = "";
  const email = co.email.trim();
  const password = co.password;

  if (!email || !email.includes("@")) {
    co.loginError = "Введіть коректний email.";
    renderContactSection();
    return;
  }
  if (!password || password.length < 8) {
    co.loginError = "Введіть пароль (мінімум 8 символів).";
    renderContactSection();
    return;
  }

  co.loginBusy = true;
  renderContactSection();

  try {
    const res = await api.login(email, password);
    saveAuthSession(res);
    co.password = "";
    co.loginBusy = false;
    co.loginError = "";

    await syncGuestCartToServer();
    await refreshCart();
    await actions.refreshAll({
      addresses: true,
      orders: true,
    });
    actions.updateHeaderUI();

    prefillFromUser();
    renderContactSection();
    renderSavedAddressesSlot();
    renderSummarySlot();
    renderPaymentSection();
    showToast("Вхід виконано — кошик та збережені адреси оновлено");
  } catch (err) {
    co.loginBusy = false;
    co.loginError = err.message || "Невірний email або пароль";
    renderContactSection();
  }
}

async function ensureGuestRegisteredForCheckout() {
  if (state.accessToken) return true;

  if (co.authTab === "login") {
    co.formError = "Спочатку натисніть «Увійти та завантажити дані», щоб перевірити кошик і суму.";
    return false;
  }

  const email = co.email.trim();
  const password = co.password;
  if (!email || !email.includes("@")) {
    co.formError = "Вкажіть коректний email для фіскального чека та ТТН.";
    return false;
  }
  if (!password || password.length < 8) {
    co.formError = "Придумайте пароль (мінімум 8 символів) для створення профілю.";
    return false;
  }

  try {
    const res = await api.register({
      email,
      password,
      last_name: co.lastName.trim(),
      first_name: co.firstName.trim(),
      middle_name: co.middleName.trim() || null,
      phone: normalizeUaPhoneE164(co.phone) || null,
    });
    saveAuthSession(res);
    co.password = "";
    await syncGuestCartToServer();
    await refreshCart();
    actions.updateHeaderUI();
    return true;
  } catch (err) {
    co.formError = err.message;
    return false;
  }
}

/* ==========================================================================
   PLACE ORDER & STEP 2 PAYMENT SUBMISSION
   ========================================================================== */

async function handlePlaceOrder() {
  if (co.submitting) return;
  co.formError = "";
  renderFormErrorSlot();

  const { items } = getCartPricing();
  if (!items.length) {
    co.formError = "Кошик порожній. Додайте товари перед оформленням.";
    renderFormErrorSlot();
    return;
  }

  if (!state.accessToken && co.authTab === "login") {
    co.formError = "Увійдіть у свій акаунт вище, щоб перевірити об'єднаний кошик перед підтвердженням.";
    renderFormErrorSlot();
    return;
  }

  if (!co.lastName.trim() || !co.firstName.trim()) {
    co.formError = "Вкажіть прізвище та ім'я отримувача.";
    renderFormErrorSlot();
    return;
  }

  const phoneE164 = normalizeUaPhoneE164(co.phone);
  if (!phoneE164) {
    co.formError = "Вкажіть коректний український номер телефону у форматі +380 XX XXX XX XX.";
    renderFormErrorSlot();
    return;
  }

  const isPickup = co.carrier === "Pickup";
  let deliveryCity = null;
  let deliveryBranch = null;
  let streetRef = null;
  let building = null;
  let apartment = null;

  if (!isPickup) {
    if (!co.selectedCity) {
      co.formError = "Оберіть населений пункт зі списку живого пошуку (наприклад, Київ або Львів).";
      renderFormErrorSlot();
      return;
    }
    deliveryCity = co.selectedCity.label || co.selectedCity.name;

    if (co.carrier === "NovaPoshtaCourier") {
      const streetText = (co.selectedStreet || co.streetQuery || "").trim();
      building = co.building.trim();
      apartment = co.apartment.trim() || null;
      if (!streetText) {
        co.formError = "Вкажіть вулицю для кур'єрської доставки.";
        renderFormErrorSlot();
        return;
      }
      if (!building) {
        co.formError = "Вкажіть номер будинку для кур'єрської доставки.";
        renderFormErrorSlot();
        return;
      }
      streetRef = co.selectedStreetRef || null;
      deliveryBranch = `Кур'єр: ${streetText}, буд. ${building}${apartment ? `, кв. ${apartment}` : ""}`;
    } else {
      deliveryBranch = (co.selectedBranch || co.branchQuery || "").trim();
      if (!deliveryBranch) {
        co.formError =
          co.carrier === "NovaPoshtaPostomat"
            ? "Оберіть поштомат зі списку."
            : "Оберіть відділення зі списку.";
        renderFormErrorSlot();
        return;
      }
    }
  }

  co.submitting = true;
  renderSubmitButtonSlot();

  const authOk = await ensureGuestRegisteredForCheckout();
  if (!authOk) {
    co.submitting = false;
    renderFormErrorSlot();
    renderSubmitButtonSlot();
    return;
  }

  const mode = isPickup ? "pickup" : "delivery";
  const pickupId = isPickup ? ensureDefaultPickupLocation() : null;
  const idemKey = getStableIdempotencyKey();

  const orderDraft = {
    promo_code: state.cart.promo_code || null,
    address_id: isPickup ? null : co.selectedSavedAddressId || null,
    idempotency_key: idemKey,
    provider: co.paymentMethod === "cod" ? "cod" : "bogus_bank_sandbox",
    payment_method: co.paymentMethod,
    fulfillment_type: mode,
    pickup_location_id: pickupId,
    carrier: isPickup ? null : co.carrier,
    delivery_city: deliveryCity,
    city_ref: isPickup ? null : co.selectedCity?.delivery_city_ref || co.selectedCity?.ref || null,
    delivery_branch: deliveryBranch,
    warehouse_ref: isPickup || co.carrier === "NovaPoshtaCourier" ? null : co.selectedWarehouseRef || null,
    street_ref: streetRef,
    building,
    apartment,
    recipient_last_name: co.lastName.trim(),
    recipient_first_name: co.firstName.trim(),
    recipient_middle_name: co.middleName.trim() || null,
    recipient_phone: phoneE164,
  };

  co.lastOrderItems = (state.cart.items || []).map((i) => ({
    variant_id: Number(i.variant_id),
    quantity: Number(i.quantity || 1),
  }));
  co.lastOrderDraft = { ...orderDraft };

  try {
    const res = await api.createOrder(orderDraft);
    // Reset idempotency key only after order creation succeeds.
    co.idempotencyKey = null;
    co.idempotencySig = "";

    await actions.refreshAll({
      catalog: true,
      cart: true,
      orders: true,
      addresses: true,
      dbStats: isAdminUser(),
    });

    co.submitting = false;
    if (co.paymentMethod === "cod") {
      co.confirmedOrder = res.order;
      co.confirmedPaid = null;
      co.step = "confirmed";
    } else {
      co.pendingOrder = res.order;
      co.bankDeclined = false;
      co.bankError = "";
      co.bank3dsActive = false;
      co.bank3dsCode = "";
      const holder = composeFullName(co.lastName, co.firstName, co.middleName);
      co.bankHolder = (holder || "CARDHOLDER").toUpperCase();
      co.step = "bank";
    }
    renderCheckout();
  } catch (err) {
    co.submitting = false;
    co.formError = err.message;
    renderFormErrorSlot();
    renderSubmitButtonSlot();
  }
}

async function handleSwitchDeclinedOrderToCod() {
  if (co.switchingToCod || !co.pendingOrder) return;
  co.switchingToCod = true;
  co.bankError = "";
  renderCheckout();

  try {
    const orderItems =
      co.lastOrderItems.length > 0
        ? co.lastOrderItems
        : (co.pendingOrder.items || [])
            .filter((i) => i.variant_id)
            .map((i) => ({ variant_id: Number(i.variant_id), quantity: Number(i.quantity || 1) }));

    await api.cancelOrder(co.pendingOrder.id);

    for (const item of orderItems) {
      await api.upsertCartItem({
        variant_id: item.variant_id,
        quantity: item.quantity,
        mode: "set",
      });
    }
    await refreshCart();

    if (co.lastOrderDraft) {
      const codPayload = {
        ...co.lastOrderDraft,
        idempotency_key: `ct-cod-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
        provider: "cod",
        payment_method: "cod",
      };
      const res = await api.createOrder(codPayload);
      await actions.refreshAll({
        catalog: true,
        cart: true,
        orders: true,
        addresses: true,
        dbStats: isAdminUser(),
      });
      co.pendingOrder = null;
      co.confirmedOrder = res.order;
      co.confirmedPaid = null;
      co.switchingToCod = false;
      co.step = "confirmed";
      showToast("Замовлення переоформлено на оплату при отриманні");
      renderCheckout();
      return;
    }

    // Fallback when resumed from Account > Orders without Step 1 draft in memory.
    co.pendingOrder = null;
    co.paymentMethod = "cod";
    co.switchingToCod = false;
    co.step = "form";
    showToast("Кошик відновлено — підтвердіть замовлення з оплатою при отриманні");
    renderCheckout();
  } catch (err) {
    co.switchingToCod = false;
    co.bankError = err.message || "Не вдалося перейти на оплату при отриманні";
    renderCheckout();
  }
}

async function handleBogusBankSubmit() {
  if (co.bankBusy || !co.pendingOrder) return;
  co.bankError = "";
  co.bankDeclined = false;

  const digits = co.bankCode.replace(/\s+/g, "");
  if (!["1", "2", "3"].includes(digits)) {
    co.bankError =
      "Для тестового шлюзу введіть код сценарію: 1 (успішна оплата), 2 (відмова банку) або 3 (перевірка 3D-Secure).";
    renderCheckout();
    return;
  }

  if (digits === "3" && !co.bank3dsActive) {
    co.bank3dsActive = true;
    co.bank3dsCode = "";
    renderCheckout();
    window.requestAnimationFrame(() => {
      document.getElementById("co-3ds-input")?.focus();
    });
    return;
  }

  if (digits === "3" && co.bank3dsActive && co.bank3dsCode.trim() !== "0000") {
    co.bankError = "Введіть тестовий SMS-код 0000 для підтвердження 3D-Secure.";
    renderCheckout();
    window.requestAnimationFrame(() => {
      document.getElementById("co-3ds-input")?.focus();
    });
    return;
  }

  co.bankBusy = true;
  renderCheckout();

  // PCI DSS SAQ-A: transmit ONLY scenario outcome, never card numbers or CVC.
  const outcome = digits === "2" ? "decline" : "approve";
  try {
    const res = await api.payOrder(co.pendingOrder.id, {
      outcome,
      test_scenario: digits,
    });
    state.orders = res.orders || state.orders;
    await actions.refreshAll({ catalog: true, cart: true, dbStats: isAdminUser() });

    const freshOrder =
      state.orders.find((o) => o.id === co.pendingOrder.id) || co.pendingOrder;
    co.confirmedOrder = freshOrder;
    co.confirmedPaid = res.paid || null;
    co.bankBusy = false;
    co.step = "confirmed";
    renderCheckout();
  } catch (err) {
    co.bankBusy = false;
    co.bankDeclined = err.status === 402 || outcome === "decline";
    co.bankError = err.message || "Оплату відхилено банком";
    renderCheckout();
  }
}

/* ==========================================================================
   STEP 1 SURGICAL RENDERERS (NO FULL-FORM TEARDOWN!)
   ========================================================================== */

function renderContactSection() {
  const section = document.getElementById("co-section-contact");
  if (!section) return;

  const head = el("div", { className: "checkout-section__head" }, [
    el("h3", { className: "checkout-section__title", text: "01 · Отримувач" }),
    !state.accessToken
      ? el("button", {
          className: "text-link",
          text: co.authTab === "register" ? "Вже є акаунт? Увійти" : "Новий покупець",
          attrs: { type: "button" },
          on: {
            click: () => {
              co.authTab = co.authTab === "register" ? "login" : "register";
              co.formError = "";
              co.loginError = "";
              renderContactSection();
              renderFormErrorSlot();
              renderSubmitButtonSlot();
            },
          },
        })
      : el("span", {
          className: "micro-label",
          text: state.user?.email || "",
        }),
  ]);

  if (!state.accessToken && co.authTab === "login") {
    const emailInput = el("input", {
      className: "input",
      attrs: {
        type: "email",
        placeholder: "name@email.com",
        value: co.email,
        autocomplete: "email",
      },
      on: {
        input: (e) => {
          co.email = e.target.value;
        },
        keydown: (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            handleReturningCustomerLogin();
          }
        },
      },
    });
    const passInput = el("input", {
      className: "input",
      attrs: {
        type: "password",
        placeholder: "Ваш пароль",
        value: co.password,
        minlength: 8,
        autocomplete: "current-password",
      },
      on: {
        input: (e) => {
          co.password = e.target.value;
        },
        keydown: (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            handleReturningCustomerLogin();
          }
        },
      },
    });

    const loginBox = el("div", { className: "checkout-login-box" }, [
      el("p", {
        className: "inline-note",
        text: "Увійдіть, щоб завантажити збережені адреси доставки та об'єднати кошик перед підтвердженням.",
      }),
      el("div", { className: "checkout-row-2" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Email" }),
          emailInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Пароль" }),
          passInput,
        ]),
      ]),
      co.loginError ? el("div", { className: "bank-error", text: co.loginError }) : null,
      el("button", {
        className: "btn btn--primary btn--full",
        text: co.loginBusy ? "Вхід..." : "Увійти та завантажити дані",
        attrs: { type: "button", disabled: co.loginBusy },
        on: { click: handleReturningCustomerLogin },
      }),
    ]);

    section.replaceChildren(head, loginBox);
    return;
  }

  const lastNameInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Шевченко",
      value: co.lastName,
      autocomplete: "family-name",
      required: true,
    },
    on: {
      input: (e) => {
        co.lastName = e.target.value;
      },
    },
  });

  const firstNameInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Олена",
      value: co.firstName,
      autocomplete: "given-name",
      required: true,
    },
    on: {
      input: (e) => {
        co.firstName = e.target.value;
      },
    },
  });

  const middleNameInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Володимирівна (за бажанням)",
      value: co.middleName,
      autocomplete: "additional-name",
    },
    on: {
      input: (e) => {
        co.middleName = e.target.value;
      },
    },
  });

  const phoneHint = el("span", {
    className: "field__hint",
    text: co.phone && !isValidUaPhone(co.phone) ? "Потрібно 9 цифр після +380" : "",
  });

  const phoneInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "tel",
      inputmode: "tel",
      placeholder: "+380 67 000 00 00",
      value: co.phone,
      autocomplete: "tel",
      required: true,
    },
    on: {
      focus: (e) => {
        if (!e.target.value.trim()) {
          e.target.value = "+380 ";
          co.phone = "+380 ";
        }
      },
      input: (e) => {
        const formatted = formatUaPhoneDisplay(e.target.value);
        co.phone = formatted;
        e.target.value = formatted;
        const valid = !formatted || isValidUaPhone(formatted);
        phoneHint.textContent = valid ? "" : "Формат: +380 XX XXX XX XX (9 цифр після +380)";
      },
    },
  });

  const children = [
    head,
    el("div", { className: "checkout-row-3" }, [
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Прізвище *" }),
        lastNameInput,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Ім'я *" }),
        firstNameInput,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "По батькові" }),
        middleNameInput,
        el("span", {
          className: "field__hint",
          text: "Рекомендовано для Нової Пошти й Укрпошти",
        }),
      ]),
    ]),
    el("div", { className: "checkout-row-2" }, [
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Телефон *" }),
        phoneInput,
        phoneHint,
      ]),
      !state.accessToken
        ? el("label", { className: "field" }, [
            el("span", { className: "field__label", text: "Email для чека та ТТН *" }),
            el("input", {
              className: "input",
              attrs: {
                type: "email",
                placeholder: "name@email.com",
                value: co.email,
                autocomplete: "email",
                required: true,
              },
              on: {
                input: (e) => {
                  co.email = e.target.value;
                },
              },
            }),
          ])
        : null,
    ]),
  ];

  if (!state.accessToken) {
    children.push(
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Пароль для профілю *" }),
        el("input", {
          className: "input",
          attrs: {
            type: "password",
            placeholder: "Мінімум 8 символів",
            value: co.password,
            minlength: 8,
            autocomplete: "new-password",
            required: true,
          },
          on: {
            input: (e) => {
              co.password = e.target.value;
            },
          },
        }),
      ]),
    );
  }

  section.replaceChildren(...children.filter(Boolean));
}

function applySavedAddress(addr) {
  co.selectedSavedAddressId = addr.id;
  const knownCarriers = new Set([
    "NovaPoshta",
    "NovaPoshtaPostomat",
    "NovaPoshtaCourier",
    "Ukrposhta",
    "Meest",
  ]);
  co.carrier = knownCarriers.has(addr.carrier) ? addr.carrier : "NovaPoshta";
  co.selectedCity = {
    ref: addr.city_ref || "",
    delivery_city_ref: addr.city_ref || "",
    name: addr.city,
    label: addr.city,
  };
  co.cityQuery = addr.city;
  co.cityDropdownOpen = false;

  if (co.carrier === "NovaPoshtaCourier") {
    co.selectedStreet = addr.branch_or_street || "";
    co.streetQuery = addr.branch_or_street || "";
    co.selectedBranch = "";
    co.branchQuery = "";
  } else {
    co.selectedBranch = addr.branch_or_street || "";
    co.branchQuery = addr.branch_or_street || "";
    co.selectedWarehouseRef = addr.warehouse_ref || null;
  }

  if (addr.recipient_name && !co.lastName && !co.firstName) {
    const split = splitUserName({ full_name: addr.recipient_name });
    co.lastName = split.lastName;
    co.firstName = split.firstName;
    co.middleName = split.middleName;
    renderContactSection();
  }
  if (addr.recipient_phone && !co.phone) {
    co.phone = formatUaPhoneDisplay(addr.recipient_phone);
    renderContactSection();
  }

  persistFulfillment("delivery", state.cart.pickup_location_id);
  refreshCart().then(() => {
    renderDeliveryFeeBadge();
    renderSummarySlot();
    renderSubmitButtonSlot();
  });
  renderSavedAddressesSlot();
  renderCarrierTabsSlot();
  renderDeliveryDynamicSlot();
  renderPaymentSection();
}

function renderSavedAddressesSlot() {
  const slot = document.getElementById("co-saved-addresses-slot");
  if (!slot) return;

  if (!state.accessToken || !state.addresses.length) {
    slot.replaceChildren();
    slot.hidden = true;
    return;
  }

  slot.hidden = false;
  const pills = state.addresses.map((addr) => {
    const isActive = co.selectedSavedAddressId === addr.id && co.carrier !== "Pickup";
    const shortCarrier = formatCarrierLabel(addr.carrier).split(" · ")[0];
    return el(
      "button",
      {
        className: isActive ? "saved-addr-pill is-selected" : "saved-addr-pill",
        attrs: { type: "button" },
        on: { click: () => applySavedAddress(addr) },
      },
      [
        el("span", { className: "saved-addr-pill__tag", text: shortCarrier }),
        el("span", {
          className: "saved-addr-pill__text",
          text: `${addr.city} · ${addr.branch_or_street}`,
        }),
      ],
    );
  });

  pills.push(
    el("button", {
      className: co.selectedSavedAddressId === null ? "saved-addr-pill is-selected" : "saved-addr-pill",
      text: "+ Нова адреса",
      attrs: { type: "button" },
      on: {
        click: () => {
          co.selectedSavedAddressId = null;
          co.selectedCity = null;
          co.cityQuery = "";
          co.selectedBranch = "";
          co.selectedWarehouseRef = null;
          co.branchQuery = "";
          co.selectedStreet = "";
          co.selectedStreetRef = null;
          co.streetQuery = "";
          co.building = "";
          co.apartment = "";
          renderSavedAddressesSlot();
          renderDeliveryDynamicSlot();
        },
      },
    }),
  );

  slot.replaceChildren(
    el("span", { className: "field__label", text: "Збережені адреси" }),
    el("div", { className: "saved-addr-list" }, pills),
  );
}

function renderDeliveryFeeBadge() {
  const badge = document.getElementById("co-delivery-fee-badge");
  if (!badge) return;
  const { items, deliveryCost } = getCartPricing();
  if (!items.length) {
    badge.textContent = "0 UAH";
    return;
  }
  if (co.carrier === "Pickup") {
    badge.textContent = "Самовивіз · 0 UAH";
  } else if (deliveryCost === 0) {
    badge.textContent = "Безкоштовно · 0 UAH";
  } else {
    badge.textContent = `${formatUAH(deliveryCost)} · 0 від 4 000`;
  }
}

async function selectCarrier(nextCarrier) {
  co.carrier = nextCarrier;
  co.selectedSavedAddressId = null;
  co.selectedBranch = "";
  co.selectedWarehouseRef = null;
  co.branchQuery = "";
  co.branchResults = [];
  co.branchSearched = false;
  co.branchDropdownOpen = false;
  co.streetDropdownOpen = false;

  const isPickup = nextCarrier === "Pickup";
  persistFulfillment(
    isPickup ? "pickup" : "delivery",
    isPickup ? ensureDefaultPickupLocation() : state.cart.pickup_location_id,
  );

  renderSavedAddressesSlot();
  renderCarrierTabsSlot();
  renderDeliveryDynamicSlot();
  renderPaymentSection();

  await refreshCart();
  renderDeliveryFeeBadge();
  renderSummarySlot();
  renderSubmitButtonSlot();

  if (!isPickup && co.selectedCity && nextCarrier !== "NovaPoshtaCourier") {
    fetchWarehousesLive();
  }
}

function renderCarrierTabsSlot() {
  const slot = document.getElementById("co-carrier-tabs-slot");
  if (!slot) return;

  const isNP = co.carrier.startsWith("NovaPoshta");
  const primaryRow = el(
    "div",
    { className: "carrier-tabs", attrs: { role: "tablist" } },
    PRIMARY_CARRIERS.map((tab) => {
      const isSelected =
        tab.id === "NovaPoshtaGroup" ? isNP : co.carrier === tab.defaultCarrier;
      return el("button", {
        className: isSelected ? "carrier-tab is-selected" : "carrier-tab",
        text: tab.label,
        attrs: { type: "button", role: "tab", "aria-selected": String(isSelected) },
        on: {
          click: () => {
            if (tab.id === "NovaPoshtaGroup" && isNP) return;
            selectCarrier(tab.defaultCarrier);
          },
        },
      });
    }),
  );

  const nodes = [primaryRow];
  if (isNP) {
    nodes.push(
      el(
        "div",
        { className: "carrier-submodes", attrs: { role: "radiogroup", "aria-label": "Тип доставки Новою Поштою" } },
        NP_SUBMODES.map((sub) =>
          el("button", {
            className: co.carrier === sub.id ? "submode-pill is-selected" : "submode-pill",
            text: sub.label,
            attrs: { type: "button", "aria-pressed": String(co.carrier === sub.id) },
            on: {
              click: () => {
                if (co.carrier !== sub.id) selectCarrier(sub.id);
              },
            },
          }),
        ),
      ),
    );
  }

  slot.replaceChildren(...nodes);
}

function renderDeliveryDynamicSlot() {
  const slot = document.getElementById("co-delivery-dynamic-slot");
  if (!slot) return;

  if (co.carrier === "Pickup") {
    const stores = getStoreLocations();
    const activeId = ensureDefaultPickupLocation();

    const cards = stores.map((store) => {
      const isSelected = Number(store.id) === Number(activeId);
      const readiness = checkStoreReadiness(store.id);
      return el(
        "button",
        {
          className: isSelected ? "pickup-store-card is-selected" : "pickup-store-card",
          attrs: { type: "button" },
          on: {
            click: async () => {
              persistFulfillment("pickup", store.id);
              await refreshCart();
              renderDeliveryDynamicSlot();
              renderDeliveryFeeBadge();
              renderSummarySlot();
              renderSubmitButtonSlot();
            },
          },
        },
        [
          el("div", { className: "pickup-store-card__top" }, [
            el("span", { className: "pickup-store-card__city", text: store.city }),
            el("span", {
              className: readiness.ok
                ? "pickup-store-card__stock is-ok"
                : "pickup-store-card__stock is-warn",
              text: readiness.ok ? "Усе в наявності" : `Немає ${readiness.missingCount} поз.`,
            }),
          ]),
          el("div", { className: "pickup-store-card__addr", text: store.address }),
          el("div", { className: "pickup-store-card__meta", text: "Готово за 15 хв · 0 UAH" }),
        ],
      );
    });

    slot.replaceChildren(
      el("span", { className: "field__label", text: "Оберіть простір CORPUS TERRAE" }),
      el("div", { className: "pickup-store-grid" }, cards),
    );
    return;
  }

  const fields = [];

  // 1. Live City Field
  if (co.selectedCity) {
    fields.push(
      el("div", { className: "field" }, [
        el("span", { className: "field__label", text: "Населений пункт" }),
        el("div", { className: "selected-pill" }, [
          el("span", { text: co.selectedCity.label || co.selectedCity.name }),
          el("button", {
            className: "selected-pill__clear",
            text: "Змінити",
            attrs: { type: "button" },
            on: {
              click: () => {
                co.selectedCity = null;
                co.cityQuery = "";
                co.cityResults = [];
                co.citySearched = false;
                co.selectedBranch = "";
                co.selectedWarehouseRef = null;
                co.branchQuery = "";
                co.branchResults = [];
                co.selectedStreet = "";
                co.selectedStreetRef = null;
                co.streetQuery = "";
                co.streetResults = [];
                co.selectedSavedAddressId = null;
                renderSavedAddressesSlot();
                renderDeliveryDynamicSlot();
                document.getElementById("co-city-input")?.focus();
              },
            },
          }),
        ]),
      ]),
    );
  } else {
    const cityInput = el("input", {
      className: "input",
      attrs: {
        id: "co-city-input",
        type: "text",
        placeholder: "Введіть від 2 літер (наприклад: Льв, Вінн, Київ...)",
        value: co.cityQuery,
        autocomplete: "off",
      },
      on: {
        focus: () => {
          co.cityDropdownOpen = true;
          if (!co.cityResults.length && !co.cityLoading) {
            fetchCitiesLive(co.cityQuery);
          } else {
            renderCityDropdown();
          }
        },
        input: (e) => {
          co.cityQuery = e.target.value;
          co.cityDropdownOpen = true;
          window.clearTimeout(cityTimer);
          const trimmed = co.cityQuery.trim();
          if (trimmed.length === 1) {
            co.cityLoading = false;
            renderCityDropdown();
            return;
          }
          cityTimer = window.setTimeout(() => fetchCitiesLive(trimmed), 200);
        },
      },
    });
    fields.push(
      el("div", { className: "field ac-wrap" }, [
        el("span", { className: "field__label", text: "Населений пункт *" }),
        cityInput,
        el("div", {
          className: "ac-dropdown",
          attrs: { id: "co-city-dropdown", role: "listbox", hidden: true },
        }),
      ]),
    );
  }

  // 2. Branch / Postomat OR Courier Live Street + Building + Apartment
  if (co.selectedCity) {
    if (co.carrier === "NovaPoshtaCourier") {
      if (co.selectedStreet) {
        fields.push(
          el("div", { className: "field" }, [
            el("span", { className: "field__label", text: "Вулиця *" }),
            el("div", { className: "selected-pill" }, [
              el("span", { text: co.selectedStreet }),
              el("button", {
                className: "selected-pill__clear",
                text: "Змінити",
                attrs: { type: "button" },
                on: {
                  click: () => {
                    co.selectedStreet = "";
                    co.selectedStreetRef = null;
                    co.streetQuery = "";
                    co.streetResults = [];
                    renderDeliveryDynamicSlot();
                    document.getElementById("co-street-input")?.focus();
                  },
                },
              }),
            ]),
          ]),
        );
      } else {
        const streetInput = el("input", {
          className: "input",
          attrs: {
            id: "co-street-input",
            type: "text",
            placeholder: "Почніть вводити вулицю (від 2 літер)...",
            value: co.streetQuery,
            autocomplete: "off",
          },
          on: {
            focus: () => {
              if (co.streetQuery.trim().length >= 2) {
                co.streetDropdownOpen = true;
                renderStreetDropdown();
              }
            },
            input: (e) => {
              co.streetQuery = e.target.value;
              window.clearTimeout(streetTimer);
              streetTimer = window.setTimeout(() => fetchStreetsLive(co.streetQuery), 220);
            },
          },
        });
        fields.push(
          el("div", { className: "field ac-wrap" }, [
            el("span", { className: "field__label", text: "Вулиця (живий пошук) *" }),
            streetInput,
            el("div", {
              className: "ac-dropdown",
              attrs: { id: "co-street-dropdown", role: "listbox", hidden: true },
            }),
          ]),
        );
      }

      fields.push(
        el("div", { className: "checkout-row-2" }, [
          el("label", { className: "field" }, [
            el("span", { className: "field__label", text: "Будинок *" }),
            el("input", {
              className: "input",
              attrs: {
                id: "co-building-input",
                type: "text",
                placeholder: "21А",
                value: co.building,
                required: true,
              },
              on: {
                input: (e) => {
                  co.building = e.target.value;
                },
              },
            }),
          ]),
          el("label", { className: "field" }, [
            el("span", { className: "field__label", text: "Квартира" }),
            el("input", {
              className: "input",
              attrs: {
                type: "text",
                placeholder: "14 (не обов'язково)",
                value: co.apartment,
              },
              on: {
                input: (e) => {
                  co.apartment = e.target.value;
                },
              },
            }),
          ]),
        ]),
      );
    } else if (co.selectedBranch) {
      const label =
        co.carrier === "NovaPoshtaPostomat"
          ? "Обраний поштомат"
          : `Обране відділення (${formatCarrierLabel(co.carrier).split(" · ")[0]})`;
      fields.push(
        el("div", { className: "field" }, [
          el("span", { className: "field__label", text: label }),
          el("div", { className: "selected-pill" }, [
            el("span", { text: co.selectedBranch }),
            el("button", {
              className: "selected-pill__clear",
              text: "Змінити",
              attrs: { type: "button" },
              on: {
                click: () => {
                  co.selectedBranch = "";
                  co.selectedWarehouseRef = null;
                  co.branchQuery = "";
                  co.selectedSavedAddressId = null;
                  renderSavedAddressesSlot();
                  renderDeliveryDynamicSlot();
                  fetchWarehousesLive();
                  document.getElementById("co-branch-input")?.focus();
                },
              },
            }),
          ]),
        ]),
      );
    } else {
      const branchLabel =
        co.carrier === "NovaPoshtaPostomat"
          ? "Поштомат Нової Пошти *"
          : co.carrier === "Ukrposhta"
            ? "Відділення Укрпошти (індекс або вулиця) *"
            : co.carrier === "Meest"
              ? "Відділення Meest *"
              : "Відділення Нової Пошти *";

      const branchInput = el("input", {
        className: "input",
        attrs: {
          id: "co-branch-input",
          type: "text",
          placeholder: "Введіть номер, вулицю або індекс...",
          value: co.branchQuery,
          autocomplete: "off",
        },
        on: {
          focus: () => {
            co.branchDropdownOpen = true;
            if (!co.branchResults.length && !co.branchLoading) {
              fetchWarehousesLive();
            } else {
              renderBranchDropdown();
            }
          },
          input: (e) => {
            co.branchQuery = e.target.value;
            co.branchDropdownOpen = true;
            window.clearTimeout(branchTimer);
            branchTimer = window.setTimeout(() => fetchWarehousesLive(), 240);
          },
        },
      });

      fields.push(
        el("div", { className: "field ac-wrap" }, [
          el("span", { className: "field__label", text: branchLabel }),
          branchInput,
          el("div", {
            className: "ac-dropdown",
            attrs: { id: "co-branch-dropdown", role: "listbox", hidden: true },
          }),
        ]),
      );
    }
  }

  slot.replaceChildren(...fields);
  if (co.cityDropdownOpen) renderCityDropdown();
  if (co.branchDropdownOpen) renderBranchDropdown();
  if (co.streetDropdownOpen) renderStreetDropdown();
}

function renderPaymentSection() {
  const slot = document.getElementById("co-payment-options-slot");
  if (!slot) return;
  const isPickup = co.carrier === "Pickup";

  const cardBtn = el(
    "button",
    {
      className: co.paymentMethod === "online_card" ? "option-card is-selected" : "option-card",
      attrs: { type: "button" },
      on: {
        click: () => {
          co.paymentMethod = "online_card";
          renderPaymentSection();
          renderSubmitButtonSlot();
        },
      },
    },
    [
      el("div", { className: "option-card__left" }, [
        el("span", { className: "option-card__radio" }),
        el("div", {}, [
          el("div", { className: "option-card__title", text: "Оплата карткою онлайн" }),
          el("div", {
            className: "option-card__sub",
            text: "Тестовий платіжний шлюз · Visa / Mastercard · дані картки не зберігаються",
          }),
        ]),
      ]),
      el("span", { className: "option-card__price", text: "Онлайн" }),
    ],
  );

  const codBtn = el(
    "button",
    {
      className: co.paymentMethod === "cod" ? "option-card is-selected" : "option-card",
      attrs: { type: "button" },
      on: {
        click: () => {
          co.paymentMethod = "cod";
          renderPaymentSection();
          renderSubmitButtonSlot();
        },
      },
    },
    [
      el("div", { className: "option-card__left" }, [
        el("span", { className: "option-card__radio" }),
        el("div", {}, [
          el("div", { className: "option-card__title", text: "Оплата при отриманні" }),
          el("div", {
            className: "option-card__sub",
            text: isPickup
              ? "Оплата карткою або готівкою при отриманні в просторі"
              : "Післяплата у відділенні або кур'єру після огляду",
          }),
        ]),
      ]),
      el("span", { className: "option-card__price", text: "При отриманні" }),
    ],
  );

  slot.replaceChildren(el("div", { className: "option-stack" }, [cardBtn, codBtn]));
}

function renderFormErrorSlot() {
  const slot = document.getElementById("co-form-error-slot");
  if (!slot) return;
  if (!co.formError) {
    slot.replaceChildren();
    slot.hidden = true;
    return;
  }
  slot.hidden = false;
  slot.replaceChildren(el("div", { className: "bank-error", text: co.formError }));
}

function renderSubmitButtonSlot() {
  const slot = document.getElementById("co-submit-slot");
  if (!slot) return;

  const { items, total } = getCartPricing();
  const isWaitingLogin = !state.accessToken && co.authTab === "login";
  const label = co.submitting
    ? "Оформлення замовлення..."
    : co.paymentMethod === "cod"
      ? `Підтвердити замовлення · ${formatUAH(total)}`
      : `Перейти до оплати · ${formatUAH(total)}`;

  slot.replaceChildren(
    el("button", {
      className: "btn btn--primary btn--full",
      text: label,
      attrs: {
        type: "button",
        disabled: co.submitting || !items.length || isWaitingLogin,
      },
      on: { click: handlePlaceOrder },
    }),
  );
}

function renderSummarySlot() {
  const slot = document.getElementById("co-summary-slot");
  if (!slot) return;

  const { items, subtotal, discount, deliveryCost, total } = getCartPricing();
  const isPickup = co.carrier === "Pickup";
  const activePickupId = isPickup ? ensureDefaultPickupLocation() : null;
  const activeStore = activePickupId
    ? state.locations.find((l) => Number(l.id) === Number(activePickupId))
    : null;

  const promoInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Промокод",
      value: state.promoInput || "",
    },
    on: {
      input: (e) => {
        state.promoInput = e.target.value.trim().toUpperCase();
      },
      keydown: (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          applyPromo();
        }
      },
    },
  });

  const applyPromo = async () => {
    persistPromoInput(promoInput.value);
    await refreshCart();
    renderDeliveryFeeBadge();
    renderSummarySlot();
    renderSubmitButtonSlot();
  };

  const itemRows = items.map((item) => {
    const prod = findProductById(item.product_id);
    const imgSrc =
      typeof item.primary_image === "string" && item.primary_image.startsWith("/static/")
        ? item.primary_image
        : resolveProductImage(prod);

    let stockBadge = null;
    if (isPickup && activePickupId) {
      const storeQty = getStoreStockForVariant(item.variant_id, activePickupId);
      const avail = storeQty !== null ? storeQty : Number(item.available_qty ?? 0);
      const enough = avail >= Number(item.quantity || 1);
      stockBadge = el("div", {
        className: enough ? "summary-item__stock is-ok" : "summary-item__stock is-err",
        text: enough
          ? `${activeStore?.city || "Простір"}: в наявності (${avail} шт.)`
          : `${activeStore?.city || "Простір"}: доступно ${avail} шт.`,
      });
    }

    return el("div", { className: "summary-item" }, [
      el("div", { className: "summary-item__thumb" }, [
        el("img", {
          attrs: { src: imgSrc, alt: item.product_name, loading: "lazy", decoding: "async" },
        }),
      ]),
      el("div", {}, [
        el("div", { className: "summary-item__title", text: item.product_name }),
        el("div", {
          className: "summary-item__meta",
          text: `${item.size} · ${item.color} × ${item.quantity}`,
        }),
        stockBadge,
      ]),
      el("span", { className: "summary-item__price tabular", text: formatUAH(item.line_total) }),
    ]);
  });

  const mobileToggleBtn = el("button", {
    className: "summary-mobile-toggle",
    attrs: {
      type: "button",
      "aria-expanded": String(co.mobileSummaryExpanded),
    },
    on: {
      click: () => {
        co.mobileSummaryExpanded = !co.mobileSummaryExpanded;
        renderSummarySlot();
      },
    },
  }, [
    el("span", {
      className: "micro-label",
      text: `Ваше замовлення (${items.length} поз.) · ${co.mobileSummaryExpanded ? "Сховати" : "Показати склад"}`,
    }),
    el("span", { className: "summary-mobile-toggle__total tabular", text: formatUAH(total) }),
  ]);

  const bodyClass = co.mobileSummaryExpanded
    ? "checkout-summary__body is-expanded"
    : "checkout-summary__body";

  slot.replaceChildren(
    mobileToggleBtn,
    el("div", { className: "checkout-section__head checkout-summary__desktop-head" }, [
      el("span", { className: "micro-label", text: "Ваше замовлення" }),
      el("span", { className: "micro-label tabular", text: `${items.length} поз.` }),
    ]),
    el("div", { className: bodyClass }, [
      items.length
        ? el("div", { className: "summary-items-list" }, itemRows)
        : el("p", { className: "inline-note", text: "Кошик порожній." }),
      el("div", { className: "promo-row" }, [
        promoInput,
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "OK",
          attrs: { type: "button" },
          on: { click: applyPromo },
        }),
      ]),
      state.cart.promo_error
        ? el("div", { className: "inline-error", text: state.cart.promo_error })
        : state.cart.promo_code
          ? el("div", {
              className: "inline-success",
              text: `Промокод ${state.cart.promo_code}: −${formatUAH(discount)}`,
            })
          : null,
      el("div", { className: "totals-stack" }, [
        el("div", { className: "totals-row" }, [
          el("span", { text: "Товари" }),
          el("span", { className: "tabular", text: formatUAH(subtotal) }),
        ]),
        discount > 0
          ? el("div", { className: "totals-row" }, [
              el("span", { text: `Знижка (${state.cart.promo_code})` }),
              el("span", { className: "tabular", text: `−${formatUAH(discount)}` }),
            ])
          : null,
        el("div", { className: "totals-row" }, [
          el("span", { text: isPickup ? "Самовивіз" : "Доставка" }),
          el("span", {
            className: "tabular",
            text: deliveryCost === 0 ? "0 UAH" : formatUAH(deliveryCost),
          }),
        ]),
        el("div", { className: "totals-row totals-row--grand" }, [
          el("span", { text: "До сплати" }),
          el("span", { className: "tabular", text: formatUAH(total) }),
        ]),
      ]),
    ]),
  );
}

function mountStep1Shell(body) {
  const deliveryHead = el("div", { className: "checkout-section__head" }, [
    el("h3", { className: "checkout-section__title", text: "02 · Доставка" }),
    el("span", {
      className: "micro-label tabular",
      attrs: { id: "co-delivery-fee-badge" },
    }),
  ]);

  const formCol = el("div", { className: "checkout-form-col" }, [
    el("section", { className: "checkout-section", attrs: { id: "co-section-contact" } }),
    el("section", { className: "checkout-section", attrs: { id: "co-section-delivery" } }, [
      deliveryHead,
      el("div", { className: "saved-addr-wrap", attrs: { id: "co-saved-addresses-slot", hidden: true } }),
      el("div", { attrs: { id: "co-carrier-tabs-slot" } }),
      el("div", { className: "delivery-dynamic", attrs: { id: "co-delivery-dynamic-slot" } }),
    ]),
    el("section", { className: "checkout-section", attrs: { id: "co-section-payment" } }, [
      el("h3", { className: "checkout-section__title", text: "03 · Оплата" }),
      el("div", { attrs: { id: "co-payment-options-slot" } }),
      el("div", { attrs: { id: "co-form-error-slot", hidden: true } }),
      el("div", { attrs: { id: "co-submit-slot" } }),
    ]),
  ]);

  const summaryCol = el("aside", {
    className: "checkout-summary",
    attrs: { id: "co-summary-slot" },
  });

  body.replaceChildren(el("div", { className: "checkout-grid" }, [formCol, summaryCol]));

  renderContactSection();
  renderDeliveryFeeBadge();
  renderSavedAddressesSlot();
  renderCarrierTabsSlot();
  renderDeliveryDynamicSlot();
  renderPaymentSection();
  renderFormErrorSlot();
  renderSubmitButtonSlot();
  renderSummarySlot();
}

/* ==========================================================================
   STEP 2 · CORPUS BANK (EXTERNAL PSP :8101) + BOGUS BANK SANDBOX (PCI SAQ-A)
   ========================================================================== */

let bankPollTimer = null;
let bankMessageBound = false;

export function stopBankPolling() {
  if (bankPollTimer) {
    window.clearInterval(bankPollTimer);
    bankPollTimer = null;
  }
}

function isAllowedBankOrigin(origin) {
  if (!origin) return false;
  const allowed = new Set();
  const candidates = [getBankPublicUrl(), co.bankSession?.payment_url];
  for (const rawUrl of candidates) {
    if (!rawUrl) continue;
    try {
      const parsed = new URL(rawUrl);
      allowed.add(parsed.origin);
      if (parsed.hostname === "127.0.0.1") {
        allowed.add(`${parsed.protocol}//localhost${parsed.port ? `:${parsed.port}` : ""}`);
      } else if (parsed.hostname === "localhost") {
        allowed.add(`${parsed.protocol}//127.0.0.1${parsed.port ? `:${parsed.port}` : ""}`);
      }
    } catch {
      // Ignore malformed bank URL
    }
  }
  return allowed.has(origin);
}

async function checkOrderPaidFromBank(orderId, bankReceiptCode = null) {
  if (!state.accessToken || co.step !== "bank" || !co.pendingOrder) return false;
  if (Number(co.pendingOrder.id) !== Number(orderId)) return false;
  try {
    const res = await api.getOrders();
    state.orders = res.orders || state.orders;
    const fresh = state.orders.find((o) => Number(o.id) === Number(orderId));
    if (fresh && fresh.status === "paid") {
      stopBankPolling();
      await actions.refreshAll({ catalog: true, cart: true, dbStats: isAdminUser() });
      co.confirmedOrder = fresh;
      const sellReceipt =
        (fresh.receipts || []).find((r) => r.receipt_type === "sell") ||
        (fresh.receipts || [])[0] ||
        null;
      co.confirmedPaid = {
        shipment: fresh.shipment || null,
        receipt: sellReceipt,
        bank_receipt_code: bankReceiptCode || null,
      };
      co.bankBusy = false;
      co.bankWaitingExternal = false;
      co.step = "confirmed";
      renderCheckout();
      showToast(`Оплату замовлення №${orderId} підтверджено через CORPUS BANK!`);
      return true;
    }
  } catch {
    // Ignore transient polling hiccups
  }
  return false;
}

function bindBankMessageListener() {
  if (bankMessageBound) return;
  bankMessageBound = true;
  window.addEventListener("message", (event) => {
    if (!isAllowedBankOrigin(event.origin)) return;
    const data = event.data;
    if (data && data.type === "CORPUS_BANK_PAID" && data.order_id) {
      checkOrderPaidFromBank(data.order_id, data.bank_receipt_code || null);
    }
  });
}

async function handleOpenCorpusBank() {
  if (!co.pendingOrder) return;
  bindBankMessageListener();
  co.bankBusy = true;
  co.bankError = "";
  renderCheckout();

  try {
    const session = await api.createBankSession(co.pendingOrder.id);
    co.bankSession = session;
    co.bankBusy = false;
    co.bankWaitingExternal = true;
    renderCheckout();

    const popup = window.open(session.payment_url, "corpus_bank_pay", "noopener=no");
    if (!popup) {
      showToast("Дозвольте спливаючі вікна або натисніть «Відкрити CORPUS BANK ↗»");
    }

    stopBankPolling();
    bankPollTimer = window.setInterval(() => {
      if (co.step !== "bank" || !co.pendingOrder) {
        stopBankPolling();
        return;
      }
      checkOrderPaidFromBank(co.pendingOrder.id);
    }, 2000);
  } catch (err) {
    co.bankBusy = false;
    co.bankWaitingExternal = false;
    co.bankError = err.message || "Не вдалося відкрити сесію CORPUS BANK";
    renderCheckout();
  }
}

function syncBankChipsActive() {
  const clean = co.bankCode.replace(/\s+/g, "");
  document.querySelectorAll("[data-bank-scenario]").forEach((chip) => {
    chip.classList.toggle("is-active", chip.dataset.bankScenario === clean);
  });
}

function buildStep2Payment() {
  const order = co.pendingOrder;
  const totalLabel = formatUAH(order ? order.total : 0);

  const chipMeta = [
    { code: "1", label: "1 · Успішна оплата" },
    { code: "2", label: "2 · Відмова банку" },
    { code: "3", label: "3 · 3D-Secure" },
  ];

  const codeInput = el("input", {
    className: "input tabular",
    attrs: {
      id: "co-bank-code-input",
      type: "text",
      inputmode: "numeric",
      autocomplete: "off",
      placeholder: "1 (успіх), 2 (відмова) або 3 (3D-Secure)",
      value: co.bankCode,
    },
    on: {
      input: (e) => {
        co.bankCode = e.target.value;
        syncBankChipsActive();
      },
    },
  });

  const scenarios = el(
    "div",
    { className: "bank-scenarios" },
    chipMeta.map((item) =>
      el("button", {
        className: co.bankCode.trim() === item.code ? "bank-chip is-active" : "bank-chip",
        text: item.label,
        dataset: { bankScenario: item.code },
        attrs: { type: "button" },
        on: {
          click: () => {
            co.bankCode = item.code;
            co.bank3dsActive = false;
            co.bankError = "";
            co.bankDeclined = false;
            codeInput.value = item.code;
            syncBankChipsActive();
            renderCheckout();
          },
        },
      }),
    ),
  );

  const corpusBankBoxChildren = [
    el("div", { className: "checkout-section__head" }, [
      el("strong", { text: "CORPUS BANK · Реальний баланс і HMAC Webhook" }),
      el("span", { className: "micro-label", text: ":8101" }),
    ]),
    el("p", {
      className: "inline-note",
      text: "Відкриє незалежний віртуальний банк із реальними балансами карток, списанням у bank_db, банківською квитанцією та сповіщенням на Mac.",
    }),
    el("button", {
      className: "btn btn--primary btn--full",
      text: co.bankBusy
        ? "Створення інвойсу в CORPUS BANK..."
        : `Оплатити через CORPUS BANK · ${totalLabel}`,
      attrs: { type: "button", disabled: co.bankBusy || co.switchingToCod },
      on: { click: handleOpenCorpusBank },
    }),
  ];

  if (co.bankWaitingExternal && co.bankSession?.payment_url) {
    corpusBankBoxChildren.push(
      el("div", { className: "inline-success" }, [
        el("span", {
          text: "Очікуємо підтвердження оплати від CORPUS BANK (авто-перевірка кожні 2 сек)… ",
        }),
      ]),
      el("div", { className: "confirm-actions" }, [
        el("a", {
          className: "btn btn--outline btn--sm",
          text: "Відкрити сторінку банку ↗",
          attrs: {
            href: co.bankSession.payment_url,
            target: "_blank",
            rel: "noopener noreferrer",
          },
        }),
        el("button", {
          className: "btn btn--subtle btn--sm",
          text: "Я вже оплатив · Перевірити",
          attrs: { type: "button" },
          on: { click: () => checkOrderPaidFromBank(order.id) },
        }),
      ]),
    );
  }

  const sandboxChildren = [
    el("div", { className: "field" }, [
      el("span", {
        className: "field__label",
        text: "Або швидкий тест-симулятор (Bogus Bank без списання балансу)",
      }),
      scenarios,
    ]),
    el("label", { className: "field" }, [
      el("span", {
        className: "field__label",
        text: "Код сценарію (1, 2 або 3)",
      }),
      codeInput,
    ]),
  ];

  if (co.bank3dsActive) {
    sandboxChildren.push(
      el("label", { className: "field" }, [
        el("span", {
          className: "field__label",
          text: "Підтвердження 3D-Secure · Введіть тестовий SMS-код 0000",
        }),
        el("input", {
          className: "input tabular",
          attrs: {
            id: "co-3ds-input",
            type: "text",
            inputmode: "numeric",
            placeholder: "0000",
            value: co.bank3dsCode,
            autocomplete: "one-time-code",
          },
          on: {
            input: (e) => {
              co.bank3dsCode = e.target.value;
            },
            keydown: (e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                handleBogusBankSubmit();
              }
            },
          },
        }),
      ]),
    );
  }

  sandboxChildren.push(
    el("button", {
      className: "btn btn--outline btn--full btn--sm",
      text: co.bankBusy
        ? "Обробка транзакції..."
        : co.bank3dsActive
          ? `Підтвердити 3D-Secure · ${totalLabel}`
          : `Симулятор Bogus Bank · ${totalLabel}`,
      attrs: { type: "button", disabled: co.bankBusy || co.switchingToCod },
      on: { click: handleBogusBankSubmit },
    }),
  );

  const bodyChildren = [
    el("div", { className: "checkout-section", attrs: { style: "padding:14px;border:1px solid var(--hairline);margin-bottom:14px;display:flex;flex-direction:column;gap:10px" } }, corpusBankBoxChildren),
  ];

  if (co.bankError) {
    bodyChildren.push(el("div", { className: "bank-error", text: co.bankError }));
  }

  if (co.bankDeclined) {
    bodyChildren.push(
      el("div", { className: "bank-cod-fallback" }, [
        el("p", {
          className: "inline-note",
          text: "Картку відхилено? Поповніть рахунок у CORPUS BANK або перейдіть на оплату при отриманні.",
        }),
        el("button", {
          className: "btn btn--outline btn--full btn--sm",
          text: co.switchingToCod
            ? "Переоформлення..."
            : "Перейти на оплату при отриманні",
          attrs: { type: "button", disabled: co.switchingToCod },
          on: { click: handleSwitchDeclinedOrderToCod },
        }),
      ]),
    );
  }

  bodyChildren.push(
    el("details", { attrs: { style: "border:1px solid var(--hairline);padding:10px 12px" } }, [
      el("summary", {
        className: "micro-label",
        text: "Тестовий симулятор Bogus Bank (альтернатива)",
        attrs: { style: "cursor:pointer" },
      }),
      el("div", { attrs: { style: "margin-top:12px;display:flex;flex-direction:column;gap:10px" } }, sandboxChildren),
    ]),
    el("button", {
      className: "btn btn--subtle btn--full btn--sm",
      text: "Оплатити пізніше (резерв 15 хв)",
      attrs: { type: "button", disabled: co.bankBusy || co.switchingToCod },
      on: {
        click: () => {
          stopBankPolling();
          actions.openAccount("orders");
        },
      },
    }),
  );

  return el("div", { className: "bank-shell" }, [
    el("div", { className: "bank-banner" }, [
      el("span", { text: "CORPUS BANK PSP (:8101) · РЕАЛЬНИЙ БАЛАНС + HMAC" }),
      el("span", { text: "PCI DSS SAQ-A" }),
    ]),
    el("div", { className: "bank-head" }, [
      el("div", {}, [
        el("div", { className: "bank-brand", text: "CORPUS TERRAE" }),
        el("div", {
          className: "inline-note",
          text: `Замовлення №${order ? order.id : "—"} · вибір картки та миттєва квитанція`,
        }),
      ]),
      el("span", { className: "bank-amount tabular", text: totalLabel }),
    ]),
    el("div", { className: "bank-body" }, bodyChildren),
  ]);
}

/* ==========================================================================
   STEP 3 · ORDER CONFIRMED RECEIPT SCREEN
   ========================================================================== */

function buildStep3Confirmed() {
  const order = co.confirmedOrder;
  const paid = co.confirmedPaid;
  const ship = (paid && paid.shipment) || (order && order.shipment) || {};
  const receipt = paid && paid.receipt;
  const isCod = !paid && order && order.status === "packing";

  return el("div", { className: "confirm-shell" }, [
    el("span", {
      className: "micro-label",
      text: isCod ? "Замовлення прийнято в роботу" : "Оплату підтверджено",
    }),
    el("h2", {
      className: "confirm-title",
      text: `Замовлення №${order ? order.id : ""}`,
    }),
    el("p", {
      className: "archive-opener__sub",
      text: isCod
        ? "Ми зарезервували позиції та підготували відправлення. Оплата відбудеться при отриманні."
        : "Оплата пройшла успішно. Сформовано фіскальний чек ПРРО та дані для отримання.",
    }),
    el("div", { className: "confirm-meta" }, [
      el("div", {}, [
        el("div", { className: "confirm-meta__label", text: "Доставка" }),
        el("div", {
          className: "confirm-meta__val",
          text:
            ship.fulfillment_type === "pickup"
              ? `Самовивіз · ${ship.source_location_name || "Простір CORPUS TERRAE"}`
              : `${formatCarrierLabel(ship.carrier)} · ${ship.city_and_branch || "Обране відділення"}`,
        }),
      ]),
      el("div", {}, [
        el("div", {
          className: "confirm-meta__label",
          text: ship.fulfillment_type === "pickup" ? "Код самовивозу" : "Номер ТТН",
        }),
        el("div", {
          className: "confirm-meta__val tabular",
          text: ship.tracking_number || "Формується",
        }),
      ]),
      el("div", {}, [
        el("div", { className: "confirm-meta__label", text: "Оплата" }),
        el("div", {
          className: "confirm-meta__val",
          text: isCod
            ? `При отриманні · ${formatUAH(order?.total || 0)}`
            : `Оплачено · ${formatUAH(order?.total || 0)}`,
        }),
      ]),
      el("div", {}, [
        el("div", { className: "confirm-meta__label", text: "Фіскальний чек ПРРО" }),
        el("div", {
          className: "confirm-meta__val tabular",
          text: receipt ? receipt.fiscal_code : "Видається при розрахунку",
        }),
      ]),
      paid && paid.bank_receipt_code
        ? el("div", {}, [
            el("div", { className: "confirm-meta__label", text: "Квитанція CORPUS BANK" }),
            el("div", {
              className: "confirm-meta__val tabular",
              text: paid.bank_receipt_code,
            }),
          ])
        : null,
    ]),
    el("div", { className: "confirm-actions" }, [
      el("button", {
        className: "btn btn--primary",
        text: "Переглянути замовлення",
        attrs: { type: "button" },
        on: { click: () => actions.openAccount("orders") },
      }),
      el("a", {
        className: "btn btn--outline",
        text: "Кабінет CORPUS BANK ↗",
        attrs: {
          href: getBankPublicUrl(),
          target: "_blank",
          rel: "noopener noreferrer",
        },
      }),
      el("button", {
        className: "btn btn--outline",
        text: "Повернутися до каталогу",
        attrs: { type: "button" },
        on: { click: () => actions.closeAllOverlays() },
      }),
    ]),
  ]);
}

export function renderCheckout() {
  const body = document.getElementById("checkout-body");
  if (!body) return;
  updateTopBar();

  if (co.step === "bank") {
    body.replaceChildren(buildStep2Payment());
  } else if (co.step === "confirmed") {
    body.replaceChildren(buildStep3Confirmed());
  } else {
    mountStep1Shell(body);
  }
}
