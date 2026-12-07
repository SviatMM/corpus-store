---
name: corpus-storefront-ui
description: >-
  Frontend architecture, exact live REST API JSON contract, local editorial
  media assets, and strict boundary rules for editing or extending the CORPUS
  TERRAE storefront in `src/static/`. Activate whenever editing HTML, CSS, JS,
  entry gate, lookbook, catalog, cart drawer, 3-step checkout, or account/ops
  drawer.
---

# CORPUS TERRAE — Вітрина магазину (`src/static/`) і контракт з API

## 1. Суворі межі роботи над сайтом
- Працювати **ТІЛЬКИ всередині `src/static/`** (`index.html`, `css/*`, `js/*`, `assets/*`).
- **НЕ змінювати Python-бекенд** (`src/api.py`, `src/routers/`, `src/services/`, `src/repositories/`, `src/db/`) без прямого запиту користувача.
- **Zero XSS:** суворо заборонено `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` — тільки безпечний DOM (`el()`, `createElement`, `textContent`, `replaceChildren`).
- **PCI DSS SAQ-A:** ніколи не передавати реальні номери карток чи CVV на сервер; Bogus Bank Sandbox працює клієнтськи й надсилає тільки `{ outcome: "approve" | "decline", test_scenario }`.

## 2. Модульна структура `src/static/`
- `index.html` — вхідний відео-гейт (`entry-gate`), хедер `CORPUS TERRAE`, lookbook-мозаїка, каталог (сітка 4/6), 4 простори, фуллскрін-пошук, оверлей «ОБРАЗ», 3-кроковий чекаут (`checkout-overlay`), модалка товару, дровери кошика й кабінету.
- `css/`: `tokens.css`, `gate.css`, `layout.css`, `lookbook.css`, `drawers.css`, `checkout.css`.
- `js/`: `api.js` (з авто-ретраєм `401` через `/api/v1/auth/refresh`), `state.js` (`ct_*` ключі + RBAC-хелпери + формат телефону `+380`), `gate.js`, `lookbook.js`, `catalog.js`, `cart.js`, `checkout.js` (Checkout 2.0: роздільне ПІБ, збережені адреси, живий пошук міст/відділень/поштоматів/вулиць, Bogus Bank + COD), `account.js` (профіль, адреси, замовлення + рольова вкладка Менеджер/Адмін), `admin.js` (4 рольові підвкладки: POS, Замовлення магазину, Склад/Поставки + 21/21 БД, Користувачі й ролі), `app.js`.

## 3. Точний JSON-контракт живого API (`http://127.0.0.1:8000`)
- **Авторизація:** `POST /api/v1/auth/login`, `register` (роздільне ПІБ), `refresh`, `GET /api/v1/auth/me`, `logout`, `GET/POST/DELETE /api/v1/addresses`, `PATCH /api/v1/addresses/{id}/default`.
- **Каталог і локації:** `GET /api/v1/products?q=&category=`, `GET /api/v1/products/{slug}`, `GET /api/v1/locations`, `GET /api/v1/categories`.
- **Жива доставка України:** `GET /api/v1/shipping/cities?q=`, `GET /api/v1/shipping/warehouses?city=&city_ref=&carrier=&q=`, `GET /api/v1/shipping/streets?settlement_ref=&city=&q=`.
- **Кошик:** `GET /api/v1/cart?promo_code=&fulfillment_type=delivery|pickup&pickup_location_id=`, `POST /api/v1/cart/items` (`mode: "set"|"add"`), `DELETE /api/v1/cart/items/{variant_id}`.
- **Замовлення:** `POST /api/v1/orders` (`201`, `409`, `422`), `GET /api/v1/orders`, `POST /api/v1/orders/{id}/pay` (`{ outcome: "approve"|"decline", test_scenario }`), `POST /api/v1/orders/{id}/cancel`.
- **Бек-офіс (RBAC Staff/Admin):** `GET/POST /api/v1/admin/orders`, `PATCH /api/v1/admin/orders/{id}/status`, `GET /api/v1/admin/customers`, `GET/PATCH /api/v1/admin/users/{id}`, `GET /api/v1/supply`, `POST /api/v1/supply/purchase-orders`, `POST /api/v1/supply/transfers`, `GET /api/v1/db/stats`, `POST /api/v1/demo/restock`.

## 4. Локальні медіа-асети (`/static/assets/`)
- Відео: `/static/assets/video/ascent-night.mp4`
- Логотип: `sutura-logo.svg`, `sutura-logo.png`
- 6 lookbook-сцен: `look-01-terra-rossa.png` .. `look-06-atelier-flash.png`
- 15 студійних фото товарів: `ct-*.png`.

## 5. Швидка перевірка після правок фронтенду
```bash
node --check src/static/js/*.js
grep -rnE "innerHTML|outerHTML|insertAdjacentHTML|document\.write" src/static/js/ || echo "0 XSS sinks OK"
curl --noproxy '*' -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/
```
