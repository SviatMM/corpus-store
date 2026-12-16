/**
 * CORPUS TERRAE · Role-Aware Account, Orders & Saved Addresses Drawer
 * Tabs by role:
 *   - customer:     ЗАМОВЛЕННЯ | ПРОФІЛЬ
 *   - manager:      ЗАМОВЛЕННЯ | ПРОФІЛЬ | ПАНЕЛЬ МАГАЗИНУ
 *   - merchandiser: ПРОФІЛЬ | СТУДІЯ КАТАЛОГУ (NO POS/Orders/Supply/Users)
 *   - admin:        ЗАМОВЛЕННЯ | ПРОФІЛЬ | АДМІН-ПАНЕЛЬ (incl. Студія каталогу)
 * 100% XSS-safe DOM rendering via el() & textContent.
 */

import { loadAdminTabData, renderStaffPanel } from "./admin.js?v=20261215a";
import { api } from "./api.js?v=20261215a";
import { createIcon } from "./icons.js?v=20261215a";
import { syncGuestCartToServer } from "./cart.js?v=20261215a";
import {
  clearAuthSession,
  composeFullName,
  el,
  formatCarrierLabel,
  formatDateTime,
  formatOrderStatus,
  formatPaymentProvider,
  formatPaymentStatus,
  formatUAH,
  formatUaPhoneDisplay,
  getBankPublicUrl,
  getCrmPublicUrl,
  isAdminUser,
  isManagerUser,
  isMerchandiserUser,
  isSafeHttpUrl,
  isStaffUser,
  isValidUaPhone,
  normalizeUaPhoneE164,
  ORDER_STATUS_META,
  registerAuthResetListener,
  resolveProductImage,
  saveAuthSession,
  showToast,
  splitUserName,
  state,
} from "./state.js?v=20261215a";
import { loadStudioOverview, renderStudioPanel } from "./studio.js?v=20261215a";

let actions = null;
let confirmCancelOrderId = null;
let confirmCancelTimer = null;
let reservationTimer = null;
let editProfileOpen = false;
let changePasswordOpen = false;

const trackModalState = {
  orderId: "",
  contact: "",
  loading: false,
  error: "",
  result: null,
};

export function stopReservationCountdown() {
  if (reservationTimer !== null) {
    window.clearInterval(reservationTimer);
    reservationTimer = null;
  }
}

registerAuthResetListener(() => {
  stopReservationCountdown();
  editProfileOpen = false;
  changePasswordOpen = false;
});

function formatRemainingMMSS(msRemaining) {
  const totalSec = Math.max(0, Math.floor(msRemaining / 1000));
  const mins = String(Math.floor(totalSec / 60)).padStart(2, "0");
  const secs = String(totalSec % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

function tickReservationCountdowns() {
  const body = document.getElementById("account-drawer-body");
  if (!body || state.activeOverlay !== "account" || state.activeAccountTab !== "orders") {
    stopReservationCountdown();
    return;
  }
  const nodes = body.querySelectorAll("[data-reserved-until]");
  if (!nodes.length) {
    stopReservationCountdown();
    return;
  }
  let anyActive = false;
  const now = Date.now();
  nodes.forEach((node) => {
    const deadlineMs = Date.parse(node.dataset.reservedUntil || "");
    if (Number.isNaN(deadlineMs)) return;
    const diff = deadlineMs - now;
    if (diff > 0) {
      node.textContent = `⏳ Резерв: ${formatRemainingMMSS(diff)}`;
      node.classList.remove("reserve-countdown--expired");
      anyActive = true;
    } else {
      node.textContent = "⏳ Резерв вичерпано";
      node.classList.add("reserve-countdown--expired");
    }
  });
  if (!anyActive) {
    stopReservationCountdown();
  }
}

function startReservationCountdownIfNeeded() {
  stopReservationCountdown();
  const body = document.getElementById("account-drawer-body");
  if (!body) return;
  const nodes = body.querySelectorAll("[data-reserved-until]");
  if (!nodes.length) return;
  tickReservationCountdowns();
  const hasActive = Array.from(nodes).some(
    (n) => !n.classList.contains("reserve-countdown--expired"),
  );
  if (hasActive) {
    reservationTimer = window.setInterval(tickReservationCountdowns, 1000);
  }
}

// Preserved across Login <-> Register tab switches
const authDraft = {
  email: "",
  lastName: "",
  firstName: "",
  middleName: "",
  phone: "",
  error: "",
};

export function initAccount(appActions) {
  actions = appActions;
  document.querySelectorAll("[data-account-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetTab = btn.dataset.accountTab;
      if (targetTab === "staff" && !isStaffUser()) return;
      if (targetTab === "studio" && !isMerchandiserUser()) return;
      if (
        (targetTab === "orders" || targetTab === "wishlist" || targetTab === "support") &&
        isMerchandiserUser()
      ) {
        return;
      }
      state.activeAccountTab = targetTab;
      renderAccountDrawer();
      if (targetTab === "orders" && state.accessToken) {
        actions.refreshAll({ orders: true });
      } else if (targetTab === "wishlist" && state.accessToken) {
        actions.refreshAll({ wishlist: true });
      } else if (targetTab === "support" && state.accessToken) {
        actions.refreshAll({ orders: true });
        actions.refreshSupport();
      } else if (targetTab === "profile" && state.accessToken) {
        actions.refreshAll({ addresses: true });
      } else if (targetTab === "staff" && isStaffUser()) {
        loadAdminTabData(state.activeAdminTab);
      } else if (targetTab === "studio" && isMerchandiserUser()) {
        loadStudioOverview();
      }
    });
  });
}

export function renderAccountDrawer() {
  stopReservationCountdown();

  const drawer = document.getElementById("account-drawer");
  const titleEl = document.getElementById("account-drawer-title");
  const ordersTabBtn = document.getElementById("tab-account-orders");
  const wishlistTabBtn = document.getElementById("tab-account-wishlist");
  const supportTabBtn = document.getElementById("tab-account-support");
  const staffTabBtn = document.getElementById("tab-account-staff");
  const studioTabBtn = document.getElementById("tab-account-studio");
  const staff = isStaffUser();
  const merch = isMerchandiserUser();

  if (merch) {
    if (state.activeAccountTab !== "profile" && state.activeAccountTab !== "studio") {
      state.activeAccountTab = "studio";
    }
  } else {
    if (state.activeAccountTab === "studio") {
      if (isAdminUser()) {
        state.activeAccountTab = "staff";
        state.activeAdminTab = "studio";
      } else {
        state.activeAccountTab = state.accessToken ? "orders" : "profile";
      }
    }
    if (!staff && state.activeAccountTab === "staff") {
      state.activeAccountTab = state.accessToken ? "orders" : "profile";
    }
  }

  if (ordersTabBtn) {
    ordersTabBtn.hidden = merch;
  }

  if (wishlistTabBtn) {
    wishlistTabBtn.hidden = merch;
    const wCount = state.wishlistIds ? state.wishlistIds.size : 0;
    wishlistTabBtn.textContent = wCount > 0 ? `Вибране (${wCount})` : "Вибране";
  }

  if (supportTabBtn) {
    supportTabBtn.hidden = merch;
  }

  if (staffTabBtn) {
    staffTabBtn.hidden = !staff;
    staffTabBtn.textContent = isAdminUser() ? "Адмін-панель" : "Панель магазину";
  }

  if (studioTabBtn) {
    studioTabBtn.hidden = !merch;
    studioTabBtn.textContent = "Студія каталогу";
  }

  const isWideBackoffice =
    (staff && state.activeAccountTab === "staff") ||
    (merch && state.activeAccountTab === "studio");

  if (drawer) {
    drawer.classList.toggle("drawer--staff", isWideBackoffice);
  }

  if (titleEl) {
    if (staff && state.activeAccountTab === "staff") {
      titleEl.textContent = isAdminUser() ? "Адмін-панель" : "Панель магазину";
    } else if (merch && state.activeAccountTab === "studio") {
      titleEl.textContent = "Студія каталогу";
    } else {
      titleEl.textContent = "Особистий кабінет";
    }
  }

  document.querySelectorAll("[data-account-tab]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.accountTab === state.activeAccountTab);
  });

  const body = document.getElementById("account-drawer-body");
  if (!body) return;

  if (state.activeAccountTab === "orders" && !merch) {
    renderOrdersTab(body);
  } else if (state.activeAccountTab === "wishlist" && !merch) {
    renderWishlistTab(body);
  } else if (state.activeAccountTab === "support" && !merch) {
    renderSupportTab(body);
  } else if (state.activeAccountTab === "staff" && staff) {
    renderStaffPanel(body);
  } else if (state.activeAccountTab === "studio" && merch) {
    renderStudioPanel(body, { standalone: true });
  } else {
    renderProfileTab(body);
  }
}

/* ==========================================================================
   TAB 1 · ЗАМОВЛЕННЯ (PSP, ПРРО-чеки, ТТН / Код самовивозу, 2-крокове повернення)
   ========================================================================== */

function renderOrdersTab(container) {
  if (!state.accessToken) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Увійдіть у профіль, щоб переглянути історію замовлень." }),
        el("button", {
          className: "btn btn--primary btn--sm",
          text: "Перейти до входу",
          attrs: { type: "button" },
          on: {
            click: () => {
              state.activeAccountTab = "profile";
              renderAccountDrawer();
            },
          },
        }),
      ]),
    );
    return;
  }

  if (!state.orders.length) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Замовлень ще немає." }),
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "До каталогу",
          attrs: { type: "button" },
          on: {
            click: () => {
              actions.closeAllOverlays();
              actions.selectCategory("Усі", true);
            },
          },
        }),
      ]),
    );
    return;
  }

  const cards = state.orders.map((order) => buildOrderCard(order));
  container.replaceChildren(...cards);
  startReservationCountdownIfNeeded();
}

const ORDER_PROGRESS_STEPS = [
  { key: "pending", label: "Створено" },
  { key: "paid", label: "Оплачено" },
  { key: "packing", label: "Пакування" },
  { key: "shipped", label: "Відправлено" },
  { key: "delivered", label: "Доставлено" },
];

const TERMINAL_STATUS_LABELS = {
  cancelled: "Скасовано",
  refunded: "Кошти повернено",
  expired: "Резерв прострочено",
};

function buildOrderProgressStepper(order) {
  const status = order.status;
  if (TERMINAL_STATUS_LABELS[status]) {
    const terminalCls =
      status === "refunded"
        ? "order-stepper__terminal order-stepper__terminal--refunded"
        : "order-stepper__terminal";
    return el("div", { className: "order-stepper order-stepper--terminated" }, [
      el("span", { className: "order-stepper__node is-done", text: "Створено" }),
      el("span", { className: "order-stepper__arrow", text: "→" }),
      el("span", {
        className: terminalCls,
        text: TERMINAL_STATUS_LABELS[status],
      }),
    ]);
  }

  const stageIndexMap = {
    pending: 0,
    paid: 1,
    packing: 2,
    shipped: 3,
    delivered: 4,
  };
  const currentIdx = stageIndexMap[status] ?? 0;
  const isUnpaidCod =
    order.payment?.provider === "cod" && order.payment?.status !== "succeeded";

  const nodes = [];
  ORDER_PROGRESS_STEPS.forEach((step, idx) => {
    if (idx > 0) {
      nodes.push(
        el("span", {
          className:
            idx <= currentIdx
              ? "order-stepper__arrow is-done"
              : "order-stepper__arrow",
          text: "→",
          attrs: { "aria-hidden": "true" },
        }),
      );
    }
    const cls = ["order-stepper__node"];
    let label = step.label;
    if (step.key === "paid" && isUnpaidCod && currentIdx >= 2 && currentIdx < 4) {
      label = "Післяплата";
      cls.push("is-cod");
    } else if (status === "delivered" || idx < currentIdx) {
      cls.push("is-done");
    } else if (idx === currentIdx) {
      cls.push("is-current");
    }
    nodes.push(el("span", { className: cls.join(" "), text: label }));
  });

  return el(
    "div",
    {
      className: "order-stepper",
      attrs: { "aria-label": `Прогрес замовлення: ${formatOrderStatus(status)}` },
    },
    nodes,
  );
}

async function executeRepeatOrder(order, btn) {
  btn.disabled = true;
  try {
    const res = await api.repeatOrder(order.id);
    const addedCount = Number(res?.added_count || 0);
    const skipped = Array.isArray(res?.skipped) ? res.skipped : [];
    await actions.refreshAll({ cart: true });

    if (addedCount > 0) {
      const msg = skipped.length
        ? `Додано ${addedCount} поз. у кошик (пропущено: ${skipped.length})`
        : `Додано ${addedCount} поз. у кошик`;
      showToast(msg);
      await actions.openCart();
    } else {
      const reason = skipped[0]?.reason ? ` — ${skipped[0].reason}` : "";
      showToast(
        `Позиції замовлення №${order.id} недоступні (пропущено: ${skipped.length}${reason})`,
        { type: "error", duration: 5000 },
      );
    }
  } catch (err) {
    showToast(err.message || "Не вдалося повторити замовлення", { type: "error" });
  } finally {
    btn.disabled = false;
  }
}

async function executeOrderCancel(order, btn) {
  btn.disabled = true;
  window.clearTimeout(confirmCancelTimer);
  confirmCancelOrderId = null;
  try {
    const res = await api.cancelOrder(order.id);
    state.orders = res.orders || state.orders;
    await actions.refreshAll({ catalog: true, cart: true, dbStats: isAdminUser() });
    renderAccountDrawer();
    const localized = formatOrderStatus(res.order?.status || "cancelled");
    if (res.bank_refund && res.bank_refund.customer_balance_after !== undefined) {
      showToast(
        `Замовлення №${order.id} скасовано · Повернуто ${formatUAH(res.bank_refund.amount)} на CORPUS BANK (залишок ${formatUAH(res.bank_refund.customer_balance_after)})`,
      );
    } else {
      showToast(`Замовлення №${order.id} переведено у статус «${localized}»`);
    }
  } catch (err) {
    showToast(err.message, { type: "error" });
    btn.disabled = false;
  }
}

function buildOrderCard(order) {
  const statusInfo = ORDER_STATUS_META[order.status] || {
    label: formatOrderStatus(order.status),
    cls: "status-badge",
  };

  const headRightChildren = [
    el("span", { className: statusInfo.cls, text: statusInfo.label }),
  ];

  if (order.status === "pending" && order.reserved_until) {
    const deadlineMs = Date.parse(order.reserved_until);
    if (!Number.isNaN(deadlineMs) && deadlineMs > Date.now()) {
      headRightChildren.push(
        el("span", {
          className: "reserve-countdown tabular",
          text: `⏳ Резерв: ${formatRemainingMMSS(deadlineMs - Date.now())}`,
          dataset: { reservedUntil: order.reserved_until },
        }),
      );
    }
  }

  const head = el("div", { className: "order-card__head" }, [
    el("div", {}, [
      el("div", { className: "section-block__title", text: `Замовлення №${order.id}` }),
      el("div", { className: "inline-note", text: formatDateTime(order.created_at) }),
    ]),
    el("div", { className: "order-card__badges" }, headRightChildren),
  ]);

  const stepper = buildOrderProgressStepper(order);

  const lines = el(
    "div",
    { className: "order-lines" },
    (order.items || []).map((item) =>
      el("div", { className: "order-line" }, [
        el("span", {
          text: `${item.product_name} (${item.size_and_color}) × ${item.quantity}`,
        }),
        el("span", { className: "tabular", text: formatUAH(item.line_total) }),
      ]),
    ),
  );

  const metaRows = [];
  if (order.shipment) {
    const s = order.shipment;
    const isPickup = s.fulfillment_type === "pickup";
    metaRows.push(
      el("div", {}, [
        el("span", {
          text: isPickup
            ? `Самовивіз · ${s.source_location_name}`
            : `Доставка (${formatCarrierLabel(s.carrier)}) · ${s.source_location_name} → ${s.city_and_branch}`,
        }),
      ]),
    );
    if (s.tracking_number) {
      metaRows.push(
        el("div", {}, [
          isPickup ? "Код самовивозу: " : "ТТН відправлення: ",
          el("span", { className: "order-code tabular", text: s.tracking_number }),
        ]),
      );
    }
  }

  if (order.payment) {
    const p = order.payment;
    const methodLabel = formatPaymentProvider(p.provider);
    const statusLabel = formatPaymentStatus(p.status);
    const paymentChildren = [`${methodLabel} · статус: ${statusLabel}`];
    if (p.provider === "corpus_bank" && p.provider_payment_id) {
      paymentChildren.push(
        " · ",
        el("a", {
          className: "text-link",
          text: "Квитанція банку ↗",
          attrs: {
            href: `${getBankPublicUrl()}/pay/${encodeURIComponent(p.provider_payment_id)}`,
            target: "_blank",
            rel: "noopener noreferrer",
          },
        }),
      );
    }
    metaRows.push(el("div", {}, paymentChildren));
  }

  if (Array.isArray(order.receipts) && order.receipts.length) {
    for (const rcpt of order.receipts) {
      const typeLabel = rcpt.receipt_type === "return" ? "ПРРО Повернення" : "ПРРО Чек";
      const rcptChildren = [
        `${typeLabel}: `,
        el("span", { className: "order-code tabular", text: rcpt.fiscal_code }),
      ];
      if (isSafeHttpUrl(rcpt.qr_url)) {
        rcptChildren.push(
          " · ",
          el("a", {
            className: "text-link",
            text: "Чек ПРРО ↗",
            attrs: {
              href: rcpt.qr_url.trim(),
              target: "_blank",
              rel: "noopener noreferrer",
            },
          }),
        );
      }
      metaRows.push(el("div", {}, rcptChildren));
    }
  }

  const totalBar = el("div", { className: "totals-row totals-row--grand" }, [
    el("span", {
      text: order.promo_code ? `Разом (${order.promo_code})` : "Разом",
    }),
    el("span", { className: "tabular", text: formatUAH(order.total) }),
  ]);

  const cardChildren = [
    head,
    stepper,
    lines,
    el("div", { className: "order-meta-grid" }, metaRows),
    totalBar,
  ];

  const actionBtns = [];
  if (order.status === "pending" || order.status === "packing" || order.status === "paid") {
    if (order.status === "pending") {
      actionBtns.push(
        el("button", {
          className: "btn btn--primary btn--sm",
          text: "Перейти до оплати",
          attrs: { type: "button" },
          on: {
            click: () => {
              actions.openCheckout({ resumeOrder: order });
            },
          },
        }),
      );
    }

    if (order.status === "paid") {
      if (confirmCancelOrderId === order.id) {
        const confirmBtn = el("button", {
          className: "btn btn--danger btn--sm",
          text: "Підтвердити повернення?",
          attrs: { type: "button" },
          on: { click: () => executeOrderCancel(order, confirmBtn) },
        });
        const keepBtn = el("button", {
          className: "btn btn--subtle btn--sm",
          text: "Ні",
          attrs: { type: "button" },
          on: {
            click: () => {
              window.clearTimeout(confirmCancelTimer);
              confirmCancelOrderId = null;
              renderAccountDrawer();
            },
          },
        });
        actionBtns.push(confirmBtn, keepBtn);
      } else {
        actionBtns.push(
          el("button", {
            className: "btn btn--danger btn--sm",
            text: "Скасувати / Повернути",
            attrs: { type: "button" },
            on: {
              click: () => {
                confirmCancelOrderId = order.id;
                window.clearTimeout(confirmCancelTimer);
                confirmCancelTimer = window.setTimeout(() => {
                  confirmCancelOrderId = null;
                  if (state.activeOverlay === "account" && state.activeAccountTab === "orders") {
                    renderAccountDrawer();
                  }
                }, 6000);
                renderAccountDrawer();
              },
            },
          }),
        );
      }
    } else {
      const cancelBtn = el("button", {
        className: "btn btn--outline btn--sm",
        text: "Скасувати",
        attrs: { type: "button" },
        on: { click: () => executeOrderCancel(order, cancelBtn) },
      });
      actionBtns.push(cancelBtn);
    }
  }

  const repeatBtn = el("button", {
    className: "btn btn--subtle btn--sm",
    text: "Повторити замовлення",
    attrs: { type: "button" },
    on: { click: () => executeRepeatOrder(order, repeatBtn) },
  });
  actionBtns.push(repeatBtn);

  cardChildren.push(el("div", { className: "order-actions" }, actionBtns));

  return el("article", { className: "order-card" }, cardChildren);
}

/* ==========================================================================
   TAB 1B · ВИБРАНЕ (WISHLIST)
   ========================================================================== */

function renderWishlistTab(container) {
  if (!state.accessToken) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Увійдіть в акаунт, щоб зберігати та переглядати Вибране." }),
        el("button", {
          className: "btn btn--primary btn--sm",
          text: "Перейти до входу",
          attrs: { type: "button" },
          on: {
            click: () => {
              state.activeAccountTab = "profile";
              renderAccountDrawer();
            },
          },
        }),
      ]),
    );
    return;
  }

  const items = state.wishlistItems || [];
  if (!items.length) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("p", { text: "Список Вибраного наразі порожній." }),
        el("button", {
          className: "btn btn--outline btn--sm",
          text: "До каталогу",
          attrs: { type: "button" },
          on: {
            click: () => {
              actions.closeAllOverlays();
              actions.selectCategory("Усі", true);
            },
          },
        }),
      ]),
    );
    return;
  }

  const rows = items.map((product) => {
    const variants = product.variants || [];
    const prices = variants.map((v) => Number(v.price || 0)).filter((n) => n > 0);
    const minPrice = prices.length ? Math.min(...prices) : 0;
    const totalAvail = variants.reduce(
      (sum, v) => sum + Number(v.total_available_qty || 0),
      0,
    );

    const removeBtn = el(
      "button",
      {
        className: "btn btn--subtle btn--sm wishlist-remove-btn",
        attrs: { type: "button", "aria-label": `Прибрати ${product.name} з Вибраного` },
        on: {
          click: () => actions.toggleWishlist(product, removeBtn),
        },
      },
      [createIcon("heart-filled", 13), document.createTextNode(" Прибрати")],
    );

    return el("article", { className: "wishlist-card" }, [
      el(
        "div",
        {
          className: "cart-item__thumb cart-item__thumb--cutout wishlist-card__thumb",
          on: { click: () => actions.openProductModal(product.id) },
        },
        [
          el("img", {
            attrs: {
              src: resolveProductImage(product),
              alt: product.name,
              loading: "lazy",
              decoding: "async",
            },
          }),
        ],
      ),
      el("div", { className: "wishlist-card__body" }, [
        el("div", { className: "wishlist-card__top" }, [
          el("button", {
            className: "cart-item__name",
            text: product.name,
            attrs: { type: "button" },
            on: { click: () => actions.openProductModal(product.id) },
          }),
          el("span", {
            className: "cart-item__price tabular",
            text: formatUAH(minPrice),
          }),
        ]),
        el("div", {
          className: "inline-note",
          text: [
            product.category,
            totalAvail > 0 ? `В наявності: ${totalAvail} шт.` : "Немає в наявності",
          ]
            .filter(Boolean)
            .join(" · "),
        }),
        el("div", { className: "order-actions" }, [
          el("button", {
            className: "btn btn--outline btn--sm",
            text: "Швидкий перегляд",
            attrs: { type: "button" },
            on: { click: () => actions.openProductModal(product.id) },
          }),
          removeBtn,
        ]),
      ]),
    ]);
  });

  container.replaceChildren(el("div", { className: "wishlist-list" }, rows));
}

/* ==========================================================================
   TAB 2 · ПРОФІЛЬ (Auth, Role Shortcut, Saved Addresses with Delete / Default)
   ========================================================================== */

function renderProfileTab(container) {
  if (!state.accessToken || !state.user) {
    container.replaceChildren(buildAuthBlock());
    return;
  }

  const logoutBtn = el("button", {
    className: "btn btn--outline btn--sm",
    text: "Вийти",
    attrs: { type: "button" },
    on: {
      click: async () => {
        logoutBtn.disabled = true;
        try {
          await api.logout(state.refreshToken);
        } catch {
          // Proceed with local logout even if token already expired.
        }
        clearAuthSession({ manual: true });
        actions.updateHeaderUI();
        await actions.refreshAll({ cart: true });
        renderAccountDrawer();
        showToast("Сесію завершено");
      },
    },
  });

  const displayName =
    composeFullName(state.user.last_name, state.user.first_name, state.user.middle_name) ||
    state.user.full_name ||
    state.user.email;

  const roleSummary = isAdminUser()
    ? "Адміністратор"
    : isManagerUser()
      ? `Менеджер · ${state.user.location_name || state.user.location_code || "Магазин"}`
      : isMerchandiserUser()
        ? "Мерчандайзер · Студія каталогу"
        : state.user.customer_tier === "vip"
          ? "VIP-клієнт"
          : "Покупець";

  const userCardChildren = [
    el("div", { className: "user-card" }, [
      el("div", {}, [
        el("span", { className: "micro-label", text: roleSummary }),
        el("div", { className: "serif-heading", text: displayName }),
        el("div", {
          className: "inline-note",
          text: [state.user.email, state.user.phone].filter(Boolean).join(" · "),
        }),
      ]),
      logoutBtn,
    ]),
    el("a", {
      className: "btn btn--outline btn--full btn--sm",
      text: "Відкрити CORPUS BANK (:8101 · Баланси й квитанції) ↗",
      attrs: {
        href: getBankPublicUrl(),
        target: "_blank",
        rel: "noopener noreferrer",
      },
    }),
  ];

  if (isStaffUser()) {
    userCardChildren.push(
      el("a", {
        className: "btn btn--outline btn--full btn--sm",
        text: "Відкрити CORPUS CRM (:8102 · Клієнти 360° і тікети) ↗",
        attrs: {
          href: getCrmPublicUrl(),
          target: "_blank",
          rel: "noopener noreferrer",
        },
      }),
    );
    if (isAdminUser()) {
      const syncBtn = el("button", {
        className: "btn btn--subtle btn--full btn--sm",
        text: "Синхронізувати CRM (Backfill + Outbox)",
        attrs: { type: "button" },
        on: {
          click: async () => {
            syncBtn.disabled = true;
            try {
              const bf = await api.crmBackfill();
              const rl = await api.crmSyncOutbox();
              showToast(
                `CRM синхронізовано: ${bf.synced_customers || 0} клієнтів, ${rl.published || 0} подій`,
              );
            } catch (err) {
              showToast(err.message || "Помилка синхронізації CRM", { type: "error" });
            } finally {
              syncBtn.disabled = false;
            }
          },
        },
      });
      userCardChildren.push(syncBtn);
    }
    userCardChildren.push(
      el("button", {
        className: "btn btn--primary btn--full btn--sm staff-shortcut-btn",
        text: isAdminUser() ? "Відкрити Адмін-панель" : "Відкрити Панель магазину (POS)",
        attrs: { type: "button" },
        on: {
          click: () => {
            state.activeAccountTab = "staff";
            renderAccountDrawer();
            loadAdminTabData(state.activeAdminTab);
          },
        },
      }),
    );
  } else if (isMerchandiserUser()) {
    userCardChildren.push(
      el("button", {
        className: "btn btn--primary btn--full btn--sm staff-shortcut-btn",
        text: "Відкрити Студію каталогу (PIM)",
        attrs: { type: "button" },
        on: {
          click: () => {
            state.activeAccountTab = "studio";
            renderAccountDrawer();
            loadStudioOverview();
          },
        },
      }),
    );
  }

  const userSection = el("section", { className: "section-block" }, userCardChildren);

  // Self-service Edit Profile & Change Password collapsible panels
  const parsedName = splitUserName(state.user);
  const editLastInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      maxlength: "80",
      value: parsedName.lastName,
      placeholder: "Прізвище",
      required: true,
    },
  });
  const editFirstInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      maxlength: "80",
      value: parsedName.firstName,
      placeholder: "Ім'я",
      required: true,
    },
  });
  const editMiddleInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      maxlength: "80",
      value: parsedName.middleName,
      placeholder: "По батькові (необов'язково)",
    },
  });
  const editPhoneInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "tel",
      maxlength: "32",
      value: state.user.phone ? formatUaPhoneDisplay(state.user.phone) : "",
      placeholder: "+380 67 000 00 00",
    },
    on: {
      input: (e) => {
        e.target.value = formatUaPhoneDisplay(e.target.value);
      },
    },
  });
  const editErrEl = el("div", { className: "inline-error", attrs: { hidden: true } });
  const editSaveBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: "Зберегти профіль",
    attrs: { type: "submit" },
  });

  const editProfileForm = el(
    "form",
    {
      className: "form-grid",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          editErrEl.hidden = true;
          const fn = editFirstInput.value.trim();
          const ln = editLastInput.value.trim();
          const mn = editMiddleInput.value.trim();
          const rawPhone = editPhoneInput.value.trim();
          if (!fn || !ln) {
            editErrEl.textContent = "Вкажіть ім'я та прізвище.";
            editErrEl.hidden = false;
            return;
          }
          if (rawPhone && !isValidUaPhone(rawPhone)) {
            editErrEl.textContent = "Невірний формат телефону. Очікується +380 XX XXX XX XX.";
            editErrEl.hidden = false;
            return;
          }
          editSaveBtn.disabled = true;
          try {
            const res = await api.updateProfile({
              first_name: fn,
              last_name: ln,
              middle_name: mn || null,
              phone: rawPhone ? normalizeUaPhoneE164(rawPhone) : null,
            });
            saveAuthSession({
              user: res.user,
              addresses: Array.isArray(res.addresses) ? res.addresses : state.addresses,
            });
            editProfileOpen = false;
            actions.updateHeaderUI();
            renderAccountDrawer();
            showToast("Профіль оновлено");
          } catch (err) {
            editErrEl.textContent = err.message || "Не вдалося оновити профіль";
            editErrEl.hidden = false;
            editSaveBtn.disabled = false;
          }
        },
      },
    },
    [
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Прізвище *" }),
        editLastInput,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Ім'я *" }),
        editFirstInput,
      ]),
      el("label", { className: "field form-full" }, [
        el("span", { className: "field__label", text: "По батькові" }),
        editMiddleInput,
      ]),
      el("label", { className: "field form-full" }, [
        el("span", { className: "field__label", text: "Телефон" }),
        editPhoneInput,
      ]),
      el("div", { className: "form-full" }, [editErrEl]),
      editSaveBtn,
    ],
  );

  const editAccordion = el("div", { className: "account-accordion" }, [
    el(
      "button",
      {
        className: "account-accordion__btn",
        attrs: { type: "button", "aria-expanded": String(editProfileOpen) },
        on: {
          click: () => {
            editProfileOpen = !editProfileOpen;
            renderAccountDrawer();
          },
        },
      },
      [
        el("span", { className: "analytics-row__left" }, [
          createIcon("edit", 13),
          el("span", { text: "Редагувати профіль" }),
        ]),
        el("span", { text: editProfileOpen ? "−" : "+" }),
      ],
    ),
    editProfileOpen
      ? el("div", { className: "account-accordion__body" }, [editProfileForm])
      : null,
  ]);

  const curPassInput = el("input", {
    className: "input",
    attrs: {
      type: "password",
      autocomplete: "current-password",
      placeholder: "Поточний пароль",
      required: true,
    },
  });
  const newPassInput = el("input", {
    className: "input",
    attrs: {
      type: "password",
      autocomplete: "new-password",
      minlength: "8",
      placeholder: "Новий пароль (мін. 8 символів)",
      required: true,
    },
  });
  const confirmPassInput = el("input", {
    className: "input",
    attrs: {
      type: "password",
      autocomplete: "new-password",
      minlength: "8",
      placeholder: "Повторіть новий пароль",
      required: true,
    },
  });
  const passErrEl = el("div", { className: "inline-error", attrs: { hidden: true } });
  const passSaveBtn = el("button", {
    className: "btn btn--outline btn--sm btn--full",
    text: "Оновити пароль",
    attrs: { type: "submit" },
  });

  const passwordForm = el(
    "form",
    {
      className: "form-stack",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          passErrEl.hidden = true;
          const curPass = curPassInput.value;
          const nextPass = newPassInput.value;
          const confirmPass = confirmPassInput.value;
          if (nextPass.length < 8) {
            passErrEl.textContent = "Новий пароль має містити щонайменше 8 символів.";
            passErrEl.hidden = false;
            return;
          }
          if (nextPass !== confirmPass) {
            passErrEl.textContent = "Новий пароль і підтвердження не збігаються.";
            passErrEl.hidden = false;
            return;
          }
          passSaveBtn.disabled = true;
          try {
            await api.changePassword({
              current_password: curPass,
              new_password: nextPass,
            });
            curPassInput.value = "";
            newPassInput.value = "";
            confirmPassInput.value = "";
            changePasswordOpen = false;
            renderAccountDrawer();
            showToast("Пароль успішно змінено");
          } catch (err) {
            passErrEl.textContent = err.message || "Не вдалося змінити пароль";
            passErrEl.hidden = false;
            passSaveBtn.disabled = false;
          }
        },
      },
    },
    [
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Поточний пароль *" }),
        curPassInput,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Новий пароль *" }),
        newPassInput,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Підтвердження пароля *" }),
        confirmPassInput,
      ]),
      passErrEl,
      passSaveBtn,
    ],
  );

  const passwordAccordion = el("div", { className: "account-accordion" }, [
    el(
      "button",
      {
        className: "account-accordion__btn",
        attrs: { type: "button", "aria-expanded": String(changePasswordOpen) },
        on: {
          click: () => {
            changePasswordOpen = !changePasswordOpen;
            renderAccountDrawer();
          },
        },
      },
      [
        el("span", { className: "analytics-row__left" }, [
          createIcon("lock", 13),
          el("span", { text: "Змінити пароль" }),
        ]),
        el("span", { text: changePasswordOpen ? "−" : "+" }),
      ],
    ),
    changePasswordOpen
      ? el("div", { className: "account-accordion__body" }, [passwordForm])
      : null,
  ]);

  const settingsSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h3", { className: "section-block__title", text: "Керування профілем і безпекою" }),
    ]),
    editAccordion,
    passwordAccordion,
  ]);

  // Saved delivery addresses (all carriers + Set Default + Delete)
  const addressNodes = state.addresses.length
    ? state.addresses.map((addr) => {
        const defaultBtn = !addr.is_default
          ? el("button", {
              className: "text-link",
              text: "Основна",
              attrs: { type: "button", title: "Зробити основною адресою" },
              on: {
                click: async () => {
                  defaultBtn.disabled = true;
                  try {
                    const res = await api.setDefaultAddress(addr.id);
                    state.addresses = res.addresses || state.addresses.map((a) => ({
                      ...a,
                      is_default: a.id === addr.id,
                    }));
                    state.selectedAddressId = addr.id;
                    renderAccountDrawer();
                    showToast("Основну адресу оновлено");
                  } catch (err) {
                    showToast(err.message, { type: "error" });
                    defaultBtn.disabled = false;
                  }
                },
              },
            })
          : el("span", { className: "micro-label address-default-tag", text: "Основна" });

        const deleteBtn = el("button", {
          className: "cart-item__remove",
          text: "Видалити",
          attrs: { type: "button", "aria-label": "Видалити адресу" },
          on: {
            click: async () => {
              deleteBtn.disabled = true;
              try {
                const res = await api.deleteAddress(addr.id);
                state.addresses =
                  res && Array.isArray(res.addresses)
                    ? res.addresses
                    : state.addresses.filter((a) => a.id !== addr.id);
                if (state.selectedAddressId === addr.id) {
                  const def = state.addresses.find((a) => a.is_default) || state.addresses[0];
                  state.selectedAddressId = def ? def.id : null;
                }
                renderAccountDrawer();
                showToast("Адресу видалено");
              } catch (err) {
                showToast(err.message, { type: "error" });
                deleteBtn.disabled = false;
              }
            },
          },
        });

        return el(
          "div",
          {
            className: addr.is_default
              ? "address-item address-item--default"
              : "address-item",
          },
          [
            el("div", {}, [
              el("div", {
                className: "stock-matrix__name",
                text: `${addr.city}, ${addr.branch_or_street}`,
              }),
              el("div", {
                className: "inline-note",
                text: `${formatCarrierLabel(addr.carrier)} · Отримувач: ${addr.recipient_name}`,
              }),
            ]),
            el("div", { className: "address-item__actions" }, [defaultBtn, deleteBtn]),
          ],
        );
      })
    : [el("p", { className: "inline-note", text: "Збережених адрес ще немає." })];

  // Add Address form
  const carrierSelect = el("select", { className: "select" }, [
    el("option", { text: "Нова Пошта · Відділення", attrs: { value: "NovaPoshta" } }),
    el("option", { text: "Нова Пошта · Поштомат", attrs: { value: "NovaPoshtaPostomat" } }),
    el("option", { text: "Нова Пошта · Кур'єр", attrs: { value: "NovaPoshtaCourier" } }),
    el("option", { text: "Укрпошта", attrs: { value: "Ukrposhta" } }),
    el("option", { text: "Meest", attrs: { value: "Meest" } }),
  ]);
  const cityInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: "Київ", required: true },
  });
  const branchInput = el("input", {
    className: "input",
    attrs: { type: "text", placeholder: "Відділення №45 або вулиця", required: true },
  });
  const recipientInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "ПІБ отримувача",
      value: displayName,
      required: true,
    },
  });
  const saveAddrBtn = el("button", {
    className: "btn btn--primary btn--sm form-full",
    text: "Зберегти адресу",
    attrs: { type: "submit" },
  });

  const addrForm = el(
    "form",
    {
      className: "form-grid",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          saveAddrBtn.disabled = true;
          try {
            const res = await api.addAddress({
              carrier: carrierSelect.value,
              city: cityInput.value.trim(),
              branch_or_street: branchInput.value.trim(),
              recipient_name: recipientInput.value.trim(),
            });
            state.addresses = res.addresses || [];
            if (res.address?.id) state.selectedAddressId = res.address.id;
            renderAccountDrawer();
            actions.refreshAll({ cart: true });
            showToast("Адресу доставки збережено");
          } catch (err) {
            showToast(err.message, { type: "error" });
            saveAddrBtn.disabled = false;
          }
        },
      },
    },
    [
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Перевізник" }),
        carrierSelect,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Місто" }),
        cityInput,
      ]),
      el("label", { className: "field form-full" }, [
        el("span", { className: "field__label", text: "Відділення або вулиця" }),
        branchInput,
      ]),
      el("label", { className: "field form-full" }, [
        el("span", { className: "field__label", text: "Отримувач" }),
        recipientInput,
      ]),
      saveAddrBtn,
    ],
  );

  const addressSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h3", { className: "section-block__title", text: "Збережені адреси доставки" }),
    ]),
    el("div", {}, addressNodes),
  ]);

  const addAddressSection = el("section", { className: "section-block" }, [
    el("div", { className: "section-block__head" }, [
      el("h3", { className: "section-block__title", text: "Додати нову адресу" }),
    ]),
    addrForm,
  ]);

  container.replaceChildren(userSection, settingsSection, addressSection, addAddressSection);
}

function buildAuthBlock() {
  const mode = state.authMode === "register" ? "register" : "login";

  const modeSwitch = el("div", { className: "fulfillment-switch" }, [
    el("button", {
      className:
        mode === "login"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Вхід",
      attrs: { type: "button" },
      on: {
        click: () => {
          state.authMode = "login";
          authDraft.error = "";
          renderAccountDrawer();
        },
      },
    }),
    el("button", {
      className:
        mode === "register"
          ? "fulfillment-switch__tab is-active"
          : "fulfillment-switch__tab",
      text: "Реєстрація",
      attrs: { type: "button" },
      on: {
        click: () => {
          state.authMode = "register";
          authDraft.error = "";
          renderAccountDrawer();
        },
      },
    }),
  ]);

  const lastNameInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Шевченко",
      value: authDraft.lastName,
      autocomplete: "family-name",
      required: mode === "register",
    },
    on: { input: (e) => { authDraft.lastName = e.target.value; } },
  });

  const firstNameInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Олена",
      value: authDraft.firstName,
      autocomplete: "given-name",
      required: mode === "register",
    },
    on: { input: (e) => { authDraft.firstName = e.target.value; } },
  });

  const middleNameInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Володимирівна (необов'язково)",
      value: authDraft.middleName,
      autocomplete: "additional-name",
    },
    on: { input: (e) => { authDraft.middleName = e.target.value; } },
  });

  const phoneInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "tel",
      placeholder: "+380 67 000 00 00 (необов'язково)",
      value: authDraft.phone,
      autocomplete: "tel",
    },
    on: {
      input: (e) => {
        const formatted = formatUaPhoneDisplay(e.target.value);
        authDraft.phone = formatted;
        e.target.value = formatted;
      },
    },
  });

  const emailInput = el("input", {
    className: "input",
    attrs: {
      type: "email",
      value: authDraft.email,
      placeholder: "name@email.com",
      autocomplete: "email",
      required: true,
    },
    on: { input: (e) => { authDraft.email = e.target.value; } },
  });

  const passwordInput = el("input", {
    className: "input",
    attrs: {
      type: "password",
      value: "",
      placeholder: mode === "login" ? "Введіть пароль" : "Мінімум 8 символів",
      minlength: mode === "login" ? 1 : 8,
      autocomplete: mode === "login" ? "current-password" : "new-password",
      required: true,
    },
  });

  const errorSlot = el("div", {
    className: "bank-error",
    text: authDraft.error,
    attrs: { hidden: !authDraft.error },
  });

  const submitBtn = el("button", {
    className: "btn btn--primary btn--full",
    text: mode === "login" ? "Увійти" : "Створити акаунт",
    attrs: { type: "submit" },
  });

  const formFields = [];
  if (mode === "register") {
    formFields.push(
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Прізвище *" }),
          lastNameInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Ім'я *" }),
          firstNameInput,
        ]),
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "По батькові" }),
        middleNameInput,
      ]),
      el("label", { className: "field" }, [
        el("span", { className: "field__label", text: "Телефон" }),
        phoneInput,
      ]),
    );
  }
  formFields.push(
    el("label", { className: "field" }, [
      el("span", { className: "field__label", text: "Email *" }),
      emailInput,
    ]),
    el("label", { className: "field" }, [
      el("span", { className: "field__label", text: "Пароль *" }),
      passwordInput,
    ]),
    errorSlot,
    submitBtn,
  );

  const form = el(
    "form",
    {
      className: "form-stack",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          authDraft.error = "";
          errorSlot.hidden = true;

          const cleanEmail = emailInput.value.trim();
          const pass = passwordInput.value;

          if (mode === "register" && pass.length < 8) {
            authDraft.error = "Пароль повинен містити щонайменше 8 символів.";
            errorSlot.textContent = authDraft.error;
            errorSlot.hidden = false;
            return;
          }
          if (mode === "login" && !pass) {
            authDraft.error = "Введіть пароль.";
            errorSlot.textContent = authDraft.error;
            errorSlot.hidden = false;
            return;
          }

          if (mode === "register") {
            if (!lastNameInput.value.trim() || !firstNameInput.value.trim()) {
              authDraft.error = "Вкажіть прізвище та ім'я.";
              errorSlot.textContent = authDraft.error;
              errorSlot.hidden = false;
              return;
            }
            if (phoneInput.value.trim() && !isValidUaPhone(phoneInput.value)) {
              authDraft.error = "Невірний формат телефону. Очікується +380 XX XXX XX XX.";
              errorSlot.textContent = authDraft.error;
              errorSlot.hidden = false;
              return;
            }
          }

          submitBtn.disabled = true;
          try {
            const res =
              mode === "login"
                ? await api.login(cleanEmail, pass)
                : await api.register({
                    email: cleanEmail,
                    password: pass,
                    last_name: lastNameInput.value.trim(),
                    first_name: firstNameInput.value.trim(),
                    middle_name: middleNameInput.value.trim() || null,
                    phone: phoneInput.value.trim()
                      ? normalizeUaPhoneE164(phoneInput.value)
                      : null,
                  });
            saveAuthSession(res);
            authDraft.error = "";
            await syncGuestCartToServer();
            actions.updateHeaderUI();
            if (isMerchandiserUser()) {
              state.activeAccountTab = "studio";
            }
            await actions.refreshAll({
              cart: true,
              orders: !isMerchandiserUser(),
              wishlist: !isMerchandiserUser(),
              addresses: true,
              studio: isMerchandiserUser(),
            });
            renderAccountDrawer();
            const welcomeName =
              res.user?.first_name || res.user?.full_name || res.user?.email || "";
            showToast(`Вітаємо, ${welcomeName}`);
          } catch (err) {
            authDraft.error = err.message || "Помилка авторизації";
            errorSlot.textContent = authDraft.error;
            errorSlot.hidden = false;
            submitBtn.disabled = false;
          }
        },
      },
    },
    formFields,
  );

  return el("section", { className: "section-block" }, [modeSwitch, form]);
}

function renderSupportTab(container) {
  if (!state.accessToken) {
    container.replaceChildren(
      el("div", { className: "empty-state" }, [
        el("h3", { className: "empty-state__title", text: "Підтримка і сповіщення" }),
        el("p", {
          className: "empty-state__desc",
          text: "Увійдіть в акаунт, щоб створювати звернення до підтримки та бачити сповіщення CORPUS CRM.",
        }),
        el("button", {
          className: "btn btn--primary",
          text: "Увійти в акаунт",
          attrs: { type: "button" },
          on: {
            click: () => {
              state.activeAccountTab = "profile";
              renderAccountDrawer();
            },
          },
        }),
      ]),
    );
    return;
  }

  const orderOptions = [
    el("option", { text: "Загальне питання (без замовлення)", attrs: { value: "" } }),
    ...(state.orders || []).map((o) =>
      el("option", {
        text: `Замовлення №${o.id} · ${formatUAH(o.total)}`,
        attrs: { value: String(o.id) },
      }),
    ),
  ];
  const orderSelect = el("select", { className: "select" }, orderOptions);
  const categorySelect = el(
    "select",
    { className: "select" },
    [
      ["order", "Замовлення"],
      ["delivery", "Доставка"],
      ["sizing", "Розмір і посадка"],
      ["payment", "Оплата"],
      ["return", "Повернення / Обмін"],
      ["other", "Інше"],
    ].map(([val, label]) => el("option", { text: label, attrs: { value: val } })),
  );
  const subjectInput = el("input", {
    className: "input",
    attrs: { type: "text", required: true, maxlength: "200", placeholder: "Коротка тема звернення" },
  });
  const messageInput = el("textarea", {
    className: "input",
    attrs: { rows: "3", required: true, maxlength: "3000", placeholder: "Опишіть ваше питання..." },
  });
  const submitBtn = el("button", {
    className: "btn btn--primary btn--full btn--sm",
    text: "Надіслати звернення в CORPUS CRM",
    attrs: { type: "submit" },
  });

  const ticketForm = el(
    "form",
    {
      className: "stack-sm",
      on: {
        submit: async (e) => {
          e.preventDefault();
          const subject = subjectInput.value.trim();
          const message = messageInput.value.trim();
          if (subject.length < 2 || message.length < 2) return;
          submitBtn.disabled = true;
          try {
            await api.createSupportTicket({
              order_id: orderSelect.value ? Number(orderSelect.value) : null,
              category: categorySelect.value,
              subject,
              message,
            });
            subjectInput.value = "";
            messageInput.value = "";
            showToast("Звернення створено в CORPUS CRM");
            await actions.refreshSupport();
          } catch (err) {
            showToast(err.message || "Не вдалося створити звернення", { type: "error" });
          } finally {
            submitBtn.disabled = false;
          }
        },
      },
    },
    [
      el("span", { className: "micro-label", text: "Нове звернення до підтримки" }),
      orderSelect,
      categorySelect,
      subjectInput,
      messageInput,
      submitBtn,
    ],
  );

  const tickets = state.supportTickets || [];
  const ticketsNodes = tickets.length
    ? tickets.map((t) => {
        const replyInput = el("input", {
          className: "input",
          attrs: { type: "text", placeholder: "Додати повідомлення..." },
        });
        const replyBtn = el("button", {
          className: "btn btn--outline btn--sm",
          text: "Надіслати",
          attrs: { type: "button" },
          on: {
            click: async () => {
              const text = replyInput.value.trim();
              if (!text) return;
              replyBtn.disabled = true;
              try {
                await api.replySupportTicket(t.id, text);
                replyInput.value = "";
                showToast("Повідомлення надіслано");
                await actions.refreshSupport();
              } catch (err) {
                showToast(err.message || "Помилка відправки", { type: "error" });
              } finally {
                replyBtn.disabled = false;
              }
            },
          },
        });

        return el("article", { className: "order-card" }, [
          el("div", { className: "order-card__head" }, [
            el("strong", { text: `#${t.id} · ${t.subject}` }),
            el("span", { className: "status-badge", text: t.status }),
          ]),
          el("div", {
            className: "inline-note",
            text: `${t.category}${t.external_order_id ? ` · Замовлення №${t.external_order_id}` : ""}`,
          }),
          el(
            "div",
            { className: "stack-xs" },
            (t.messages || []).map((m) =>
              el("div", { className: "inline-note" }, [
                el("strong", {
                  text: `${m.sender_type === "operator" ? "Підтримка" : "Ви"}: `,
                }),
                m.body,
              ]),
            ),
          ),
          t.status !== "closed"
            ? el("div", { className: "inline-row" }, [replyInput, replyBtn])
            : null,
        ]);
      })
    : [el("p", { className: "inline-note", text: "Звернень поки немає." })];

  const notifications = state.supportNotifications || [];
  const notifNodes = notifications.length
    ? notifications.slice(0, 12).map((n) =>
        el("article", { className: "order-card" }, [
          el("div", { className: "order-card__head" }, [
            el("strong", { text: n.subject }),
            el("span", { className: "micro-label", text: n.template_key }),
          ]),
          el("p", { className: "inline-note", text: n.body }),
        ]),
      )
    : [el("p", { className: "inline-note", text: "Персональних сповіщень поки немає." })];

  const bisSubs = (state.backInStockSubscriptions || []).filter(
    (s) => s && s.status !== "cancelled",
  );
  const bisNodes = bisSubs.length
    ? bisSubs.map((sub) => {
        const unsubBtn = el("button", {
          className: "btn btn--subtle btn--sm",
          text: "Відписатися",
          attrs: { type: "button" },
          on: {
            click: async () => {
              unsubBtn.disabled = true;
              try {
                const res = await api.unsubscribeBackInStock(sub.variant_id);
                state.backInStockVariantIds = new Set(
                  (res.variant_ids || []).map(Number),
                );
                state.backInStockSubscriptions = (
                  state.backInStockSubscriptions || []
                ).filter((item) => Number(item.variant_id) !== Number(sub.variant_id));
                renderAccountDrawer();
                showToast("Підписку Back-in-Stock скасовано");
              } catch (err) {
                showToast(err.message || "Не вдалося скасувати підписку", { type: "error" });
                unsubBtn.disabled = false;
              }
            },
          },
        });
        const statusLabel = sub.status === "notified" ? "Надійшло" : "Очікується";
        const statusCls =
          sub.status === "notified"
            ? "status-badge status-badge--paid"
            : "status-badge status-badge--info";
        return el("article", { className: "bis-card" }, [
          el("div", { className: "bis-card__meta" }, [
            el("strong", { text: sub.product_name || `SKU #${sub.variant_id}` }),
            el("span", {
              className: "inline-note tabular",
              text: `${sub.size || ""} · ${sub.color || ""}${sub.sku ? ` · ${sub.sku}` : ""}`,
            }),
            el("span", { className: statusCls, text: statusLabel }),
          ]),
          unsubBtn,
        ]);
      })
    : [
        el("p", {
          className: "inline-note",
          text: "Активних підписок на появу розмірів поки немає.",
        }),
      ];

  container.replaceChildren(
    el("section", { className: "section-block" }, [
      el("span", {
        className: "micro-label",
        text: `Очікування наявності · Back-in-Stock (${bisSubs.length})`,
      }),
      ...bisNodes,
    ]),
    el("section", { className: "section-block" }, [ticketForm]),
    el("section", { className: "section-block" }, [
      el("span", { className: "micro-label", text: `Мої звернення (${tickets.length})` }),
      ...ticketsNodes,
    ]),
    el("section", { className: "section-block" }, [
      el("span", {
        className: "micro-label",
        text: `Сповіщення CORPUS CRM (${notifications.length})`,
      }),
      ...notifNodes,
    ]),
  );
}

/* ==========================================================================
   PUBLIC GUEST ORDER TRACKING MODAL (POST /api/v1/orders/track)
   ========================================================================== */

export function renderTrackOrderModal() {
  const body = document.getElementById("track-modal-body");
  if (!body) return;

  const orderIdInput = el("input", {
    className: "input tabular",
    attrs: {
      type: "number",
      min: "1",
      step: "1",
      placeholder: "Напр., 172",
      value: trackModalState.orderId,
      required: true,
    },
    on: {
      input: (e) => {
        trackModalState.orderId = e.target.value;
      },
    },
  });

  const contactInput = el("input", {
    className: "input",
    attrs: {
      type: "text",
      placeholder: "name@email.com або +380...",
      value: trackModalState.contact,
      required: true,
    },
    on: {
      input: (e) => {
        trackModalState.contact = e.target.value;
      },
    },
  });

  const submitBtn = el("button", {
    className: "btn btn--primary btn--full",
    text: trackModalState.loading ? "Перевіряємо..." : "Перевірити статус",
    attrs: { type: "submit", disabled: trackModalState.loading },
  });

  const form = el(
    "form",
    {
      className: "form-stack",
      on: {
        submit: async (evt) => {
          evt.preventDefault();
          const numId = Number(orderIdInput.value.trim());
          const cleanContact = contactInput.value.trim();
          if (!Number.isInteger(numId) || numId <= 0 || cleanContact.length < 3) {
            trackModalState.error = "Вкажіть коректний номер замовлення та email або телефон.";
            trackModalState.result = null;
            renderTrackOrderModal();
            return;
          }
          trackModalState.orderId = String(numId);
          trackModalState.contact = cleanContact;
          trackModalState.loading = true;
          trackModalState.error = "";
          renderTrackOrderModal();

          try {
            const data = await api.trackOrder({ order_id: numId, contact: cleanContact });
            trackModalState.result = data;
            trackModalState.error = "";
          } catch (err) {
            trackModalState.result = null;
            trackModalState.error =
              err.message || "Замовлення не знайдено або контакт не збігається";
          } finally {
            trackModalState.loading = false;
            renderTrackOrderModal();
          }
        },
      },
    },
    [
      el("p", {
        className: "inline-note",
        text: "Введіть номер замовлення та email або номер телефону, вказаний при оформленні.",
      }),
      el("div", { className: "form-grid" }, [
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Номер замовлення *" }),
          orderIdInput,
        ]),
        el("label", { className: "field" }, [
          el("span", { className: "field__label", text: "Email або телефон *" }),
          contactInput,
        ]),
      ]),
      trackModalState.error
        ? el("div", { className: "bank-error", text: trackModalState.error })
        : null,
      submitBtn,
    ],
  );

  const nodes = [form];

  if (trackModalState.result) {
    const tr = trackModalState.result;
    const statusInfo = ORDER_STATUS_META[tr.status] || {
      label: formatOrderStatus(tr.status),
      cls: "status-badge",
    };

    const metaRows = [];
    const isPickup = tr.fulfillment_type === "pickup";
    metaRows.push(
      el("div", {
        text: isPickup
          ? `Отримання: Самовивіз${tr.delivery_city ? ` · ${tr.delivery_city}` : ""}`
          : `Доставка: ${formatCarrierLabel(tr.carrier)}${tr.delivery_city ? ` · ${tr.delivery_city}` : ""}`,
      }),
    );
    if (tr.tracking_number) {
      metaRows.push(
        el("div", {}, [
          isPickup ? "Код самовивозу: " : "ТТН: ",
          el("span", { className: "order-code tabular", text: tr.tracking_number }),
        ]),
      );
    }

    const itemRows = (tr.items || []).map((item) =>
      el("div", { className: "order-line" }, [
        el("span", { text: `${item.name} (${item.size}) × ${item.qty}` }),
        el("span", { className: "tabular", text: formatUAH(item.price * item.qty) }),
      ]),
    );

    const historyNodes =
      Array.isArray(tr.status_history) && tr.status_history.length
        ? el("div", {}, [
            el("span", { className: "micro-label", text: "Історія статусів" }),
            el(
              "div",
              { className: "track-history-list" },
              tr.status_history.map((h) =>
                el("div", { className: "track-history-row" }, [
                  el("span", {
                    text: h.from_status
                      ? `${formatOrderStatus(h.from_status)} → ${formatOrderStatus(h.to_status)}`
                      : formatOrderStatus(h.to_status),
                  }),
                  el("span", {
                    className: "tabular",
                    text: formatDateTime(h.created_at),
                  }),
                ]),
              ),
            ),
          ])
        : null;

    nodes.push(
      el("div", { className: "track-result" }, [
        el("div", { className: "order-card__head" }, [
          el("div", {}, [
            el("div", { className: "section-block__title", text: `Замовлення №${tr.order_id}` }),
            el("div", { className: "inline-note", text: formatDateTime(tr.created_at) }),
          ]),
          el("span", { className: statusInfo.cls, text: statusInfo.label }),
        ]),
        buildOrderProgressStepper({ status: tr.status }),
        el("div", { className: "order-meta-grid" }, metaRows),
        el("div", { className: "order-lines" }, itemRows),
        el("div", { className: "totals-row totals-row--grand" }, [
          el("span", { text: "Разом" }),
          el("span", { className: "tabular", text: formatUAH(tr.total) }),
        ]),
        historyNodes,
      ]),
    );
  }

  body.replaceChildren(...nodes);
}
