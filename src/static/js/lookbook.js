/**
 * CORPUS TERRAE · Editorial Lookbook Mosaic & Zara-Style "ОБРАЗ" (Shop the Look)
 * Renders live PostgreSQL lookbooks (state.lookbooks) with graceful fallback
 * and opens the split Look view + "ВАС МОЖЕ ЗАЦІКАВИТИ" studio grid.
 */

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
  },
];

export const LOOKBOOK_COLLECTION = FALLBACK_LOOKBOOK_COLLECTION;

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

function findProductsBySlugs(slugs) {
  const pool = state.allProducts.length ? state.allProducts : state.products;
  const bySlug = new Map(pool.map((p) => [p.slug, p]));
  return slugs.map((slug) => bySlug.get(slug)).filter(Boolean);
}

function getCapsuleProducts() {
  return state.allProducts.length ? state.allProducts : state.products;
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
    text: "+",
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
  });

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
  const frag = document.createDocumentFragment();
  lookbooks.forEach((look, idx) => {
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
        on: { click: () => actions.openLookOverlay(look.id) },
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

  container.replaceChildren(frag);
}

export function renderLookOverlay(lookId) {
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

  if (headingEl) {
    headingEl.textContent = `ОБРАЗ ${look.index} · ${displayLabel}`;
  }

  const lookItems = findProductsBySlugs(look.slugs);
  const lookSlugSet = new Set(look.slugs);
  const relatedItems = getCapsuleProducts().filter((p) => !lookSlugSet.has(p.slug));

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

  const splitSection = el("div", { className: "look-split" }, [leftCol, rightCol]);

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
