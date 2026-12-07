/**
 * CORPUS TERRAE · Editorial Catalog, Product Detail Modal, Search Overlay & Boutiques
 * Strict 0px monochrome aesthetic · 100% XSS-safe DOM rendering.
 */

import { api } from "./api.js";
import {
  el,
  findProductById,
  formatQuickAddLabel,
  formatUAH,
  formatWeight,
  getStoreLocations,
  getWarehouseLocation,
  persistViewDensity,
  pluralizePositions,
  resolveProductImage,
  state,
} from "./state.js";

const SUGGESTED_SEARCH_TERMS = ["Terroni", "Basalt", "Пуховик", "Черевики", "Рюкзак"];

let actions = null;
let searchDebounceTimer = null;

export function initCatalog(appActions) {
  actions = appActions;
  bindToolbarEvents();
  bindSearchEvents();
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

  const mediaBox = el(
    "div",
    {
      className: "product-card__media",
      on: { click: openDetails },
    },
    [img],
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

  for (const col of publishedCollections) {
    const colKey = col.slug || col.code || String(col.id);
    const isActive = state.activeCollection === colKey;
    const count = Number(
      col.product_count ?? (Array.isArray(col.product_slugs) ? col.product_slugs.length : 0),
    );
    const labelText =
      col.code && col.title ? `${col.code} · ${col.title}` : col.title || col.code || colKey;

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

function getSortedProducts(products) {
  const copy = [...products];
  if (state.sortBy === "price_asc") {
    copy.sort((a, b) => getProductPriceRange(a).min - getProductPriceRange(b).min);
  } else if (state.sortBy === "price_desc") {
    copy.sort((a, b) => getProductPriceRange(b).min - getProductPriceRange(a).min);
  }
  return copy;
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

  const sorted = getSortedProducts(state.products);
  if (countEl) {
    countEl.textContent = pluralizePositions(sorted.length).toUpperCase();
  }

  if (!sorted.length) {
    const emptyNode = el("div", { className: "catalog-empty" }, [
      el("h3", {
        className: "catalog-empty__title",
        text: "У цьому розділі наразі порожньо",
      }),
      el("p", {
        className: "catalog-empty__copy",
        text: "Оберіть іншу колекцію або категорію, або перегляньте всі доступні позиції.",
      }),
      el("button", {
        className: "btn btn--outline",
        text: "Показати всі позиції",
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
  for (const product of sorted) {
    fragment.appendChild(buildProductCard(product));
  }
  grid.replaceChildren(fragment);
}

export function renderProductModal(productId, preferredVariantId = null) {
  const panel = document.getElementById("product-modal-panel");
  if (!panel) return;

  const product = findProductById(productId);
  if (!product) return;

  state.activeProductId = product.id;
  const variants = product.variants || [];
  let activeVariant =
    variants.find((v) => v.id === preferredVariantId) ||
    variants.find((v) => v.id === state.activeVariantId) ||
    variants.find((v) => Number(v.total_available_qty || 0) > 0) ||
    variants[0];

  if (!activeVariant) return;
  state.activeVariantId = activeVariant.id;

  const mediaCol = el("div", { className: "product-modal__media" }, [
    el("img", {
      className: "product-modal__img",
      attrs: {
        src: resolveProductImage(product),
        alt: product.name,
      },
    }),
  ]);

  const topbar = el("div", { className: "product-modal__topbar" }, [
    el("span", {
      className: "micro-label",
      text: `${product.brand} · ${product.category}`,
    }),
    el("button", {
      className: "close-btn",
      text: "×",
      attrs: { type: "button", "aria-label": "Закрити" },
      on: { click: () => actions.popOverlay() },
    }),
  ]);

  const priceRow = el("div", { className: "pdp-price-row" }, [
    el("span", {
      className: "pdp-price tabular",
      text: formatUAH(activeVariant.price),
    }),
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
    const isSelected = v.id === activeVariant.id;
    return el(
      "button",
      {
        className: isSelected ? "variant-tile is-selected" : "variant-tile",
        attrs: { type: "button" },
        on: {
          click: () => {
            state.activeVariantId = v.id;
            renderProductModal(product.id, v.id);
          },
        },
      },
      [
        el("span", { className: "variant-tile__size", text: v.size }),
        el("span", { className: "variant-tile__color", text: v.color }),
      ],
    );
  });

  const variantBlock = el("div", {}, [
    el("span", {
      className: "micro-label",
      text: `Розмір та колір (${activeVariant.size} · ${activeVariant.color})`,
    }),
    el("div", { className: "variant-grid" }, variantTiles),
  ]);

  const hasStock = Number(activeVariant.total_available_qty || 0) > 0;
  const addBtn = el("button", {
    className: "btn btn--primary btn--full",
    text: hasStock ? "Додати до кошика" : "Немає в наявності",
    attrs: { type: "button", disabled: !hasStock },
    on: {
      click: () => actions.quickAddVariant(activeVariant, addBtn),
    },
  });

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

  const pdpCollections =
    Array.isArray(product.collections) && product.collections.length
      ? el(
          "div",
          { className: "pdp-collections" },
          product.collections.map((col) =>
            el("span", {
              className: "collection-tag",
              text: col.code && col.title ? `${col.code} · ${col.title}` : col.code || col.title,
            }),
          ),
        )
      : null;

  const scrollBody = el("div", { className: "product-modal__scroll" }, [
    pdpCollections,
    el("h2", { className: "pdp-title", text: product.name }),
    priceRow,
    metaRow,
    el("p", { className: "pdp-description", text: product.description || "" }),
    variantBlock,
    addBtn,
    stockMatrix,
  ]);

  const detailCol = el("div", { className: "product-modal__detail" }, [
    topbar,
    scrollBody,
  ]);

  panel.replaceChildren(mediaCol, detailCol);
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

  meta.replaceChildren(
    el("span", {
      className: "micro-label",
      text: clean ? `Пошук: «${clean}»...` : "Уся колекція Lot 004",
    }),
  );

  try {
    const data = await api.getProducts({ q: clean, category: "Усі" });
    const list = data.products || [];
    meta.replaceChildren(
      el("span", {
        className: "micro-label",
        text: clean
          ? `Результати для «${clean}»: ${pluralizePositions(list.length)}`
          : `Опублікований каталог: ${pluralizePositions(list.length)}`,
      }),
      clean
        ? el("button", {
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
          })
        : null,
    );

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
      renderCatalogGrid();
    });
  }

  document.querySelectorAll("[data-density]").forEach((btn) => {
    btn.addEventListener("click", () => {
      persistViewDensity(Number(btn.dataset.density));
      renderCatalogGrid();
    });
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
