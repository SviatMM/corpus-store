/**
 * CORPUS TERRAE · Application Orchestrator
 * Manages sticky header, role-aware staff access, overlay stack navigation,
 * quick-add locks, session validation with silent refresh, and cross-module state sync.
 */

import { initAccount, renderAccountDrawer } from "./account.js";
import { initAdmin, loadAdminTabData } from "./admin.js";
import { api, setSessionExpiredHandler } from "./api.js";
import {
  getCartItemCount,
  initCart,
  refreshCart,
  renderCartDrawer,
  updateCartItemQuantity,
} from "./cart.js";
import {
  initCatalog,
  renderBoutiquesBand,
  renderCatalogGrid,
  renderCollectionPills,
  renderProductModal,
  runLiveSearch,
} from "./catalog.js";
import {
  closeActiveCheckoutDropdown,
  initCheckout,
  openCheckoutFlow,
  renderCheckout,
  stopBankPolling,
} from "./checkout.js";
import { initGate } from "./gate.js";
import { initLookbook, renderLookbookMosaic, renderLookOverlay } from "./lookbook.js";
import {
  clearAuthSession,
  hasBackofficeAccess,
  isAdminUser,
  isCatalogEditorUser,
  isManagerUser,
  isMerchandiserUser,
  isStaffUser,
  persistFulfillment,
  saveAuthSession,
  showToast,
  state,
} from "./state.js";
import { initStudio, loadStudioOverview } from "./studio.js";

const quickAddLocks = new Set();
let lookbookRenderedOnce = false;

function updateHeaderScrollState() {
  const header = document.getElementById("site-header");
  if (!header) return;
  const shouldSolid = window.scrollY > 24 || state.activeOverlay !== null;
  header.classList.toggle("is-solid", shouldSolid);
}

function updateHeaderUI() {
  const accountBtn = document.getElementById("btn-open-account");
  const cartBtn = document.getElementById("btn-open-cart");
  const staffBtn = document.getElementById("btn-open-staff");

  if (accountBtn) {
    if (state.user && state.user.first_name) {
      accountBtn.textContent = state.user.first_name;
    } else if (state.user && state.user.full_name) {
      accountBtn.textContent = state.user.full_name.split(" ")[0];
    } else if (state.user && state.user.email) {
      accountBtn.textContent = state.user.email.split("@")[0];
    } else {
      accountBtn.textContent = "Увійти";
    }
  }

  if (staffBtn) {
    if (hasBackofficeAccess()) {
      staffBtn.hidden = false;
      if (isAdminUser()) {
        staffBtn.textContent = "АДМІН";
      } else if (isManagerUser()) {
        staffBtn.textContent = "МЕНЕДЖЕР";
      } else if (isMerchandiserUser()) {
        staffBtn.textContent = "СТУДІЯ";
      }
    } else {
      staffBtn.hidden = true;
    }
  }

  if (cartBtn) {
    cartBtn.textContent = `Кошик (${getCartItemCount()})`;
  }
}

function applyOverlayDom(name) {
  if (state.activeOverlay === "checkout" && name !== "checkout") {
    stopBankPolling();
  }
  state.activeOverlay = name;
  const backdrop = document.getElementById("backdrop");
  const searchEl = document.getElementById("search-overlay");
  const lookEl = document.getElementById("look-overlay");
  const checkoutEl = document.getElementById("checkout-overlay");
  const productModal = document.getElementById("product-modal");
  const cartDrawer = document.getElementById("cart-drawer");
  const accountDrawer = document.getElementById("account-drawer");

  const showBackdrop = name === "product" || name === "cart" || name === "account";
  backdrop?.classList.toggle("is-open", showBackdrop);
  searchEl?.classList.toggle("is-open", name === "search");
  lookEl?.classList.toggle("is-open", name === "look");
  checkoutEl?.classList.toggle("is-open", name === "checkout");
  productModal?.classList.toggle("is-open", name === "product");
  cartDrawer?.classList.toggle("is-open", name === "cart");
  accountDrawer?.classList.toggle("is-open", name === "account");

  document.body.classList.toggle("no-scroll", name !== null);
  updateHeaderScrollState();
}

function setOverlay(name, { pushParent = false } = {}) {
  if (pushParent && state.activeOverlay && state.activeOverlay !== name) {
    state.overlayStack.push(state.activeOverlay);
  } else if (!pushParent) {
    state.overlayStack = [];
  }
  applyOverlayDom(name);
}

function popOverlay() {
  const prev = state.overlayStack.pop() || null;
  applyOverlayDom(prev);
  if (prev === "cart") renderCartDrawer();
  if (prev === "account") renderAccountDrawer();
  if (prev === "look" && state.activeLookId) renderLookOverlay(state.activeLookId);
}

function closeAllOverlays() {
  state.overlayStack = [];
  applyOverlayDom(null);
}

async function fetchCatalog(
  category = state.activeCategory,
  { collection = state.activeCollection, forceAll = false } = {},
) {
  state.activeCategory = category;
  state.activeCollection = collection || "Усі";
  try {
    const isUnfiltered = category === "Усі" && state.activeCollection === "Усі";
    const needAll = !isUnfiltered && (forceAll || !state.allProducts.length);
    const [filteredRes, allRes] = await Promise.all([
      api.getProducts({ category, collection: state.activeCollection }),
      needAll ? api.getProducts({ category: "Усі", collection: "" }) : Promise.resolve(null),
    ]);
    state.products = filteredRes.products || [];
    if (isUnfiltered) {
      state.allProducts = state.products;
    } else if (allRes) {
      state.allProducts = allRes.products || [];
    }

    if (!lookbookRenderedOnce || forceAll) {
      renderLookbookMosaic();
      lookbookRenderedOnce = true;
    }
    renderCollectionPills();
    renderCatalogGrid();
    if (state.activeOverlay === "product" && state.activeProductId) {
      renderProductModal(state.activeProductId, state.activeVariantId);
    }
    if (state.activeOverlay === "look" && state.activeLookId) {
      renderLookOverlay(state.activeLookId);
    }
  } catch (err) {
    showToast(err.message, { type: "error" });
  }
}

async function refreshAll({
  catalog = false,
  collections = false,
  lookbooks = false,
  cart = false,
  orders = false,
  supply = false,
  dbStats = false,
  addresses = false,
  studio = false,
} = {}) {
  const tasks = [];

  let activeCollectionReset = false;

  if (collections || catalog) {
    tasks.push(
      api
        .getCollections()
        .then((res) => {
          state.collections = res.collections || [];
          if (state.activeCollection && state.activeCollection !== "Усі") {
            const exists = state.collections.some(
              (c) => (c.slug || c.code || String(c.id)) === state.activeCollection,
            );
            if (!exists) {
              state.activeCollection = "Усі";
              activeCollectionReset = true;
            }
          }
          renderCollectionPills();
        })
        .catch(() => {}),
    );
  }
  if (lookbooks || catalog) {
    tasks.push(
      api
        .getLookbooks()
        .then((res) => {
          state.lookbooks = res.lookbooks || [];
          renderLookbookMosaic();
          lookbookRenderedOnce = true;
          if (state.activeOverlay === "look" && state.activeLookId) {
            renderLookOverlay(state.activeLookId);
          }
        })
        .catch(() => {}),
    );
  }
  if (catalog) {
    tasks.push(fetchCatalog(state.activeCategory, { collection: state.activeCollection, forceAll: true }));
  }
  if (cart) {
    tasks.push(refreshCart());
  }
  if (orders && state.accessToken) {
    tasks.push(
      api
        .getOrders()
        .then((res) => {
          state.orders = res.orders || [];
        })
        .catch(() => {}),
    );
  }
  if (addresses && state.accessToken) {
    tasks.push(
      api
        .getAddresses()
        .then((res) => {
          state.addresses = res.addresses || [];
          const def = state.addresses.find((a) => a.is_default) || state.addresses[0];
          if (def && !state.addresses.some((a) => a.id === state.selectedAddressId)) {
            state.selectedAddressId = def.id;
          }
        })
        .catch(() => {}),
    );
  }
  if (supply && isStaffUser() && state.accessToken) {
    tasks.push(
      api
        .getSupply()
        .then((res) => {
          state.supply = res;
        })
        .catch(() => {}),
    );
  }
  if (dbStats && isAdminUser() && state.accessToken) {
    tasks.push(
      api
        .getDbStats()
        .then((res) => {
          state.dbStats = res;
        })
        .catch(() => {}),
    );
  }
  if (studio && isCatalogEditorUser() && state.accessToken) {
    tasks.push(loadStudioOverview({ silent: true }));
  }

  await Promise.all(tasks);
  if (activeCollectionReset) {
    await fetchCatalog(state.activeCategory, { collection: "Усі", forceAll: true });
  }
  renderCollectionPills();
  updateHeaderUI();
  if (state.activeOverlay === "cart") renderCartDrawer();
  if (state.activeOverlay === "account") renderAccountDrawer();
}

const actions = {
  openOverlay: setOverlay,
  popOverlay,
  closeAllOverlays,
  updateHeaderUI,
  refreshAll,

  openProductModal(productId, variantId = null) {
    const canReturnToParent =
      state.activeOverlay === "look" ||
      state.activeOverlay === "cart" ||
      state.activeOverlay === "search";
    renderProductModal(productId, variantId);
    setOverlay("product", { pushParent: canReturnToParent });
  },

  openLookOverlay(lookId) {
    state.activeLookId = lookId;
    renderLookOverlay(lookId);
    setOverlay("look");
  },

  openCheckout(options = {}) {
    setOverlay("checkout");
    openCheckoutFlow(options);
  },

  async openCart() {
    setOverlay("cart");
    renderCartDrawer();
    await refreshCart();
  },

  async openAccount(tab = "orders") {
    let safeTab = tab;
    if (isMerchandiserUser()) {
      safeTab = tab === "profile" ? "profile" : "studio";
    } else if (tab === "studio") {
      if (isAdminUser()) {
        safeTab = "staff";
        state.activeAdminTab = "studio";
      } else {
        safeTab = "profile";
      }
    } else if (tab === "staff" && !isStaffUser()) {
      safeTab = "profile";
    }

    state.activeAccountTab = safeTab;
    setOverlay("account");
    renderAccountDrawer();
    if (safeTab === "staff" && isStaffUser()) {
      await loadAdminTabData(state.activeAdminTab);
    } else if (safeTab === "studio" && isMerchandiserUser()) {
      await loadStudioOverview();
    } else {
      await refreshAll({
        orders: safeTab === "orders" && !isMerchandiserUser(),
        addresses: safeTab === "profile",
      });
    }
  },

  async selectCategory(category, scrollToCatalog = false) {
    await fetchCatalog(category, { collection: state.activeCollection });
    if (scrollToCatalog) {
      document.getElementById("catalog")?.scrollIntoView({ behavior: "smooth" });
    }
  },

  async selectCollection(collectionSlug, scrollToCatalog = false) {
    await fetchCatalog(state.activeCategory, { collection: collectionSlug || "Усі" });
    if (scrollToCatalog) {
      document.getElementById("catalog")?.scrollIntoView({ behavior: "smooth" });
    }
  },

  async resetCatalogFilters() {
    await fetchCatalog("Усі", { collection: "Усі" });
  },

  async quickAddVariant(variant, triggerBtn = null) {
    const key = Number(variant.id);
    if (quickAddLocks.has(key)) return;
    quickAddLocks.add(key);

    if (triggerBtn && !triggerBtn.dataset.origLabel) {
      triggerBtn.dataset.origLabel = triggerBtn.textContent;
    }

    try {
      const existing = (state.cart.items || []).find((i) => Number(i.variant_id) === key);
      const nextQty = (existing ? Number(existing.quantity) : 0) + 1;
      const ok = await updateCartItemQuantity(key, nextQty);
      if (!ok) return;

      if (triggerBtn) {
        const origLabel = triggerBtn.dataset.origLabel || "+";
        if (triggerBtn._addedTimer) {
          window.clearTimeout(triggerBtn._addedTimer);
        }
        triggerBtn.classList.add("is-added");
        triggerBtn.textContent = "✓";
        triggerBtn._addedTimer = window.setTimeout(() => {
          triggerBtn.classList.remove("is-added");
          triggerBtn.textContent = origLabel;
          triggerBtn._addedTimer = null;
        }, 900);
      }

      showToast(`Додано: ${variant.size} (${variant.color})`, {
        actionLabel: "Кошик",
        onAction: () => actions.openCart(),
      });
    } finally {
      quickAddLocks.delete(key);
    }
  },

  async selectStoreForPickup(locationId, openBag = false) {
    persistFulfillment("pickup", locationId);
    const store = state.locations.find((l) => l.id === locationId);
    if (openBag) {
      await actions.openCart();
    } else {
      await refreshCart();
    }
    if (store) {
      showToast(`Самовивіз: ${store.city} · 0 UAH`, {
        actionLabel: openBag ? "" : "Кошик",
        onAction: openBag ? null : () => actions.openCart(),
      });
    }
  },
};

function bindGlobalEvents() {
  window.addEventListener("scroll", updateHeaderScrollState, { passive: true });

  document.querySelectorAll("[data-category]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const fromHeader = Boolean(btn.closest("#header-nav"));
      actions.selectCategory(btn.dataset.category, fromHeader);
    });
  });

  document.getElementById("btn-open-search")?.addEventListener("click", () => {
    setOverlay("search");
    const input = document.getElementById("search-input");
    if (input) {
      input.focus();
      runLiveSearch(input.value);
    }
  });
  document.getElementById("btn-close-search")?.addEventListener("click", closeAllOverlays);

  document.getElementById("btn-open-cart")?.addEventListener("click", () => {
    actions.openCart();
  });
  document.getElementById("btn-close-cart")?.addEventListener("click", closeAllOverlays);

  document.getElementById("btn-open-account")?.addEventListener("click", () => {
    if (isMerchandiserUser()) {
      actions.openAccount("profile");
    } else {
      actions.openAccount(state.accessToken ? "orders" : "profile");
    }
  });
  document.getElementById("btn-footer-account")?.addEventListener("click", () => {
    if (isMerchandiserUser()) {
      actions.openAccount("profile");
    } else {
      actions.openAccount(state.accessToken ? "orders" : "profile");
    }
  });
  document.getElementById("btn-close-account")?.addEventListener("click", closeAllOverlays);

  document.getElementById("btn-open-staff")?.addEventListener("click", () => {
    if (isMerchandiserUser()) {
      actions.openAccount("studio");
    } else if (isStaffUser()) {
      actions.openAccount("staff");
    }
  });

  document.getElementById("backdrop")?.addEventListener("click", () => {
    if (state.activeOverlay === "product" && state.overlayStack.length) {
      popOverlay();
    } else {
      closeAllOverlays();
    }
  });

  document.getElementById("product-modal")?.addEventListener("click", (evt) => {
    if (evt.target.id === "product-modal") {
      popOverlay();
    }
  });

  window.addEventListener("keydown", (evt) => {
    if (evt.key !== "Escape" || state.activeOverlay === null) return;
    if (state.activeOverlay === "checkout" && closeActiveCheckoutDropdown()) {
      evt.preventDefault();
      return;
    }
    if (state.overlayStack.length) {
      popOverlay();
    } else {
      closeAllOverlays();
    }
  });
}

async function validateExistingSession() {
  if (!state.accessToken && !state.refreshToken) return;
  try {
    const res = await api.me();
    if (res && res.user) {
      saveAuthSession({
        access_token: state.accessToken,
        refresh_token: state.refreshToken,
        user: res.user,
        addresses: Array.isArray(res.addresses) ? res.addresses : state.addresses,
      });
    }
  } catch (err) {
    // Only clear session on definitive auth failure (401/403); keep session on transient 5xx/offline!
    if (err && (err.status === 401 || err.status === 403)) {
      clearAuthSession({ manual: false });
    }
  }
}

async function bootstrap() {
  const urlParams = new URLSearchParams(window.location.search);
  const paidOrderParam = (urlParams.get("paid_order") || "").trim();
  const bankReceiptParam = (urlParams.get("bank_receipt") || "").trim();
  const returnedFromBank = Boolean(paidOrderParam || bankReceiptParam);
  if (returnedFromBank) {
    window.history.replaceState({}, "", window.location.pathname);
  }

  setSessionExpiredHandler(() => {
    updateHeaderUI();
    renderCartDrawer();
    if (state.activeOverlay === "account") renderAccountDrawer();
    if (state.activeOverlay === "checkout") renderCheckout();
  });

  initGate({ autoDismiss: returnedFromBank });
  initLookbook(actions);
  initCatalog(actions);
  initCart(actions);
  initCheckout(actions);
  initStudio(actions);
  initAdmin(actions);
  initAccount(actions);
  bindGlobalEvents();
  updateHeaderScrollState();

  const [, locRes] = await Promise.all([
    validateExistingSession(),
    api.getLocations().catch(() => ({ locations: [] })),
    fetchCatalog("Усі", { collection: "Усі" }),
  ]);

  state.locations = locRes.locations || [];
  renderBoutiquesBand();
  updateHeaderUI();

  await refreshAll({
    collections: true,
    lookbooks: true,
    cart: true,
    orders: Boolean(state.accessToken) && !isMerchandiserUser(),
  });
  renderCartDrawer();
  updateHeaderUI();

  if (returnedFromBank) {
    const toastMsg = bankReceiptParam
      ? `Оплату підтверджено · Квитанція ${bankReceiptParam}`
      : `Оплату замовлення №${paidOrderParam} підтверджено`;
    showToast(toastMsg, {
      duration: 6000,
      actionLabel: state.accessToken && !isMerchandiserUser() ? "Замовлення" : "",
      onAction:
        state.accessToken && !isMerchandiserUser()
          ? () => actions.openAccount("orders")
          : null,
    });
  }
}

bootstrap();
