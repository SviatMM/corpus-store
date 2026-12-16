/**
 * CORPUS TERRAE · Editorial Lookbook Mosaic, Collection Split-View,
 * Sideways Campaign <-> Full-Height Portrait Carousel & Full-Height Lightbox.
 * Zero-XSS DOM construction via el(), textContent, replaceChildren & SVG icons.
 */

import { createIcon } from "./icons.js?v=20261215a";
import {
  copyShareUrl,
  el,
  formatQuickAddLabel,
  formatUAH,
  resolveProductImage,
  state,
  withAssetVersion,
} from "./state.js?v=20261215a";

export const FALLBACK_LOOKBOOK_COLLECTION = [
  {
    id: "look-01",
    index: "01",
    code: "TERRA ROSSA",
    title: "TERRA ROSSA",
    subtitle: "3L Waxed Shell · Scoria Cargo · Cruda",
    image: "/static/assets/images/look-01-terra-rossa.webp",
    collection_code: "LOT-001",
    collection_title: "LOT 001 · SUTURA",
    collection_slug: "lot-001-sutura",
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
    collection_code: "LOT-001",
    collection_title: "LOT 001 · SUTURA",
    collection_slug: "lot-001-sutura",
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
    collection_code: "LOT-001",
    collection_title: "LOT 001 · SUTURA",
    collection_slug: "lot-001-sutura",
    slugs: ["specimen-reflect-shell", "nightwalk-tech-pants"],
    subjects: [],
  },
  {
    id: "look-04",
    index: "04",
    code: "EQUUS NIGHT",
    title: "EQUUS NIGHT",
    subtitle: "Calce Light Shell · Alabaster Ripstop · Nivis Hood",
    image: "/static/assets/images/look-07-equus-night.webp",
    collection_code: "LOT-001",
    collection_title: "LOT 001 · SUTURA",
    collection_slug: "lot-001-sutura",
    slugs: [
      "calce-light-shell",
      "alabaster-ripstop-pants",
      "nivis-light-hood",
      "trail-tactile-gloves",
      "solum-trail-low",
    ],
    subjects: [],
  },
  {
    id: "look-05",
    index: "05",
    code: "HELI CAMP",
    title: "HELI CAMP",
    subtitle: "Magma 800 Down · Bivouac Primaloft · Talus 3L Mittens",
    image: "/static/assets/images/look-08-heli-camp.webp",
    collection_code: "LOT-001",
    collection_title: "LOT 001 · SUTURA",
    collection_slug: "lot-001-sutura",
    slugs: [
      "magma-800-down-jacket",
      "bivouac-primaloft-pants",
      "ridge-ribbed-beanie",
      "talus-3l-mittens",
      "glacier-vibram-boots",
    ],
    subjects: [],
  },
  {
    id: "look-06",
    index: "06",
    code: "COULOIR MIST",
    title: "COULOIR MIST",
    subtitle: "Couloir 3L Pro · Piste 3L Bib · Ridge 28L",
    image: "/static/assets/images/look-09-couloir-mist.webp",
    collection_code: "LOT-001",
    collection_title: "LOT 001 · SUTURA",
    collection_slug: "lot-001-sutura",
    slugs: [
      "couloir-3l-pro-shell",
      "piste-3l-bib",
      "vertex-alpine-helmet",
      "sutura-frost-goggles",
      "ridge-28l-ski-pack",
      "talus-3l-mittens",
      "glacier-vibram-boots",
    ],
    subjects: [],
  },
];

export const LOOKBOOK_COLLECTION = FALLBACK_LOOKBOOK_COLLECTION;

let actions = null;
let activeCarousel = null;
let lightboxState = null;
let activeLookRecord = null;

function getActiveLookbooks() {
  if (Array.isArray(state.lookbooks) && state.lookbooks.length > 0) {
    return state.lookbooks.map((item, idx) => ({
      id: item.id,
      index: String(item.index || String(idx + 1).padStart(2, "0")),
      code: item.code || item.title || `LOOK ${idx + 1}`,
      title: item.title || item.code || `LOOK ${idx + 1}`,
      subtitle: item.subtitle || "",
      image: item.image_url || item.image || "/static/assets/images/look-01-terra-rossa.webp",
      collection_id: item.collection_id ?? null,
      collection_code: item.collection_code || "",
      collection_title: item.collection_title || "",
      collection_slug: item.collection_slug || "",
      slugs: Array.isArray(item.slugs) ? item.slugs : [],
      subjects: Array.isArray(item.subjects) ? item.subjects : [],
    }));
  }
  return FALLBACK_LOOKBOOK_COLLECTION;
}

export function findLookByCodeOrId(codeOrId) {
  const clean = String(codeOrId || "").trim().toLowerCase();
  if (!clean) return null;
  const lookbooks = getActiveLookbooks();
  return (
    lookbooks.find(
      (l) =>
        String(l.code || "").trim().toLowerCase() === clean ||
        String(l.id || "").trim().toLowerCase() === clean ||
        String(l.title || "").trim().toLowerCase() === clean,
    ) || null
  );
}

export function getLookShareCode(lookId) {
  const lookbooks = getActiveLookbooks();
  const found = lookbooks.find((l) => String(l.id) === String(lookId));
  return found ? String(found.code || found.id || "").trim() : "";
}

function findCollectionMeta(look) {
  const cols = Array.isArray(state.collections) ? state.collections : [];
  return (
    cols.find(
      (c) =>
        (look.collection_id && Number(c.id) === Number(look.collection_id)) ||
        (look.collection_slug && c.slug === look.collection_slug) ||
        (look.collection_code && c.code === look.collection_code),
    ) || null
  );
}

function isSameCollection(a, b) {
  if (a.collection_id && b.collection_id) {
    return Number(a.collection_id) === Number(b.collection_id);
  }
  if (a.collection_slug && b.collection_slug) {
    return a.collection_slug === b.collection_slug;
  }
  if (a.collection_code && b.collection_code) {
    return a.collection_code === b.collection_code;
  }
  return false;
}

function formatCollectionLabel(look) {
  if (look.collection_code && look.collection_title) {
    const titleUpper = look.collection_title.toUpperCase();
    const codeNorm = look.collection_code.replace("-", " ").toUpperCase();
    if (titleUpper.includes(codeNorm) || titleUpper.includes(look.collection_code.toUpperCase())) {
      return look.collection_title;
    }
    return `${look.collection_code} · ${look.collection_title}`;
  }
  return look.collection_title || look.collection_code || "LOT 001 · SUTURA";
}

function formatModelLine(model) {
  if (!model || !model.display_name) return "";
  const parts = [`Модель: ${model.display_name}`];
  if (model.height_cm) {
    parts.push(`${model.height_cm} см`);
  }
  return parts.join(" · ");
}

export function closeLookLightbox() {
  const box = document.getElementById("look-lightbox");
  if (!box || box.hidden) {
    lightboxState = null;
    return false;
  }
  box.classList.remove("is-open");
  box.hidden = true;
  box.replaceChildren();
  lightboxState = null;
  return true;
}

function renderLookLightbox() {
  const box = document.getElementById("look-lightbox");
  if (!box || !lightboxState) return;

  const { slides, index, onSyncIndex } = lightboxState;
  const slide = slides[index] || slides[0];
  if (!slide) {
    closeLookLightbox();
    return;
  }

  const counterText = `${String(index + 1).padStart(2, "0")} / ${String(slides.length).padStart(2, "0")}`;
  const headingParts = [slide.shortLabel];
  if (slide.title) headingParts.push(slide.title);

  const stepLightbox = (delta) => {
    const next = index + delta;
    if (next < 0 || next >= slides.length) return;
    lightboxState.index = next;
    if (typeof onSyncIndex === "function") onSyncIndex(next);
    renderLookLightbox();
  };

  const closeBtn = el(
    "button",
    {
      className: "look-lightbox__close",
      attrs: { type: "button", "aria-label": "Закрити перегляд фото" },
      on: { click: () => closeLookLightbox() },
    },
    [el("span", { className: "micro-label", text: "Закрити" }), createIcon("close", 15)],
  );

  const topBar = el("div", { className: "look-lightbox__top" }, [
    el("div", { className: "look-lightbox__meta" }, [
      el("span", { className: "look-lightbox__counter tabular-nums", text: counterText }),
      el("span", { className: "look-lightbox__title", text: headingParts.join(" · ") }),
    ]),
    closeBtn,
  ]);

  const imgEl = createSafeImage(
    slide.src,
    slide.alt,
    "look-lightbox__img",
    slide.code,
    slide.title,
  );

  const stageChildren = [];
  if (slides.length > 1) {
    stageChildren.push(
      el(
        "button",
        {
          className: "look-lightbox__arrow look-lightbox__arrow--prev",
          attrs: {
            type: "button",
            disabled: index === 0,
            "aria-label": "Попереднє фото",
          },
          on: {
            click: (evt) => {
              evt.stopPropagation();
              stepLightbox(-1);
            },
          },
        },
        [createIcon("chevron-left", 18)],
      ),
    );
  }

  stageChildren.push(el("div", { className: "look-lightbox__frame" }, [imgEl]));

  if (slides.length > 1) {
    stageChildren.push(
      el(
        "button",
        {
          className: "look-lightbox__arrow look-lightbox__arrow--next",
          attrs: {
            type: "button",
            disabled: index === slides.length - 1,
            "aria-label": "Наступне фото",
          },
          on: {
            click: (evt) => {
              evt.stopPropagation();
              stepLightbox(1);
            },
          },
        },
        [createIcon("chevron-right", 18)],
      ),
    );
  }

  let pointerStartX = null;
  let pointerStartY = null;
  const stageEl = el(
    "div",
    {
      className: "look-lightbox__stage",
      on: {
        click: (evt) => {
          if (evt.target === stageEl) closeLookLightbox();
        },
        pointerdown: (evt) => {
          if (evt.target.closest("button")) return;
          pointerStartX = evt.clientX;
          pointerStartY = evt.clientY;
        },
        pointerup: (evt) => {
          if (pointerStartX === null || pointerStartY === null) return;
          const dx = evt.clientX - pointerStartX;
          const dy = evt.clientY - pointerStartY;
          pointerStartX = null;
          pointerStartY = null;
          if (slides.length > 1 && Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) {
            stepLightbox(dx < 0 ? 1 : -1);
          }
        },
        pointercancel: () => {
          pointerStartX = null;
          pointerStartY = null;
        },
      },
    },
    stageChildren,
  );

  const bottomChildren = [];
  if (slides.length > 1) {
    const tabs = el(
      "div",
      { className: "look-lightbox__tabs" },
      slides.map((item, idx) =>
        el("button", {
          className: `look-slide-tab${idx === index ? " is-active" : ""}`,
          text: item.tabLabel,
          attrs: { type: "button", "aria-pressed": String(idx === index) },
          on: {
            click: () => {
              if (idx === index) return;
              lightboxState.index = idx;
              if (typeof onSyncIndex === "function") onSyncIndex(idx);
              renderLookLightbox();
            },
          },
        }),
      ),
    );
    bottomChildren.push(tabs);
  }
  if (slide.modelLine) {
    bottomChildren.push(
      el("span", { className: "look-lightbox__model" }, [
        createIcon("user", 12),
        el("span", { text: slide.modelLine }),
      ]),
    );
  }

  const bottomBar = bottomChildren.length
    ? el("div", { className: "look-lightbox__bottom" }, bottomChildren)
    : null;

  box.replaceChildren(topBar, stageEl, ...(bottomBar ? [bottomBar] : []));
  box.hidden = false;
  box.classList.add("is-open");
}

function openLookLightbox(slides, startIndex, onSyncIndex) {
  if (!Array.isArray(slides) || !slides.length) return;
  const safeIndex = Math.max(0, Math.min(slides.length - 1, Number(startIndex || 0)));
  lightboxState = { slides, index: safeIndex, onSyncIndex };
  renderLookLightbox();
}

export function initLookbook(appActions) {
  actions = appActions;
  document.getElementById("btn-close-look")?.addEventListener("click", () => {
    closeLookLightbox();
    actions.closeAllOverlays();
  });
  document.getElementById("btn-back-look")?.addEventListener("click", () => {
    closeLookLightbox();
    actions.popOverlay();
  });
  document.getElementById("btn-share-look")?.addEventListener("click", () => {
    const code = activeLookRecord?.code || getLookShareCode(state.activeLookId);
    if (!code) return;
    const shareUrl = `${window.location.origin}${window.location.pathname}?look=${encodeURIComponent(code)}`;
    copyShareUrl(shareUrl, "Посилання на образ скопійовано");
  });

  window.addEventListener("keydown", (evt) => {
    if (state.activeOverlay !== "look") return;
    if (evt.key !== "ArrowLeft" && evt.key !== "ArrowRight") return;
    const tag = evt.target?.tagName?.toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;

    const delta = evt.key === "ArrowRight" ? 1 : -1;
    if (lightboxState && lightboxState.slides.length > 1) {
      const next = lightboxState.index + delta;
      if (next >= 0 && next < lightboxState.slides.length) {
        evt.preventDefault();
        lightboxState.index = next;
        if (typeof lightboxState.onSyncIndex === "function") {
          lightboxState.onSyncIndex(next);
        }
        renderLookLightbox();
      }
      return;
    }

    if (activeCarousel && activeCarousel.step(delta)) {
      evt.preventDefault();
    }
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
    attrs: { src: withAssetVersion(src), alt, loading: "lazy", decoding: "async" },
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

function getCapsuleProducts() {
  return state.allProducts.length ? state.allProducts : state.products;
}

function findProductsBySlugs(slugs) {
  const pool = getCapsuleProducts();
  const bySlug = new Map(pool.map((p) => [p.slug, p]));
  return slugs.map((slug) => bySlug.get(slug)).filter(Boolean);
}

function resolveSubjectProducts(subject) {
  const items = Array.isArray(subject?.items) ? subject.items : [];
  const pool = getCapsuleProducts();
  const bySlug = new Map(pool.map((p) => [p.slug, p]));
  const byId = new Map(pool.map((p) => [Number(p.id), p]));
  const seen = new Set();
  const resolved = [];

  for (const item of items) {
    const matched = bySlug.get(item.product_slug) || byId.get(Number(item.product_id));
    const prod = matched || {
      id: item.product_id,
      slug: item.product_slug,
      name: item.product_name,
      primary_image: item.image_url,
      variants: (item.variants || []).map((v) => ({
        ...v,
        price: v.price_override ?? item.price,
        total_available_qty: v.available_qty,
      })),
    };
    if (!prod || seen.has(Number(prod.id))) continue;
    seen.add(Number(prod.id));
    resolved.push(prod);
  }
  return resolved;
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
        product.safety_cert || "LOT 001",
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

  const plusBtn = el(
    "button",
    {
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
    },
    [createIcon("plus", 14)],
  );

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

function formatCollectionRecordLabel(col) {
  if (!col) return "";
  if (col.code && col.title) {
    const titleUpper = String(col.title).toUpperCase();
    const codeNorm = String(col.code).replace("-", " ").toUpperCase();
    if (titleUpper.includes(codeNorm) || titleUpper.includes(String(col.code).toUpperCase())) {
      return col.title;
    }
    return `${col.code} · ${col.title}`;
  }
  return col.title || col.code || "";
}

function formatLookbookCountLabel(count) {
  const safe = Math.max(0, Number(count || 0));
  const padded = String(safe).padStart(2, "0");
  const mod10 = safe % 10;
  const mod100 = safe % 100;
  let word = "ОБРАЗІВ";
  if (mod10 === 1 && mod100 !== 11) {
    word = "ОБРАЗ";
  } else if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) {
    word = "ОБРАЗИ";
  }
  return `LOOKBOOK · ${padded} ${word}`;
}

export function updateArchiveOpenerMeta() {
  const lookbooks = getActiveLookbooks();
  const cols = Array.isArray(state.collections) ? state.collections : [];
  const activeCol =
    state.activeCollection && state.activeCollection !== "Усі"
      ? cols.find(
          (c) =>
            (c.slug || c.code || String(c.id)) === state.activeCollection,
        ) || null
      : cols[0] || null;

  const colLabel =
    formatCollectionRecordLabel(activeCol) ||
    (lookbooks[0] ? formatCollectionLabel(lookbooks[0]) : "") ||
    "LOT 001 · SUTURA";

  const openerEl = document.getElementById("archive-opener");
  if (openerEl) {
    openerEl.setAttribute("aria-label", colLabel);
  }
  const colLabelEl = document.getElementById("opener-collection-label");
  if (colLabelEl) {
    colLabelEl.textContent = colLabel;
  }
  const countEl = document.getElementById("opener-lookbook-count");
  if (countEl) {
    countEl.textContent = formatLookbookCountLabel(lookbooks.length);
  }
}

export function renderLookbookMosaic() {
  const container = document.getElementById("lookbook-mosaic");
  updateArchiveOpenerMeta();
  if (!container) return;

  const lookbooks = getActiveLookbooks();
  const frag = document.createDocumentFragment();

  // Unified 6-Plate Editorial Mosaic for LOT 001 · SUTURA (zero hotspots, zero hover zoom, zero flash)
  lookbooks.forEach((look, idx) => {
    const primarySubject = Array.isArray(look.subjects) ? look.subjects[0] || null : null;
    const itemCount = primarySubject
      ? (primarySubject.items || []).length
      : findProductsBySlugs(look.slugs).length || look.slugs.length;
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
        attrs: {
          type: "button",
          "aria-label": `Відкрити колекцію та образ ${displayLabel}`,
        },
        on: {
          click: () => actions.openLookOverlay(look.id, primarySubject ? primarySubject.id : null),
        },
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

function buildLookSlides(look, activeSubject) {
  const displayLabel = look.title || look.code;
  const subjects = Array.isArray(look.subjects) ? look.subjects : [];
  const primarySubject = activeSubject || subjects[0] || null;

  // Slide 0 is ALWAYS the exact same designer/campaign photo clicked on the homepage.
  const slides = [
    {
      type: "campaign",
      src: look.image,
      alt: `${look.index} · ${displayLabel}`,
      tabLabel: "01 Кампейн",
      shortLabel: "Кампейн",
      code: `ОБРАЗ ${look.index}`,
      title: displayLabel,
      subtitle: look.subtitle || "",
      subject: primarySubject,
      modelLine: primarySubject ? formatModelLine(primarySubject.model) : "",
    },
  ];

  const multiSubject = subjects.length > 1;
  subjects.forEach((sub, idx) => {
    const portraitUrl = String(sub.portrait_image_url || "").trim();
    if (!portraitUrl || portraitUrl === look.image) return;
    const num = String(slides.length + 1).padStart(2, "0");
    slides.push({
      type: "portrait",
      src: portraitUrl,
      alt: `${sub.title} · Повний зріст`,
      tabLabel: multiSubject ? `${num} Повний зріст ${idx + 1}` : `${num} Повний зріст`,
      shortLabel: multiSubject ? `Повний зріст ${idx + 1}` : "Повний зріст",
      code: sub.model_look_code || sub.code || `ОБРАЗ ${look.index}`,
      title: sub.title || displayLabel,
      subtitle: look.subtitle || "",
      subject: sub,
      modelLine: formatModelLine(sub.model),
    });
  });

  return slides;
}

function buildLookCarouselColumn(look, slides, colLabel, { itemCountLabel, onSubjectChange }) {
  let activeIndex = 0;

  const track = el("div", { className: "look-carousel__track" });
  const slideImages = [];

  slides.forEach((slide) => {
    const img = createSafeImage(
      slide.src,
      slide.alt,
      `look-carousel__img look-carousel__img--${slide.type}`,
      slide.code,
      slide.title,
    );
    slideImages.push(img);
    track.appendChild(
      el("div", { className: "look-carousel__slide" }, [img]),
    );
  });

  const viewport = el("div", { className: "look-carousel__viewport" }, [track]);

  const syncOrientationForActiveSlide = () => {
    const img = slideImages[activeIndex];
    if (!img) return;
    const apply = () => {
      if (!img.naturalWidth || !img.naturalHeight) return;
      const isLandscape = img.naturalWidth > img.naturalHeight * 1.05;
      viewport.classList.toggle("is-landscape", isLandscape);
    };
    if (img.complete) {
      apply();
    } else {
      img.addEventListener("load", apply, { once: true });
    }
  };

  let prevBtn = null;
  let nextBtn = null;
  const tabButtons = [];
  const counterEl = el("span", { className: "look-carousel__counter tabular-nums" });
  const captionCodeEl = el("span", { className: "micro-label" });
  const captionCountEl = el("span", {
    className: "micro-label tabular-nums",
    text: itemCountLabel,
  });
  const captionTitleEl = el("h3", { className: "look-split__title" });
  const captionModelEl = el("div", { className: "look-carousel__model", attrs: { hidden: true } });
  const captionSubEl = look.subtitle
    ? el("p", { className: "archive-opener__sub", text: look.subtitle })
    : null;

  const fullScreenBtn = el(
    "button",
    {
      className: "look-carousel__expand-btn",
      attrs: { type: "button", "aria-label": "Відкрити фото на весь екран" },
      on: {
        click: () => {
          openLookLightbox(slides, activeIndex, (nextIdx) => {
            goToSlide(nextIdx);
          });
        },
      },
    },
    [createIcon("maximize", 13), el("span", { text: "На весь екран" })],
  );

  const updateSlideUI = () => {
    const slide = slides[activeIndex] || slides[0];
    track.style.transform = `translateX(-${activeIndex * 100}%)`;
    syncOrientationForActiveSlide();

    if (prevBtn) prevBtn.disabled = activeIndex === 0;
    if (nextBtn) nextBtn.disabled = activeIndex === slides.length - 1;

    tabButtons.forEach((btn, idx) => {
      const isActive = idx === activeIndex;
      btn.classList.toggle("is-active", isActive);
      btn.setAttribute("aria-pressed", String(isActive));
    });

    counterEl.textContent = `${String(activeIndex + 1).padStart(2, "0")} / ${String(slides.length).padStart(2, "0")}`;
    captionCodeEl.textContent = `${colLabel} · ${slide.code}`;
    captionTitleEl.textContent = slide.title;

    if (slide.modelLine) {
      captionModelEl.hidden = false;
      captionModelEl.replaceChildren(
        createIcon("user", 12),
        el("span", { text: slide.modelLine }),
      );
    } else {
      captionModelEl.hidden = true;
      captionModelEl.replaceChildren();
    }

    if (slide.subject && typeof onSubjectChange === "function") {
      onSubjectChange(slide.subject, captionCountEl);
    }
  };

  const goToSlide = (nextIdx) => {
    const clamped = Math.max(0, Math.min(slides.length - 1, nextIdx));
    if (clamped === activeIndex) return false;
    activeIndex = clamped;
    updateSlideUI();
    return true;
  };

  const stepSlide = (delta) => goToSlide(activeIndex + delta);

  if (slides.length > 1) {
    prevBtn = el(
      "button",
      {
        className: "look-carousel__arrow look-carousel__arrow--prev",
        attrs: { type: "button", "aria-label": "Попереднє фото (кампейн)" },
        on: {
          click: (evt) => {
            evt.stopPropagation();
            stepSlide(-1);
          },
        },
      },
      [createIcon("chevron-left", 16)],
    );
    nextBtn = el(
      "button",
      {
        className: "look-carousel__arrow look-carousel__arrow--next",
        attrs: { type: "button", "aria-label": "Наступне фото (повний зріст)" },
        on: {
          click: (evt) => {
            evt.stopPropagation();
            stepSlide(1);
          },
        },
      },
      [createIcon("chevron-right", 16)],
    );
    viewport.append(prevBtn, nextBtn);
  }

  // Horizontal swipe gesture + clean click-to-open full-height lightbox
  let dragStartX = null;
  let dragStartY = null;
  let suppressNextClick = false;

  viewport.addEventListener("pointerdown", (evt) => {
    if (evt.target.closest("button")) return;
    dragStartX = evt.clientX;
    dragStartY = evt.clientY;
    suppressNextClick = false;
  });

  viewport.addEventListener("pointerup", (evt) => {
    if (dragStartX === null || dragStartY === null) return;
    const dx = evt.clientX - dragStartX;
    const dy = evt.clientY - dragStartY;
    dragStartX = null;
    dragStartY = null;
    if (slides.length > 1 && Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) {
      suppressNextClick = true;
      stepSlide(dx < 0 ? 1 : -1);
    }
  });

  viewport.addEventListener("pointercancel", () => {
    dragStartX = null;
    dragStartY = null;
  });

  viewport.addEventListener("click", (evt) => {
    if (evt.target.closest("button")) return;
    if (suppressNextClick) {
      suppressNextClick = false;
      return;
    }
    openLookLightbox(slides, activeIndex, (nextIdx) => {
      goToSlide(nextIdx);
    });
  });

  const controlsLeft = el("div", { className: "look-carousel__tabs" });
  if (slides.length > 1) {
    slides.forEach((slide, idx) => {
      const btn = el("button", {
        className: `look-slide-tab${idx === 0 ? " is-active" : ""}`,
        text: slide.tabLabel,
        attrs: { type: "button", "aria-pressed": String(idx === 0) },
        on: { click: () => goToSlide(idx) },
      });
      tabButtons.push(btn);
      controlsLeft.appendChild(btn);
    });
  } else {
    controlsLeft.appendChild(
      el("span", { className: "micro-label", text: "01 · Кампейн" }),
    );
  }

  const controlsBar = el("div", { className: "look-carousel__controls" }, [
    controlsLeft,
    el("div", { className: "look-carousel__controls-right" }, [
      slides.length > 1 ? counterEl : null,
      fullScreenBtn,
    ]),
  ]);

  const caption = el("div", { className: "look-split__caption" }, [
    el("div", { className: "look-split__meta-row" }, [captionCodeEl, captionCountEl]),
    captionTitleEl,
    captionModelEl,
    captionSubEl,
  ]);

  activeCarousel = {
    step: stepSlide,
    goTo: goToSlide,
    openLightbox: () =>
      openLookLightbox(slides, activeIndex, (nextIdx) => {
        goToSlide(nextIdx);
      }),
  };

  updateSlideUI();

  return el("div", { className: "look-split__photo-col" }, [
    viewport,
    controlsBar,
    caption,
  ]);
}

function buildCollectionContextBar(look, allLookbooks, colLabel) {
  const colMeta = findCollectionMeta(look);
  const sameCollectionLooks = allLookbooks.filter((lb) => isSameCollection(lb, look));
  const colTargetSlug = look.collection_slug || colMeta?.slug || look.collection_code || "";

  const leftMeta = [
    el("span", {
      className: "micro-label",
      text: colMeta?.season ? `КОЛЕКЦІЯ · ${colMeta.season}` : "КОЛЕКЦІЯ",
    }),
    el("h3", { className: "look-collection-bar__title", text: colLabel }),
  ];
  if (colMeta?.subtitle) {
    leftMeta.push(
      el("p", { className: "look-collection-bar__sub", text: colMeta.subtitle }),
    );
  }

  const rightActions = [];
  if (colTargetSlug && actions?.openCollectionCatalog) {
    rightActions.push(
      el(
        "button",
        {
          className: "look-collection-bar__cta",
          attrs: { type: "button" },
          on: { click: () => actions.openCollectionCatalog(colTargetSlug) },
        },
        [el("span", { text: "Усі товари колекції" }), createIcon("arrow-right", 13)],
      ),
    );
  }

  const topRow = el("div", { className: "look-collection-bar__top" }, [
    el("div", { className: "look-collection-bar__info" }, leftMeta),
    ...rightActions,
  ]);

  const barChildren = [topRow];

  if (sameCollectionLooks.length > 1) {
    const looksRow = el(
      "nav",
      {
        className: "look-collection-bar__looks",
        attrs: { "aria-label": `Образи колекції ${colLabel}` },
      },
      sameCollectionLooks.map((item) => {
        const isCurrent = String(item.id) === String(look.id);
        const itemTitle = item.title || item.code;
        const primarySubId = item.subjects?.[0]?.id ?? null;
        return el("button", {
          className: `look-collection-pill${isCurrent ? " is-active" : ""}`,
          text: `${item.index} · ${itemTitle}`,
          attrs: { type: "button", "aria-current": isCurrent ? "page" : "false" },
          on: {
            click: () => {
              if (isCurrent) return;
              actions.openLookOverlay(item.id, primarySubId);
            },
          },
        });
      }),
    );
    barChildren.push(looksRow);
  }

  return el("section", { className: "look-collection-bar" }, barChildren);
}

export function renderLookOverlay(lookId, subjectId = null) {
  closeLookLightbox();
  activeCarousel = null;

  const lookbooks = getActiveLookbooks();
  const look =
    lookbooks.find((l) => String(l.id) === String(lookId)) || lookbooks[0];
  const headingEl = document.getElementById("look-overlay-heading");
  const bodyEl = document.getElementById("look-overlay-body");
  if (!look || !bodyEl) return;
  activeLookRecord = look;

  const displayLabel = look.title || look.code;
  const colLabel = formatCollectionLabel(look);
  const colMeta = findCollectionMeta(look);
  const hasSubjects = Array.isArray(look.subjects) && look.subjects.length > 0;

  if (headingEl) {
    headingEl.textContent = `${colLabel} · ${look.index} ${displayLabel}`;
  }

  const collectionBar = buildCollectionContextBar(look, lookbooks, colLabel);

  let activeSubject = hasSubjects
    ? look.subjects.find((s) => String(s.id) === String(subjectId)) || look.subjects[0]
    : null;
  state.activeLookSubjectId = activeSubject ? activeSubject.id : null;

  const initialProducts = activeSubject
    ? resolveSubjectProducts(activeSubject)
    : findProductsBySlugs(look.slugs);

  const itemsCountEl = el("span", {
    className: "micro-label tabular",
    text: `${initialProducts.length} шт.`,
  });
  const itemsGridEl = el(
    "div",
    { className: "look-items-grid" },
    initialProducts.map((prod) => buildZaraStudioTile(prod)),
  );

  const rightCol = el("div", { className: "look-split__items-col" }, [
    el("div", { className: "look-split__items-head" }, [
      el("span", { className: "micro-label", text: "Речі в цьому образі" }),
      itemsCountEl,
    ]),
    itemsGridEl,
  ]);

  const slides = buildLookSlides(look, activeSubject);
  const leftCol = buildLookCarouselColumn(look, slides, colLabel, {
    itemCountLabel: `${initialProducts.length} РЕЧ.`,
    onSubjectChange: hasSubjects
      ? (nextSubject, captionCountEl) => {
          if (!nextSubject || Number(nextSubject.id) === Number(activeSubject?.id)) return;
          activeSubject = nextSubject;
          state.activeLookSubjectId = nextSubject.id;
          const nextProducts = resolveSubjectProducts(activeSubject);
          itemsCountEl.textContent = `${nextProducts.length} шт.`;
          if (captionCountEl) captionCountEl.textContent = `${nextProducts.length} РЕЧ.`;
          itemsGridEl.replaceChildren(...nextProducts.map((prod) => buildZaraStudioTile(prod)));
        }
      : null,
  });

  const splitSection = el("div", { className: "look-split" }, [leftCol, rightCol]);

  // Prioritize other items from THIS collection first, then capsule recommendations.
  const excludedSlugs = new Set(initialProducts.map((p) => p.slug).filter(Boolean));
  const allProducts = getCapsuleProducts();
  const collectionSlugSet = new Set(
    Array.isArray(colMeta?.product_slugs) ? colMeta.product_slugs : [],
  );
  const sameCollectionItems = collectionSlugSet.size
    ? allProducts.filter(
        (p) => collectionSlugSet.has(p.slug) && !excludedSlugs.has(p.slug),
      )
    : [];
  const otherItems = allProducts.filter(
    (p) => !excludedSlugs.has(p.slug) && !collectionSlugSet.has(p.slug),
  );
  const hasSameCollectionExtras = sameCollectionItems.length > 0;
  const relatedItems = (
    hasSameCollectionExtras
      ? [...sameCollectionItems, ...otherItems]
      : otherItems
  ).slice(0, 12);

  const collectionTotalCount = Number(
    colMeta?.product_count ??
      (collectionSlugSet.size ||
        state.catalogTotal ||
        state.allProducts.length ||
        state.pagination?.total ||
        relatedItems.length),
  );

  const recommendBand = el("section", { className: "recommend-band" }, [
    el("div", { className: "recommend-band__head" }, [
      el("h3", {
        className: "recommend-band__title",
        text: hasSameCollectionExtras
          ? `ІНШІ РЕЧІ КОЛЕКЦІЇ · ${colLabel}`
          : "ВАС МОЖЕ ЗАЦІКАВИТИ",
      }),
      el("span", {
        className: "micro-label tabular-nums",
        text: `${colLabel} · ${collectionTotalCount} ПОЗ.`,
      }),
    ]),
    el(
      "div",
      { className: "recommend-grid" },
      relatedItems.map((prod) => buildZaraStudioTile(prod)),
    ),
  ]);

  bodyEl.replaceChildren(collectionBar, splitSection, recommendBand);
  bodyEl.scrollTop = 0;
}
