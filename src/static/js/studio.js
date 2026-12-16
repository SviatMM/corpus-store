/**
 * CORPUS TERRAE · Catalog Studio (PIM) Module
 * Merchandiser (Draft / In-Review / Media / SKUs) & Admin (Full Publish Drop / Archive).
 * 100% XSS-safe DOM rendering via el() & textContent exclusively.
 */

import { api } from "./api.js?v=20261215a";
import {
  el,
  formatUAH,
  formatWeight,
  isAdminUser,
  isCatalogEditorUser,
  isMerchandiserUser,
  PRODUCT_STATUS_META,
  registerAuthResetListener,
  resolveProductImage,
  showToast,
  state,
} from "./state.js?v=20261215a";

const UA_TRANSLIT = {
  а: "a",
  б: "b",
  в: "v",
  г: "h",
  ґ: "g",
  д: "d",
  е: "e",
  є: "ye",
  ж: "zh",
  з: "z",
  и: "y",
  і: "i",
  ї: "yi",
  й: "y",
  к: "k",
  л: "l",
  м: "m",
  н: "n",
  о: "o",
  п: "p",
  р: "r",
  с: "s",
  т: "t",
  у: "u",
  ф: "f",
  х: "kh",
  ц: "ts",
  ч: "ch",
  ш: "sh",
  щ: "shch",
  ь: "",
  ю: "yu",
  я: "ya",
  ы: "y",
  э: "e",
  ё: "yo",
  ъ: "",
};

const ALLOWED_IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);
const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;

let actions = null;
let mountedContainer = null;
let mountedStandalone = false;

function createInitialCollectionDraft() {
  return {
    code: "",
    slug: "",
    slugTouched: false,
    title: "",
    subtitle: "",
    season: "AW26",
    description: "",
    cover_image_url: "",
    uploading: false,
    uploadInfo: "",
    busy: false,
    error: "",
  };
}

function createInitialProductDraft() {
  return {
    category_id: "",
    name: "",
    slug: "",
    slugTouched: false,
    brand: "CORPUS TERRAE",
    safety_cert: "",
    description: "",
    collection_ids: [],
    image_url: "",
    uploading: false,
    uploadInfo: "",
    sku: "",
    skuTouched: false,
    size: "M",
    color: "Charcoal",
    weight_grams: 450,
    price: 6800,
    busy: false,
    error: "",
  };
}

function createInitialLookbookDraft() {
  return {
    collection_id: "",
    code: "",
    title: "",
    subtitle: "",
    image_url: "",
    sort_order: 10,
    is_active: true,
    product_ids: [],
    uploading: false,
    uploadInfo: "",
    busy: false,
    error: "",
  };
}

function createInitialStudioState() {
  return {
    section: "collections", // "collections" | "products" | "lookbooks"
    loading: false,
    loadedOnce: false,
    productStatusFilter: "all", // "all" | "draft" | "in_review" | "published" | "archived"
    productSearch: "",
    showCreateCollection: false,
    showCreateProduct: false,
    showCreateLookbook: false,
    openSkuProductId: null,
    openEditProductId: null,
    openCollectionsProductId: null,
    editingVariantId: null,
    editingLookbookId: null,
    newCol: createInitialCollectionDraft(),
    newProd: createInitialProductDraft(),
    newLook: createInitialLookbookDraft(),
  };
}

let st = createInitialStudioState();

registerAuthResetListener(() => {
  st = createInitialStudioState();
});

export function initStudio(appActions) {
  actions = appActions;
}

function slugify(raw) {
  const lower = String(raw || "").trim().toLowerCase();
  let translit = "";
  for (const ch of lower) {
    translit += UA_TRANSLIT[ch] !== undefined ? UA_TRANSLIT[ch] : ch;
  }
  return translit
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);
}

function suggestSku(slug, size) {
  const base = (slug || "ITEM")
    .split("-")
    .slice(0, 2)
    .join("-")
    .toUpperCase()
    .replace(/[^A-Z0-9-]/g, "");
  const sz = String(size || "OS")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
    .slice(0, 4);
  return `CT-${base || "NEW"}-${sz || "OS"}`;
}

function formatFileSize(bytes) {
  const num = Number(bytes || 0);
  if (!num) return "";
  if (num < 1024) return `${num} Б`;
  if (num < 1024 * 1024) return `${Math.round(num / 1024)} КБ`;
  return `${(num / (1024 * 1024)).toFixed(1)} МБ`;
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("Не вдалося прочитати файл зображення"));
    reader.readAsDataURL(file);
  });
}

async function uploadImageFile(file) {
  if (!file) throw new Error("Файл не вибрано");
  const contentType = file.type || "image/png";
  if (!ALLOWED_IMAGE_TYPES.has(contentType)) {
    throw new Error("Підтримуються лише зображення PNG, JPEG або WebP");
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new Error("Файл занадто великий (максимум 5 МБ)");
  }
  const dataUrl = await readFileAsDataUrl(file);
  return api.studioUploadMedia({
    filename: file.name,
    content_type: contentType,
    data_base64: dataUrl,
  });
}

function getStatusMeta(status) {
  return (
    PRODUCT_STATUS_META[status] || {
      label: status || "Чернетка",
      cls: "pim-badge pim-badge--draft",
    }
  );
}

function getProductCollectionIds(product) {
  const ids = new Set();
  if (Array.isArray(product.collection_ids)) {
    for (const id of product.collection_ids) {
      if (id !== null && id !== undefined) ids.add(Number(id));
    }
  }
  if (Array.isArray(product.collections)) {
    for (const c of product.collections) {
      if (c && c.id !== undefined && c.id !== null) ids.add(Number(c.id));
    }
  }
  if (!ids.size && product.slug) {
    for (const col of state.studio.collections || []) {
      if (Array.isArray(col.product_slugs) && col.product_slugs.includes(product.slug)) {
        ids.add(Number(col.id));
      } else if (Array.isArray(col.product_ids) && col.product_ids.includes(product.id)) {
        ids.add(Number(col.id));
      }
    }
  }
  return ids;
}

function getCategoryLabel(product) {
  if (product.category) return product.category;
  if (product.category_name) return product.category_name;
  const found = (state.studio.categories || []).find(
    (c) => Number(c.id) === Number(product.category_id),
  );
  return found ? found.name : "Без категорії";
}

function rerenderIfMounted() {
  if (mountedContainer && mountedContainer.isConnected) {
    renderStudioPanel(mountedContainer, { standalone: mountedStandalone });
  }
}

export async function loadStudioOverview({ silent = false } = {}) {
  if (!isCatalogEditorUser() || !state.accessToken) return;
  if (!silent) {
    st.loading = true;
    rerenderIfMounted();
  }
  try {
    const res = await api.studioGetOverview();
    state.studio = {
      collections: Array.isArray(res?.collections) ? res.collections : [],
      products: Array.isArray(res?.products) ? res.products : [],
      categories: Array.isArray(res?.categories) ? res.categories : [],
      lookbooks: Array.isArray(res?.lookbooks) ? res.lookbooks : [],
      all_variants: Array.isArray(res?.all_variants) ? res.all_variants : [],
    };
    st.loadedOnce = true;
    if (!st.newProd.category_id && state.studio.categories.length) {
      st.newProd.category_id = String(state.studio.categories[0].id);
    }
    if (!st.newLook.collection_id && state.studio.collections.length) {
      st.newLook.collection_id = String(state.studio.collections[0].id);
    }
  } catch (err) {
    showToast(err.message || "Помилка завантаження Студії каталогу", { type: "error" });
  } finally {
    st.loading = false;
    rerenderIfMounted();
  }
}

async function syncStorefrontAfterStudioChange() {
  await Promise.all([
    loadStudioOverview({ silent: true }),
    actions
      ? actions.refreshAll({
          catalog: true,
          collections: true,
          lookbooks: true,
          dbStats: isAdminUser(),
        })
      : Promise.resolve(),
  ]);
  rerenderIfMounted();
}

export function renderStudioPanel(container, { standalone = false } = {}) {
  mountedContainer = container;
  mountedStandalone = standalone;

  if (!isCatalogEditorUser()) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Студія каталогу доступна лише для Мерчандайзера або Адміністратора." }),
      ]),
    );
    return;
  }

  const children = [];

  if (standalone) {
    const roleLabel = isAdminUser()
      ? "ADMIN · СТУДІЯ КАТАЛОГУ"
      : "MERCHANDISER · СТУДІЯ КАТАЛОГУ (PIM)";
    children.push(
      el("div", { className: "staff-banner" }, [
        el("div", {}, [
          el("span", { className: "staff-role-badge", text: roleLabel }),
          el("div", {
            className: "inline-note",
            text: `${state.user?.full_name || state.user?.email} · Створення дропів, SKU та фото`,
          }),
        ]),
        el("button", {
          className: "text-link",
          text: "Оновити дані",
          attrs: { type: "button" },
          on: { click: () => loadStudioOverview() },
        }),
      ]),
    );
  }

  if (isMerchandiserUser()) {
    children.push(
      el("div", { className: "studio-sod-note" }, [
        el("span", {
          text: "РЕЖИМ МЕРЧАНДАЙЗЕРА · Створюйте чернетки, додавайте SKU й фото, відправляйте на перевірку. Публікація дропу на вітрину доступна лише адміністратору.",
        }),
      ]),
    );
  }

  const collectionsCount = (state.studio.collections || []).length;
  const productsCount = (state.studio.products || []).length;
  const lookbooksCount = (state.studio.lookbooks || []).length;

  const navBar = el("div", { className: "studio-nav", attrs: { role: "tablist" } }, [
    el("button", {
      className:
        st.section === "collections"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: `Колекції (${collectionsCount})`,
      attrs: {
        type: "button",
        role: "tab",
        "aria-selected": String(st.section === "collections"),
      },
      on: {
        click: () => {
          st.section = "collections";
          rerenderIfMounted();
        },
      },
    }),
    el("button", {
      className:
        st.section === "products"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: `Моделі (${productsCount})`,
      attrs: {
        type: "button",
        role: "tab",
        "aria-selected": String(st.section === "products"),
      },
      on: {
        click: () => {
          st.section = "products";
          rerenderIfMounted();
        },
      },
    }),
    el("button", {
      className:
        st.section === "lookbooks"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: `Lookbook (${lookbooksCount})`,
      attrs: {
        type: "button",
        role: "tab",
        "aria-selected": String(st.section === "lookbooks"),
      },
      on: {
        click: () => {
          st.section = "lookbooks";
          rerenderIfMounted();
        },
      },
    }),
  ]);
  children.push(navBar);

  if (st.loading && !st.loadedOnce) {
    children.push(
      el("div", { className: "empty-state" }, [
        el("span", { className: "ac-spinner", attrs: { "aria-hidden": "true" } }),
        el("p", { text: "Завантаження Студії каталогу..." }),
      ]),
    );
    container.replaceChildren(el("div", { className: "studio-root" }, children));
    return;
  }

  if (st.section === "collections") {
    children.push(buildCollectionsSection());
  } else if (st.section === "lookbooks") {
    children.push(buildLookbooksSection());
  } else {
    children.push(buildProductsSection());
  }

  container.replaceChildren(el("div", { className: "studio-root" }, children));
}

/* ==========================================================================
   SECTION 1 · КОЛЕКЦІЇ ТА ДРОПИ
   ========================================================================== */

function buildCollectionsSection() {
  const sectionChildren = [];

  sectionChildren.push(
    el("div", { className: "studio-toolbar" }, [
      el("div", {}, [
        el("h3", { className: "section-block__title", text: "Колекції та капсульні дропи" }),
        el("div", {
          className: "inline-note",
          text: "Життєвий цикл: Чернетка → На перевірці → Опубліковано → Архів",
        }),
      ]),
      el("button", {
        className: st.showCreateCollection ? "btn btn--outline btn--sm" : "btn btn--primary btn--sm",
        text: st.showCreateCollection ? "Сховати форму" : "+ Нова колекція (Draft)",
        attrs: { type: "button" },
        on: {
          click: () => {
            st.showCreateCollection = !st.showCreateCollection;
            rerenderIfMounted();
          },
        },
      }),
    ]),
  );

  if (st.showCreateCollection) {
    sectionChildren.push(buildCreateCollectionForm());
  }

  const collections = state.studio.collections || [];
  if (!collections.length) {
    sectionChildren.push(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Колекцій у базі поки немає. Створіть першу чернетку дропу." }),
      ]),
    );
  } else {
    sectionChildren.push(
      el(
        "div",
        { className: "studio-list" },
        collections.map((col) => buildCollectionCard(col)),
      ),
    );
  }

  return el("div", { className: "studio-section" }, sectionChildren);
}

function buildCreateCollectionForm() {
  const draft = st.newCol;

  const slugInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "lot-005-obsidian",
      value: draft.slug,
      required: true,
    },
    on: {
      input: (e) => {
        draft.slugTouched = true;
        draft.slug = e.target.value;
      },
    },
  });

  function syncAutoSlug() {
    if (draft.slugTouched) return;
    const next = slugify([draft.code, draft.title].filter(Boolean).join(" "));
    draft.slug = next;
    slugInput.value = next;
  }

  const codeInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "LOT-005",
      value: draft.code,
      required: true,
    },
    on: {
      input: (e) => {
        draft.code = e.target.value;
        syncAutoSlug();
      },
    },
  });

  const titleInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "OBSIDIAN",
      value: draft.title,
      required: true,
    },
    on: {
      input: (e) => {
        draft.title = e.target.value;
        syncAutoSlug();
      },
    },
  });

  const seasonInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "AW26 / ARCHIVE",
      value: draft.season,
    },
    on: { input: (e) => { draft.season = e.target.value; } },
  });

  const subtitleInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Обмежений технічний дроп · 3L мембрана",
      value: draft.subtitle,
    },
    on: { input: (e) => { draft.subtitle = e.target.value; } },
  });

  const descInput = el("textarea", {
    className: "input studio-textarea",
    attrs: {
      rows: 2,
      placeholder: "Короткий кураторський опис колекції...",
    },
    on: { input: (e) => { draft.description = e.target.value; } },
  });
  descInput.value = draft.description;

  const coverUrlInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "/static/assets/images/look-01-terra-rossa.webp (необов'язково)",
      value: draft.cover_image_url,
    },
    on: { input: (e) => { draft.cover_image_url = e.target.value; } },
  });

  const fileInput = el("input", {
    className: "studio-file-input",
    attrs: {
      type: "file",
      accept: "image/png,image/jpeg,image/webp",
      disabled: draft.uploading,
    },
    on: {
      change: async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        draft.uploading = true;
        draft.error = "";
        rerenderIfMounted();
        try {
          const uploaded = await uploadImageFile(file);
          draft.cover_image_url = uploaded.url || "";
          draft.uploadInfo = `${file.name}${uploaded.size_bytes ? ` · ${formatFileSize(uploaded.size_bytes)}` : ""}`;
          showToast("Обкладинку завантажено");
        } catch (err) {
          draft.error = err.message || "Не вдалося завантажити обкладинку";
          showToast(draft.error, { type: "error" });
        } finally {
          draft.uploading = false;
          rerenderIfMounted();
        }
      },
    },
  });

  const uploadPreviewNodes = [];
  if (draft.cover_image_url) {
    uploadPreviewNodes.push(
      el("img", {
        className: "studio-upload-preview",
        attrs: {
          src: draft.cover_image_url,
          alt: "Прев'ю обкладинки",
          loading: "lazy",
          decoding: "async",
        },
      }),
    );
  }
  uploadPreviewNodes.push(
    el("div", { className: "studio-upload-meta" }, [
      el("span", {
        className: "field__label",
        text: draft.uploading ? "Завантаження обкладинки..." : "Завантажити фото обкладинки (PNG/JPG/WebP)",
      }),
      fileInput,
      draft.uploadInfo
        ? el("span", { className: "inline-success", text: `Завантажено: ${draft.uploadInfo}` })
        : null,
    ]),
  );

  const submitBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: draft.busy ? "Створення..." : "Створити колекцію (Чернетка)",
    attrs: { type: "submit", disabled: draft.busy || draft.uploading },
  });

  return el(
    "form",
    {
      className: "studio-form-card",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          draft.error = "";
          const cleanCode = draft.code.trim().toUpperCase();
          const cleanTitle = draft.title.trim();
          const cleanSlug = (draft.slug.trim() || slugify(`${cleanCode} ${cleanTitle}`)).toLowerCase();

          if (!cleanCode || !cleanTitle || !cleanSlug) {
            draft.error = "Заповніть код, назву та slug колекції.";
            rerenderIfMounted();
            return;
          }

          draft.busy = true;
          rerenderIfMounted();
          try {
            const res = await api.studioCreateCollection({
              code: cleanCode,
              slug: cleanSlug,
              title: cleanTitle,
              subtitle: draft.subtitle.trim(),
              season: draft.season.trim(),
              description: draft.description.trim(),
              cover_image_url: draft.cover_image_url.trim() || null,
            });
            st.newCol = createInitialCollectionDraft();
            st.showCreateCollection = false;
            showToast(res?.message || `Колекцію ${cleanCode} створено як чернетку`);
            await loadStudioOverview();
          } catch (err) {
            draft.busy = false;
            draft.error = err.message || "Помилка створення колекції";
            rerenderIfMounted();
          }
        },
      },
    },
    [
      el("div", { className: "section-block__head" }, [
        el("h4", { className: "section-block__title", text: "Нова колекція (Draft)" }),
      ]),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Код дропу *" }),
          codeInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Назва *" }),
          titleInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "URL Slug *" }),
          slugInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Сезон" }),
          seasonInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Підзаголовок" }),
          subtitleInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Опис колекції" }),
          descInput,
        ]),
        el("div", { className: "studio-upload-box form-full" }, uploadPreviewNodes),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Або шлях обкладинки вручну" }),
          coverUrlInput,
        ]),
        draft.error ? el("div", { className: "bank-error form-full", text: draft.error }) : null,
        submitBtn,
      ]),
    ],
  );
}

function buildCollectionCard(col) {
  const statusMeta = getStatusMeta(col.status);
  const productCount = Number(
    col.product_count ?? (Array.isArray(col.product_slugs) ? col.product_slugs.length : 0),
  );

  let thumbEl;
  if (col.cover_image_url) {
    const img = el("img", {
      className: "studio-thumb__img studio-thumb__img--cover",
      attrs: {
        src: col.cover_image_url,
        alt: col.title || col.code,
        loading: "lazy",
        decoding: "async",
      },
    });
    img.addEventListener("error", () => {
      img.style.display = "none";
    });
    thumbEl = el("div", { className: "studio-thumb" }, [img]);
  } else {
    thumbEl = el("div", { className: "studio-thumb studio-thumb--monogram" }, [
      el("span", { className: "micro-label", text: col.code || "LOT" }),
    ]);
  }

  const metaParts = [col.code, col.season, `${productCount} мод.`].filter(Boolean);

  const topBlock = el("div", { className: "studio-card__top" }, [
    thumbEl,
    el("div", { className: "studio-card__main" }, [
      el("div", { className: "studio-card__head" }, [
        el("div", {}, [
          el("div", { className: "studio-card__title", text: col.title || col.code }),
          el("div", { className: "inline-note tabular", text: metaParts.join(" · ") }),
        ]),
        el("span", { className: statusMeta.cls, text: statusMeta.label }),
      ]),
      col.subtitle
        ? el("div", { className: "studio-card__subtitle", text: col.subtitle })
        : null,
      col.description
        ? el("p", { className: "inline-note", text: col.description })
        : null,
      el("div", { className: "studio-card__slug tabular", text: `slug: /${col.slug}` }),
    ]),
  ]);

  const actionNodes = [];

  // Hidden file input to update cover image right from card
  const coverPicker = el("input", {
    className: "sr-only",
    attrs: { type: "file", accept: "image/png,image/jpeg,image/webp" },
    on: {
      change: async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        try {
          const uploaded = await uploadImageFile(file);
          await api.studioUpdateCollection(col.id, { cover_image_url: uploaded.url });
          showToast(`Обкладинку колекції ${col.code} оновлено`);
          await syncStorefrontAfterStudioChange();
        } catch (err) {
          showToast(err.message || "Помилка оновлення обкладинки", { type: "error" });
        } finally {
          coverPicker.value = "";
        }
      },
    },
  });

  actionNodes.push(
    coverPicker,
    el("button", {
      className: "btn btn--subtle btn--sm",
      text: "Обкладинка",
      attrs: { type: "button" },
      on: { click: () => coverPicker.click() },
    }),
  );

  // Merchandiser & Admin: Draft <-> In Review transitions
  if (col.status === "draft") {
    const reviewBtn = el("button", {
      className: "btn btn--outline btn--sm",
      text: "На перевірку",
      attrs: { type: "button" },
      on: {
        click: async () => {
          reviewBtn.disabled = true;
          try {
            const res = await api.studioUpdateCollection(col.id, { status: "in_review" });
            showToast(res?.message || `Колекцію ${col.code} відправлено на перевірку`);
            await loadStudioOverview();
          } catch (err) {
            showToast(err.message, { type: "error" });
            reviewBtn.disabled = false;
          }
        },
      },
    });
    actionNodes.push(reviewBtn);
  } else if (col.status === "in_review") {
    const draftBtn = el("button", {
      className: "btn btn--subtle btn--sm",
      text: "В чернетку",
      attrs: { type: "button" },
      on: {
        click: async () => {
          draftBtn.disabled = true;
          try {
            const res = await api.studioUpdateCollection(col.id, { status: "draft" });
            showToast(res?.message || `Колекцію ${col.code} повернуто в чернетку`);
            await loadStudioOverview();
          } catch (err) {
            showToast(err.message, { type: "error" });
            draftBtn.disabled = false;
          }
        },
      },
    });
    actionNodes.push(draftBtn);
  }

  // Admin ONLY: Publish Drop & Archive controls
  if (isAdminUser()) {
    if (col.status !== "published") {
      const pubBtn = el("button", {
        className: "btn btn--primary btn--sm",
        text: "Опублікувати дроп",
        attrs: { type: "button" },
        on: {
          click: async () => {
            pubBtn.disabled = true;
            try {
              const res = await api.studioPublishCollection(col.id, true);
              const pubCount = res?.published_products_count;
              const defaultMsg =
                pubCount !== undefined
                  ? `Дроп ${col.code} опубліковано (моделей: ${pubCount})`
                  : `Дроп ${col.code} опубліковано на вітрині`;
              showToast(res?.message || defaultMsg);
              await syncStorefrontAfterStudioChange();
            } catch (err) {
              showToast(err.message, { type: "error" });
              pubBtn.disabled = false;
            }
          },
        },
      });
      actionNodes.push(pubBtn);
    }

    if (col.status !== "archived") {
      const archBtn = el("button", {
        className: "btn btn--danger btn--sm",
        text: "Архівувати",
        attrs: { type: "button" },
        on: {
          click: async () => {
            archBtn.disabled = true;
            try {
              const res = await api.studioUpdateCollection(col.id, { status: "archived" });
              showToast(res?.message || `Колекцію ${col.code} перенесено в архів`);
              await syncStorefrontAfterStudioChange();
            } catch (err) {
              showToast(err.message, { type: "error" });
              archBtn.disabled = false;
            }
          },
        },
      });
      actionNodes.push(archBtn);
    } else {
      const restoreBtn = el("button", {
        className: "btn btn--outline btn--sm",
        text: "В чернетку",
        attrs: { type: "button" },
        on: {
          click: async () => {
            restoreBtn.disabled = true;
            try {
              const res = await api.studioUpdateCollection(col.id, { status: "draft" });
              showToast(res?.message || `Колекцію ${col.code} відновлено як чернетку`);
              await syncStorefrontAfterStudioChange();
            } catch (err) {
              showToast(err.message, { type: "error" });
              restoreBtn.disabled = false;
            }
          },
        },
      });
      actionNodes.push(restoreBtn);
    }
  } else if (isMerchandiserUser() && col.status !== "published") {
    actionNodes.push(
      el("span", {
        className: "studio-sod-badge",
        text:
          col.status === "in_review"
            ? "Очікує публікації адміністратором"
            : "Публікація доступна лише адміністратору",
      }),
    );
  }

  return el("article", { className: "studio-card" }, [
    topBlock,
    el("div", { className: "order-actions" }, actionNodes),
  ]);
}

/* ==========================================================================
   SECTION 2 · МОДЕЛІ ТА ЧЕРНЕТКИ (PIM)
   ========================================================================== */

function buildProductsSection() {
  const allProducts = state.studio.products || [];
  const counts = {
    all: allProducts.length,
    draft: 0,
    in_review: 0,
    published: 0,
    archived: 0,
  };
  for (const p of allProducts) {
    if (counts[p.status] !== undefined) counts[p.status] += 1;
  }

  const filterMeta = [
    ["all", `Усі (${counts.all})`],
    ["draft", `Чернетки (${counts.draft})`],
    ["in_review", `На перевірці (${counts.in_review})`],
    ["published", `Опубліковані (${counts.published})`],
    ["archived", `Архів (${counts.archived})`],
  ];

  const listWrap = el("div", {
    className: "studio-list",
    attrs: { id: "studio-products-list-slot" },
  });

  function renderFilteredProducts() {
    const q = st.productSearch.trim().toLowerCase();
    const filtered = allProducts.filter((prod) => {
      if (st.productStatusFilter !== "all" && prod.status !== st.productStatusFilter) {
        return false;
      }
      if (!q) return true;
      const skuText = (prod.variants || []).map((v) => `${v.sku} ${v.color}`).join(" ");
      const hay = [prod.name, prod.slug, prod.safety_cert, getCategoryLabel(prod), skuText]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });

    if (!filtered.length) {
      listWrap.replaceChildren(
        el("div", { className: "empty-state" }, [
          el("p", { text: "Моделей за вибраним фільтром не знайдено." }),
        ]),
      );
      return;
    }

    listWrap.replaceChildren(...filtered.map((prod) => buildStudioProductCard(prod)));
  }

  const searchInput = el("input", {
    className: "input",
    attrs: {
      type: "search",
      placeholder: "Пошук моделі за назвою, slug або SKU...",
      value: st.productSearch,
    },
    on: {
      input: (e) => {
        st.productSearch = e.target.value;
        renderFilteredProducts();
      },
    },
  });

  const statusBar = el(
    "div",
    { className: "studio-status-filters", attrs: { role: "tablist" } },
    filterMeta.map(([key, lbl]) =>
      el("button", {
        className:
          st.productStatusFilter === key
            ? "studio-filter-pill is-active"
            : "studio-filter-pill",
        text: lbl,
        attrs: {
          type: "button",
          role: "tab",
          "aria-selected": String(st.productStatusFilter === key),
        },
        on: {
          click: () => {
            st.productStatusFilter = key;
            rerenderIfMounted();
          },
        },
      }),
    ),
  );

  const sectionChildren = [
    el("div", { className: "studio-toolbar" }, [
      el("div", {}, [
        el("h3", { className: "section-block__title", text: "Моделі та чернетки (PIM)" }),
        el("div", {
          className: "inline-note",
          text: "Керуйте SKU, фотографіями, прив'язкою до колекцій (M:N) та статусами",
        }),
      ]),
      el("button", {
        className: st.showCreateProduct ? "btn btn--outline btn--sm" : "btn btn--primary btn--sm",
        text: st.showCreateProduct ? "Сховати форму" : "+ Створити нову модель (Draft)",
        attrs: { type: "button" },
        on: {
          click: () => {
            st.showCreateProduct = !st.showCreateProduct;
            rerenderIfMounted();
          },
        },
      }),
    ]),
  ];

  if (st.showCreateProduct) {
    sectionChildren.push(buildCreateProductForm());
  }

  sectionChildren.push(statusBar, searchInput, listWrap);
  renderFilteredProducts();

  return el("div", { className: "studio-section" }, sectionChildren);
}

function buildCreateProductForm() {
  const draft = st.newProd;
  const categories = state.studio.categories || [];
  const collections = state.studio.collections || [];

  if (!draft.category_id && categories.length) {
    draft.category_id = String(categories[0].id);
  }

  const categorySelect = el(
    "select",
    {
      className: "select",
      attrs: { required: true },
      on: { change: (e) => { draft.category_id = e.target.value; } },
    },
    categories.length
      ? categories.map((c) =>
          el("option", {
            text: c.name,
            attrs: {
              value: c.id,
              selected: String(draft.category_id) === String(c.id),
            },
          }),
        )
      : [el("option", { text: "Оберіть категорію", attrs: { value: "" } })],
  );

  const slugInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "monolith-storm-shell",
      value: draft.slug,
      required: true,
    },
    on: {
      input: (e) => {
        draft.slugTouched = true;
        draft.slug = e.target.value;
      },
    },
  });

  const skuInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "CT-MONOLITH-M",
      value: draft.sku,
      required: true,
    },
    on: {
      input: (e) => {
        draft.skuTouched = true;
        draft.sku = e.target.value;
      },
    },
  });

  function syncSlugAndSku() {
    if (!draft.slugTouched) {
      draft.slug = slugify(draft.name);
      slugInput.value = draft.slug;
    }
    if (!draft.skuTouched && draft.slug) {
      draft.sku = suggestSku(draft.slug, draft.size);
      skuInput.value = draft.sku;
    }
  }

  const nameInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Monolith Storm Shell",
      value: draft.name,
      required: true,
    },
    on: {
      input: (e) => {
        draft.name = e.target.value;
        syncSlugAndSku();
      },
    },
  });

  const certInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "LOT 005 · 3L DWR",
      value: draft.safety_cert,
    },
    on: { input: (e) => { draft.safety_cert = e.target.value; } },
  });

  const descInput = el("textarea", {
    className: "input studio-textarea",
    attrs: {
      rows: 2,
      placeholder: "Тканина, крій, технічні деталі виробу...",
    },
    on: { input: (e) => { draft.description = e.target.value; } },
  });
  descInput.value = draft.description;

  // M:N Collection multi-select checkboxes
  const selectedColSet = new Set(draft.collection_ids.map(Number));
  const collectionCheckboxes = el(
    "div",
    { className: "studio-checkbox-grid" },
    collections.length
      ? collections.map((col) => {
          const checked = selectedColSet.has(Number(col.id));
          const cb = el("input", {
            attrs: { type: "checkbox", checked },
            on: {
              change: () => {
                if (cb.checked) {
                  selectedColSet.add(Number(col.id));
                } else {
                  selectedColSet.delete(Number(col.id));
                }
                draft.collection_ids = Array.from(selectedColSet);
              },
            },
          });
          return el("label", { className: "studio-check-chip" }, [
            cb,
            el("span", {
              text: col.code ? `${col.code} · ${col.title}` : col.title,
            }),
          ]);
        })
      : [el("span", { className: "inline-note", text: "Колекцій поки немає" })],
  );

  // Real Photo Uploader (FileReader -> POST /api/v1/studio/media/upload)
  const photoFileInput = el("input", {
    className: "studio-file-input",
    attrs: {
      type: "file",
      accept: "image/png,image/jpeg,image/webp",
      disabled: draft.uploading,
    },
    on: {
      change: async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        draft.uploading = true;
        draft.error = "";
        rerenderIfMounted();
        try {
          const uploaded = await uploadImageFile(file);
          draft.image_url = uploaded.url || "";
          draft.uploadInfo = `${file.name}${uploaded.size_bytes ? ` · ${formatFileSize(uploaded.size_bytes)}` : ""}`;
          showToast("Фото моделі завантажено");
        } catch (err) {
          draft.error = err.message || "Помилка завантаження фото";
          showToast(draft.error, { type: "error" });
        } finally {
          draft.uploading = false;
          rerenderIfMounted();
        }
      },
    },
  });

  const manualUrlInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "/static/assets/images/ct-terroni-shell.webp",
      value: draft.image_url,
    },
    on: { input: (e) => { draft.image_url = e.target.value; } },
  });

  const uploadBoxChildren = [];
  if (draft.image_url) {
    uploadBoxChildren.push(
      el("img", {
        className: "studio-upload-preview",
        attrs: {
          src: draft.image_url,
          alt: "Прев'ю фото моделі",
          loading: "lazy",
          decoding: "async",
        },
      }),
    );
  }
  uploadBoxChildren.push(
    el("div", { className: "studio-upload-meta" }, [
      el("span", {
        className: "field__label",
        text: draft.uploading
          ? "Завантаження фото на сервер..."
          : "Фото виробу (PNG / JPEG / WebP)",
      }),
      photoFileInput,
      draft.uploadInfo
        ? el("span", { className: "inline-success", text: `Завантажено: ${draft.uploadInfo}` })
        : el("span", {
            className: "inline-note",
            text: "Файл одразу завантажується через Studio Media API",
          }),
    ]),
  );

  // Initial SKU fields
  const sizeInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: "M", value: draft.size, required: true },
    on: {
      input: (e) => {
        draft.size = e.target.value;
        syncSlugAndSku();
      },
    },
  });

  const colorInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: "Charcoal", value: draft.color, required: true },
    on: { input: (e) => { draft.color = e.target.value; } },
  });

  const weightInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 10, max: 10000, value: draft.weight_grams },
    on: { input: (e) => { draft.weight_grams = Number(e.target.value || 0); } },
  });

  const priceInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 1, step: 1, value: draft.price, required: true },
    on: { input: (e) => { draft.price = Number(e.target.value || 0); } },
  });

  const submitBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: draft.busy ? "Створення моделі..." : "Створити модель (Чернетка)",
    attrs: { type: "submit", disabled: draft.busy || draft.uploading },
  });

  return el(
    "form",
    {
      className: "studio-form-card",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          draft.error = "";
          const catId = Number(draft.category_id);
          const cleanName = draft.name.trim();
          const cleanSlug = (draft.slug.trim() || slugify(cleanName)).toLowerCase();
          const cleanSku = draft.sku.trim().toUpperCase();
          const cleanSize = draft.size.trim();
          const cleanColor = draft.color.trim();
          const numPrice = Number(draft.price);
          const numWeight = Number(draft.weight_grams || 350);

          if (!catId || !cleanName || !cleanSlug) {
            draft.error = "Оберіть категорію та вкажіть назву й slug моделі.";
            rerenderIfMounted();
            return;
          }
          if (!cleanSku || !cleanSize || !cleanColor || !(numPrice > 0)) {
            draft.error = "Заповніть стартовий SKU: артикул, розмір, колір і ціну > 0.";
            rerenderIfMounted();
            return;
          }

          draft.busy = true;
          rerenderIfMounted();
          try {
            const res = await api.studioCreateProduct({
              category_id: catId,
              slug: cleanSlug,
              name: cleanName,
              brand: (draft.brand || "CORPUS TERRAE").trim(),
              description: draft.description.trim(),
              safety_cert: draft.safety_cert.trim() || null,
              collection_ids: draft.collection_ids.map(Number),
              image_url: draft.image_url.trim() || null,
              variants: [
                {
                  sku: cleanSku,
                  size: cleanSize,
                  color: cleanColor,
                  weight_grams: numWeight > 0 ? numWeight : 350,
                  price: numPrice,
                },
              ],
            });
            st.newProd = createInitialProductDraft();
            st.showCreateProduct = false;
            showToast(res?.message || `Модель «${cleanName}» створено як чернетку`);
            await loadStudioOverview();
          } catch (err) {
            draft.busy = false;
            draft.error = err.message || "Помилка створення моделі";
            rerenderIfMounted();
          }
        },
      },
    },
    [
      el("div", { className: "section-block__head" }, [
        el("h4", { className: "section-block__title", text: "Нова модель (Draft)" }),
      ]),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Категорія *" }),
          categorySelect,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Тег / сертифікат" }),
          certInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Назва моделі *" }),
          nameInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "URL Slug *" }),
          slugInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Опис виробу" }),
          descInput,
        ]),
        el("div", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Колекції (M:N — можна обрати кілька)" }),
          collectionCheckboxes,
        ]),
        el("div", { className: "studio-upload-box form-full" }, uploadBoxChildren),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Або шлях фото вручну (/static/assets/images/...)" }),
          manualUrlInput,
        ]),
        el("div", { className: "studio-subsection-label form-full" }, [
          el("span", { className: "micro-label", text: "Стартовий варіант (SKU)" }),
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "SKU *" }),
          skuInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Ціна (UAH) *" }),
          priceInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Розмір *" }),
          sizeInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Колір *" }),
          colorInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Вага (г)" }),
          weightInput,
        ]),
        draft.error ? el("div", { className: "bank-error form-full", text: draft.error }) : null,
        submitBtn,
      ]),
    ],
  );
}

function buildStudioProductCard(prod) {
  const statusMeta = getStatusMeta(prod.status);
  const prodColIds = getProductCollectionIds(prod);
  const allCollections = state.studio.collections || [];
  const linkedCollections = allCollections.filter((c) => prodColIds.has(Number(c.id)));
  const variants = prod.variants || [];

  const img = el("img", {
    className: "studio-thumb__img",
    attrs: {
      src: resolveProductImage(prod),
      alt: prod.name,
      loading: "lazy",
      decoding: "async",
    },
  });
  img.addEventListener("error", () => {
    img.style.display = "none";
  });

  const colPills = linkedCollections.length
    ? el(
        "div",
        { className: "studio-card__collections" },
        linkedCollections.map((c) =>
          el("span", {
            className: "collection-tag",
            text: c.code || c.title,
          }),
        ),
      )
    : el("div", { className: "inline-note", text: "Не прив'язано до колекцій" });

  const topBlock = el("div", { className: "studio-card__top" }, [
    el("div", { className: "studio-thumb" }, [img]),
    el("div", { className: "studio-card__main" }, [
      el("div", { className: "studio-card__head" }, [
        el("div", {}, [
          el("div", { className: "studio-card__title", text: prod.name }),
          el("div", {
            className: "inline-note",
            text: [getCategoryLabel(prod), prod.safety_cert, `/${prod.slug}`]
              .filter(Boolean)
              .join(" · "),
          }),
        ]),
        el("span", { className: statusMeta.cls, text: statusMeta.label }),
      ]),
      colPills,
    ]),
  ]);

  // SKUs list with inline edit (price, size, color) & stock
  const skuList = variants.length
    ? el(
        "div",
        { className: "studio-sku-list" },
        variants.map((v) => {
          const totalQty =
            v.total_available_qty !== undefined
              ? `${v.total_available_qty} шт.`
              : v.warehouse_available_qty !== undefined
                ? `Хаб: ${v.warehouse_available_qty} шт.`
                : "";
          const isEditingVar = Number(st.editingVariantId) === Number(v.id);

          const rowEl = el("div", { className: "studio-sku-row" }, [
            el("span", {
              className: "studio-sku-row__code tabular",
              text: v.sku,
            }),
            el("span", {
              className: "studio-sku-row__meta",
              text: [v.size, v.color, v.weight_grams ? formatWeight(v.weight_grams) : ""]
                .filter(Boolean)
                .join(" · "),
            }),
            el("div", { className: "studio-sku-row__actions" }, [
              el("span", {
                className: "studio-sku-row__right tabular",
                text: totalQty ? `${formatUAH(v.price)} · ${totalQty}` : formatUAH(v.price),
              }),
              el("button", {
                className: "text-link",
                text: isEditingVar ? "Сховати" : "Змінити",
                attrs: { type: "button" },
                on: {
                  click: () => {
                    st.editingVariantId = isEditingVar ? null : v.id;
                    rerenderIfMounted();
                  },
                },
              }),
            ]),
          ]);

          if (!isEditingVar) return rowEl;
          return el("div", { className: "studio-sku-item" }, [
            rowEl,
            buildInlineEditVariantForm(v),
          ]);
        }),
      )
    : el("div", { className: "inline-note", text: "SKU-варіантів ще немає." });

  // Quick actions
  const actionNodes = [];

  // 1. Change Primary Photo
  const photoPicker = el("input", {
    className: "sr-only",
    attrs: { type: "file", accept: "image/png,image/jpeg,image/webp" },
    on: {
      change: async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        try {
          const uploaded = await uploadImageFile(file);
          await api.studioAddImage(prod.id, { url: uploaded.url, is_primary: true });
          showToast(`Основне фото «${prod.name}» оновлено`);
          await syncStorefrontAfterStudioChange();
        } catch (err) {
          showToast(err.message || "Помилка оновлення фото", { type: "error" });
        } finally {
          photoPicker.value = "";
        }
      },
    },
  });

  actionNodes.push(
    photoPicker,
    el("button", {
      className: "btn btn--subtle btn--sm",
      text: "Змінити фото",
      attrs: { type: "button" },
      on: { click: () => photoPicker.click() },
    }),
  );

  // 1b. Toggle Inline Edit Product (name, description, category_id)
  const isEditProdOpen = st.openEditProductId === prod.id;
  actionNodes.push(
    el("button", {
      className: isEditProdOpen ? "btn btn--outline btn--sm" : "btn btn--subtle btn--sm",
      text: isEditProdOpen ? "Сховати правку" : "Редагувати",
      attrs: { type: "button" },
      on: {
        click: () => {
          st.openEditProductId = isEditProdOpen ? null : prod.id;
          rerenderIfMounted();
        },
      },
    }),
  );

  // 2. Toggle "+ Додати SKU"
  const isSkuOpen = st.openSkuProductId === prod.id;
  actionNodes.push(
    el("button", {
      className: isSkuOpen ? "btn btn--outline btn--sm" : "btn btn--subtle btn--sm",
      text: isSkuOpen ? "Сховати SKU" : "+ Додати SKU",
      attrs: { type: "button" },
      on: {
        click: () => {
          st.openSkuProductId = isSkuOpen ? null : prod.id;
          rerenderIfMounted();
        },
      },
    }),
  );

  // 3. Toggle M:N Collections panel
  const isColOpen = st.openCollectionsProductId === prod.id;
  actionNodes.push(
    el("button", {
      className: isColOpen ? "btn btn--outline btn--sm" : "btn btn--subtle btn--sm",
      text: isColOpen ? "Сховати колекції" : `Колекції (${prodColIds.size})`,
      attrs: { type: "button" },
      on: {
        click: () => {
          st.openCollectionsProductId = isColOpen ? null : prod.id;
          rerenderIfMounted();
        },
      },
    }),
  );

  // 4. Status transitions (RBAC!)
  async function updateProductStatus(nextStatus, btn, toastLabel) {
    btn.disabled = true;
    try {
      const res = await api.studioUpdateProduct(prod.id, { status: nextStatus });
      showToast(res?.message || toastLabel);
      await syncStorefrontAfterStudioChange();
    } catch (err) {
      showToast(err.message, { type: "error" });
      btn.disabled = false;
    }
  }

  if (prod.status === "draft") {
    const toReviewBtn = el("button", {
      className: "btn btn--outline btn--sm",
      text: "На перевірку",
      attrs: { type: "button" },
      on: {
        click: () =>
          updateProductStatus("in_review", toReviewBtn, `«${prod.name}» відправлено на перевірку`),
      },
    });
    actionNodes.push(toReviewBtn);
  } else if (prod.status === "in_review") {
    const toDraftBtn = el("button", {
      className: "btn btn--subtle btn--sm",
      text: "В чернетку",
      attrs: { type: "button" },
      on: {
        click: () =>
          updateProductStatus("draft", toDraftBtn, `«${prod.name}» повернуто в чернетку`),
      },
    });
    actionNodes.push(toDraftBtn);
  }

  if (isAdminUser()) {
    if (prod.status !== "published") {
      const pubBtn = el("button", {
        className: "btn btn--primary btn--sm",
        text: "Опублікувати",
        attrs: { type: "button" },
        on: {
          click: () =>
            updateProductStatus("published", pubBtn, `«${prod.name}» опубліковано на вітрині`),
        },
      });
      actionNodes.push(pubBtn);
    }
    if (prod.status !== "archived") {
      const archBtn = el("button", {
        className: "btn btn--danger btn--sm",
        text: "В архів",
        attrs: { type: "button" },
        on: {
          click: () =>
            updateProductStatus("archived", archBtn, `«${prod.name}» переміщено в архів`),
        },
      });
      actionNodes.push(archBtn);
    } else {
      const restoreBtn = el("button", {
        className: "btn btn--outline btn--sm",
        text: "В чернетку",
        attrs: { type: "button" },
        on: {
          click: () =>
            updateProductStatus("draft", restoreBtn, `«${prod.name}» повернуто в чернетку`),
        },
      });
      actionNodes.push(restoreBtn);
    }
  } else if (isMerchandiserUser() && prod.status !== "published") {
    actionNodes.push(
      el("span", {
        className: "studio-sod-badge",
        text:
          prod.status === "in_review"
            ? "Очікує публікації адміністратором"
            : "Публікація доступна лише адміністратору",
      }),
    );
  }

  const cardChildren = [
    topBlock,
    skuList,
    el("div", { className: "order-actions" }, actionNodes),
  ];

  // Inline Edit Product mini-form
  if (isEditProdOpen) {
    cardChildren.push(buildInlineEditProductForm(prod));
  }

  // Inline "+ Додати SKU" mini-form
  if (isSkuOpen) {
    cardChildren.push(buildInlineAddSkuForm(prod));
  }

  // Inline M:N Collection Membership Checkboxes
  if (isColOpen) {
    cardChildren.push(buildInlineCollectionsEditor(prod, prodColIds));
  }

  return el("article", { className: "studio-card" }, cardChildren);
}

function buildInlineAddSkuForm(prod) {
  const defaultPrice = prod.variants?.[0]?.price || 5400;
  const defaultWeight = prod.variants?.[0]?.weight_grams || 420;
  const defaultColor = prod.variants?.[0]?.color || "Charcoal";

  const skuInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: suggestSku(prod.slug, "XL"),
      required: true,
    },
  });
  const sizeInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: "XL", required: true },
  });
  const colorInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: defaultColor, value: defaultColor, required: true },
  });
  const weightInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 10, max: 10000, value: defaultWeight },
  });
  const priceInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 1, step: 1, value: defaultPrice, required: true },
  });

  const saveBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: "Додати SKU до моделі",
    attrs: { type: "submit" },
  });

  return el(
    "form",
    {
      className: "studio-inline-form",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          const sku = skuInput.value.trim().toUpperCase();
          const size = sizeInput.value.trim();
          const color = colorInput.value.trim();
          const weight_grams = Number(weightInput.value || 350);
          const price = Number(priceInput.value || 0);
          if (!sku || !size || !color || !(price > 0)) {
            showToast("Заповніть SKU, розмір, колір і ціну", { type: "error" });
            return;
          }
          saveBtn.disabled = true;
          try {
            const res = await api.studioAddVariant(prod.id, {
              sku,
              size,
              color,
              weight_grams,
              price,
            });
            st.openSkuProductId = null;
            showToast(res?.message || `SKU ${sku} додано`);
            await syncStorefrontAfterStudioChange();
          } catch (err) {
            showToast(err.message || "Помилка додавання SKU", { type: "error" });
            saveBtn.disabled = false;
          }
        },
      },
    },
    [
      el("span", { className: "micro-label", text: `Новий SKU для «${prod.name}»` }),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "SKU *" }),
          skuInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Ціна (UAH) *" }),
          priceInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Розмір *" }),
          sizeInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Колір *" }),
          colorInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Вага (г)" }),
          weightInput,
        ]),
        saveBtn,
      ]),
    ],
  );
}

function buildInlineCollectionsEditor(prod, initialIdsSet) {
  const allCollections = state.studio.collections || [];
  const selected = new Set(initialIdsSet);

  const checkboxes = allCollections.map((col) => {
    const colId = Number(col.id);
    const cb = el("input", {
      attrs: { type: "checkbox", checked: selected.has(colId) },
      on: {
        change: () => {
          if (cb.checked) {
            selected.add(colId);
          } else {
            selected.delete(colId);
          }
        },
      },
    });
    const statusLabel = getStatusMeta(col.status).label;
    return el("label", { className: "studio-check-chip" }, [
      cb,
      el("span", {
        text: `${col.code || col.title} · ${col.title} (${statusLabel})`,
      }),
    ]);
  });

  const saveBtn = el("button", {
    className: "btn btn--primary btn--sm",
    text: "Зберегти колекції",
    attrs: { type: "button" },
    on: {
      click: async () => {
        saveBtn.disabled = true;
        try {
          const res = await api.studioUpdateProduct(prod.id, {
            collection_ids: Array.from(selected),
          });
          st.openCollectionsProductId = null;
          showToast(res?.message || `Колекції моделі «${prod.name}» оновлено`);
          await syncStorefrontAfterStudioChange();
        } catch (err) {
          showToast(err.message || "Помилка оновлення колекцій", { type: "error" });
          saveBtn.disabled = false;
        }
      },
    },
  });

  return el("div", { className: "studio-inline-form" }, [
    el("span", { className: "micro-label", text: "Участь моделі в колекціях (M:N)" }),
    el("div", { className: "studio-checkbox-grid" }, checkboxes),
    el("div", { className: "order-actions" }, [saveBtn]),
  ]);
}

function buildInlineEditProductForm(prod) {
  const categories = state.studio.categories || [];
  const nameInput = el("input", {
    className: "input",
    attrs: { type: "text", value: prod.name || "", minlength: 2, required: true },
  });
  const catSelect = el(
    "select",
    { className: "select" },
    categories.map((c) =>
      el("option", {
        text: c.name,
        attrs: {
          value: c.id,
          selected: Number(prod.category_id) === Number(c.id),
        },
      }),
    ),
  );
  const descInput = el("textarea", {
    className: "input studio-textarea",
    attrs: { rows: 2, placeholder: "Опис моделі..." },
  });
  descInput.value = prod.description || "";

  const saveBtn = el("button", {
    className: "btn btn--primary btn--sm",
    text: "Зберегти модель",
    attrs: { type: "submit" },
  });

  return el(
    "form",
    {
      className: "studio-inline-form",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          const cleanName = nameInput.value.trim();
          const catId = Number(catSelect.value);
          if (cleanName.length < 2 || !catId) {
            showToast("Вкажіть назву моделі (мін. 2 символи) та категорію", { type: "error" });
            return;
          }
          saveBtn.disabled = true;
          try {
            const res = await api.studioUpdateProduct(prod.id, {
              name: cleanName,
              description: descInput.value.trim(),
              category_id: catId,
            });
            st.openEditProductId = null;
            showToast(res?.message || `Модель «${cleanName}» оновлено`);
            await syncStorefrontAfterStudioChange();
          } catch (err) {
            showToast(err.message || "Помилка оновлення моделі", { type: "error" });
            saveBtn.disabled = false;
          }
        },
      },
    },
    [
      el("span", { className: "micro-label", text: `Редагування моделі «${prod.name}»` }),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Назва *" }),
          nameInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Категорія *" }),
          catSelect,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Опис" }),
          descInput,
        ]),
      ]),
      el("div", { className: "order-actions" }, [
        saveBtn,
        el("button", {
          className: "btn btn--subtle btn--sm",
          text: "Скасувати",
          attrs: { type: "button" },
          on: {
            click: () => {
              st.openEditProductId = null;
              rerenderIfMounted();
            },
          },
        }),
      ]),
    ],
  );
}

function buildInlineEditVariantForm(variant) {
  const sizeInput = el("input", {
    className: "input",
    attrs: { type: "text", value: variant.size || "", required: true },
  });
  const colorInput = el("input", {
    className: "input",
    attrs: { type: "text", value: variant.color || "", required: true },
  });
  const priceInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: "0.01", step: "1", value: variant.price, required: true },
  });
  const saveBtn = el("button", {
    className: "btn btn--primary btn--sm",
    text: "Зберегти SKU",
    attrs: { type: "submit" },
  });

  return el(
    "form",
    {
      className: "studio-inline-form studio-sku-edit-form",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          const size = sizeInput.value.trim();
          const color = colorInput.value.trim();
          const price = Number(priceInput.value);
          if (!size || !color || !(price > 0)) {
            showToast("Вкажіть розмір, колір та ціну > 0", { type: "error" });
            return;
          }
          saveBtn.disabled = true;
          try {
            const res = await api.updateStudioVariant(variant.id, {
              size,
              color,
              price,
            });
            st.editingVariantId = null;
            showToast(res?.message || `SKU ${variant.sku} оновлено`);
            await syncStorefrontAfterStudioChange();
          } catch (err) {
            showToast(err.message || "Помилка оновлення SKU", { type: "error" });
            saveBtn.disabled = false;
          }
        },
      },
    },
    [
      el("div", { className: "studio-sku-edit-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Розмір" }),
          sizeInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Колір" }),
          colorInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Ціна (UAH)" }),
          priceInput,
        ]),
      ]),
      el("div", { className: "order-actions" }, [
        saveBtn,
        el("button", {
          className: "btn btn--subtle btn--sm",
          text: "Скасувати",
          attrs: { type: "button" },
          on: {
            click: () => {
              st.editingVariantId = null;
              rerenderIfMounted();
            },
          },
        }),
      ]),
    ],
  );
}

/* ==========================================================================
   SECTION 3 · ОБРАЗИ LOOKBOOK (POST / PATCH /api/v1/studio/lookbooks)
   ========================================================================== */

function buildLookbooksSection() {
  const lookbooks = state.studio.lookbooks || [];
  const sectionChildren = [
    el("div", { className: "studio-toolbar" }, [
      el("div", {}, [
        el("h3", { className: "section-block__title", text: "Образи Lookbook" }),
        el("div", {
          className: "inline-note",
          text: "Редакційні сцени з M:N прив'язкою моделей вітрини",
        }),
      ]),
      el("button", {
        className: st.showCreateLookbook ? "btn btn--outline btn--sm" : "btn btn--primary btn--sm",
        text: st.showCreateLookbook ? "Сховати форму" : "+ Новий образ Lookbook",
        attrs: { type: "button" },
        on: {
          click: () => {
            st.showCreateLookbook = !st.showCreateLookbook;
            rerenderIfMounted();
          },
        },
      }),
    ]),
  ];

  if (st.showCreateLookbook) {
    sectionChildren.push(buildCreateLookbookForm());
  }

  if (!lookbooks.length) {
    sectionChildren.push(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Образів Lookbook ще немає. Додайте перший кадр." }),
      ]),
    );
  } else {
    sectionChildren.push(
      el(
        "div",
        { className: "studio-list" },
        lookbooks.map((lb) => buildStudioLookbookCard(lb)),
      ),
    );
  }

  return el("div", { className: "studio-section" }, sectionChildren);
}

function buildCreateLookbookForm() {
  const draft = st.newLook;
  const collections = state.studio.collections || [];
  const products = state.studio.products || [];

  if (!draft.collection_id && collections.length) {
    draft.collection_id = String(collections[0].id);
  }

  const colSelect = el(
    "select",
    {
      className: "select",
      attrs: { required: true },
      on: { change: (e) => { draft.collection_id = e.target.value; } },
    },
    collections.map((c) =>
      el("option", {
        text: `${c.code} · ${c.title}`,
        attrs: { value: c.id, selected: String(draft.collection_id) === String(c.id) },
      }),
    ),
  );

  const codeInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: "LOOK-07", value: draft.code, required: true },
    on: { input: (e) => { draft.code = e.target.value; } },
  });

  const titleInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: "MONOLITH", value: draft.title, required: true },
    on: { input: (e) => { draft.title = e.target.value; } },
  });

  const subtitleInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "3L Waxed Shell · Basalt Denim",
      value: draft.subtitle,
    },
    on: { input: (e) => { draft.subtitle = e.target.value; } },
  });

  const sortInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 0, max: 9999, value: draft.sort_order },
    on: { input: (e) => { draft.sort_order = Number(e.target.value || 0); } },
  });

  const imageUrlInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "/static/assets/images/look-01-terra-rossa.webp",
      value: draft.image_url,
      required: true,
    },
    on: { input: (e) => { draft.image_url = e.target.value; } },
  });

  const fileInput = el("input", {
    className: "studio-file-input",
    attrs: {
      type: "file",
      accept: "image/png,image/jpeg,image/webp",
      disabled: draft.uploading,
    },
    on: {
      change: async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        draft.uploading = true;
        draft.error = "";
        rerenderIfMounted();
        try {
          const uploaded = await uploadImageFile(file);
          draft.image_url = uploaded.url || "";
          draft.uploadInfo = `${file.name}${uploaded.size_bytes ? ` · ${formatFileSize(uploaded.size_bytes)}` : ""}`;
          showToast("Кадр Lookbook завантажено");
        } catch (err) {
          draft.error = err.message || "Помилка завантаження кадру";
          showToast(draft.error, { type: "error" });
        } finally {
          draft.uploading = false;
          rerenderIfMounted();
        }
      },
    },
  });

  const activeCheckbox = el("input", {
    attrs: { type: "checkbox", checked: Boolean(draft.is_active) },
    on: { change: () => { draft.is_active = activeCheckbox.checked; } },
  });

  const selectedProdSet = new Set(draft.product_ids.map(Number));
  const productCheckboxes = el(
    "div",
    { className: "studio-checkbox-grid studio-checkbox-grid--scroll" },
    products.map((p) => {
      const pid = Number(p.id);
      const cb = el("input", {
        attrs: { type: "checkbox", checked: selectedProdSet.has(pid) },
        on: {
          change: () => {
            if (cb.checked) selectedProdSet.add(pid);
            else selectedProdSet.delete(pid);
            draft.product_ids = Array.from(selectedProdSet);
          },
        },
      });
      return el("label", { className: "studio-check-chip" }, [
        cb,
        el("span", { text: p.name }),
      ]);
    }),
  );

  const uploadChildren = [];
  if (draft.image_url) {
    uploadChildren.push(
      el("img", {
        className: "studio-upload-preview",
        attrs: {
          src: draft.image_url,
          alt: "Прев'ю Lookbook",
          loading: "lazy",
          decoding: "async",
        },
      }),
    );
  }
  uploadChildren.push(
    el("div", { className: "studio-upload-meta" }, [
      el("span", {
        className: "field__label",
        text: draft.uploading ? "Завантаження кадру..." : "Завантажити кадр (PNG/JPG/WebP)",
      }),
      fileInput,
      draft.uploadInfo
        ? el("span", { className: "inline-success", text: `Завантажено: ${draft.uploadInfo}` })
        : null,
    ]),
  );

  const submitBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: draft.busy ? "Створення..." : "Створити образ Lookbook",
    attrs: { type: "submit", disabled: draft.busy || draft.uploading },
  });

  return el(
    "form",
    {
      className: "studio-form-card",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          draft.error = "";
          const collectionId = Number(draft.collection_id);
          const code = draft.code.trim();
          const title = draft.title.trim();
          const imageUrl = draft.image_url.trim();
          if (!collectionId || code.length < 2 || !title || !imageUrl) {
            draft.error = "Заповніть колекцію, код (мін. 2 символи), назву та URL фото.";
            rerenderIfMounted();
            return;
          }
          draft.busy = true;
          rerenderIfMounted();
          try {
            const res = await api.createStudioLookbook({
              collection_id: collectionId,
              code,
              title,
              subtitle: draft.subtitle.trim(),
              image_url: imageUrl,
              sort_order: Number(draft.sort_order || 0),
              is_active: Boolean(draft.is_active),
              product_ids: draft.product_ids.map(Number),
            });
            st.newLook = createInitialLookbookDraft();
            st.showCreateLookbook = false;
            showToast(res?.message || `Образ «${title}» створено`);
            await syncStorefrontAfterStudioChange();
          } catch (err) {
            draft.busy = false;
            draft.error = err.message || "Помилка створення образу";
            rerenderIfMounted();
          }
        },
      },
    },
    [
      el("div", { className: "section-block__head" }, [
        el("h4", { className: "section-block__title", text: "Новий образ Lookbook" }),
      ]),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Колекція *" }),
          colSelect,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Код образу *" }),
          codeInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Назва *" }),
          titleInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Порядок (sort_order)" }),
          sortInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Підзаголовок" }),
          subtitleInput,
        ]),
        el("div", { className: "studio-upload-box form-full" }, uploadChildren),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "URL зображення (/static/... або https://) *" }),
          imageUrlInput,
        ]),
        el("label", { className: "studio-check-chip form-full" }, [
          activeCheckbox,
          el("span", { text: "Активний на вітрині" }),
        ]),
        el("div", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Моделі в образі (M:N)" }),
          productCheckboxes,
        ]),
        draft.error ? el("div", { className: "bank-error form-full", text: draft.error }) : null,
        submitBtn,
      ]),
    ],
  );
}

function buildStudioLookbookCard(lb) {
  const isEditing = Number(st.editingLookbookId) === Number(lb.id);
  const linkedCount = Array.isArray(lb.product_ids) ? lb.product_ids.length : 0;

  const img = el("img", {
    className: "studio-thumb__img studio-thumb__img--cover",
    attrs: {
      src: lb.image_url,
      alt: lb.title || lb.code,
      loading: "lazy",
      decoding: "async",
    },
  });
  img.addEventListener("error", () => {
    img.style.display = "none";
  });

  const toggleBtn = el("button", {
    className: lb.is_active ? "btn btn--subtle btn--sm" : "btn btn--outline btn--sm",
    text: lb.is_active ? "Приховати" : "Активувати",
    attrs: { type: "button" },
    on: {
      click: async () => {
        toggleBtn.disabled = true;
        try {
          const res = await api.updateStudioLookbook(lb.id, {
            is_active: !lb.is_active,
          });
          showToast(res?.message || `Статус образу «${lb.title}» оновлено`);
          await syncStorefrontAfterStudioChange();
        } catch (err) {
          showToast(err.message, { type: "error" });
          toggleBtn.disabled = false;
        }
      },
    },
  });

  const editBtn = el("button", {
    className: isEditing ? "btn btn--outline btn--sm" : "btn btn--subtle btn--sm",
    text: isEditing ? "Сховати правку" : "Редагувати",
    attrs: { type: "button" },
    on: {
      click: () => {
        st.editingLookbookId = isEditing ? null : lb.id;
        rerenderIfMounted();
      },
    },
  });

  const cardChildren = [
    el("div", { className: "studio-card__top" }, [
      el("div", { className: "studio-thumb" }, [img]),
      el("div", { className: "studio-card__main" }, [
        el("div", { className: "studio-card__head" }, [
          el("div", {}, [
            el("div", {
              className: "studio-card__title",
              text: `${lb.code} · ${lb.title}`,
            }),
            el("div", {
              className: "inline-note tabular",
              text: [
                lb.collection_code || lb.collection_title,
                `#${lb.sort_order}`,
                `${linkedCount} мод.`,
              ]
                .filter(Boolean)
                .join(" · "),
            }),
          ]),
          el("span", {
            className: lb.is_active
              ? "pim-badge pim-badge--published"
              : "pim-badge pim-badge--archived",
            text: lb.is_active ? "Активний" : "Приховано",
          }),
        ]),
        lb.subtitle
          ? el("div", { className: "studio-card__subtitle", text: lb.subtitle })
          : null,
      ]),
    ]),
    el("div", { className: "order-actions" }, [editBtn, toggleBtn]),
  ];

  if (isEditing) {
    cardChildren.push(buildInlineEditLookbookForm(lb));
  }

  return el("article", { className: "studio-card" }, cardChildren);
}

function buildInlineEditLookbookForm(lb) {
  const collections = state.studio.collections || [];
  const products = state.studio.products || [];
  const selectedIds = new Set((lb.product_ids || []).map(Number));

  const colSelect = el(
    "select",
    { className: "select" },
    collections.map((c) =>
      el("option", {
        text: `${c.code} · ${c.title}`,
        attrs: {
          value: c.id,
          selected: Number(lb.collection_id) === Number(c.id),
        },
      }),
    ),
  );
  const codeInput = el("input", {
    className: "input",
    attrs: { type: "text", value: lb.code || "", required: true },
  });
  const titleInput = el("input", {
    className: "input",
    attrs: { type: "text", value: lb.title || "", required: true },
  });
  const subtitleInput = el("input", {
    className: "input",
    attrs: { type: "text", value: lb.subtitle || "" },
  });
  const sortInput = el("input", {
    className: "input tabular",
    attrs: { type: "number", min: 0, max: 9999, value: lb.sort_order ?? 0 },
  });
  const imgUrlInput = el("input", {
    className: "input",
    attrs: { type: "text", value: lb.image_url || "", required: true },
  });

  const prodChecks = el(
    "div",
    { className: "studio-checkbox-grid studio-checkbox-grid--scroll" },
    products.map((p) => {
      const pid = Number(p.id);
      const cb = el("input", {
        attrs: { type: "checkbox", checked: selectedIds.has(pid) },
        on: {
          change: () => {
            if (cb.checked) selectedIds.add(pid);
            else selectedIds.delete(pid);
          },
        },
      });
      return el("label", { className: "studio-check-chip" }, [
        cb,
        el("span", { text: p.name }),
      ]);
    }),
  );

  const saveBtn = el("button", {
    className: "btn btn--primary btn--sm",
    text: "Зберегти образ",
    attrs: { type: "submit" },
  });

  return el(
    "form",
    {
      className: "studio-inline-form",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          const code = codeInput.value.trim();
          const title = titleInput.value.trim();
          const imageUrl = imgUrlInput.value.trim();
          if (code.length < 2 || !title || !imageUrl) {
            showToast("Перевірте код, назву та URL зображення", { type: "error" });
            return;
          }
          saveBtn.disabled = true;
          try {
            const res = await api.updateStudioLookbook(lb.id, {
              collection_id: Number(colSelect.value),
              code,
              title,
              subtitle: subtitleInput.value.trim(),
              image_url: imageUrl,
              sort_order: Number(sortInput.value || 0),
              product_ids: Array.from(selectedIds),
            });
            st.editingLookbookId = null;
            showToast(res?.message || `Образ «${title}» оновлено`);
            await syncStorefrontAfterStudioChange();
          } catch (err) {
            showToast(err.message || "Помилка оновлення образу", { type: "error" });
            saveBtn.disabled = false;
          }
        },
      },
    },
    [
      el("span", { className: "micro-label", text: `Редагування «${lb.title}»` }),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Колекція" }),
          colSelect,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Код" }),
          codeInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Назва" }),
          titleInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Порядок" }),
          sortInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Підзаголовок" }),
          subtitleInput,
        ]),
        el("label", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "URL зображення" }),
          imgUrlInput,
        ]),
        el("div", { className: "field form-full" }, [
          el("span", { className: "field__label", text: "Моделі в образі (M:N)" }),
          prodChecks,
        ]),
      ]),
      el("div", { className: "order-actions" }, [
        saveBtn,
        el("button", {
          className: "btn btn--subtle btn--sm",
          text: "Скасувати",
          attrs: { type: "button" },
          on: {
            click: () => {
              st.editingLookbookId = null;
              rerenderIfMounted();
            },
          },
        }),
      ]),
    ],
  );
}
