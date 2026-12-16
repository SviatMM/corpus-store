/**
 * CORPUS TERRAE · Editorial Catalog, Facets, Pagination, Multi-Photo PDP & Search
 * Strict 0px monochrome aesthetic · 100% XSS-safe DOM rendering.
 */

import { api } from "./api.js?v=20261215a";
import { createIcon } from "./icons.js?v=20261215a";
import {
  clearRecentSlugs,
  copyShareUrl,
  el,
  findProductById,
  findProductBySlug,
  formatQuickAddLabel,
  formatUAH,
  formatWeight,
  getStoreLocations,
  getWarehouseLocation,
  persistViewDensity,
  pluralizePositions,
  readRecentSlugs,
  recordRecentSlug,
  resolveProductImage,
  state,
  withAssetVersion,
} from "./state.js?v=20261215a";

const SUGGESTED_SEARCH_TERMS = ["Terroni", "Basalt", "Пуховик", "Черевики", "Рюкзак"];

let actions = null;
let searchDebounceTimer = null;
let searchAbortController = null;
let searchSeq = 0;
let priceDebounceTimer = null;
let pdpFetchSeq = 0;
let activeModalProductId = null;
let activeModalImageUrl = null;
let activeFreshProduct = null;
let sizeGuideOpen = false;

export function initCatalog(appActions) {
  actions = appActions;
  bindToolbarEvents();
  bindFacetEvents();
  bindSearchEvents();
  document.getElementById("btn-clear-recent")?.addEventListener("click", () => {
    clearRecentSlugs();
    renderRecentlyViewed();
  });
}

function getProductPriceRange(product) {
  const variants = product.variants || [];
  if (!variants.length) return { min: 0, max: 0 };
  const prices = variants.map((v) => Number(v.price || 0));
  return {
    min: Math.min(...prices),
    max: Math.max(...prices),
  };
}

function isValidImageUrl(url) {
  if (typeof url !== "string") return false;
  const clean = url.trim();
  if (!clean) return false;
  if (clean.startsWith("/") && !clean.startsWith("//")) return true;
  return clean.startsWith("https://");
}

const IMAGE_ROLE_RANK = {
  product_studio: 0,
  product_detail: 1,
  product_on_model: 2,
};

function formatCollectionLabel(col) {
  const titleUpper = String(col?.title || "").toUpperCase();
  const codeNorm = String(col?.code || "").replace("-", " ").toUpperCase();
  const alreadyHasCode =
    Boolean(col?.code && col?.title) &&
    (titleUpper.includes(codeNorm) || titleUpper.includes(String(col.code).toUpperCase()));
  return col?.code && col?.title && !alreadyHasCode
    ? `${col.code} · ${col.title}`
    : col?.title || col?.code || col?.slug || "";
}

function getProductTotalStock(product) {
  const variants = product?.variants || [];
  return variants.reduce((sum, v) => sum + Number(v.total_available_qty || 0), 0);
}

function getLowStockLabel(qty) {
  const n = Number(qty || 0);
  if (n === 1) return "Залишилось 1 шт.";
  if (n === 2) return "Залишилось 2 шт.";
  return "";
}

function getSizeGuideSpec(categoryName) {
  const cat = String(categoryName || "").toLowerCase();
  if (cat.includes("штан") || cat.includes("брюк") || cat.includes("denim") || cat.includes("шорт")) {
    return {
      title: "Таблиця замірів · Штани (см)",
      headers: ["Розмір", "Талія", "Стегна", "Довжина"],
      rows: [
        ["S", "74–78", "96–100", "103"],
        ["M", "79–84", "101–105", "105"],
        ["L", "85–90", "106–111", "107"],
        ["XL", "91–96", "112–117", "109"],
      ],
      care: "Делікатне прання до 30 °C навиворіт · Без відбілювачів і кондиціонерів · Природне сушіння без барабана · Легке відпарювання.",
    };
  }
  if (cat.includes("взут") || cat.includes("черевик") || cat.includes("бут")) {
    return {
      title: "Таблиця замірів · Взуття (EU / Устілка)",
      headers: ["EU", "Устілка (см)", "Стопа (см)"],
      rows: [
        ["40", "25.8", "25.0–25.4"],
        ["41", "26.5", "25.5–26.1"],
        ["42", "27.2", "26.2–26.8"],
        ["43", "27.9", "26.9–27.5"],
        ["44", "28.6", "27.6–28.2"],
      ],
      care: "Очищувати м'якою щіткою та вологою серветкою · Не прати в машині · Сушити за кімнатної температури подалі від батарей · Обробляти водовідштовхувальним спреєм.",
    };
  }
  if (cat.includes("аксесуар") || cat.includes("рюкзак") || cat.includes("сумк") || cat.includes("шапк") || cat.includes("рукав") || cat.includes("шкарпет")) {
    return {
      title: "Габарити та посадка · Аксесуари (см)",
      headers: ["Розмір", "Обхват / Габарити", "Призначення"],
      rows: [
        ["One Size", "Універсальна посадка", "Сумки, рюкзаки, головні убори"],
        ["S/M", "19–21 см (долоня) / 38–41 EU", "Рукавиці, технічні шкарпетки"],
        ["L/XL", "21.5–23.5 см (долоня) / 42–45 EU", "Рукавиці, технічні шкарпетки"],
      ],
      care: "Ручне або делікатне чищення до 30 °C · Без агресивних відбілювачів · Сушити природно в тіні на горизонтальній поверхні.",
    };
  }
  return {
    title: "Таблиця замірів · Верхній одяг та трикотаж (см)",
    headers: ["Розмір", "Груди", "Довжина", "Рукав"],
    rows: [
      ["S", "112", "68", "62"],
      ["M", "118", "71", "64"],
      ["L", "124", "74", "66"],
      ["XL", "130", "76", "68"],
    ],
    care: "Делікатне прання до 30 °C із застібнутими блискавками · Без відбілювачів · Сушити природно на плічках або розкладено · Не прасувати проклеєні мембранні шви.",
  };
}

function getProductGalleryUrls(product, selectedVariantId = null) {
  const urls = [];
  const seen = new Set();
  const pushUrl = (raw) => {
    if (!isValidImageUrl(raw)) return;
    const clean = raw.trim();
    const baseKey = clean.split("?")[0];
    if (!seen.has(baseKey)) {
      seen.add(baseKey);
      urls.push(withAssetVersion(clean));
    }
  };

  const targetVid = selectedVariantId !== null && selectedVariantId !== undefined
    ? Number(selectedVariantId)
    : null;

  if (Array.isArray(product?.images)) {
    const ordered = [...product.images].sort((a, b) => {
      if (targetVid) {
        const varA = Number(a?.variant_id) === targetVid ? 1 : 0;
        const varB = Number(b?.variant_id) === targetVid ? 1 : 0;
        if (varA !== varB) return varB - varA;
      }
      const primDiff = Number(Boolean(b?.is_primary)) - Number(Boolean(a?.is_primary));
      if (primDiff !== 0) return primDiff;
      const roleA = IMAGE_ROLE_RANK[a?.image_role] ?? 1;
      const roleB = IMAGE_ROLE_RANK[b?.image_role] ?? 1;
      if (roleA !== roleB) return roleA - roleB;
      return Number(a?.sort_order ?? 0) - Number(b?.sort_order ?? 0);
    });
    for (const img of ordered) {
      pushUrl(img?.url);
    }
  }
  pushUrl(product?.primary_image);
  if (!urls.length) {
    pushUrl(resolveProductImage(product));
  }
  return urls;
}

function getVariantPrimaryImageUrl(product, variantId) {
  if (!variantId || !Array.isArray(product?.images)) return null;
  const targetVid = Number(variantId);
  const matches = product.images
    .filter((img) => Number(img?.variant_id) === targetVid && isValidImageUrl(img?.url))
    .sort((a, b) => {
      const primDiff = Number(Boolean(b?.is_primary)) - Number(Boolean(a?.is_primary));
      if (primDiff !== 0) return primDiff;
      return Number(a?.sort_order ?? 0) - Number(b?.sort_order ?? 0);
    });
  return matches.length ? withAssetVersion(matches[0].url.trim()) : null;
}

function pickCrossSellProducts(product, limit = 3) {
  const pool = (state.allProducts.length ? state.allProducts : state.products).filter(
    (p) =>
      p &&
      Number(p.id) !== Number(product.id) &&
      (!p.status || p.status === "published"),
  );
  if (!pool.length) return [];

  const sameCat = String(product.category || "").toLowerCase();
  const inStockPool = pool.filter((p) => getProductTotalStock(p) > 0);
  const source = inStockPool.length >= limit ? inStockPool : pool;

  const picked = [];
  const usedIds = new Set();
  const usedCategories = new Set(sameCat ? [sameCat] : []);

  // Pass 1: distinct categories different from current product
  for (const item of source) {
    if (picked.length >= limit) break;
    const cat = String(item.category || "").toLowerCase();
    if (!usedCategories.has(cat)) {
      picked.push(item);
      usedIds.add(Number(item.id));
      if (cat) usedCategories.add(cat);
    }
  }
  // Pass 2: any other category different from current product
  for (const item of source) {
    if (picked.length >= limit) break;
    if (usedIds.has(Number(item.id))) continue;
    const cat = String(item.category || "").toLowerCase();
    if (cat !== sameCat) {
      picked.push(item);
      usedIds.add(Number(item.id));
    }
  }
  // Pass 3: fill remaining slots from any published product
  for (const item of source) {
    if (picked.length >= limit) break;
    if (usedIds.has(Number(item.id))) continue;
    picked.push(item);
    usedIds.add(Number(item.id));
  }
  return picked;
}

function buildWishlistHeartButton(product, { variant = "card" } = {}) {
  const productId = Number(product.id);
  const isSaved = state.wishlistIds.has(productId);
  const baseClass =
    variant === "pdp"
      ? "wishlist-btn wishlist-btn--pdp"
      : "wishlist-btn wishlist-btn--card";

  const btn = el(
    "button",
    {
      className: isSaved ? `${baseClass} is-saved` : baseClass,
      dataset: { wishlistProductId: String(productId) },
      attrs: {
        type: "button",
        "aria-pressed": String(isSaved),
        "aria-label": isSaved ? "Видалити з Вибраного" : "Додати у Вибране",
        title: isSaved ? "У Вибраному" : "Додати у Вибране",
      },
      on: {
        click: (evt) => {
          evt.stopPropagation();
          actions.toggleWishlist(product, btn);
        },
      },
    },
    [createIcon(isSaved ? "heart-filled" : "heart", 15)],
  );
  return btn;
}

export function syncWishlistHearts() {
  document.querySelectorAll("[data-wishlist-product-id]").forEach((btn) => {
    const pid = Number(btn.dataset.wishlistProductId);
    const isSaved = state.wishlistIds.has(pid);
    btn.classList.toggle("is-saved", isSaved);
    btn.replaceChildren(createIcon(isSaved ? "heart-filled" : "heart", 15));
    btn.setAttribute("aria-pressed", String(isSaved));
    btn.setAttribute(
      "aria-label",
      isSaved ? "Видалити з Вибраного" : "Додати у Вибране",
    );
    btn.setAttribute("title", isSaved ? "У Вибраному" : "Додати у Вибране");
  });
}

function buildProductCard(product) {
  const variants = product.variants || [];
  const { min, max } = getProductPriceRange(product);
  const priceLabel = min === max ? formatUAH(min) : `від ${formatUAH(min)}`;

  const openDetails = () => {
    actions.openProductModal(product.id);
  };

  const img = el("img", {
    className: "product-card__img",
    attrs: {
      src: resolveProductImage(product),
      alt: product.name,
      loading: "lazy",
      decoding: "async",
    },
  });
  img.addEventListener("error", () => {
    const parent = img.parentElement;
    if (!parent || parent.querySelector(".media-pending")) return;
    img.style.display = "none";
    parent.prepend(
      el("div", { className: "media-pending" }, [
        el("span", { className: "media-pending__name", text: product.name }),
      ]),
    );
  });

  const heartBtn = buildWishlistHeartButton(product, { variant: "card" });
  const lowStockText = getLowStockLabel(getProductTotalStock(product));
  const lowStockBadge = lowStockText
    ? el("span", {
        className: "low-stock-badge low-stock-badge--card tabular",
        text: lowStockText,
      })
    : null;

  const mediaBox = el(
    "div",
    {
      className: "product-card__media",
      on: { click: openDetails },
    },
    [img, lowStockBadge, heartBtn],
  );

  const sizesRow = el("div", { className: "zara-tile__sizes" });
  variants.forEach((variant) => {
    const avail = Number(variant.total_available_qty || 0);
    const label = formatQuickAddLabel(variant, variants);
    const btn = el("button", {
      className: "quick-add__btn",
      text: label,
      attrs: {
        type: "button",
        disabled: avail <= 0,
        title:
          avail > 0
            ? `Додати ${variant.size} (${formatUAH(variant.price)})`
            : "Немає в наявності",
      },
      on: {
        click: (evt) => {
          evt.stopPropagation();
          actions.quickAddVariant(variant, btn);
        },
      },
    });
    sizesRow.appendChild(btn);
  });

  const plusBtn = el("button", {
    className: "zara-tile__plus",
    text: "+",
    attrs: {
      type: "button",
      "aria-label": `Додати ${product.name}`,
    },
    on: {
      click: (evt) => {
        evt.stopPropagation();
        if (variants.length === 1 && Number(variants[0].total_available_qty || 0) > 0) {
          actions.quickAddVariant(variants[0], plusBtn);
          return;
        }
        const open = sizesRow.classList.toggle("is-open");
        plusBtn.classList.toggle("is-open", open);
      },
    },
  });

  const collectionTags =
    Array.isArray(product.collections) && product.collections.length
      ? el(
          "div",
          { className: "product-card__collections" },
          product.collections.map((col) =>
            el("span", {
              className: "collection-tag",
              text: col.code || col.title,
              attrs: { title: col.title || col.code || "" },
            }),
          ),
        )
      : null;

  const info = el("div", { className: "product-card__info" }, [
    collectionTags,
    el("button", {
      className: "product-card__title",
      text: product.name,
      attrs: { type: "button" },
      on: { click: openDetails },
    }),
    el("span", {
      className: "product-card__price tabular",
      text: priceLabel,
    }),
    plusBtn,
    sizesRow,
  ]);

  return el("article", { className: "product-card" }, [mediaBox, info]);
}

export function renderCategoryTabs() {
  const categories = Array.isArray(state.categories) ? state.categories : [];
  if (!categories.length) return;

  const topCategories = categories.filter((c) => !c.parent_id);
  const list = topCategories.length ? topCategories : categories;

  const toolbarEl = document.getElementById("toolbar-categories");
  if (toolbarEl) {
    const tabs = [
      el("button", {
        className: state.activeCategory === "Усі" ? "category-tab is-active" : "category-tab",
        text: "Усе",
        dataset: { category: "Усі" },
        attrs: { type: "button", role: "tab" },
        on: { click: () => actions.selectCategory("Усі", false) },
      }),
      ...list.map((cat) =>
        el("button", {
          className:
            state.activeCategory === cat.name ? "category-tab is-active" : "category-tab",
          text: cat.name,
          dataset: { category: cat.name },
          attrs: { type: "button", role: "tab" },
          on: { click: () => actions.selectCategory(cat.name, false) },
        }),
      ),
    ];
    toolbarEl.replaceChildren(...tabs);
  }

  const headerNav = document.getElementById("header-nav");
  if (headerNav) {
    const links = [
      el("button", {
        className:
          state.activeCategory === "Усі" ? "header-nav__link is-active" : "header-nav__link",
        text: "Усе",
        dataset: { category: "Усі" },
        attrs: { type: "button" },
        on: { click: () => actions.selectCategory("Усі", true) },
      }),
      ...list.map((cat) =>
        el("button", {
          className:
            state.activeCategory === cat.name
              ? "header-nav__link is-active"
              : "header-nav__link",
          text: cat.name,
          dataset: { category: cat.name },
          attrs: { type: "button" },
          on: { click: () => actions.selectCategory(cat.name, true) },
        }),
      ),
    ];
    headerNav.replaceChildren(...links);
  }

  const mobileNavCats = document.getElementById("mobile-nav-categories");
  if (mobileNavCats) {
    const mobileLinks = [
      el("button", {
        className:
          state.activeCategory === "Усі" ? "mobile-nav__link is-active" : "mobile-nav__link",
        text: "Усе",
        dataset: { category: "Усі" },
        attrs: { type: "button" },
        on: {
          click: () => {
            actions.closeAllOverlays();
            actions.selectCategory("Усі", true);
          },
        },
      }),
      ...list.map((cat) =>
        el("button", {
          className:
            state.activeCategory === cat.name
              ? "mobile-nav__link is-active"
              : "mobile-nav__link",
          text: cat.name,
          dataset: { category: cat.name },
          attrs: { type: "button" },
          on: {
            click: () => {
              actions.closeAllOverlays();
              actions.selectCategory(cat.name, true);
            },
          },
        }),
      ),
    ];
    mobileNavCats.replaceChildren(...mobileLinks);
  }
}

export function renderCollectionPills() {
  const bar = document.getElementById("catalog-collections-bar");
  const container = document.getElementById("collection-pills");
  if (!bar || !container) return;

  const publishedCollections = (state.collections || []).filter(
    (c) => !c.status || c.status === "published",
  );
  if (!publishedCollections.length) {
    bar.hidden = true;
    container.replaceChildren();
    return;
  }

  bar.hidden = false;
  const totalCount = state.allProducts.length;
  const pills = [];

  if (publishedCollections.length > 1) {
    const allActive = !state.activeCollection || state.activeCollection === "Усі";
    pills.push(
      el(
        "button",
        {
          className: allActive ? "collection-pill is-active" : "collection-pill",
          attrs: {
            type: "button",
            role: "tab",
            "aria-selected": String(allActive),
          },
          on: { click: () => actions.selectCollection("Усі", false) },
        },
        [
          el("span", { text: "Усі колекції" }),
          totalCount
            ? el("span", { className: "collection-pill__count tabular", text: `(${totalCount})` })
            : null,
        ],
      ),
    );
  }

  for (const col of publishedCollections) {
    const colKey = col.slug || col.code || String(col.id);
    const isSingle = publishedCollections.length === 1;
    const isActive = isSingle || state.activeCollection === colKey;
    const count = Number(
      col.product_count ?? (Array.isArray(col.product_slugs) ? col.product_slugs.length : 0),
    );
    const labelText = formatCollectionLabel(col) || colKey;

    pills.push(
      el(
        "button",
        {
          className: isActive ? "collection-pill is-active" : "collection-pill",
          attrs: {
            type: "button",
            role: "tab",
            "aria-selected": String(isActive),
            title: col.subtitle || col.season || labelText,
          },
          on: { click: () => actions.selectCollection(colKey, false) },
        },
        [
          el("span", { text: labelText }),
          el("span", { className: "collection-pill__count tabular", text: `(${count})` }),
        ],
      ),
    );
  }

  container.replaceChildren(...pills);
}

export function renderFacetControls() {
  const facets = state.facets || {};
  const filters = state.catalogFilters;

  const sizeSelect = document.getElementById("facet-size");
  if (sizeSelect) {
    const sizes = Array.isArray(facets.sizes) ? facets.sizes : [];
    const options = [
      el("option", { text: "Усі розміри", attrs: { value: "" } }),
      ...sizes.map((sz) =>
        el("option", {
          text: sz,
          attrs: { value: sz, selected: filters.size === sz },
        }),
      ),
    ];
    sizeSelect.replaceChildren(...options);
    sizeSelect.value = filters.size || "";
  }

  const colorSelect = document.getElementById("facet-color");
  if (colorSelect) {
    const colors = Array.isArray(facets.colors) ? facets.colors : [];
    const options = [
      el("option", { text: "Усі кольори", attrs: { value: "" } }),
      ...colors.map((clr) =>
        el("option", {
          text: clr,
          attrs: { value: clr, selected: filters.color === clr },
        }),
      ),
    ];
    colorSelect.replaceChildren(...options);
    colorSelect.value = filters.color || "";
  }

  const locSelect = document.getElementById("facet-location");
  if (locSelect) {
    const locs =
      Array.isArray(facets.locations) && facets.locations.length
        ? facets.locations
        : state.locations || [];
    const options = [
      el("option", { text: "Усі локації", attrs: { value: "" } }),
      ...locs.map((loc) =>
        el("option", {
          text: loc.city ? `${loc.name} (${loc.city})` : loc.name,
          attrs: {
            value: String(loc.id),
            selected: String(filters.location_id) === String(loc.id),
          },
        }),
      ),
    ];
    locSelect.replaceChildren(...options);
    locSelect.value = filters.location_id ? String(filters.location_id) : "";
  }

  const minPriceEl = document.getElementById("facet-min-price");
  if (minPriceEl) {
    if (document.activeElement !== minPriceEl) {
      minPriceEl.value = filters.min_price !== "" ? String(filters.min_price) : "";
    }
    minPriceEl.placeholder =
      facets.min_price > 0 ? `Мін. ${Math.floor(facets.min_price)}` : "Мін.";
  }

  const maxPriceEl = document.getElementById("facet-max-price");
  if (maxPriceEl) {
    if (document.activeElement !== maxPriceEl) {
      maxPriceEl.value = filters.max_price !== "" ? String(filters.max_price) : "";
    }
    maxPriceEl.placeholder =
      facets.max_price > 0 ? `Макс. ${Math.ceil(facets.max_price)}` : "Макс.";
  }

  const inStockEl = document.getElementById("facet-in-stock");
  if (inStockEl) {
    inStockEl.checked = Boolean(filters.in_stock);
  }

  const sortSelect = document.getElementById("catalog-sort");
  if (sortSelect) {
    sortSelect.value = filters.sort || "default";
  }

  const resetBtn = document.getElementById("btn-reset-facets");
  if (resetBtn) {
    const hasActiveFilters = Boolean(
      state.activeCategory !== "Усі" ||
        state.activeCollection !== "Усі" ||
        filters.size ||
        filters.color ||
        filters.min_price !== "" ||
        filters.max_price !== "" ||
        filters.in_stock ||
        filters.location_id ||
        filters.sort !== "default",
    );
    resetBtn.classList.toggle("is-active", hasActiveFilters);
  }
}

export function renderPagination() {
  const nav = document.getElementById("catalog-pagination");
  if (!nav) return;

  const { total = 0, page = 1, total_pages = 1 } = state.pagination || {};
  if (total_pages <= 1) {
    nav.hidden = true;
    nav.replaceChildren();
    return;
  }

  nav.hidden = false;

  const prevBtn = el("button", {
    className: "btn btn--subtle btn--sm",
    text: "← Назад",
    attrs: { type: "button", disabled: page <= 1 },
    on: {
      click: () => {
        if (page > 1) actions.goToCatalogPage(page - 1);
      },
    },
  });

  const infoSpan = el("span", {
    className: "catalog-pagination__info tabular",
    text: `Стор. ${page} / ${total_pages} (усього ${total})`,
  });

  const nextBtn = el("button", {
    className: "btn btn--subtle btn--sm",
    text: "Далі →",
    attrs: { type: "button", disabled: page >= total_pages },
    on: {
      click: () => {
        if (page < total_pages) actions.goToCatalogPage(page + 1);
      },
    },
  });

  nav.replaceChildren(prevBtn, infoSpan, nextBtn);
}

export function renderCatalogGrid() {
  const grid = document.getElementById("product-grid");
  const countEl = document.getElementById("catalog-count");
  if (!grid) return;

  grid.classList.toggle("product-grid--4", state.viewDensity === 4);

  const btn4 = document.getElementById("btn-view-4");
  const btn6 = document.getElementById("btn-view-6");
  if (btn4 && btn6) {
    btn4.classList.toggle("is-active", state.viewDensity === 4);
    btn4.setAttribute("aria-pressed", String(state.viewDensity === 4));
    btn6.classList.toggle("is-active", state.viewDensity === 6);
    btn6.setAttribute("aria-pressed", String(state.viewDensity === 6));
  }

  document.querySelectorAll("[data-category]").forEach((btn) => {
    const isActive = btn.dataset.category === state.activeCategory;
    btn.classList.toggle("is-active", isActive);
  });

  const list = state.products || [];
  const totalCount =
    state.pagination && Number.isFinite(Number(state.pagination.total))
      ? Number(state.pagination.total)
      : list.length;

  if (countEl) {
    countEl.textContent = pluralizePositions(totalCount).toUpperCase();
  }

  renderFacetControls();
  renderPagination();

  if (!list.length) {
    const emptyNode = el("div", { className: "catalog-empty" }, [
      el("h3", {
        className: "catalog-empty__title",
        text: "За вибраними фільтрами моделей не знайдено",
      }),
      el("p", {
        className: "catalog-empty__copy",
        text: "Спробуйте змінити розмір, колір, ціну або скиньте фільтри, щоб переглянути весь каталог.",
      }),
      el("button", {
        className: "btn btn--outline",
        text: "Скинути фільтри",
        attrs: { type: "button" },
        on: {
          click: () => {
            if (typeof actions.resetCatalogFilters === "function") {
              actions.resetCatalogFilters();
            } else {
              actions.selectCategory("Усі", false);
            }
          },
        },
      }),
    ]);
    grid.replaceChildren(emptyNode);
    return;
  }

  const fragment = document.createDocumentFragment();
  for (const product of list) {
    fragment.appendChild(buildProductCard(product));
  }
  grid.replaceChildren(fragment);
}

export async function refreshProductModalDetail(product) {
  if (!product || !product.slug) return;
  const seq = ++pdpFetchSeq;
  try {
    const data = await api.getProductDetail(product.slug);
    if (seq !== pdpFetchSeq) return;
    if (state.activeOverlay !== "product" || Number(state.activeProductId) !== Number(product.id)) {
      return;
    }
    const fresh = data?.product;
    if (!fresh) return;
    if (Array.isArray(data.lookbooks)) {
      fresh.lookbooks = data.lookbooks;
    }
    activeFreshProduct = fresh;

    // Keep cached arrays in sync with fresh stock & images
    const updateArr = (arr) => {
      const idx = arr.findIndex((p) => Number(p.id) === Number(fresh.id));
      if (idx >= 0) arr[idx] = { ...arr[idx], ...fresh };
    };
    updateArr(state.products);
    updateArr(state.allProducts);
    updateArr(state.wishlistItems);

    renderProductModal(fresh.id, state.activeVariantId, { freshProduct: fresh });
  } catch {
    // Keep rendering cached product silently if detail refresh fails.
  }
}

export function renderProductModal(productId, preferredVariantId = null, { freshProduct = null } = {}) {
  const panel = document.getElementById("product-modal-panel");
  if (!panel) return;

  let product = freshProduct;
  if (!product && activeFreshProduct && Number(activeFreshProduct.id) === Number(productId)) {
    product = activeFreshProduct;
  }
  if (!product) {
    product = findProductById(productId);
  }
  if (!product) return;

  if (Number(activeModalProductId) !== Number(product.id)) {
    activeModalProductId = product.id;
    activeModalImageUrl = null;
    sizeGuideOpen = false;
    if (!freshProduct) {
      activeFreshProduct = null;
    }
    if (product.slug) {
      recordRecentSlug(product.slug);
      renderRecentlyViewed();
    }
  }

  state.activeProductId = product.id;
  const variants = product.variants || [];
  const activeVariant =
    variants.find((v) => Number(v.id) === Number(preferredVariantId)) ||
    variants.find((v) => Number(v.id) === Number(state.activeVariantId)) ||
    variants.find((v) => Number(v.total_available_qty || 0) > 0) ||
    variants[0];

  if (!activeVariant) return;
  state.activeVariantId = activeVariant.id;

  // Variant-linked multi-photo gallery
  const galleryUrls = getProductGalleryUrls(product, activeVariant.id);
  if (!activeModalImageUrl || !galleryUrls.includes(activeModalImageUrl)) {
    activeModalImageUrl = galleryUrls[0] || resolveProductImage(product);
  }

  const mainImg = el("img", {
    className: "product-modal__img",
    attrs: {
      src: activeModalImageUrl,
      alt: product.name,
      decoding: "async",
    },
  });

  const mediaChildren = [el("div", { className: "product-modal__stage" }, [mainImg])];

  if (galleryUrls.length > 1) {
    const thumbButtons = galleryUrls.map((url, idx) => {
      const thumbBtn = el(
        "button",
        {
          className: url === activeModalImageUrl ? "pdp-thumb is-active" : "pdp-thumb",
          attrs: {
            type: "button",
            "aria-label": `Фото ${idx + 1} з ${galleryUrls.length}`,
          },
          on: {
            click: () => {
              activeModalImageUrl = url;
              mainImg.src = url;
              thumbButtons.forEach((b) => b.classList.remove("is-active"));
              thumbBtn.classList.add("is-active");
            },
          },
        },
        [
          el("img", {
            className: "pdp-thumb__img",
            attrs: {
              src: url,
              alt: `${product.name} — ракурс ${idx + 1}`,
              loading: "lazy",
              decoding: "async",
            },
          }),
        ],
      );
      return thumbBtn;
    });
    mediaChildren.push(el("div", { className: "pdp-thumbs" }, thumbButtons));
  }

  const mediaCol = el(
    "div",
    {
      className:
        galleryUrls.length > 1
          ? "product-modal__media product-modal__media--gallery"
          : "product-modal__media",
    },
    mediaChildren,
  );

  const shareProductBtn = product.slug
    ? el(
        "button",
        {
          className: "pdp-share-btn",
          attrs: { type: "button", "aria-label": "Копіювати посилання на товар" },
          on: {
            click: () => {
              const shareUrl = `${window.location.origin}${window.location.pathname}?product=${encodeURIComponent(product.slug)}`;
              copyShareUrl(shareUrl, "Посилання на товар скопійовано");
            },
          },
        },
        [createIcon("link", 13), el("span", { text: "Копіювати посилання" })],
      )
    : null;

  const topbar = el("div", { className: "product-modal__topbar" }, [
    el("span", {
      className: "micro-label",
      text: `${product.brand} · ${product.category}`,
    }),
    el("div", { className: "product-modal__actions" }, [
      shareProductBtn,
      el("button", {
        className: "close-btn",
        text: "×",
        attrs: { type: "button", "aria-label": "Закрити" },
        on: { click: () => actions.popOverlay() },
      }),
    ]),
  ]);

  const variantLowStockText = getLowStockLabel(activeVariant.total_available_qty);
  const priceRow = el("div", { className: "pdp-price-row" }, [
    el("span", {
      className: "pdp-price tabular",
      text: formatUAH(activeVariant.price),
    }),
    variantLowStockText
      ? el("span", {
          className: "low-stock-badge tabular",
          text: variantLowStockText,
        })
      : null,
    el("span", {
      className: "micro-label tabular",
      text: `SKU: ${activeVariant.sku}`,
    }),
  ]);

  const metaChildren = [];
  if (activeVariant.weight_grams) {
    metaChildren.push(
      el("span", { text: `Вага: ${formatWeight(activeVariant.weight_grams)}` }),
    );
  }
  metaChildren.push(
    el("span", {
      text: `Загалом у мережі: ${activeVariant.total_available_qty || 0} шт.`,
    }),
  );
  if (product.safety_cert) {
    metaChildren.push(
      el("span", {
        className: "pdp-cert",
        text: product.safety_cert,
      }),
    );
  }
  const metaRow = el("div", { className: "pdp-meta-row" }, metaChildren);

  const variantTiles = variants.map((v) => {
    const isSelected = Number(v.id) === Number(activeVariant.id);
    const avail = Number(v.total_available_qty || 0);
    const tileClasses = ["variant-tile"];
    if (isSelected) tileClasses.push("is-selected");
    if (avail <= 0) tileClasses.push("variant-btn--oos");

    return el(
      "button",
      {
        className: tileClasses.join(" "),
        attrs: {
          type: "button",
          title: avail > 0 ? `${v.size} · ${v.color} (${avail} шт.)` : "Немає в наявності",
        },
        on: {
          click: () => {
            state.activeVariantId = v.id;
            const variantImg = getVariantPrimaryImageUrl(product, v.id);
            if (variantImg) {
              activeModalImageUrl = variantImg;
            }
            renderProductModal(product.id, v.id, { freshProduct: product });
          },
        },
      },
      [
        el("span", { className: "variant-tile__size", text: v.size }),
        el("span", {
          className: "variant-tile__color",
          text: avail > 0 ? v.color : `${v.color} · немає`,
        }),
      ],
    );
  });

  const guideSpec = getSizeGuideSpec(product.category);
  const sizeGuidePanel = sizeGuideOpen
    ? el("div", { className: "pdp-size-guide" }, [
        el("span", { className: "micro-label", text: guideSpec.title }),
        el("table", { className: "size-guide-table" }, [
          el("thead", {}, [
            el(
              "tr",
              {},
              guideSpec.headers.map((h) => el("th", { text: h })),
            ),
          ]),
          el(
            "tbody",
            {},
            guideSpec.rows.map((cells) =>
              el(
                "tr",
                {},
                cells.map((cell) => el("td", { text: cell })),
              ),
            ),
          ),
        ]),
        el("div", { className: "pdp-care-box" }, [
          el("span", { className: "micro-label", text: "Догляд за матеріалом" }),
          el("p", { className: "pdp-care-box__copy", text: guideSpec.care }),
        ]),
      ])
    : null;

  const variantBlock = el("div", {}, [
    el("div", { className: "pdp-variant-head" }, [
      el("span", {
        className: "micro-label",
        text: `Розмір та колір (${activeVariant.size} · ${activeVariant.color})`,
      }),
      el(
        "button",
        {
          className: "pdp-guide-toggle",
          attrs: {
            type: "button",
            "aria-expanded": String(sizeGuideOpen),
          },
          on: {
            click: () => {
              sizeGuideOpen = !sizeGuideOpen;
              renderProductModal(product.id, activeVariant.id, { freshProduct: product });
            },
          },
        },
        [createIcon("ruler", 13), el("span", { text: "Розмірна сітка та догляд" })],
      ),
    ]),
    sizeGuidePanel,
    el("div", { className: "variant-grid" }, variantTiles),
  ]);

  const hasStock = Number(activeVariant.total_available_qty || 0) > 0;
  const isBisSubscribed =
    state.backInStockVariantIds &&
    state.backInStockVariantIds.has(Number(activeVariant.id));
  const addBtn = hasStock
    ? el("button", {
        className: "btn btn--primary btn--full",
        text: "Додати до кошика",
        attrs: { type: "button" },
        on: {
          click: () => actions.quickAddVariant(activeVariant, addBtn),
        },
      })
    : el(
        "button",
        {
          className: isBisSubscribed
            ? "btn btn--subtle btn--full"
            : "btn btn--outline btn--full",
          attrs: { type: "button" },
          on: {
            click: () => actions.toggleBackInStock(activeVariant, addBtn),
          },
        },
        isBisSubscribed
          ? [
              createIcon("check", 14),
              document.createTextNode(" Сповіщення активне (скасувати)"),
            ]
          : [document.createTextNode("Повідомити, коли з'явиться")],
      );

  const pdpHeartBtn = buildWishlistHeartButton(product, { variant: "pdp" });
  const ctaRow = el("div", { className: "pdp-cta-row" }, [addBtn, pdpHeartBtn]);

  const locationLookup = new Map(state.locations.map((l) => [l.id, l]));
  const stockRows = (activeVariant.locations || []).map((loc) => {
    const isWarehouse = loc.location_type === "warehouse";
    const metaLoc = locationLookup.get(loc.location_id);
    const avail = Number(loc.available_qty || 0);
    const reserved = Number(loc.reserved_qty || 0);

    const subtitle = isWarehouse
      ? "Доставка Новою Поштою, Укрпоштою та Meest по Україні"
      : `Самовивіз · 0 UAH${metaLoc?.address ? ` · ${metaLoc.address}` : ""}`;

    const rightChildren = [
      el("span", {
        className: avail > 0 ? "stock-qty tabular" : "stock-qty stock-qty--empty",
        text: avail > 0 ? `${avail} шт.` : "Немає",
      }),
    ];

    if (reserved > 0) {
      rightChildren.push(
        el("span", {
          className: "stock-reserved tabular",
          text: `резерв: ${reserved} шт.`,
        }),
      );
    }

    if (!isWarehouse && avail > 0) {
      rightChildren.push(
        el("button", {
          className: "stock-pickup-link",
          text: "Обрати самовивіз",
          attrs: { type: "button" },
          on: {
            click: () => {
              actions.selectStoreForPickup(loc.location_id, false);
            },
          },
        }),
      );
    }

    return el(
      "div",
      {
        className: isWarehouse
          ? "stock-matrix__row stock-matrix__row--warehouse"
          : "stock-matrix__row",
      },
      [
        el("div", {}, [
          el("div", { className: "stock-matrix__name", text: loc.name }),
          el("div", { className: "stock-matrix__sub", text: subtitle }),
        ]),
        el("div", { className: "stock-matrix__right" }, rightChildren),
      ],
    );
  });

  const stockMatrix = el("div", { className: "stock-matrix" }, [
    el("span", {
      className: "micro-label",
      text: "Наявність на складі та в магазинах",
    }),
    el("div", { className: "stock-matrix__list" }, stockRows),
  ]);

  const lookbooks = Array.isArray(product.lookbooks) ? product.lookbooks : [];
  const lookbooksBlock = lookbooks.length
    ? el("div", { className: "pdp-lookbooks" }, [
        el("span", { className: "micro-label", text: "В образах Lookbook" }),
        el(
          "div",
          { className: "pdp-lookbooks__list" },
          lookbooks.map((lb) => {
            const thumb = isValidImageUrl(lb.image_url)
              ? el("img", {
                  className: "pdp-lookbook-chip__img",
                  attrs: {
                    src: withAssetVersion(lb.image_url),
                    alt: lb.title || lb.code,
                    loading: "lazy",
                    decoding: "async",
                  },
                })
              : null;
            return el(
              "button",
              {
                className: "pdp-lookbook-chip",
                attrs: { type: "button" },
                on: { click: () => actions.openLookOverlay(lb.id) },
              },
              [
                thumb,
                el("div", { className: "pdp-lookbook-chip__meta" }, [
                  el("span", { className: "micro-label", text: lb.code || "LOOK" }),
                  el("span", {
                    className: "pdp-lookbook-chip__title",
                    text: `${lb.title || lb.code} ↗`,
                  }),
                ]),
              ],
            );
          }),
        ),
      ])
    : null;

  const pdpCollections =
    Array.isArray(product.collections) && product.collections.length
      ? el(
          "div",
          { className: "pdp-collections" },
          product.collections.map((col) =>
            el("span", {
              className: "collection-tag",
              text: formatCollectionLabel(col),
            }),
          ),
        )
      : null;

  const crossSellItems = pickCrossSellProducts(product, 3);
  const crossSellBlock = crossSellItems.length
    ? el("div", { className: "pdp-cross-sell" }, [
        el("span", { className: "micro-label", text: "Поєднати образ" }),
        el(
          "div",
          { className: "pdp-cross-sell__grid" },
          crossSellItems.map((item) => {
            const { min } = getProductPriceRange(item);
            return el(
              "button",
              {
                className: "cross-sell-card",
                attrs: { type: "button" },
                on: { click: () => actions.openProductModal(item.id) },
              },
              [
                el("div", { className: "cross-sell-card__media" }, [
                  el("img", {
                    className: "cross-sell-card__img",
                    attrs: {
                      src: resolveProductImage(item),
                      alt: item.name,
                      loading: "lazy",
                      decoding: "async",
                    },
                  }),
                ]),
                el("span", { className: "cross-sell-card__name", text: item.name }),
                el("span", {
                  className: "cross-sell-card__price tabular",
                  text: formatUAH(min),
                }),
              ],
            );
          }),
        ),
      ])
    : null;

  const scrollBody = el("div", { className: "product-modal__scroll" }, [
    pdpCollections,
    el("h2", { className: "pdp-title", text: product.name }),
    priceRow,
    metaRow,
    el("p", { className: "pdp-description", text: product.description || "" }),
    variantBlock,
    ctaRow,
    stockMatrix,
    lookbooksBlock,
    crossSellBlock,
  ]);

  const detailCol = el("div", { className: "product-modal__detail" }, [
    topbar,
    scrollBody,
  ]);

  panel.replaceChildren(mediaCol, detailCol);
}

export function renderRecentlyViewed() {
  const section = document.getElementById("recent-section");
  const grid = document.getElementById("recent-grid");
  if (!section || !grid) return;

  const slugs = readRecentSlugs();
  const products = slugs
    .map((slug) => findProductBySlug(slug))
    .filter(Boolean);

  if (!products.length) {
    section.hidden = true;
    grid.replaceChildren();
    return;
  }

  section.hidden = false;
  const frag = document.createDocumentFragment();
  for (const product of products) {
    frag.appendChild(buildProductCard(product));
  }
  grid.replaceChildren(frag);
}

export function renderBoutiquesBand() {
  const grid = document.getElementById("boutiques-grid");
  const warehouseStrip = document.getElementById("warehouse-strip");
  if (!grid || !warehouseStrip) return;

  const stores = getStoreLocations();
  const cards = stores.map((store, idx) => {
    const number = String(idx + 1).padStart(2, "0");
    return el("article", { className: "boutique-card" }, [
      el("div", {}, [
        el("div", {
          className: "boutique-card__index",
          text: `${number} · ${store.city}`,
        }),
        el("h3", { className: "boutique-card__name", text: store.name }),
        el("p", { className: "boutique-card__address", text: store.address }),
        el("div", {
          className: "boutique-card__promise",
          text: "Самовивіз за 15 хв · Безкоштовно",
        }),
        el("div", {
          className: "boutique-card__hours",
          text: "Щодня 10:00 — 21:00",
        }),
      ]),
      el("button", {
        className: "btn btn--subtle btn--sm",
        text: "Обрати для самовивозу",
        attrs: { type: "button" },
        on: { click: () => actions.selectStoreForPickup(store.id, true) },
      }),
    ]);
  });

  grid.replaceChildren(...cards);

  const wh = getWarehouseLocation();
  if (wh) {
    warehouseStrip.replaceChildren(
      el("div", { className: "warehouse-strip__main" }, [
        el("span", { className: "micro-label", text: `Логістичний центр · ${wh.code}` }),
        el("div", { className: "warehouse-strip__title", text: wh.name }),
        el("div", {
          className: "warehouse-strip__meta",
          text: `${wh.city}, ${wh.address} · Відправлення по Україні`,
        }),
      ]),
      el("span", {
        className: "micro-label",
        text: "Безкоштовна доставка від 4 000 UAH",
      }),
    );
  } else {
    warehouseStrip.replaceChildren();
  }
}

export function renderSearchSuggestions() {
  const container = document.getElementById("search-suggestions");
  if (!container) return;

  const chips = [
    el("span", { className: "micro-label", text: "Популярні запити:" }),
    ...SUGGESTED_SEARCH_TERMS.map((term) =>
      el("button", {
        className: "search-chip",
        text: term,
        attrs: { type: "button" },
        on: {
          click: () => {
            const input = document.getElementById("search-input");
            if (input) {
              input.value = term;
              input.focus();
            }
            runLiveSearch(term);
          },
        },
      }),
    ),
  ];
  container.replaceChildren(...chips);
}

export async function runLiveSearch(query) {
  const clean = (query || "").trim();
  state.searchQuery = clean;
  const meta = document.getElementById("search-meta");
  const resultsEl = document.getElementById("search-results");
  if (!meta || !resultsEl) return;

  const seq = ++searchSeq;
  if (searchAbortController) {
    searchAbortController.abort();
  }
  searchAbortController = new AbortController();

  const activeCol = (state.collections || []).find(
    (c) =>
      state.activeCollection &&
      state.activeCollection !== "Усі" &&
      (c.slug || c.code || String(c.id)) === state.activeCollection,
  );
  const singleCol =
    !activeCol && (state.collections || []).length === 1 ? state.collections[0] : null;
  const colLabel = formatCollectionLabel(activeCol || singleCol);
  const defaultLoadingText = colLabel ? `Уся колекція ${colLabel}` : "Увесь каталог";

  meta.replaceChildren(
    el("span", {
      className: "micro-label",
      text: clean ? `Пошук: «${clean}»...` : defaultLoadingText,
    }),
  );

  try {
    const data = await api.getProducts(
      { q: clean, category: "Усі", limit: 50 },
      { signal: searchAbortController.signal },
    );
    if (seq !== searchSeq) return;

    const list = data.products || [];
    const metaNodes = [
      el("span", {
        className: "micro-label",
        text: clean
          ? `Результати для «${clean}»: ${pluralizePositions(list.length)}`
          : `Опублікований каталог: ${pluralizePositions(list.length)}`,
      }),
    ];
    if (clean) {
      metaNodes.push(
        el("button", {
          className: "text-link",
          text: "Очистити",
          attrs: { type: "button" },
          on: {
            click: () => {
              const input = document.getElementById("search-input");
              if (input) input.value = "";
              runLiveSearch("");
            },
          },
        }),
      );
    }
    meta.replaceChildren(...metaNodes);

    if (!list.length) {
      resultsEl.replaceChildren(
        el("div", { className: "catalog-empty" }, [
          el("h3", {
            className: "catalog-empty__title",
            text: `За запитом «${clean}» нічого не знайдено`,
          }),
          el("p", {
            className: "catalog-empty__copy",
            text: "Спробуйте пошукати за назвою моделі, кольором або артикулом SKU.",
          }),
        ]),
      );
      return;
    }

    const fragment = document.createDocumentFragment();
    for (const product of list) {
      fragment.appendChild(buildProductCard(product));
    }
    resultsEl.replaceChildren(fragment);
  } catch (err) {
    if (err?.name === "AbortError" || seq !== searchSeq) return;
    meta.replaceChildren(
      el("span", { className: "inline-error", text: err.message }),
    );
  }
}

function bindToolbarEvents() {
  const sortSelect = document.getElementById("catalog-sort");
  if (sortSelect) {
    sortSelect.addEventListener("change", () => {
      state.sortBy = sortSelect.value;
      state.catalogFilters.sort = sortSelect.value;
      state.catalogFilters.page = 1;
      actions.applyCatalogFilters();
    });
  }

  document.querySelectorAll("[data-density]").forEach((btn) => {
    btn.addEventListener("click", () => {
      persistViewDensity(Number(btn.dataset.density));
      renderCatalogGrid();
    });
  });
}

function bindFacetEvents() {
  const sizeSelect = document.getElementById("facet-size");
  sizeSelect?.addEventListener("change", () => {
    state.catalogFilters.size = sizeSelect.value;
    state.catalogFilters.page = 1;
    actions.applyCatalogFilters();
  });

  const colorSelect = document.getElementById("facet-color");
  colorSelect?.addEventListener("change", () => {
    state.catalogFilters.color = colorSelect.value;
    state.catalogFilters.page = 1;
    actions.applyCatalogFilters();
  });

  const locSelect = document.getElementById("facet-location");
  locSelect?.addEventListener("change", () => {
    state.catalogFilters.location_id = locSelect.value;
    state.catalogFilters.page = 1;
    actions.applyCatalogFilters();
  });

  const inStockEl = document.getElementById("facet-in-stock");
  inStockEl?.addEventListener("change", () => {
    state.catalogFilters.in_stock = inStockEl.checked;
    state.catalogFilters.page = 1;
    actions.applyCatalogFilters();
  });

  const minPriceEl = document.getElementById("facet-min-price");
  const maxPriceEl = document.getElementById("facet-max-price");

  const schedulePriceFetch = () => {
    window.clearTimeout(priceDebounceTimer);
    priceDebounceTimer = window.setTimeout(() => {
      state.catalogFilters.min_price = minPriceEl?.value.trim() || "";
      state.catalogFilters.max_price = maxPriceEl?.value.trim() || "";
      state.catalogFilters.page = 1;
      actions.applyCatalogFilters();
    }, 320);
  };

  minPriceEl?.addEventListener("input", schedulePriceFetch);
  maxPriceEl?.addEventListener("input", schedulePriceFetch);

  const resetBtn = document.getElementById("btn-reset-facets");
  resetBtn?.addEventListener("click", () => {
    actions.resetCatalogFilters();
  });
}

function bindSearchEvents() {
  renderSearchSuggestions();
  const input = document.getElementById("search-input");
  if (!input) return;

  input.addEventListener("input", () => {
    window.clearTimeout(searchDebounceTimer);
    searchDebounceTimer = window.setTimeout(() => {
      runLiveSearch(input.value);
    }, 220);
  });
}
