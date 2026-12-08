# Агент #9 · Vanilla JS Storefront, Async UI & Контракти API (Лінза C + G + J)

> **Зона аудиту:** `src/static/index.html`, `src/static/js/*.js` (11 ES-модулів), `bank_service/src/static/{index.html,pay.html,bank.js}` та security-заголовки `src/api.py` / `bank_service/src/bank_api.py`.  
> **Джерела 80/20:** *You Don't Know JS: Async & Performance / ES6 & Beyond* (Kyle Simpson), *JavaScript Notes for Professionals*, *Hacking APIs* (Corey Ball — виключно Blue Team), *FastAPI: Modern Python Web Development* (Bill Lubanovic), [MDN AbortController](https://developer.mozilla.org/en-US/docs/Web/API/AbortController), [MDN Window.postMessage](https://developer.mozilla.org/en-US/docs/Web/API/Window/postMessage).

---

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **Асинхронний UI живе в умовах Out-of-Order Responses (*YDKJS: Async & Performance*, MDN `AbortController`).**  
   Debounce лише зменшує кількість запитів, але **не захищає** від race condition: повільний попередній `fetch` може прийти пізніше швидкого нового і перезаписати DOM застарілими даними. Для будь-якого пошуку, фільтра чи перемикання вкладок обов'язкова зв'язка `AbortController` + монотонний лічильник `reqSeq`.
2. **Single-Flight Mutex для Refresh Token Rotation (*Hacking APIs*, *FastAPI Modern Web Dev*).**  
   Коли сторінка запускає `Promise.all([getCart(), getOrders(), getAddresses()])` із простроченим `access_token`, усі 3 запити отримують `401` одночасно. Без спільного `refreshPromise` три паралельні виклики `/auth/refresh` спровокують Refresh Token Reuse Detection на бекенді й миттєво анулюють сесію користувача.
3. **Розрізняй auth-відмову (`401`/`403`) і мережевий збій (*YDKJS: Async & Performance*).**  
   Тимчасова втрата мережі (`TypeError: Failed to fetch`) або `503` під час оновлення токена — не причина знищувати валідний `refresh_token` у `localStorage`. Очищати сесію треба лише після явної відповіді сервера `401`/`403`.
4. **Бекенд — єдине джерело бізнес-правил (Single Source of Truth, *FastAPI Modern Web Dev*, *Hacking APIs*).**  
   Ціни, пороги безкоштовної доставки та таблиці промокодів не можна дублювати в клієнтському JS (ще й у `Number` замість серверного `Decimal`). Клієнтський розрахунок — це ризик **Price/Logic Drift** і зайва поверхня для плутанини в UX: фронтенд має рендерити результат серверного `preview`/розрахунку.
5. **Zero-XSS DOM Construction + суворий CSP (*Hacking APIs*, MDN CSP).**  
   Будуй DOM виключно через `document.createElement`, `textContent` і `replaceChildren`. У поєднанні з HTTP-заголовком `Content-Security-Policy: script-src 'self'; object-src 'none'; frame-ancestors 'none'` це створює Defense-in-Depth проти DOM-based XSS і Clickjacking.
6. **Двостороння верифікація `postMessage`: `origin` + `source` + schema (*MDN Window.postMessage*, *Hacking APIs*).**  
   На стороні відправника завжди передавай точний `targetOrigin` (ніколи wildcard), причому отриманий із серверного allowlist, а не з довільного query/return URL. На стороні отримувача перевіряй і `event.origin`, і `event.source === expectedWindow`, і структуру `event.data`.
7. **Керований Polling без накладання запитів (*JSNotesForProfessionals*, *YDKJS*).**  
   Сліпий `setInterval` із `async`-колбеком не чекає завершення попереднього `fetch` і накопичує чергу запитів при лагах мережі або у фоновій вкладці. Правильний стандарт — рекурсивний `setTimeout` після `finally`, перевірка `document.visibilityState` та `AbortSignal.timeout()`.
8. **Ідемпотентність клієнтських мутацій (`Idempotency-Key`, *FastAPI Modern Web Dev*).**  
   Кнопки оплати й оформлення замовлення потребують двох рівнів захисту: UI-блокування (`disabled` / `inFlight` Set) від подвійного кліку та стабільного криптографічно випадкового `crypto.randomUUID()` як `idempotency_key` на час ретраїв одного й того самого кошика.

---

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### Що вже зроблено на високому рівні (підтверджено читанням коду)
- **Zero XSS у всьому фронтенді:** `src/static/index.html`, усі 11 файлів `src/static/js/*.js` та `bank_service/src/static/{index.html,pay.html,bank.js}` мають **нуль** небезпечних HTML-ін'єкцій, `eval` або inline-обробників подій. Увесь DOM будується через безпечний фабричний хелпер `el()` (`src/static/js/state.js:419-457`, `bank_service/src/static/bank.js:6-24`).
- **Коректна `AbortController` + `seq`-охорона в Checkout 2.0 і POS:** `fetchCitiesLive`, `fetchWarehousesLive`, `fetchStreetsLive` (`src/static/js/checkout.js:339-447`) та `searchCustomersLive` (`src/static/js/admin.js:267-292`) скасовують попередні запити й відкидають застарілі відповіді.
- **Single-Flight Refresh Mutex:** `performTokenRefresh()` у `src/static/js/api.js:23-51` дедуплікує паралельні `401` через спільний `refreshPromise`, а `_retried` + `NO_REFRESH_PATHS` (`api.js:9-14,88-94`) виключають нескінченну рекурсію.
- **CSP + `X-Frame-Options: DENY` на обох сервісах:** `src/api.py:21-32,87-91` і `bank_service/src/bank_api.py:118-131` виставляють `script-src 'self'` і `frame-ancestors 'none'`.

### Виявлені дефекти, гонки та технічний борг

| # | Серйозність | Файл і рядки | Суть проблеми та наслідок |
|---|---|---|---|
| **1** | **High** | `src/static/js/catalog.js:599-658`, `src/static/js/api.js:187-193` | **Race Condition у живому пошуку товарів.** `runLiveSearch()` має debounce `220ms` (`catalog.js:690-693`), але **не використовує `AbortController` і `reqSeq`**, а `api.getProducts()` не приймає `{ signal }`. Повільний ранній запит може перезаписати результати нового. |
| **2** | **High** | `src/static/js/cart.js:24-25,87-111` | **Дублювання бізнес-правил із бекендом.** У `buildGuestCartSnapshot()` захардкоджені `FREE_DELIVERY_THRESHOLD = 4000`, `BASE_DELIVERY_FEE = 120` та вся таблиця `GUEST_PROMOS` (`CORPUS10`, `SUTURA500`, `LOT004`, `TERRAE1000`). Зміна тарифу чи промокоду в PostgreSQL призведе до розходження ціни між гостьовим кошиком і чекаутом. |
| **3** | **High** | `src/static/js/api.js:23-51,88-94` | **Примусовий logout при мережевому збої під час refresh.** У `performTokenRefresh()` блок `catch` (`api.js:44-46`) повертає `false` так само, як `401`. Далі `api.js:93` викликає `handleExpiredSession()` → `clearAuthSession()`, стираючи валідні токени користувача при короткому розриві Wi-Fi (тоді як `app.js:522-525` правильно розрізняє `401/403` і `5xx`). |
| **4** | **Medium** | `src/static/js/checkout.js:2181-2254` | **Паралельний race між `postMessage` і `setInterval` полінгом.** `bankPollTimer` (`checkout.js:2246-2252`) кожні 2с викликає `checkOrderPaidFromBank()` без `inFlight`-прапорця і без TTL-обмеження. Одночасний прихід `CORPUS_BANK_PAID` і тік таймера можуть двічі виконати `refreshAll()` і продублювати toast. Також `bindBankMessageListener()` (`checkout.js:2217-2222`) перевіряє `event.origin`, але **не перевіряє `event.source === bankPopup`**. |
| **5** | **Medium** | `bank_service/src/static/bank.js:498-510,605-619`, `bank_service/src/bank_api.py:42-51` | **Необмежений `targetOrigin` із `return_url`.** `resolveTargetOrigin(returnUrl)` бере будь-який `http(s)` origin із поля `return_url` інвойсу, бо `CreateInvoiceRequest.validate_return_url` перевіряє лише схему й хост, але не allowlist доменів мерчанта. Це відкриває ризик Open Redirect у кнопці повернення (`bank.js:534,650`) та витоку `bank_receipt_code`/`balance_after` через `postMessage`. |
| **6** | **Medium** | `bank_service/src/static/bank.js:103-118,198-235,698-699` | **Некерований polling дашборду банку.** `setInterval(() => loadDashboard({ notifyNew: true }), 4000)` не має захисту від накладання повільних запитів, не ставиться на паузу при `document.visibilityState === "hidden"`, а `bankFetch()` не підтримує `AbortSignal` / таймаут. |
| **7** | **Medium** | `src/static/js/app.js:144-174`, `src/static/js/admin.js:126-140` | **Гонки при перемиканні фільтрів.** `fetchCatalog()` (категорії/колекції) та `loadAdminTabData("orders")` (фільтри статусу/каналу/локації) не мають `AbortController`/`seq`. Швидке перемикання вкладок може відрендерити дані від попереднього фільтра. |
| **8** | **Low** | `src/static/js/state.js:6-8,187-190`, `src/static/js/account.js:286,460`, `src/static/js/checkout.js:329,2399-2424`, `bank_service/src/static/bank.js:179,586` | **Архітектурний борг контракту:** (a) JWT і `refresh_token` у `localStorage` (для prod краще `HttpOnly` cookie для refresh + in-memory access); (b) захардкоджені `http://127.0.0.1:8001` у `account.js:286,460` та `checkout.js:2565`; (c) `Math.random()` замість `crypto.randomUUID()` у `getStableIdempotencyKey()` (`checkout.js:329`); (d) inline `attrs: { style: ... }` у `checkout.js` і `bank.js` блокують прибирання `'unsafe-inline'` із CSP `style-src`. |

---

## 3. Бібліотека шаблонів і патернів (JS / HTTP / Security)

### Шаблон 1. Скасовуваний асинхронний пошук (`AbortController` + `seq` Guard)

```js
export function createLatestRequestRunner(fetcher) {
  let controller = null;
  let seq = 0;

  return async function run(params) {
    const currentSeq = ++seq;
    if (controller) controller.abort();
    controller = new AbortController();

    try {
      const data = await fetcher(params, { signal: controller.signal });
      if (currentSeq !== seq) return { stale: true, data: null };
      return { stale: false, data };
    } catch (err) {
      if (err?.name === "AbortError" || currentSeq !== seq) {
        return { stale: true, data: null };
      }
      throw err;
    }
  };
}
```

- **Коли застосовувати:** будь-який live-пошук, фільтрація списків або перемикання категорій/вкладок, де користувач може ініціювати новий запит до завершення попереднього (Code Smell: *Out-of-Order UI Overwrite*).
- **Коли НЕ застосовувати:** для мутацій (`POST /orders`, `POST /pay`, `DELETE`), де скасування клієнтського `fetch` **не відкочує** вже запущену транзакцію на сервері — там потрібні `inFlight`-лок і `Idempotency-Key`.
- **Куди лягає в CORPUS TERRAE / CORPUS BANK:** `src/static/js/catalog.js` (`runLiveSearch`), `src/static/js/app.js` (`fetchCatalog`), `src/static/js/admin.js` (`loadAdminTabData`), а також як уніфікація трьох контролерів у `src/static/js/checkout.js`.

### Шаблон 2. Single-Flight Token Refresh із розрізненням мережевого збою і `401`

```js
let refreshPromise = null;

async function refreshAccessToken(refreshToken) {
  if (!refreshToken) return { status: "expired" };
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      const res = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
        signal: AbortSignal.timeout(8000),
      });
      if (res.status === 401 || res.status === 403) return { status: "expired" };
      if (!res.ok) return { status: "transient_error" };
      const data = await res.json();
      return data?.access_token ? { status: "ok", data } : { status: "expired" };
    } catch {
      return { status: "transient_error" };
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}
```

- **Коли застосовувати:** коли SPA робить паралельні авторизовані запити з коротким `access_token` і ротацією `refresh_token` (вирішує *Refresh Token Reuse Storm* і *False Logout on Offline*).
- **Коли НЕ застосовувати:** якщо бекенд працює на server-side cookie-сесіях без клієнтського refresh-циклу або для публічних ендпоїнтів без `Authorization`.
- **Куди лягає в CORPUS TERRAE / CORPUS BANK:** `src/static/js/api.js:23-51,88-94` (`performTokenRefresh` + гілка `401` у `request()`).

### Шаблон 3. Безпечний `postMessage` Handshake (`origin` + `source` + schema)

```js
export function listenBankPaymentResult({ expectedWindow, allowedOrigins, onPaid }) {
  const controller = new AbortController();

  window.addEventListener(
    "message",
    (event) => {
      if (!allowedOrigins.has(event.origin)) return;
      if (expectedWindow && event.source !== expectedWindow) return;

      const msg = event.data;
      if (!msg || typeof msg !== "object" || msg.type !== "CORPUS_BANK_PAID") return;
      const orderId = Number(msg.order_id);
      if (!Number.isInteger(orderId) || orderId <= 0) return;

      onPaid({
        orderId,
        bankReceiptCode: typeof msg.bank_receipt_code === "string" ? msg.bank_receipt_code : null,
      });
    },
    { signal: controller.signal },
  );

  return () => controller.abort();
}
```

- **Коли застосовувати:** будь-яка cross-origin комунікація між магазином і зовнішнім hosted-шлюзом оплати (popup або iframe), коли треба прискорити UX без очікування наступного тіку полінгу.
- **Коли НЕ застосовувати:** для same-origin вкладок одного застосунку (краще `BroadcastChannel`) і **ніколи** як єдине джерело істини про оплату (фінальний статус завжди підтверджує серверний HMAC-вебхук + `GET /api/v1/orders`).
- **Куди лягає в CORPUS TERRAE / CORPUS BANK:** `src/static/js/checkout.js:2168-2224` (приймач із передачею посилання `popup`) та парний allowlist `return_url` origin у `bank_service/src/bank_api.py:42-51` + `bank_service/src/static/bank.js:498-510`.

### Шаблон 4. Керований Polling без накладання запитів + `Page Visibility`

```js
export function createSafePoller(taskFn, { intervalMs = 2000, maxDurationMs = 900_000 } = {}) {
  let timerId = null;
  let running = false;
  let stopped = true;
  let startedAt = 0;

  async function tick() {
    if (stopped || running) return;
    if (Date.now() - startedAt > maxDurationMs) {
      stop();
      return;
    }
    if (document.visibilityState === "hidden") {
      timerId = window.setTimeout(tick, intervalMs);
      return;
    }
    running = true;
    try {
      const done = await taskFn();
      if (done === true) {
        stop();
        return;
      }
    } finally {
      running = false;
      if (!stopped) timerId = window.setTimeout(tick, intervalMs);
    }
  }

  function start() {
    if (!stopped) return;
    stopped = false;
    startedAt = Date.now();
    timerId = window.setTimeout(tick, intervalMs);
  }

  function stop() {
    stopped = true;
    if (timerId) window.clearTimeout(timerId);
    timerId = null;
  }

  return { start, stop };
}
```

- **Коли застосовувати:** очікування асинхронного статусу оплати/вебхука або live-оновлення дашборду без WebSockets/SSE (вирішує *Request Pile-up* і *Zombie Background Polling*).
- **Коли НЕ застосовувати:** для високочастотних подій (<500ms) або чатів — там потрібен SSE (`EventSource`) або WebSocket; також не потрібен для разових запитів.
- **Куди лягає в CORPUS TERRAE / CORPUS BANK:** `src/static/js/checkout.js:2158-2254` (очікування оплати `CORPUS BANK` із TTL 15 хв = резерв замовлення) та `bank_service/src/static/bank.js:698-699` (оновлення дашборду банку).

---

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чому debounce у пошуку не вирішує race condition і як це виправити?**  
   *Еталон (35 сек):* Debounce лише відкладає старт запиту, але не гарантує порядок відповідей мережі. Якщо запит `"Bas"` пішов раніше й завис на 800 мс, а `"Basalt"` повернувся за 100 мс, старий результат затре новий. У нашому `checkout.js` ми вирішили це подвійним захистом: `AbortController.abort()` скасовує попередній `fetch` на рівні мережі, а монотонний лічильник `reqSeq` гарантує, що навіть якщо відповідь встигла дійти в чергу мікротасків, вона буде проігнорована. У `catalog.js` (`runLiveSearch`) це треба додати за тим самим шаблоном.

2. **Що станеться при ротації Refresh Token, якщо на сторінці одночасно впадуть 3 запити з `401`?**  
   *Еталон (35 сек):* Без координації кожен із трьох запитів викличе `/api/v1/auth/refresh` з тим самим старим `refresh_token`. Перший успішно зробить ротацію, а другий і третій сервер сприйме як **Refresh Token Reuse Attack** і відкличе всю сесію користувача. У `src/static/js/api.js` ми застосували патерн **Single-Flight Mutex**: зберігаємо активний `refreshPromise` у замиканні, усі паралельні `401` чекають один і той самий проміс, а потім кожен робить рівно один ретрай (`_retried: true`) із новим `access_token`.

3. **Чому не можна довіряти `postMessage` навіть після перевірки `event.origin`?**  
   *Еталон (35 сек):* По-перше, на тому самому `origin` може бути відкрита інша вкладка або скомпрометований скрипт, тому MDN радить додатково звіряти `event.source === expectedPopup` і валідувати схему `event.data`. По-друге, у платіжному флоу (`CORPUS TERRAE` ↔ `CORPUS BANK`) `postMessage` — це лише **UI-тригер** для миттєвого оновлення екрана, але не доказ оплати. Реальний перехід замовлення у статус `paid` відбувається тільки після серверного `HMAC-SHA256` вебхука, а фронтенд після `postMessage` усе одно звіряється з `GET /api/v1/orders`.

4. **У чому небезпека дублювання промокодів і тарифів доставки в JS гостьового кошика?**  
   *Еталон (30 сек):* Це порушення **Single Source of Truth**. У `src/static/js/cart.js` зараз захардкоджені `FREE_DELIVERY_THRESHOLD = 4000`, `120 UAH` і 4 промокоди для гостя. Якщо бізнес змінить поріг або вимкне промокод у PostgreSQL, гість побачить одну суму в кошику й іншу на чекауті, плюс JS рахує в `Number` (IEEE 754), а бекенд — у `Decimal`. Правильно перенести розрахунок у stateless-ендпоїнт на кшталт `POST /api/v1/cart/preview`.

5. **Чому `setInterval` з `async`-функцією — антипатерн для полінгу статусу оплати?**  
   *Еталон (30 сек):* `setInterval` запускає наступний виклик за фіксованим годинником, не чекаючи завершення попереднього `Promise`. При повільній мережі або перевантаженні БД запити починають накладатися, множачи навантаження на сервер і створюючи гонки оновлення UI. Замість нього використовують рекурсивний `setTimeout` у блоці `finally`, паузу при `document.visibilityState === "hidden"` і максимальний TTL полінгу.

---

## 5. Апгрейд AI-вчителя та AI-кодера (для `.agents/skills/` і методики навчання)

### Конкретні правила для `.agents/skills/corpus-storefront-ui` та `python-backend-cheatsheets`
1. **Правило `Abortable-Read-by-Default`:** додати в `corpus-storefront-ui` чекліст — кожен метод читання в `api.js`, який викликається на `input`, `change` або перемикання табів (`getProducts`, `adminGetOrders`, `searchCities`), **мусить** приймати `{ signal }` і викликатися через `createLatestRequestRunner`.
2. **Правило `Zero-Business-Math-in-JS`:** заборонити хардкод тарифів, промокодів і формул знижок у `src/static/js/`. Якщо гостьовому UI потрібен прев'ю-розрахунок — створювати тонкий read-only серверний контракт (`POST /api/v1/cart/preview`), щоб єдиним калькулятором лишався `src/logic/pricing.py` на `Decimal`.
3. **Правило `CSP-Strict-No-Inline-Style`:** доповнити фронтенд-перевірку (`src/static/AGENTS.md`) грепом не лише на `innerHTML`, а й на `style:` / `style=` у JS-фабриках `el()`, щоб прибрати `'unsafe-inline'` із `style-src` у `src/api.py` і `bank_service/src/bank_api.py`.
4. **Правило `Origin-Allowlist-End-to-End`:** зафіксувати у `corpus-storefront-ui` та `bank_service/AGENTS.md` вимогу не хардкодити `http://127.0.0.1:8001` у JS і перевіряти `return_url` у банку за білим списком дозволених `origin` мерчанта (захист від Open Redirect і витоку через `postMessage`).

### Що покращити в методиці навчання Святослава (`corpus-mentor-curriculum`)
- **Вправа «Зламай свій Async UI через DevTools Network Throttling»:** замість теорії про Event Loop дати 10-хвилинну практику в Chrome DevTools (Slow 3G + швидкий ввід у пошук `catalog.js` і клік по категоріях у `app.js`), щоб наживо побачити Out-of-Order баг, а потім закрити його через `AbortController` + `seq`.
- **Контрактний чекліст перед кожною фічею (Backend ↔ Frontend):** привчати починати задачу не з коду, а з 4 рядків контракту: *Endpoint + Status Codes (`401/402/409/422`) + Ідемпотентність + Джерело правди (де рахуються гроші й статуси)*. Це прямо закриває перехід Strong Junior → Middle.
