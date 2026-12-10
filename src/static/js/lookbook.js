/**
 * CORPUS TERRAE · Editorial Lookbook Mosaic, Interactive Layering Stage (LOT 005)
 * & Zara-Style "ОБРАЗ" (Shop the Look) Split-View.
 * Zero-XSS DOM construction via el(), textContent, replaceChildren & SVG icons.
 */

import { createIcon } from "./icons.js";
import {
  el,
  formatQuickAddLabel,
  formatUAH,
  resolveProductImage,
  state,
} from "./state.js";

export const FALLBACK_LOOKBOOK_COLLECTION = [
  {
    id: "look-01",
    index: "01",
    code: "TERRA ROSSA",
    title: "TERRA ROSSA",
    subtitle: "3L Waxed Shell · Scoria Cargo · Cruda",
    image: "/static/assets/images/look-01-terra-rossa.webp",
    collection_code: "LOT-004",
    collection_title: "SUTURA",
    slugs: [
      "terroni-shell-anorak",
      "scoria-cargo-pants",
      "cruda-stripe-oversuit",
      "stratum-rib-hood",
    ],
    subjects: [],
  },
  {
    id: "look-02",
    index: "02",
    code: "NOCTIS",
    title: "NOCTIS",
    subtitle: "Cenere 800FP · Radix 35L",
    image: "/static/assets/images/look-02-noctis-flash.webp",
    collection_code: "LOT-004",
    collection_title: "SUTURA",
    slugs: ["cenere-down-parka", "radix-35l-pack"],
    subjects: [],
  },
  {
    id: "look-03",
    index: "03",
    code: "CAM 08/09",
    title: "CAM 08/09",
    subtitle: "Specimen 3M · Nightwalk",
    image: "/static/assets/images/look-03-trailcam.webp",
    collection_code: "LOT-004",
    collection_title: "SUTURA",
    slugs: ["specimen-reflect-shell", "nightwalk-tech-pants", "stratum-rib-hood"],
    subjects: [],
  },
  {
    id: "look-04",
    index: "04",
    code: "RIDGE",
    title: "RIDGE",
    subtitle: "Oxidized Knit · Basalt 14oz · Solum",
    image: "/static/assets/images/look-04-ridge-2004.webp",
    collection_code: "LOT-004",
    collection_title: "SUTURA",
    slugs: [
      "oxidized-knit-longsleeve",
      "basalt-wide-zip-denim",
      "terra-messenger-bag",
      "solum-lug-boots",
    ],
    subjects: [],
  },
  {
    id: "look-05",
    index: "05",
    code: "LIMESTONE",
    title: "LIMESTONE",
    subtitle: "Raw Rib Linen · Scoria · Solum",
    image: "/static/assets/images/look-05-limestone.webp",
    collection_code: "LOT-004",
    collection_title: "SUTURA",
    slugs: ["raw-rib-tank", "scoria-cargo-pants", "solum-lug-boots"],
    subjects: [],
  },
  {
    id: "look-06",
    index: "06",
    code: "ATELIER",
    title: "ATELIER",
    subtitle: "Dry Wool · Pinstripe · Basalt",
    image: "/static/assets/images/look-06-atelier-flash.webp",
    collection_code: "LOT-004",
    collection_title: "SUTURA",
    slugs: [
      "archivio-tailored-coat",
      "oxidized-knit-longsleeve",
      "raw-rib-tank",
      "pinstripe-wide-trousers",
      "basalt-wide-zip-denim",
      "solum-lug-boots",
    ],
    subjects: [],
  },
];

export const LOOKBOOK_COLLECTION = FALLBACK_LOOKBOOK_COLLECTION;

const LAYER_BUCKETS = [
  {
    id: "base",
    index: "01",
    title: "BASE LAYER",
    subtitle: "Базовий шар до тіла",
    groups: new Set(["base"]),
  },
  {
    id: "mid",
    index: "02",
    title: "MID LAYER",
    subtitle: "Утеплення та середній шар",
    groups: new Set(["mid"]),
  },
  {
    id: "outer",
    index: "03",
    title: "OUTER & SHELL",
    subtitle: "Мембрана та зовнішня оболонка",
    groups: new Set(["shell", "insulation"]),
  },
  {
    id: "gear",
    index: "04",
    title: "HEAD, HANDS, FOOTWEAR & GEAR",
    subtitle: "Взуття, захист та спорядження",
    groups: new Set(["footwear", "accessories"]),
  },
];

const LAYER_GROUP_LABELS = {
  base: "BASE",
  mid: "MID",
  shell: "SHELL",
  insulation: "INSULATION",
  footwear: "FOOTWEAR",
  accessories: "GEAR",
};

function getActiveLookbooks() {
  if (Array.isArray(state.lookbooks) && state.lookbooks.length > 0) {
    return state.lookbooks.map((item, idx) => ({
      id: item.id,
      index: String(item.index || String(idx + 1).padStart(2, "0")),
      code: item.code || item.title || `LOOK ${idx + 1}`,
      title: item.title || item.code || `LOOK ${idx + 1}`,
      subtitle: item.subtitle || "",
      image: item.image_url || item.image || "/static/assets/images/look-01-terra-rossa.webp",
      collection_code: item.collection_code || "",
      collection_title: item.collection_title || "",
      collection_slug: item.collection_slug || "",
      slugs: Array.isArray(item.slugs) ? item.slugs : [],
      subjects: Array.isArray(item.subjects) ? item.subjects : [],
    }));
  }
  return FALLBACK_LOOKBOOK_COLLECTION;
}

let actions = null;

export function initLookbook(appActions) {
  actions = appActions;
  document.getElementById("btn-close-look")?.addEventListener("click", () => {
    actions.closeAllOverlays();
  });
  document.getElementById("btn-back-look")?.addEventListener("click", () => {
    actions.popOverlay();
  });
}

function createPendingPlate(code, title, hint) {
  return el("div", { className: "media-pending" }, [
    el("span", { className: "media-pending__code", text: code }),
    el("span", { className: "media-pending__name", text: title }),
    el("span", { className: "media-pending__hint", text: hint }),
  ]);
}

function createSafeImage(src, alt, className, fallbackCode, fallbackTitle) {
  const img = el("img", {
    className,
    attrs: { src, alt, loading: "lazy", decoding: "async" },
  });
  img.addEventListener("error", () => {
    const parent = img.parentElement;
    if (!parent || parent.querySelector(".media-pending")) return;
    img.style.display = "none";
    parent.appendChild(
      createPendingPlate(fallbackCode, fallbackTitle, "CORPUS TERRAE · ФОТО ОНОВЛЮЄТЬСЯ"),
    );
  });
  return img;
}

function syncViewportOrientation(img, viewportEl) {
  const apply = () => {
    if (!img.naturalWidth || !img.naturalHeight) return;
    const isLandscape = img.naturalWidth > img.naturalHeight * 1.05;
    viewportEl.classList.toggle("is-landscape", isLandscape);
  };
  if (img.complete) {
    apply();
  } else {
    img.addEventListener("load", apply, { once: true });
  }
}

function prefersReducedMotion() {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

function triggerEditorialFlash(flashEl, onComplete) {
  if (!flashEl || prefersReducedMotion()) {
    onComplete();
    return;
  }
  flashEl.classList.remove("is-flashing");
  // Force style flush so repeated clicks replay flash animation cleanly.
  void flashEl.offsetWidth;
  flashEl.classList.add("is-flashing");
  window.setTimeout(() => {
    onComplete();
    window.setTimeout(() => {
      flashEl.classList.remove("is-flashing");
    }, 180);
  }, 190);
}

function findProductsBySlugs(slugs) {
  const pool = state.allProducts.length ? state.allProducts : state.products;
  const bySlug = new Map(pool.map((p) => [p.slug, p]));
  return slugs.map((slug) => bySlug.get(slug)).filter(Boolean);
}

function getCapsuleProducts() {
  return state.allProducts.length ? state.allProducts : state.products;
}

function resolveItemPrice(item, selectedVariant) {
  if (
    selectedVariant &&
    selectedVariant.price_override !== null &&
    selectedVariant.price_override !== undefined
  ) {
    return Number(selectedVariant.price_override);
  }
  return Number(item.price || 0);
}

function pickDefaultVariant(item) {
  const variants = Array.isArray(item.variants) ? item.variants : [];
  if (!variants.length) return null;
  const inStock = variants.filter((v) => Number(v.available_qty || 0) > 0);
  const noteLower = String(item.layer_note || "").toLowerCase();
  if (noteLower && inStock.length > 1) {
    const colorMatched = inStock.find(
      (v) => v.color && noteLower.includes(String(v.color).toLowerCase()),
    );
    if (colorMatched) return colorMatched;
  }
  return inStock[0] || variants[0];
}

function buildInteractiveStageViewport(look, { onSelectSubject, isLandscapeHint = false }) {
  const displayLabel = look.title || look.code;
  const img = createSafeImage(
    look.image,
    `${look.index} · ${displayLabel}`,
    "look-stage__img",
    `ОБРАЗ ${look.index}`,
    displayLabel,
  );
  const vignette = el("div", { className: "look-stage__vignette", attrs: { "aria-hidden": "true" } });
  const flashEl = el("div", { className: "look-stage__flash", attrs: { "aria-hidden": "true" } });
  const badge = el("div", { className: "look-stage__badge" }, [
    createIcon("layers", 12),
    el("span", {
      text: `${look.collection_code || "LOT-005"} · ${look.subjects.length} ПЕРСОНАЖ`,
    }),
  ]);

  const viewport = el(
    "div",
    {
      className: `look-stage__viewport${isLandscapeHint ? " is-landscape" : ""}`,
      on: {
        click: () => {
          const primary = look.subjects[0] || null;
          triggerEditorialFlash(flashEl, () => {
            onSelectSubject(primary ? primary.id : null);
          });
        },
      },
    },
    [img, vignette, badge, flashEl],
  );
  syncViewportOrientation(img, viewport);

  const resetZoom = () => {
    viewport.classList.remove("is-zoomed");
    img.style.transform = "scale(1)";
  };

  look.subjects.forEach((subject, sIdx) => {
    const xPct = Math.max(4, Math.min(96, Number(subject.hotspot_x ?? 50)));
    const yPct = Math.max(6, Math.min(94, Number(subject.hotspot_y ?? 50)));
    const zoom = Math.max(1.05, Math.min(2.4, Number(subject.zoom_scale ?? 1.4)));
    const itemCount = Array.isArray(subject.items) ? subject.items.length : 0;

    let alignCls = "";
    if (yPct >= 66) {
      alignCls = " look-hotspot--align-top";
    } else if (xPct >= 54) {
      alignCls = " look-hotspot--align-left";
    }

    const hotspotBtn = el(
      "button",
      {
        className: `look-hotspot${alignCls}`,
        attrs: {
          type: "button",
          "aria-label": `Пошаровий розбір: ${subject.title} (${itemCount} шарів)`,
        },
      },
      [
        el("span", { className: "look-hotspot__pulse", attrs: { "aria-hidden": "true" } }),
        el("span", { className: "look-hotspot__core", attrs: { "aria-hidden": "true" } }, [
          el("span", { className: "look-hotspot__dot" }),
        ]),
        el("span", { className: "look-hotspot__tag" }, [
          el("span", {
            className: "look-hotspot__code",
            text: `SUBJECT ${String(sIdx + 1).padStart(2, "0")} · ${subject.code}`,
          }),
          el("span", { className: "look-hotspot__title", text: subject.title }),
          el("span", { className: "look-hotspot__cta" }, [
            el("span", { text: `${itemCount} ШАРІВ · РОЗБІР` }),
            createIcon("arrow-right", 11),
          ]),
        ]),
      ],
    );

    hotspotBtn.style.left = `${xPct}%`;
    hotspotBtn.style.top = `${yPct}%`;

    const activateZoom = () => {
      viewport.classList.add("is-zoomed");
      hotspotBtn.classList.add("is-active");
      img.style.transformOrigin = `${xPct}% ${yPct}%`;
      img.style.transform = `scale(${zoom})`;
    };

    const deactivateZoom = () => {
      hotspotBtn.classList.remove("is-active");
      resetZoom();
    };

    hotspotBtn.addEventListener("pointerenter", activateZoom);
    hotspotBtn.addEventListener("focus", activateZoom);
    hotspotBtn.addEventListener("pointerleave", deactivateZoom);
    hotspotBtn.addEventListener("blur", deactivateZoom);
    hotspotBtn.addEventListener("click", (evt) => {
      evt.stopPropagation();
      triggerEditorialFlash(flashEl, () => {
        onSelectSubject(subject.id);
      });
    });

    viewport.appendChild(hotspotBtn);
  });

  return viewport;
}

function buildZaraStudioTile(product) {
  const variants = product.variants || [];
  const prices = variants.map((v) => Number(v.price || 0));
  const minPrice = prices.length ? Math.min(...prices) : 0;

  const openDetails = () => {
    actions.openProductModal(product.id);
  };

  const mediaWrap = el(
    "div",
    {
      className: "zara-tile__media",
      on: { click: openDetails },
    },
    [
      createSafeImage(
        resolveProductImage(product),
        product.name,
        "zara-tile__img",
        product.safety_cert || "LOT 004",
        product.name,
      ),
    ],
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
        title: avail > 0 ? `Додати ${label}` : "Немає в наявності",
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
    attrs: {
      type: "button",
      "aria-label": `Швидко додати ${product.name}`,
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
  }, [createIcon("plus", 14)]);

  return el("article", { className: "zara-tile" }, [
    mediaWrap,
    el("button", {
      className: "zara-tile__name",
      text: product.name,
      attrs: { type: "button" },
      on: { click: openDetails },
    }),
    el("span", {
      className: "zara-tile__price",
      text: formatUAH(minPrice),
    }),
    plusBtn,
    sizesRow,
  ]);
}

export function renderLookbookMosaic() {
  const container = document.getElementById("lookbook-mosaic");
  if (!container) return;

  const lookbooks = getActiveLookbooks();
  const interactiveLooks = lookbooks.filter((l) => l.subjects && l.subjects.length > 0);
  const classicLooks = lookbooks.filter((l) => !l.subjects || l.subjects.length === 0);

  const frag = document.createDocumentFragment();

  // 1. Featured LOT 005 · BASALT Interactive Layering Showcase
  if (interactiveLooks.length > 0) {
    frag.appendChild(
      el("div", { className: "look-section-divider" }, [
        el("div", { className: "look-section-divider__left" }, [
          el("span", { className: "micro-label", text: "LOT 005 · BASALT · НОВИЙ ДРОП" }),
          el("h3", {
            className: "look-section-divider__title",
            text: "Інтерактивний пошаровий Lookbook",
          }),
        ]),
        el("span", { className: "look-section-divider__hint" }, [
          createIcon("crosshair", 13),
          el("span", {
            text: "Наведіть на мітку для наближення · Клікніть для пошарового розбору",
          }),
        ]),
      ]),
    );

    interactiveLooks.forEach((look, idx) => {
      const displayLabel = look.title || look.code;
      const isWideThird = interactiveLooks.length % 2 === 1 && idx === interactiveLooks.length - 1;
      const totalItems = look.subjects.reduce(
        (sum, sub) => sum + (Array.isArray(sub.items) ? sub.items.length : 0),
        0,
      );

      const viewport = buildInteractiveStageViewport(look, {
        isLandscapeHint: isWideThird,
        onSelectSubject: (subjectId) => {
          actions.openLookOverlay(look.id, subjectId);
        },
      });

      const primarySubjectId = look.subjects[0]?.id ?? null;
      const stageCard = el(
        "article",
        { className: `look-stage${isWideThird ? " look-stage--wide" : ""}` },
        [
          viewport,
          el("div", { className: "look-stage__footer" }, [
            el("div", { className: "look-stage__info" }, [
              el("button", {
                className: "look-stage__title-btn",
                text: `${look.index} — ${displayLabel}`,
                attrs: { type: "button" },
                on: { click: () => actions.openLookOverlay(look.id, primarySubjectId) },
              }),
              el("span", {
                className: "look-stage__sub",
                text: look.subtitle || `${look.collection_code} · ${totalItems} шарів`,
              }),
            ]),
            el(
              "button",
              {
                className: "look-stage__open-btn",
                attrs: { type: "button" },
                on: { click: () => actions.openLookOverlay(look.id, primarySubjectId) },
              },
              [
                createIcon("layers", 13),
                el("span", { text: `Розбір (${totalItems})` }),
              ],
            ),
          ]),
        ],
      );
      frag.appendChild(stageCard);
    });
  }

  // 2. Classic Archival Lookbook Mosaic (LOT 004 · SUTURA)
  if (classicLooks.length > 0) {
    if (interactiveLooks.length > 0) {
      frag.appendChild(
        el("div", { className: "look-section-divider look-section-divider--archive" }, [
          el("div", { className: "look-section-divider__left" }, [
            el("span", { className: "micro-label", text: "LOT 004 · SUTURA" }),
            el("h3", {
              className: "look-section-divider__title",
              text: "Архівні образи",
            }),
          ]),
          el("span", {
            className: "look-section-divider__hint",
            text: `${classicLooks.length} ОБРАЗІВ · SHOP THE LOOK`,
          }),
        ]),
      );
    }

    classicLooks.forEach((look, idx) => {
      const matched = findProductsBySlugs(look.slugs);
      const itemCount = matched.length || look.slugs.length;
      const layoutSlot = String((idx % 6) + 1).padStart(2, "0");
      const displayLabel = look.title || look.code;

      const frame = el("div", { className: "look-plate__frame" }, [
        createSafeImage(
          look.image,
          `${look.index} · ${displayLabel}`,
          "look-plate__img",
          `ОБРАЗ ${look.index}`,
          displayLabel,
        ),
      ]);

      const card = el(
        "button",
        {
          className: `look-plate look-plate--${layoutSlot}`,
          attrs: { type: "button", "aria-label": `Відкрити образ ${displayLabel}` },
          on: { click: () => actions.openLookOverlay(look.id, null) },
        },
        [
          frame,
          el("div", { className: "look-plate__meta" }, [
            el("span", {
              className: "look-plate__title",
              text: `${look.index} — ${displayLabel}`,
            }),
            el("span", {
              className: "look-plate__count",
              text: look.collection_code
                ? `${look.collection_code} · ${itemCount} реч.`
                : `${itemCount} реч.`,
            }),
          ]),
        ],
      );
      frag.appendChild(card);
    });
  }

  container.replaceChildren(frag);
}

function buildLayerItemCard(item, selectedMap, onSelectionChange) {
  const variants = Array.isArray(item.variants) ? item.variants : [];
  let activeVariant = selectedMap.get(item.id) || pickDefaultVariant(item);
  if (activeVariant) selectedMap.set(item.id, activeVariant);

  const openProduct = () => {
    actions.openProductModal(item.product_id, activeVariant ? activeVariant.id : null);
  };

  const priceEl = el("span", {
    className: "layer-card__price",
    text: formatUAH(resolveItemPrice(item, activeVariant)),
  });

  const stockEl = el("span", { className: "layer-card__stock" });

  const addBtn = el(
    "button",
    {
      className: "layer-add-btn",
      attrs: { type: "button" },
      on: {
        click: () => {
          if (!activeVariant) return;
          actions.quickAddVariant(
            {
              ...activeVariant,
              total_available_qty: activeVariant.available_qty,
            },
            addBtn,
          );
        },
      },
    },
    [createIcon("plus", 12), el("span", { text: "В кошик" })],
  );

  const syncVariantUI = () => {
    const avail = activeVariant ? Number(activeVariant.available_qty || 0) : 0;
    priceEl.textContent = formatUAH(resolveItemPrice(item, activeVariant));
    stockEl.textContent = avail > 0 ? `В наявності · ${avail} шт.` : "Немає в наявності";
    stockEl.classList.toggle("is-out", avail <= 0);
    addBtn.disabled = !activeVariant || avail <= 0;
  };
  syncVariantUI();

  const sizeButtons = [];
  const sizesRow = el("div", { className: "layer-card__sizes" });
  variants.forEach((variant) => {
    const avail = Number(variant.available_qty || 0);
    const isSelected = activeVariant && Number(activeVariant.id) === Number(variant.id);
    const label = formatQuickAddLabel(variant, variants);
    const sBtn = el("button", {
      className: `layer-size-btn${isSelected ? " is-selected" : ""}`,
      text: label,
      attrs: {
        type: "button",
        disabled: avail <= 0,
        title: avail > 0 ? `${variant.size} · ${variant.color}` : "Немає в наявності",
      },
      on: {
        click: () => {
          activeVariant = variant;
          selectedMap.set(item.id, variant);
          sizeButtons.forEach((btn) => btn.classList.remove("is-selected"));
          sBtn.classList.add("is-selected");
          syncVariantUI();
          onSelectionChange();
        },
      },
    });
    sizeButtons.push(sBtn);
    sizesRow.appendChild(sBtn);
  });

  const groupKey = String(item.layer_group || "base").toLowerCase();
  const groupTag = LAYER_GROUP_LABELS[groupKey] || groupKey.toUpperCase();
  const isOuter = groupKey === "shell" || groupKey === "insulation";

  const thumbBtn = el(
    "button",
    {
      className: "layer-card__thumb-btn",
      attrs: { type: "button", "aria-label": `Детальніше: ${item.product_name}` },
      on: { click: openProduct },
    },
    [
      createSafeImage(
        item.image_url,
        item.product_name,
        "layer-card__thumb",
        groupTag,
        item.product_name,
      ),
    ],
  );

  const bodyCol = el("div", { className: "layer-card__body" }, [
    el("div", { className: "layer-card__meta" }, [
      el("span", {
        className: `layer-badge${isOuter ? " layer-badge--shell" : ""}`,
        text: `ШАР ${String(item.layer_order || 1).padStart(2, "0")} · ${groupTag}`,
      }),
      stockEl,
    ]),
    el("button", {
      className: "layer-card__name",
      text: item.product_name,
      attrs: { type: "button" },
      on: { click: openProduct },
    }),
    item.layer_note
      ? el("p", { className: "layer-card__note", text: item.layer_note })
      : null,
    sizesRow,
  ]);

  const asideCol = el("div", { className: "layer-card__aside" }, [priceEl, addBtn]);

  return el("article", { className: "layer-card" }, [thumbBtn, bodyCol, asideCol]);
}

function renderInteractiveSubjectSplit(look, activeSubject, colLabel) {
  const items = Array.isArray(activeSubject.items) ? activeSubject.items : [];
  const selectedMap = new Map();
  items.forEach((item) => {
    const def = pickDefaultVariant(item);
    if (def) selectedMap.set(item.id, def);
  });

  // Left Column: Portrait <-> Campaign Scene switcher + Sticky Frame
  let visualMode = "portrait"; // 'portrait' | 'scene'
  const stageSlot = el("div");

  const portraitBtn = el(
    "button",
    {
      className: "layer-mode-btn is-active",
      attrs: { type: "button" },
    },
    [createIcon("user", 12), el("span", { text: "Портрет (повний зріст)" })],
  );
  const sceneBtn = el(
    "button",
    {
      className: "layer-mode-btn",
      attrs: { type: "button" },
    },
    [createIcon("crosshair", 12), el("span", { text: "Кампейн-сцена" })],
  );

  const renderLeftStage = () => {
    portraitBtn.classList.toggle("is-active", visualMode === "portrait");
    sceneBtn.classList.toggle("is-active", visualMode === "scene");

    if (visualMode === "scene") {
      const interactiveScene = buildInteractiveStageViewport(look, {
        onSelectSubject: (nextSubjectId) => {
          state.activeLookSubjectId = nextSubjectId;
          renderLookOverlay(look.id, nextSubjectId);
        },
      });
      stageSlot.replaceChildren(interactiveScene);
      return;
    }

    const portraitImg = createSafeImage(
      activeSubject.portrait_image_url || look.image,
      activeSubject.title,
      "layer-portrait__img",
      activeSubject.code,
      activeSubject.title,
    );
    const portraitFrame = el("div", { className: "layer-portrait__stage" }, [portraitImg]);
    syncViewportOrientation(portraitImg, portraitFrame);
    stageSlot.replaceChildren(portraitFrame);
  };

  portraitBtn.addEventListener("click", () => {
    if (visualMode === "portrait") return;
    visualMode = "portrait";
    renderLeftStage();
  });
  sceneBtn.addEventListener("click", () => {
    if (visualMode === "scene") return;
    visualMode = "scene";
    renderLeftStage();
  });

  const modeBarChildren = [el("div", { className: "layer-mode-tabs" }, [portraitBtn, sceneBtn])];

  if (look.subjects.length > 1) {
    const subjectPills = el("div", { className: "layer-subject-pills" });
    look.subjects.forEach((sub, idx) => {
      const isCurrent = Number(sub.id) === Number(activeSubject.id);
      subjectPills.appendChild(
        el("button", {
          className: `layer-mode-btn${isCurrent ? " is-active" : ""}`,
          text: `SUBJECT ${String(idx + 1).padStart(2, "0")}`,
          attrs: { type: "button" },
          on: {
            click: () => {
              state.activeLookSubjectId = sub.id;
              renderLookOverlay(look.id, sub.id);
            },
          },
        }),
      );
    });
    modeBarChildren.push(subjectPills);
  }

  renderLeftStage();

  const leftCol = el("div", { className: "layer-split__portrait-col" }, [
    el("div", { className: "layer-mode-bar" }, modeBarChildren),
    stageSlot,
    el("div", { className: "layer-portrait__caption" }, [
      el("div", { className: "layer-portrait__meta-row" }, [
        el("span", {
          className: "micro-label",
          text: `${colLabel} · ${activeSubject.code}`,
        }),
        el("span", {
          className: "micro-label tabular-nums",
          text: `${items.length} ШАРІВ`,
        }),
      ]),
      el("h3", { className: "layer-portrait__title", text: activeSubject.title }),
      look.subtitle
        ? el("p", { className: "archive-opener__sub", text: look.subtitle })
        : null,
    ]),
  ]);

  // Right Column: Dynamic Kit Summary Bar + 4 Layer Groups
  const kitTotalEl = el("span", { className: "layer-kit-bar__total" });
  const addAllBtn = el(
    "button",
    {
      className: "layer-kit-bar__cta",
      attrs: { type: "button" },
      on: {
        click: () => {
          const selectedVariants = items
            .map((it) => selectedMap.get(it.id))
            .filter((v) => v && Number(v.available_qty || 0) > 0);
          actions.quickAddVariantsBatch(selectedVariants, addAllBtn);
        },
      },
    },
    [createIcon("bag", 14), el("span", { text: "Додати весь комплект" })],
  );

  const recalcKitSummary = () => {
    let total = 0;
    let availableCount = 0;
    items.forEach((it) => {
      const sel = selectedMap.get(it.id);
      total += resolveItemPrice(it, sel);
      if (sel && Number(sel.available_qty || 0) > 0) {
        availableCount += 1;
      }
    });
    kitTotalEl.textContent = `Весь комплект (${items.length} поз.) · ${formatUAH(total)}`;
    addAllBtn.disabled = availableCount === 0;
  };

  const groupsWrap = el("div", { className: "layer-split__breakdown-col" }, [
    el("div", { className: "layer-kit-bar" }, [
      el("div", { className: "layer-kit-bar__info" }, [
        el("span", {
          className: "micro-label",
          text: "Пошаровий розбір · від тіла назовні",
        }),
        kitTotalEl,
      ]),
      addAllBtn,
    ]),
  ]);

  LAYER_BUCKETS.forEach((bucket) => {
    const bucketItems = items.filter((it) =>
      bucket.groups.has(String(it.layer_group || "base").toLowerCase()),
    );
    if (!bucketItems.length) return;

    const cards = bucketItems.map((it) =>
      buildLayerItemCard(it, selectedMap, recalcKitSummary),
    );

    groupsWrap.appendChild(
      el("section", { className: "layer-group" }, [
        el("div", { className: "layer-group__head" }, [
          el("h4", { className: "layer-group__title" }, [
            el("span", { className: "layer-group__index", text: bucket.index }),
            el("span", { text: `· ${bucket.title}` }),
          ]),
          el("span", {
            className: "micro-label tabular-nums",
            text: `${bucket.subtitle} · ${bucketItems.length}`,
          }),
        ]),
        el("div", { className: "layer-group__list" }, cards),
      ]),
    );
  });

  recalcKitSummary();

  return el("div", { className: "layer-split" }, [leftCol, groupsWrap]);
}

export function renderLookOverlay(lookId, subjectId = null) {
  const lookbooks = getActiveLookbooks();
  const look =
    lookbooks.find((l) => String(l.id) === String(lookId)) || lookbooks[0];
  const headingEl = document.getElementById("look-overlay-heading");
  const bodyEl = document.getElementById("look-overlay-body");
  if (!look || !bodyEl) return;

  const displayLabel = look.title || look.code;
  const colLabel =
    look.collection_code && look.collection_title
      ? `${look.collection_code} · ${look.collection_title}`
      : look.collection_code || look.collection_title || "ARCHIVIO LOT 004";

  const hasSubjects = Array.isArray(look.subjects) && look.subjects.length > 0;

  let splitSection;
  let excludedSlugs;

  if (hasSubjects) {
    const activeSubject =
      look.subjects.find((s) => String(s.id) === String(subjectId)) || look.subjects[0];
    state.activeLookSubjectId = activeSubject.id;

    if (headingEl) {
      headingEl.textContent = `ОБРАЗ ${look.index} · ${displayLabel} · ПОШАРОВИЙ РОЗБІР`;
    }
    splitSection = renderInteractiveSubjectSplit(look, activeSubject, colLabel);
    excludedSlugs = new Set(
      (activeSubject.items || []).map((it) => it.product_slug).filter(Boolean),
    );
  } else {
    state.activeLookSubjectId = null;
    if (headingEl) {
      headingEl.textContent = `ОБРАЗ ${look.index} · ${displayLabel}`;
    }

    const lookItems = findProductsBySlugs(look.slugs);
    excludedSlugs = new Set(look.slugs);

    const photoWrap = el("div", { className: "look-split__photo-wrap" }, [
      createSafeImage(
        look.image,
        displayLabel,
        "look-split__photo",
        `ОБРАЗ ${look.index}`,
        displayLabel,
      ),
    ]);

    const leftCol = el("div", { className: "look-split__photo-col" }, [
      photoWrap,
      el("div", { className: "look-split__caption" }, [
        el("span", {
          className: "micro-label",
          text: `${colLabel} · ОБРАЗ ${look.index}`,
        }),
        el("p", { className: "archive-opener__sub", text: look.subtitle }),
      ]),
    ]);

    const itemsGrid = el(
      "div",
      { className: "look-items-grid" },
      lookItems.map((prod) => buildZaraStudioTile(prod)),
    );

    const rightCol = el("div", { className: "look-split__items-col" }, [
      el("div", { className: "look-split__items-head" }, [
        el("span", { className: "micro-label", text: "Речі в цьому образі" }),
        el("span", {
          className: "micro-label tabular",
          text: `${lookItems.length} шт.`,
        }),
      ]),
      itemsGrid,
    ]);

    splitSection = el("div", { className: "look-split" }, [leftCol, rightCol]);
  }

  const relatedItems = getCapsuleProducts()
    .filter((p) => !excludedSlugs.has(p.slug))
    .slice(0, 12);

  const recommendBand = el("section", { className: "recommend-band" }, [
    el("div", { className: "recommend-band__head" }, [
      el("h3", {
        className: "recommend-band__title",
        text: "ВАС МОЖЕ ЗАЦІКАВИТИ",
      }),
      el("span", {
        className: "micro-label",
        text: `${colLabel} · ${relatedItems.length} ПОЗ.`,
      }),
    ]),
    el(
      "div",
      { className: "recommend-grid" },
      relatedItems.map((prod) => buildZaraStudioTile(prod)),
    ),
  ]);

  bodyEl.replaceChildren(splitSection, recommendBand);
  bodyEl.scrollTop = 0;
}
