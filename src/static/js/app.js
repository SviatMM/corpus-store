/**
 * CORPUS TERRAE · Application Orchestrator
 * Manages sticky header, role-aware staff access, overlay stack navigation,
 * quick-add locks, session validation with silent refresh, and cross-module state sync.
 */

import { initAccount, renderAccountDrawer, renderTrackOrderModal, stopReservationCountdown } from "./account.js?v=20261215a";
import { initAdmin, loadAdminTabData } from "./admin.js?v=20261215a";
import { api, setSessionExpiredHandler } from "./api.js?v=20261215a";
import { createIcon } from "./icons.js?v=20261215a";
import {
  getCartItemCount,
  initCart,
  refreshCart,
  renderCartDrawer,
  updateCartItemQuantity,
} from "./cart.js?v=20261215a";
import {
  initCatalog,
  refreshProductModalDetail,
  renderBoutiquesBand,
  renderCatalogGrid,
  renderCategoryTabs,
  renderCollectionPills,
  renderFacetControls,
  renderProductModal,
  runLiveSearch,
  syncWishlistHearts,
} from "./catalog.js?v=20261215a";
import {
  closeActiveCheckoutDropdown,
  initCheckout,
  openCheckoutFlow,
  renderCheckout,
  stopBankPolling,
} from "./checkout.js?v=20261215a";
import { initGate } from "./gate.js?v=20261215a";
import {
  closeLookLightbox,
  findLookByCodeOrId,
  getLookShareCode,
  initLookbook,
  renderLookbookMosaic,
  renderLookOverlay,
  updateArchiveOpenerMeta,
} from "./lookbook.js?v=20261215a";
import {
  clearAuthSession,
  findProductById,
  findProductBySlug,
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
} from "./state.js?v=20261215a";
import { initStudio, loadStudioOverview } from "./studio.js?v=20261215a";

const quickAddLocks = new Set();
const wishlistLocks = new Set();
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
  syncWishlistHearts();
}

function applyOverlayDom(name) {
  const visible = new Set(state.overlayStack);
  if (name) visible.add(name);

  if (state.activeOverlay === "checkout" && !visible.has("checkout")) {
    stopBankPolling();
  }
  if (state.activeOverlay === "account" && !visible.has("account")) {
    stopReservationCountdown();
  }
  if (!visible.has("look")) {
    closeLookLightbox();
  }

  state.activeOverlay = name;
  const backdrop = document.getElementById("backdrop");
  const searchEl = document.getElementById("search-overlay");
  const lookEl = document.getElementById("look-overlay");
  const checkoutEl = document.getElementById("checkout-overlay");
  const productModal = document.getElementById("product-modal");
  const trackModal = document.getElementById("track-modal");
  const mobileNavDrawer = document.getElementById("mobile-nav-drawer");
  const cartDrawer = document.getElementById("cart-drawer");
  const accountDrawer = document.getElementById("account-drawer");
  const menuBtn = document.getElementById("btn-open-menu");

  // Keep parent overlays (look / search / cart / account) visible behind product-modal.
  const menuOpen = visible.has("menu");
  const showBackdrop = visible.has("cart") || visible.has("account") || menuOpen;
  backdrop?.classList.toggle("is-open", showBackdrop);
  searchEl?.classList.toggle("is-open", visible.has("search"));
  lookEl?.classList.toggle("is-open", visible.has("look"));
  checkoutEl?.classList.toggle("is-open", visible.has("checkout"));
  productModal?.classList.toggle("is-open", visible.has("product"));
  trackModal?.classList.toggle("is-open", visible.has("track"));
  mobileNavDrawer?.classList.toggle("is-open", menuOpen);
  cartDrawer?.classList.toggle("is-open", visible.has("cart"));
  accountDrawer?.classList.toggle("is-open", visible.has("account"));

  if (menuBtn) {
    menuBtn.setAttribute("aria-expanded", String(menuOpen));
    menuBtn.replaceChildren(createIcon(menuOpen ? "close" : "menu", 18));
  }

  document.body.classList.toggle("no-scroll", name !== null);
  updateHeaderScrollState();
}

function syncDeepLinkUrl(overlayName, { skipHistory = false } = {}) {
  if (skipHistory) return;
  let desiredSearch = "";
  if (overlayName === "product" && state.activeProductId) {
    const prod = findProductById(state.activeProductId);
    if (prod && prod.slug) {
      desiredSearch = `?product=${encodeURIComponent(prod.slug)}`;
    }
  } else if (overlayName === "look" && state.activeLookId) {
    const code = getLookShareCode(state.activeLookId);
    if (code) {
      desiredSearch = `?look=${encodeURIComponent(code)}`;
    }
  } else if (overlayName === null) {
    const cur = new URLSearchParams(window.location.search);
    if (!cur.has("product") && !cur.has("look")) return;
    desiredSearch = "";
  } else {
    return;
  }

  const targetUrl = `${window.location.pathname}${desiredSearch}`;
  const currentUrl = `${window.location.pathname}${window.location.search}`;
  if (targetUrl !== currentUrl) {
    window.history.pushState({ overlay: overlayName, search: desiredSearch }, "", targetUrl);
  }
}

function setOverlay(name, { pushParent = false, skipHistory = false } = {}) {
  if (pushParent && state.activeOverlay && state.activeOverlay !== name) {
    state.overlayStack.push(state.activeOverlay);
  } else if (!pushParent) {
    state.overlayStack = [];
  }
  applyOverlayDom(name);
  syncDeepLinkUrl(name, { skipHistory });
}

function popOverlay({ skipHistory = false } = {}) {
  const prev = state.overlayStack.pop() || null;
  applyOverlayDom(prev);
  syncDeepLinkUrl(prev, { skipHistory });
  if (prev === "cart") renderCartDrawer();
  if (prev === "account") renderAccountDrawer();
  if (prev === "look" && state.activeLookId) {
    const bodyEl = document.getElementById("look-overlay-body");
    if (!bodyEl || !bodyEl.childElementCount) {
      renderLookOverlay(state.activeLookId, state.activeLookSubjectId);
    }
  }
}

function closeAllOverlays({ skipHistory = false } = {}) {
  state.overlayStack = [];
  applyOverlayDom(null);
  syncDeepLinkUrl(null, { skipHistory });
}

async function fetchCatalog(
  category = state.activeCategory,
  { collection = state.activeCollection, forceAll = false } = {},
) {
  state.activeCategory = category;
  state.activeCollection = collection || "Усі";
  const filters = state.catalogFilters;

  try {
    const needAll = forceAll || !state.allProducts.length;
    const [filteredRes, allRes] = await Promise.all([
      api.getProducts({
        category,
        collection: state.activeCollection,
        size: filters.size,
        color: filters.color,
        min_price: filters.min_price,
        max_price: filters.max_price,
        in_stock: filters.in_stock,
        location_id: filters.location_id,
        sort: filters.sort || "default",
        page: filters.page || 1,
        limit: filters.limit || 12,
      }),
      needAll
        ? api.getProducts({ category: "Усі", collection: "", page: 1, limit: 100 })
        : Promise.resolve(null),
    ]);

    state.products = filteredRes.products || [];
    state.pagination = {
      total: Number(filteredRes.total ?? state.products.length),
      page: Number(filteredRes.page ?? filters.page ?? 1),
      total_pages: Number(filteredRes.total_pages ?? 1),
    };
    if (filteredRes.facets) {
      state.facets = filteredRes.facets;
    }
    if (allRes) {
      state.allProducts = allRes.products || [];
      state.catalogTotal = Number(allRes.total ?? state.allProducts.length);
    } else if (!state.allProducts.length) {
      state.allProducts = state.products;
      state.catalogTotal = Number(filteredRes.total ?? state.products.length);
    }

    if (!lookbookRenderedOnce || forceAll) {
      renderLookbookMosaic();
      lookbookRenderedOnce = true;
    } else {
      updateArchiveOpenerMeta();
    }
    renderCollectionPills();
    renderFacetControls();
    renderCatalogGrid();
    if (state.activeOverlay === "product" && state.activeProductId) {
      renderProductModal(state.activeProductId, state.activeVariantId);
    }
    if (state.activeOverlay === "look" && state.activeLookId) {
      renderLookOverlay(state.activeLookId, state.activeLookSubjectId);
    }
  } catch (err) {
    showToast(err.message, { type: "error" });
  }
}

async function refreshAll({
  catalog = false,
  categories = false,
  collections = false,
  lookbooks = false,
  cart = false,
  orders = false,
  wishlist = false,
  supply = false,
  dbStats = false,
  addresses = false,
  studio = false,
} = {}) {
  const tasks = [];

  let activeCollectionReset = false;

  if (categories || catalog) {
    tasks.push(
      api
        .getCategories()
        .then((res) => {
          state.categories = res.categories || [];
          renderCategoryTabs();
        })
        .catch(() => {}),
    );
  }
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
          updateArchiveOpenerMeta();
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
            renderLookOverlay(state.activeLookId, state.activeLookSubjectId);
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
  if (wishlist && state.accessToken) {
    tasks.push(
      api
        .getWishlist()
        .then((res) => {
          state.wishlistItems = res.items || [];
          state.wishlistIds = new Set((res.product_ids || []).map(Number));
          syncWishlistHearts();
        })
        .catch(() => {}),
    );
    tasks.push(
      api
        .getBackInStock()
        .then((res) => {
          state.backInStockVariantIds = new Set((res.variant_ids || []).map(Number));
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

  openProductModal(productId, variantId = null, { skipHistory = false } = {}) {
    const canReturnToParent =
      state.activeOverlay === "look" ||
      state.activeOverlay === "cart" ||
      state.activeOverlay === "search" ||
      state.activeOverlay === "account";
    const cached = findProductById(productId);
    renderProductModal(productId, variantId);
    setOverlay("product", { pushParent: canReturnToParent, skipHistory });
    if (cached && cached.slug) {
      refreshProductModalDetail(cached);
    }
  },

  openLookOverlay(lookId, subjectId = null, { skipHistory = false } = {}) {
    state.activeLookId = lookId;
    state.activeLookSubjectId = subjectId;
    renderLookOverlay(lookId, subjectId);
    setOverlay("look", { skipHistory });
  },

  openTrackModal() {
    renderTrackOrderModal();
    setOverlay("track");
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
        orders: (safeTab === "orders" || safeTab === "support") && !isMerchandiserUser(),
        wishlist: safeTab === "wishlist" && !isMerchandiserUser(),
        addresses: safeTab === "profile",
      });
      if (safeTab === "support" && state.accessToken && !isMerchandiserUser()) {
        await actions.refreshSupport();
      }
    }
  },

  async selectCategory(category, scrollToCatalog = false) {
    state.catalogFilters.page = 1;
    await fetchCatalog(category, { collection: state.activeCollection });
    if (scrollToCatalog) {
      document.getElementById("catalog")?.scrollIntoView({ behavior: "smooth" });
    }
  },

  async selectCollection(collectionSlug, scrollToCatalog = false) {
    state.catalogFilters.page = 1;
    await fetchCatalog(state.activeCategory, { collection: collectionSlug || "Усі" });
    if (scrollToCatalog) {
      document.getElementById("catalog")?.scrollIntoView({ behavior: "smooth" });
    }
  },

  async openCollectionCatalog(collectionSlug) {
    closeAllOverlays();
    state.catalogFilters.page = 1;
    await fetchCatalog("Усі", { collection: collectionSlug || "Усі" });
    document.getElementById("catalog")?.scrollIntoView({ behavior: "smooth" });
  },

  async applyCatalogFilters() {
    await fetchCatalog(state.activeCategory, { collection: state.activeCollection });
  },

  async goToCatalogPage(nextPage) {
    state.catalogFilters.page = Math.max(1, Number(nextPage || 1));
    await fetchCatalog(state.activeCategory, { collection: state.activeCollection });
    document.getElementById("catalog")?.scrollIntoView({ behavior: "smooth" });
  },

  async resetCatalogFilters() {
    state.sortBy = "default";
    state.catalogFilters = {
      size: "",
      color: "",
      min_price: "",
      max_price: "",
      in_stock: false,
      location_id: "",
      sort: "default",
      page: 1,
      limit: 12,
    };
    await fetchCatalog("Усі", { collection: "Усі" });
  },

  async toggleWishlist(product, triggerBtn = null) {
    if (!product || !product.id) return;
    if (!state.accessToken) {
      showToast("Увійдіть в акаунт, щоб зберігати у Вибране", {
        actionLabel: "Увійти",
        onAction: () => actions.openAccount("profile"),
      });
      return;
    }

    const pid = Number(product.id);
    if (wishlistLocks.has(pid)) return;
    wishlistLocks.add(pid);
    if (triggerBtn) triggerBtn.disabled = true;

    const wasSaved = state.wishlistIds.has(pid);
    try {
      const res = wasSaved ? await api.removeWishlist(pid) : await api.addWishlist(pid);
      const nextIds = Array.isArray(res?.product_ids) ? res.product_ids.map(Number) : [];
      state.wishlistIds = new Set(nextIds);

      if (wasSaved) {
        state.wishlistItems = state.wishlistItems.filter((item) => Number(item.id) !== pid);
        showToast("Видалено з Вибраного");
      } else {
        if (!state.wishlistItems.some((item) => Number(item.id) === pid)) {
          state.wishlistItems = [product, ...state.wishlistItems];
        }
        api
          .getWishlist()
          .then((fresh) => {
            state.wishlistItems = fresh.items || state.wishlistItems;
            state.wishlistIds = new Set((fresh.product_ids || []).map(Number));
            syncWishlistHearts();
            if (state.activeOverlay === "account") renderAccountDrawer();
          })
          .catch(() => {});
        showToast("Додано у Вибране", {
          actionLabel: "Вибране",
          onAction: () => actions.openAccount("wishlist"),
        });
      }

      syncWishlistHearts();
      if (state.activeOverlay === "account") {
        renderAccountDrawer();
      }
    } catch (err) {
      showToast(err.message || "Не вдалося оновити Вибране", { type: "error" });
    } finally {
      wishlistLocks.delete(pid);
      if (triggerBtn) triggerBtn.disabled = false;
    }
  },

  async refreshSupport() {
    if (!state.accessToken) return;
    try {
      const [ticketsRes, notifRes] = await Promise.all([
        api.getSupportTickets(),
        api.getSupportNotifications(),
      ]);
      state.supportTickets = ticketsRes.tickets || [];
      state.supportNotifications = notifRes.notifications || [];
      if (state.activeOverlay === "account" && state.activeAccountTab === "support") {
        renderAccountDrawer();
      }
    } catch {
      // CRM може бути тимчасово зупинений — вітрина не падає
    }
  },

  async toggleBackInStock(variant, triggerBtn = null) {
    if (!variant || !variant.id) return;
    if (!state.accessToken) {
      showToast("Увійдіть в акаунт, щоб підписатися на повідомлення про наявність", {
        actionLabel: "Увійти",
        onAction: () => actions.openAccount("profile"),
      });
      return;
    }

    const vid = Number(variant.id);
    if (triggerBtn) triggerBtn.disabled = true;
    try {
      const already = state.backInStockVariantIds.has(vid);
      const res = already
        ? await api.unsubscribeBackInStock(vid)
        : await api.subscribeBackInStock(vid);
      state.backInStockVariantIds = new Set((res.variant_ids || []).map(Number));
      showToast(
        already
          ? "Підписку Back-in-Stock скасовано"
          : `Повідомимо, коли розмір ${variant.size} з'явиться у наявності`,
      );
      if (state.activeOverlay === "product" && state.activeProductId) {
        renderProductModal(state.activeProductId, vid);
      }
    } catch (err) {
      showToast(err.message || "CORPUS CRM тимчасово недоступний", { type: "error" });
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  },

  async quickAddVariant(variant, triggerBtn = null) {
    const key = Number(variant.id);
    if (quickAddLocks.has(key)) return;
    quickAddLocks.add(key);

    if (triggerBtn && !triggerBtn._origNodes) {
      triggerBtn._origNodes = Array.from(triggerBtn.childNodes).map((n) => n.cloneNode(true));
    }

    try {
      const existing = (state.cart.items || []).find((i) => Number(i.variant_id) === key);
      const nextQty = (existing ? Number(existing.quantity) : 0) + 1;
      const ok = await updateCartItemQuantity(key, nextQty);
      if (!ok) return;

      if (triggerBtn) {
        if (triggerBtn._addedTimer) {
          window.clearTimeout(triggerBtn._addedTimer);
        }
        triggerBtn.classList.add("is-added");
        triggerBtn.replaceChildren(createIcon("check", 14));
        triggerBtn._addedTimer = window.setTimeout(() => {
          triggerBtn.classList.remove("is-added");
          if (triggerBtn._origNodes) {
            triggerBtn.replaceChildren(...triggerBtn._origNodes.map((n) => n.cloneNode(true)));
          }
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

  async quickAddVariantsBatch(variants, triggerBtn = null) {
    const valid = (Array.isArray(variants) ? variants : []).filter(
      (v) => v && Number(v.id) > 0 && Number(v.available_qty ?? v.total_available_qty ?? 0) > 0,
    );
    if (!valid.length) {
      showToast("Немає доступних розмірів у цьому комплекті", { type: "error" });
      return;
    }

    const origChildren = triggerBtn ? Array.from(triggerBtn.childNodes) : null;
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.textContent = `Додаємо (${valid.length})...`;
    }

    let addedCount = 0;
    try {
      for (const variant of valid) {
        const key = Number(variant.id);
        const existing = (state.cart.items || []).find((i) => Number(i.variant_id) === key);
        const nextQty = (existing ? Number(existing.quantity) : 0) + 1;
        const ok = await updateCartItemQuantity(key, nextQty);
        if (ok) addedCount += 1;
      }

      if (addedCount > 0) {
        if (triggerBtn) {
          triggerBtn.classList.add("is-added");
          triggerBtn.replaceChildren(
            createIcon("check", 14),
            document.createTextNode(` Додано комплект (${addedCount})`),
          );
          window.setTimeout(() => {
            triggerBtn.classList.remove("is-added");
            if (origChildren) triggerBtn.replaceChildren(...origChildren);
            triggerBtn.disabled = false;
          }, 1400);
        }
        showToast(`Додано весь комплект: ${addedCount} поз.`, {
          actionLabel: "Кошик",
          onAction: () => actions.openCart(),
        });
      } else if (triggerBtn) {
        if (origChildren) triggerBtn.replaceChildren(...origChildren);
        triggerBtn.disabled = false;
      }
    } catch (err) {
      if (triggerBtn) {
        if (origChildren) triggerBtn.replaceChildren(...origChildren);
        triggerBtn.disabled = false;
      }
      showToast(err.message || "Не вдалося додати комплект у кошик", { type: "error" });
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

  document.getElementById("btn-open-menu")?.addEventListener("click", () => {
    if (state.activeOverlay === "menu") {
      closeAllOverlays();
    } else {
      setOverlay("menu");
    }
  });
  document.getElementById("btn-close-menu")?.addEventListener("click", closeAllOverlays);

  document.querySelectorAll("[data-nav-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.navTarget;
      closeAllOverlays();
      if (targetId) {
        document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth" });
      }
    });
  });

  document.querySelectorAll("[data-category]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const fromMobile = Boolean(btn.closest("#mobile-nav-categories"));
      if (fromMobile) closeAllOverlays();
      const shouldScroll = Boolean(btn.closest("#header-nav")) || fromMobile;
      actions.selectCategory(btn.dataset.category, shouldScroll);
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

  document.getElementById("btn-open-track")?.addEventListener("click", () => {
    actions.openTrackModal();
  });
  document.getElementById("btn-footer-track")?.addEventListener("click", () => {
    actions.openTrackModal();
  });
  document.getElementById("btn-close-track")?.addEventListener("click", () => popOverlay());
  document.getElementById("track-modal")?.addEventListener("click", (evt) => {
    if (evt.target.id === "track-modal") {
      popOverlay();
    }
  });

  window.addEventListener("popstate", async () => {
    const params = new URLSearchParams(window.location.search);
    const productSlug = (params.get("product") || "").trim();
    const lookCode = (params.get("look") || "").trim();
    if (productSlug) {
      let prod = findProductBySlug(productSlug);
      if (!prod) {
        try {
          const res = await api.getProduct(productSlug);
          prod = res?.product || res || null;
        } catch {
          prod = null;
        }
      }
      if (prod && prod.id) {
        actions.openProductModal(prod.id, null, { skipHistory: true });
        return;
      }
    }
    if (lookCode) {
      const look = findLookByCodeOrId(lookCode);
      if (look && look.id) {
        actions.openLookOverlay(look.id, null, { skipHistory: true });
        return;
      }
    }
    closeAllOverlays({ skipHistory: true });
  });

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
    if (state.activeOverlay === "look" && closeLookLightbox()) {
      evt.preventDefault();
      return;
    }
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
  const productDeepLink = (urlParams.get("product") || "").trim();
  const lookDeepLink = (urlParams.get("look") || "").trim();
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

  initGate({ autoDismiss: returnedFromBank || Boolean(productDeepLink || lookDeepLink) });
  initLookbook(actions);
  initCatalog(actions);
  initCart(actions);
  initCheckout(actions);
  initStudio(actions);
  initAdmin(actions);
  initAccount(actions);
  bindGlobalEvents();
  updateHeaderScrollState();

  const [, cfgRes, locRes, catRes] = await Promise.all([
    validateExistingSession(),
    api.getPublicConfig().catch(() => null),
    api.getLocations().catch(() => ({ locations: [] })),
    api.getCategories().catch(() => ({ categories: [] })),
    fetchCatalog("Усі", { collection: "Усі", forceAll: true }),
  ]);

  if (cfgRes && typeof cfgRes === "object") {
    state.publicConfig = {
      bankPublicUrl: cfgRes.bank_public_url || "",
      crmPublicUrl: cfgRes.crm_public_url || "",
      storePublicUrl: cfgRes.store_public_url || "",
    };
    if (cfgRes.asset_version && String(cfgRes.asset_version) !== state.assetVersion) {
      state.assetVersion = String(cfgRes.asset_version);
      renderCatalogGrid();
    }
  }
  state.locations = locRes.locations || [];
  state.categories = catRes.categories || [];
  renderCategoryTabs();
  renderFacetControls();
  renderBoutiquesBand();
  updateHeaderUI();

  await refreshAll({
    collections: true,
    lookbooks: true,
    cart: true,
    orders: Boolean(state.accessToken) && !isMerchandiserUser(),
    wishlist: Boolean(state.accessToken) && !isMerchandiserUser(),
  });
  renderCartDrawer();
  updateHeaderUI();

  if (!returnedFromBank) {
    if (productDeepLink) {
      let prod = findProductBySlug(productDeepLink);
      if (!prod) {
        try {
          const res = await api.getProduct(productDeepLink);
          prod = res?.product || res || null;
        } catch {
          prod = null;
        }
      }
      if (prod && prod.id) {
        actions.openProductModal(prod.id, null, { skipHistory: true });
      }
    } else if (lookDeepLink) {
      const look = findLookByCodeOrId(lookDeepLink);
      if (look && look.id) {
        actions.openLookOverlay(look.id, null, { skipHistory: true });
      }
    }
  }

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
