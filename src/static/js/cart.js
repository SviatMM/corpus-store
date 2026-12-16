/**
 * CORPUS TERRAE · Shopping Bag Drawer (Guest + Authenticated Additive Sync)
 * Clean slide-over bag: cutout thumbnails, in-flight qty locks, pickup notice,
 * promo preview, and single CTA launching Checkout 2.0.
 */

import { api } from "./api.js?v=20261215a";
import {
  clearGuestCart,
  el,
  ensureDefaultPickupLocation,
  findProductById,
  formatUAH,
  getAllCatalogVariants,
  persistFulfillment,
  persistPromoInput,
  readGuestCart,
  resolveProductImage,
  showToast,
  state,
  writeGuestCart,
} from "./state.js?v=20261215a";

const FREE_DELIVERY_THRESHOLD = 4000;
const BASE_DELIVERY_FEE = 120;

let actions = null;
const inFlightVariants = new Set();

export function initCart(appActions) {
  actions = appActions;
}

export function getCartItemCount() {
  return (state.cart.items || []).reduce((sum, item) => sum + Number(item.quantity || 0), 0);
}

function resolveVariantStockForMode(variant, mode, pickupLocationId) {
  if (!variant) return 0;
  if (mode === "pickup" && pickupLocationId && Array.isArray(variant.locations)) {
    const loc = variant.locations.find((l) => Number(l.location_id) === Number(pickupLocationId));
    if (loc) return Number(loc.available_qty ?? 0);
  }
  if (mode === "delivery" && variant.warehouse_available_qty !== undefined) {
    return Number(variant.warehouse_available_qty ?? 0);
  }
  return Number(variant.total_available_qty ?? 0);
}

function buildGuestCartSnapshot(promoValidation = null) {
  const stored = readGuestCart();
  const catalogEntries = getAllCatalogVariants();
  const byVarId = new Map(catalogEntries.map((entry) => [entry.variant.id, entry]));

  const mode = state.cart.fulfillment_type === "pickup" ? "pickup" : "delivery";
  const pickupId = mode === "pickup" ? ensureDefaultPickupLocation() : null;

  const items = [];
  let subtotal = 0;

  for (const row of stored) {
    const found = byVarId.get(Number(row.variant_id));
    if (!found) continue;
    const qty = Math.max(1, Number(row.quantity || 1));
    const unitPrice = Number(found.variant.price || 0);
    const lineTotal = unitPrice * qty;
    subtotal += lineTotal;
    items.push({
      variant_id: found.variant.id,
      product_id: found.product.id,
      product_name: found.product.name,
      sku: found.variant.sku,
      size: found.variant.size,
      color: found.variant.color,
      unit_price: unitPrice,
      quantity: qty,
      line_total: lineTotal,
      available_qty: resolveVariantStockForMode(found.variant, mode, pickupId),
      primary_image: resolveProductImage(found.product),
    });
  }

  const promoCode = (state.promoInput || "").trim().toUpperCase();
  let discount = 0;
  let activePromo = null;
  let promoError = null;

  if (promoCode && items.length > 0 && promoValidation) {
    if (promoValidation.valid) {
      discount = Number(promoValidation.discount_amount || 0);
      activePromo = promoValidation.code || promoCode;
      promoError = null;
    } else {
      discount = 0;
      activePromo = null;
      promoError = promoValidation.error || `Промокод «${promoCode}» недійсний`;
    }
  }

  const afterDiscount = Math.max(0, subtotal - discount);
  const deliveryCost =
    items.length === 0 || mode === "pickup" || afterDiscount >= FREE_DELIVERY_THRESHOLD
      ? 0
      : BASE_DELIVERY_FEE;

  return {
    items,
    subtotal,
    discount_amount: discount,
    delivery_cost: deliveryCost,
    total: afterDiscount + deliveryCost,
    fulfillment_type: mode,
    pickup_location_id: pickupId,
    promo_code: activePromo,
    promo_error: promoError,
  };
}

/**
 * Additive merge of guest cart into authenticated server cart (mode: "add").
 * Keeps failed items reported clearly instead of silently dropping them.
 */
export async function syncGuestCartToServer() {
  if (!state.accessToken) return { failed: [] };
  const guestItems = readGuestCart();
  if (!guestItems.length) return { failed: [] };

  const failedItems = [];
  const failedReasons = [];

  for (const item of guestItems) {
    try {
      await api.upsertCartItem({
        variant_id: Number(item.variant_id),
        quantity: Math.max(1, Number(item.quantity || 1)),
        mode: "add",
      });
    } catch (err) {
      failedItems.push(item);
      failedReasons.push(err?.message || `SKU #${item.variant_id}`);
    }
  }

  if (failedItems.length) {
    writeGuestCart(failedItems);
    showToast(
      `Частину позицій не вдалося перенести до кошика (${failedItems.length}): ${failedReasons[0]}`,
      { type: "error", duration: 5200 },
    );
  } else {
    clearGuestCart();
  }

  return { failed: failedItems };
}

export async function refreshCart({ fromUserPromoAction = false } = {}) {
  if (!state.accessToken) {
    const baseSnapshot = buildGuestCartSnapshot(null);
    const promoCode = (state.promoInput || "").trim().toUpperCase();
    let promoValidation = null;

    if (promoCode && baseSnapshot.items.length > 0) {
      try {
        promoValidation = await api.validatePromo(promoCode, baseSnapshot.subtotal);
      } catch (err) {
        promoValidation = {
          valid: false,
          code: promoCode,
          discount_amount: 0,
          error: err?.message || `Промокод «${promoCode}» недійсний`,
        };
      }
    }

    state.cart = buildGuestCartSnapshot(promoValidation);
    renderCartDrawer();
    actions?.updateHeaderUI();

    if (fromUserPromoAction && promoCode) {
      if (state.cart.promo_error) {
        showToast(state.cart.promo_error, { type: "error" });
      } else if (state.cart.promo_code) {
        showToast(
          `Промокод ${state.cart.promo_code}: −${formatUAH(state.cart.discount_amount)}`,
        );
      }
    }
    return;
  }

  const mode = state.cart.fulfillment_type === "pickup" ? "pickup" : "delivery";
  const pickupId = mode === "pickup" ? ensureDefaultPickupLocation() : null;

  try {
    const data = await api.getCart({
      promoCode: state.promoInput,
      fulfillmentType: mode,
      pickupLocationId: pickupId,
    });
    state.cart = {
      items: data.items || [],
      subtotal: Number(data.subtotal || 0),
      discount_amount: Number(data.discount_amount || 0),
      delivery_cost: Number(data.delivery_cost || 0),
      total: Number(data.total || 0),
      fulfillment_type: data.fulfillment_type || mode,
      pickup_location_id: data.pickup_location_id || pickupId,
      promo_code: data.promo_code || null,
      promo_error: data.promo_error || null,
    };
    if (fromUserPromoAction && state.promoInput) {
      if (state.cart.promo_error) {
        showToast(state.cart.promo_error, { type: "error" });
      } else if (state.cart.promo_code) {
        showToast(
          `Промокод ${state.cart.promo_code}: −${formatUAH(state.cart.discount_amount)}`,
        );
      }
    }
  } catch (err) {
    if (err.status !== 401) {
      showToast(err.message, { type: "error" });
    }
  }
  renderCartDrawer();
  actions?.updateHeaderUI();
}

export async function updateCartItemQuantity(variantId, nextQty) {
  const key = Number(variantId);
  if (inFlightVariants.has(key)) return false;

  if (!state.accessToken) {
    const list = readGuestCart();
    const idx = list.findIndex((x) => Number(x.variant_id) === key);
    if (nextQty <= 0) {
      if (idx >= 0) list.splice(idx, 1);
    } else {
      const found = getAllCatalogVariants().find((e) => e.variant.id === key);
      const maxStock = found
        ? resolveVariantStockForMode(
            found.variant,
            state.cart.fulfillment_type,
            state.cart.pickup_location_id,
          )
        : 0;
      if (maxStock <= 0) {
        showToast("Цього розміру наразі немає в наявності", { type: "error" });
        return false;
      }
      if (nextQty > maxStock) {
        showToast(`Доступно лише ${maxStock} шт.`, { type: "error" });
        return false;
      }
      if (idx >= 0) {
        list[idx].quantity = nextQty;
      } else {
        list.push({ variant_id: key, quantity: nextQty });
      }
    }
    writeGuestCart(list);
    await refreshCart();
    return true;
  }

  inFlightVariants.add(key);
  renderCartDrawer();

  try {
    if (nextQty <= 0) {
      await api.deleteCartItem(key);
    } else {
      await api.upsertCartItem({
        variant_id: key,
        quantity: nextQty,
        mode: "set",
      });
    }
    inFlightVariants.delete(key);
    await refreshCart();
    return true;
  } catch (err) {
    inFlightVariants.delete(key);
    renderCartDrawer();
    showToast(err.message, { type: "error" });
    return false;
  }
}

function buildCartItemRow(item) {
  const product = findProductById(item.product_id);
  const imgSrc =
    typeof item.primary_image === "string" && item.primary_image.startsWith("/static/")
      ? item.primary_image
      : resolveProductImage(product);
  const available = Number(item.available_qty ?? 0);
  const overLimit = Number(item.quantity) > available;
  const isBusy = inFlightVariants.has(Number(item.variant_id));

  const qtyControl = el("div", { className: "qty-stepper" }, [
    el("button", {
      className: "qty-stepper__btn",
      text: "−",
      attrs: {
        type: "button",
        "aria-label": "Зменшити кількість",
        disabled: isBusy,
      },
      on: { click: () => updateCartItemQuantity(item.variant_id, Number(item.quantity) - 1) },
    }),
    el("span", { className: "qty-stepper__val tabular", text: item.quantity }),
    el("button", {
      className: "qty-stepper__btn",
      text: "+",
      attrs: {
        type: "button",
        "aria-label": "Збільшити кількість",
        disabled: isBusy || Number(item.quantity) >= available,
      },
      on: { click: () => updateCartItemQuantity(item.variant_id, Number(item.quantity) + 1) },
    }),
  ]);

  return el("div", { className: isBusy ? "cart-item is-busy" : "cart-item" }, [
    el("div", { className: "cart-item__thumb cart-item__thumb--cutout" }, [
      el("img", {
        attrs: { src: imgSrc, alt: item.product_name, loading: "lazy", decoding: "async" },
      }),
    ]),
    el("div", { className: "cart-item__info" }, [
      el("div", { className: "cart-item__top" }, [
        el("button", {
          className: "cart-item__name",
          text: item.product_name,
          attrs: { type: "button" },
          on: {
            click: () => {
              if (product) actions.openProductModal(product.id, item.variant_id);
            },
          },
        }),
        el("button", {
          className: "cart-item__remove",
          text: "×",
          attrs: {
            type: "button",
            "aria-label": "Видалити з кошика",
            disabled: isBusy,
          },
          on: { click: () => updateCartItemQuantity(item.variant_id, 0) },
        }),
      ]),
      el("div", {
        className: "cart-item__meta",
        text: `${item.size} · ${item.color}`,
      }),
      overLimit
        ? el("div", {
            className: "cart-item__warn",
            text: available <= 0 ? "Немає в наявності в обраній локації" : `Доступно лише ${available} шт.`,
          })
        : null,
      el("div", { className: "cart-item__bottom" }, [
        qtyControl,
        el("span", {
          className: "cart-item__price tabular",
          text: formatUAH(item.line_total),
        }),
      ]),
    ]),
  ]);
}

function buildShippingProgressBar(subtotal, discount) {
  if (state.cart.fulfillment_type === "pickup") return null;
  const effectiveAmount = Math.max(0, Number(subtotal || 0) - Number(discount || 0));
  const isFree = effectiveAmount >= FREE_DELIVERY_THRESHOLD;
  const pct = Math.min(100, Math.round((effectiveAmount / FREE_DELIVERY_THRESHOLD) * 100));
  const remaining = Math.max(0, Math.ceil(FREE_DELIVERY_THRESHOLD - effectiveAmount));
  const formattedRem = remaining.toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ");

  const fill = el("div", {
    className: isFree ? "shipping-progress__fill is-free" : "shipping-progress__fill",
  });
  fill.style.width = `${pct}%`;

  return el("div", { className: isFree ? "shipping-progress is-free" : "shipping-progress" }, [
    el("div", { className: "shipping-progress__head" }, [
      el("span", {
        text: isFree
          ? "Безкоштовну доставку активовано · 0 ₴"
          : `Ще ${formattedRem} ₴ до безкоштовної доставки`,
      }),
      el("span", {
        className: "shipping-progress__pct tabular",
        text: `${pct}%`,
      }),
    ]),
    el("div", {
      className: "shipping-progress__track",
      attrs: {
        role: "progressbar",
        "aria-valuenow": String(pct),
        "aria-valuemin": "0",
        "aria-valuemax": "100",
        "aria-label": "Прогрес до безкоштовної доставки",
      },
    }, [fill]),
  ]);
}

function buildPickupNotice() {
  if (state.cart.fulfillment_type !== "pickup") return null;
  const store = state.locations.find(
    (l) => Number(l.id) === Number(state.cart.pickup_location_id),
  );
  const storeLabel = store ? `${store.name} (${store.city}, ${store.address})` : "Обраний простір CORPUS TERRAE";

  return el("div", { className: "fulfillment-panel" }, [
    el("div", { className: "fulfillment-panel__row" }, [
      el("span", { className: "micro-label", text: "Самовивіз · 0 UAH" }),
      el("button", {
        className: "text-link",
        text: "Змінити на доставку",
        attrs: { type: "button" },
        on: {
          click: async () => {
            persistFulfillment("delivery", state.cart.pickup_location_id);
            await refreshCart();
          },
        },
      }),
    ]),
    el("div", { className: "stock-matrix__name", text: storeLabel }),
  ]);
}

export function renderCartDrawer() {
  const titleEl = document.getElementById("cart-drawer-title");
  const body = document.getElementById("cart-drawer-body");
  const footer = document.getElementById("cart-drawer-footer");
  if (!body || !footer) return;

  const count = getCartItemCount();
  if (titleEl) titleEl.textContent = `Кошик (${count})`;

  const items = state.cart.items || [];
  if (!items.length) {
    body.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Кошик порожній." }),
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "Перейти до каталогу",
          attrs: { type: "button" },
          on: {
            click: () => {
              actions.closeAllOverlays();
              document.getElementById("catalog")?.scrollIntoView({ behavior: "smooth" });
            },
          },
        }),
      ]),
    );
    footer.replaceChildren();
    return;
  }

  const promoInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Промокод",
      value: state.promoInput || "",
    },
    on: {
      input: (evt) => {
        state.promoInput = evt.target.value.trim().toUpperCase();
      },
      keydown: (evt) => {
        if (evt.key === "Enter") {
          evt.preventDefault();
          applyPromo();
        }
      },
    },
  });

  const applyPromo = async () => {
    persistPromoInput(promoInput.value);
    await refreshCart({ fromUserPromoAction: true });
  };

  const promoHint = !state.cart.promo_code
    ? el("div", { className: "promo-hint" }, [
        el("span", {}, [
          "Промокод для першого замовлення від 2 000 ₴: ",
          el("span", { className: "promo-hint__code", text: "CORPUS10" }),
          " (−10%)",
        ]),
        el("button", {
          className: "text-link",
          text: "Застосувати",
          attrs: { type: "button" },
          on: {
            click: async () => {
              promoInput.value = "CORPUS10";
              persistPromoInput("CORPUS10");
              await refreshCart({ fromUserPromoAction: true });
            },
          },
        }),
      ])
    : null;

  const promoBlock = el("div", { className: "section-block" }, [
    el("div", { className: "promo-row" }, [
      promoInput,
      el("button", {
        className: "btn btn--outline btn--sm",
        text: "Застосувати",
        attrs: { type: "button" },
        on: { click: applyPromo },
      }),
    ]),
    state.cart.promo_error
      ? el("div", { className: "inline-error", text: state.cart.promo_error })
      : state.cart.promo_code
        ? el("div", {
            className: "inline-success",
            text: `Промокод ${state.cart.promo_code}: −${formatUAH(state.cart.discount_amount)}`,
          })
        : null,
    promoHint,
  ]);

  const subtotal = Number(state.cart.subtotal || 0);
  const discount = Number(state.cart.discount_amount || 0);
  const shippingProgress = buildShippingProgressBar(subtotal, discount);
  const pickupNotice = buildPickupNotice();
  const itemsWrap = el(
    "div",
    { className: "cart-items-list" },
    items.map((item) => buildCartItemRow(item)),
  );

  body.replaceChildren(
    ...[shippingProgress, pickupNotice, itemsWrap, promoBlock].filter(Boolean),
  );

  const deliveryCost = Number(state.cart.delivery_cost || 0);
  const total = Number(state.cart.total || Math.max(0, subtotal - discount) + deliveryCost);
  const isPickup = state.cart.fulfillment_type === "pickup";

  const deliveryLabel = isPickup
    ? "0 UAH · Самовивіз"
    : deliveryCost === 0
      ? "Безкоштовно"
      : `${formatUAH(deliveryCost)} · 0 від 4 000`;

  const totals = el("div", { className: "totals-stack" }, [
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
      el("span", { className: "tabular", text: deliveryLabel }),
    ]),
    el("div", { className: "totals-row totals-row--grand" }, [
      el("span", { text: "Разом" }),
      el("span", { className: "tabular", text: formatUAH(total) }),
    ]),
  ]);

  const proceedBtn = el("button", {
    className: "btn btn--primary btn--full",
    text: "Оформити замовлення",
    attrs: { type: "button" },
    on: {
      click: () => actions.openCheckout(),
    },
  });

  footer.replaceChildren(totals, proceedBtn);
}
