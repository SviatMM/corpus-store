# CORPUS TERRAE — Frontend Scope Rules (`src/static/AGENTS.md`)

> Ці правила автоматично діють під час будь-якої роботи з вітриною сайту в `src/static/`.

## 1. Межа відповідальності (Contract Boundary)
- **Редагувати ТІЛЬКИ файли всередині `src/static/`** (HTML, CSS, JS, медіа-ресурси).
- **НЕ змінювати Python-бекенд** (`src/api.py`, `src/routers/`, `src/services/`, `src/repositories/`, `src/db/`) і схему PostgreSQL, якщо користувач прямо про це не попросив.

## 2. Безпека й інженерні стандарти фронтенду
- **Zero XSS:** суворо заборонено `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`. Будувати DOM тільки безпечними методами (`createElement`, `textContent`, `replaceChildren`).
- **PCI DSS SAQ-A:** ніколи не передавати номери банківських карток чи CVV на бекенд — клієнтський Bogus Bank Sandbox надсилає лише `{ outcome: "approve" | "decline", test_scenario }` у `POST /api/v1/orders/{id}/pay`.
- **Модульність:** тримати `index.html` компактним, розносити стилі в `css/` і логіку в ES-модулі `js/`, використовувати префікс `ct_*` для `localStorage`.
- **Узгодженість тарифів:** доставка зі складу — `120 UAH`, безкоштовно від `4 000 UAH`; самовивіз із 4 просторів — `0 UAH`.
- **Перевірка JS/CSS:** після правок запускати `node --check src/static/js/*.js` і grep на відсутність `innerHTML`.

## 3. Живий API-контракт бекенду (`http://127.0.0.1:8000`)
Усі маршрути обгорнуті в `src/static/js/api.js` (Swagger: `http://127.0.0.1:8000/docs`):
- `GET /api/v1/products?q=&category=&collection=` → опубліковані моделі CORPUS TERRAE (`collections[]`, `variants[]`, `locations[]`)
- `GET /api/v1/products/{slug}` → `{ product }` (тільки `published`)
- `GET /api/v1/collections` → опубліковані колекції (`LOT-001` · `LOT 001 · SUTURA`)
- `GET /api/v1/lookbooks` → активні образи Lookbook із PostgreSQL (замість хардкоду)
- `GET /api/v1/locations` → `{ locations }` (`WH-KYIV-HUB` + 4 простори `CORPUS TERRAE Київ / Львів / Одеса / Харків`)
- `GET /api/v1/categories` → 5 категорій (`Верхній одяг`, `Штани`, `Трикотаж і Топи`, `Взуття`, `Аксесуари`)
- `GET /api/v1/health` → `{ status: "ok", db: "connected" }`
- **Студія каталогу PIM (`merchandiser` або `admin`, публікація — тільки `admin`):**
  - `GET /api/v1/studio/overview`, `POST/PATCH /api/v1/studio/collections`, `POST /api/v1/studio/collections/{id}/publish`, `POST/PATCH /api/v1/studio/products`, `POST /api/v1/studio/products/{id}/variants`, `POST /api/v1/studio/products/{id}/images`, `POST /api/v1/studio/media/upload`
- `GET /api/v1/shipping/cities?q=`, `GET /api/v1/shipping/warehouses?city=&city_ref=&carrier=&q=` і `GET /api/v1/shipping/streets?settlement_ref=&city=&q=` — живий пошук міст/відділень/поштоматів/вулиць (Нова Пошта API v2 + Укрпошта/Meest)
- `POST /api/v1/auth/login`, `register` (роздільне ПІБ: `last_name`, `first_name`, `middle_name`), `refresh` (ротація Refresh-токена, авто-ретрай у `api.js`), `GET /api/v1/auth/me`, `logout`
- `GET/POST /api/v1/addresses`, `DELETE /api/v1/addresses/{id}`, `PATCH /api/v1/addresses/{id}/default`
- `GET /api/v1/cart?promo_code=&fulfillment_type=delivery|pickup&pickup_location_id=` → `{ items: [{ variant_id, product_id, product_name, sku, size, color, unit_price, quantity, line_total, available_qty, primary_image }], subtotal, discount_amount, delivery_cost, total, fulfillment_type, pickup_location_id, promo_code, promo_error }`
- `POST /api/v1/cart/items` (`mode: "set" | "add"`), `DELETE /api/v1/cart/items/{variant_id}`
- `POST /api/v1/orders` (`payment_method: "online_card" | "cod"`, `carrier`, `delivery_city`, `city_ref`, `delivery_branch`, `warehouse_ref`, `street_ref`, `building`, `apartment`, `recipient_last_name`, `recipient_first_name`, `recipient_middle_name`, `recipient_phone`) → `201` (або `409` / `422`)
- `GET /api/v1/orders`, `POST /api/v1/orders/{id}/pay` (`{ outcome: "approve" | "decline", test_scenario }`) → `200 { paid, orders }` або `402` на `decline`, `POST /api/v1/orders/{id}/cancel` → `{ order, orders }`
- **RBAC Staff/Admin (вимагають JWT Bearer `manager` або `admin`):**
  - `GET /api/v1/admin/orders`, `POST /api/v1/admin/orders` (POS/телефон), `PATCH /api/v1/admin/orders/{id}/status`, `GET /api/v1/admin/customers?q=`
  - `GET /api/v1/admin/users`, `PATCH /api/v1/admin/users/{id}` (**Admin only**)
  - `GET /api/v1/supply` (Staff), `POST /api/v1/supply/transfers` (Staff, менеджер — лише свій простір), `POST /api/v1/supply/purchase-orders` (**Admin**), `GET /api/v1/db/stats` (**Admin**), `POST /api/v1/demo/restock` (**Admin**)

## 4. Локальні асети (`/static/assets/`)
- Відео-гейт: `/static/assets/video/ascent-night.mp4`
- Логотип SUTURA: `sutura-logo.svg`, `sutura-logo.webp`
- 6 lookbook-сцен (`LOT 001 · SUTURA`): `look-01`..`look-03` (`TERRA ROSSA`, `NOCTIS`, `CAM 08/09`) та `look-04`..`look-06` (`EQUUS NIGHT`, `HELI CAMP`, `COULOIR MIST` + `subject-01..03-full.webp`)
- Студійні фото: `ct-*.webp`
- Промокоди: `CORPUS10` (-10% від 2 000), `SUTURA500` (-500 грн від 4 000), `LOT001` (-15% від 10 000), `TERRAE1000` (-1 000 грн від 15 000).
