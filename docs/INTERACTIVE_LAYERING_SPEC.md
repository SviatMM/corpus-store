# LOT 005 · BASALT — Interactive Layering Lookbook & Winter Drop Spec

> Продуктово-технічна специфікація для реалізації інтерактивного пошарового Lookbook (Hotspot → Full-Body Portrait → Layered Kit) у `corpus-store` (Backend + Frontend).

---

## 1. Продуктова механіка (UX Flow)

1. **Кампейн-сцена (`Lookbook Scene`):**
   - Користувач бачить атмосферне широкоформатне фото сцени (наприклад, лісовий табір біля гелікоптера, вершниця вночі перед панельками, альпініст у сніжному кулуарі).
   - На сцені розміщені інтерактивні зони/точки (`Subjects`) поверх конкретних людей у кадрі.
2. **Hover (Наведення на людину):**
   - Кадр плавно наближається (`transform: scale(...)` з `transform-origin: x_pct% y_pct%`), підсвічується мітка персонажа та коротка підказка образу (наприклад, `SUBJECT 01 · EXPEDITION CAMP KIT`).
3. **Click (Клік по людині):**
   - Спрацьовує коротка анімація висвітлення/спалаху (editorial flash transition).
   - Відкривається **Split-View (розбір персонажа)**:
     - **Ліворуч:** студійний / польовий портрет **цієї самої людини в повний зріст** (фронтальний або 3/4 ракурс, де чітко видно посадку екіпірування).
     - **Праворуч:** повний **пошаровий список товарів (Layering Breakdown)**, у які вдягнена ця людина — від базового шару до зовнішньої оболонки та аксесуарів, з можливістю обрати розмір і додати в кошик окрему річ або весь комплект.

---

## 2. Необхідні зміни на Бекенді (`corpus-store`)

Поточна схема (`src/db/schema.sql`) має `lookbooks` (одне `image_url`) та пласку таблицю `lookbook_products (lookbook_id, product_id, sort_order)`. Для нової механіки потрібно:

1. **Неруйнівна міграція БД (`src/db/schema.sql` + `alembic`):**
   - Таблиця `lookbook_subjects`:
     - `id BIGSERIAL PRIMARY KEY`
     - `lookbook_id BIGINT NOT NULL REFERENCES lookbooks(id) ON DELETE CASCADE`
     - `code TEXT NOT NULL` (наприклад, `CAMP-ALPINIST-01`)
     - `title TEXT NOT NULL` (наприклад, `Альпініст біля кострища · -20°C`)
     - `portrait_image_url TEXT NOT NULL` (шлях до фото в повний зріст `/static/assets/images/...`)
     - `hotspot_x NUMERIC(5,2) NOT NULL` (`0.00..100.00` у %)
     - `hotspot_y NUMERIC(5,2) NOT NULL` (`0.00..100.00` у %)
     - `zoom_scale NUMERIC(3,2) NOT NULL DEFAULT 1.25`
     - `sort_order INTEGER NOT NULL DEFAULT 0`
   - Таблиця `lookbook_subject_items`:
     - `id BIGSERIAL PRIMARY KEY`
     - `subject_id BIGINT NOT NULL REFERENCES lookbook_subjects(id) ON DELETE CASCADE`
     - `product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE`
     - `layer_group TEXT NOT NULL` (`'base' | 'mid' | 'shell' | 'insulation' | 'footwear' | 'accessories'`)
     - `layer_order INTEGER NOT NULL DEFAULT 0` (порядок вдягання від тіла назовні)
     - `layer_note TEXT NOT NULL DEFAULT ''` (наприклад, `"Нижній шар під самоскиди"`)
2. **API-контракти (`src/routers/catalog.py` та `src/routers/catalog_studio.py`):**
   - Публічний `GET /api/v1/catalog/lookbooks` (або розширення існуючого каталожного ендпоінта) має повертати масив `subjects` для кожного lookbook-образу, а всередині — `items`, згруповані/відсортовані за `layer_order`.
   - Студія каталогу (`/api/v1/studio/lookbooks/{id}/subjects`) — CRUD для додавання персонажів, координат хотспотів, портретів та пошарової прив'язки товарів.

---

## 3. Необхідні зміни на Фронтенді (`src/static/`)

Дотримуючись дизайн-системи CORPUS TERRAE (нуль `.innerHTML`, `0px` архітектурна геометрія, CENERE + Parchment токени):

1. **Інтерактивний контейнер сцени (`Lookbook Stage`):**
   - Обгортка з `overflow: hidden`, зображення з `will-change: transform` та `transition: transform 0.45s cubic-bezier(...)`.
   - На `pointerenter` по хотспоту — задаємо `transform-origin: ${x}% ${y}%` і `transform: scale(${zoom_scale})`.
   - На `click` — запускаємо коротку CSS-анімацію спалаху/висвітлення (`@keyframes flashReveal`) і відкриваємо Split-View.
2. **Split-View («Пошаровий розбір образу»):**
   - **Ліва колонка (sticky):** `portrait_image_url` у повний зріст + кнопка повернення до загальної сцени або перемикач між іншими персонажами цієї ж сцени.
   - **Права колонка (scrollable):** картки товарів, згруповані за шарами:
     - `01 · BASE LAYER` (термокофта, термоштани, шкарпетки)
     - `02 · MID LAYER` (фліс, утеплені штани-самоскиди)
     - `03 · OUTER & SHELL` (мембранна куртка, пуховик)
     - `04 · HEAD, HANDS, FOOTWEAR & GEAR` (шапка/балаклава, маска, рукавиці, черевики, рюкзак)
   - Швидкий вибір розміру та кнопка **«Додати в кошик»** на кожному шарі + опція **«Додати весь комплект»**.

---

## 4. Повний склад зимово-гірської колекції `LOT 005 · BASALT`

> У чернетці `LOT 005` вже є: `Плащ-пончо Obsidian Storm` (`draft`) та `Шорти-карго Feldspar Ripstop` (`in_review`). Нижче — новий зимовий/гірський дроп (сніг, сноуборд, лижі, альпінізм).

### А. Сцена 1 — «Нічний спалах · Вершниця на природі» (легкий незимовий технічний образ)
- **Сцена:** Жінка на білому коні на дибах на темній природі (гірська полонина / край темного лісу, без міста й без снігу) вночі, прямий жорсткий спалах, прохолодна міжсезонна погода.
- **Персонаж (`SUBJECT 01` — повний зріст + пошаровий розбір, незимовий комплект):**
  1. `BASE` — **Лонгслів Light Tech Mesh Top** (`Chalk / Bone`, ~4 200 UAH)
  2. `BASE` — **Шкарпетки Trail Crew Socks** (`Bone / Ash`, ~950 UAH)
  3. `SHELL` — **Вітрівка-анорак Calce Light Shell** *(тонкий незимовий рипстоп)* (`Chalk White`, ~12 800 UAH)
  4. `SHELL` — **Легкі технічні штани Alabaster Ripstop** (`Ice Ash`, ~9 600 UAH)
  5. `ACCESSORIES` — **Легкий каптур-гейтор Nivis Light Hood** (`Chalk White`, ~2 600 UAH)
  6. `ACCESSORIES` — **Тонкі рукавиці Trail Tactile Gloves** (`Basalt Black`, ~2 900 UAH)
  7. `FOOTWEAR` — **Трейлові черевики Solum Trail Low** (`Bone / Basalt`, ~13 900 UAH)

### Б. Сцена 2 — «Лісовий табір · Гелікоптер і кострище» (сутінки, альпіністи без наметів)
- **Сцена:** Сутінки, старий гелікоптер на лісовій галявині, невисоке металеве кільце-вогнище, навколо сидять альпіністи.
- **Персонаж (`SUBJECT 02` — Альпініст біля вогнища, повний зріст + максимальне утеплення):**
  1. `BASE` — **Термокофта Merino Core 260 Top** (`Basalt Black`, ~4 800 UAH)
  2. `BASE` — **Термоштани Merino Core 260 Legging** (`Basalt Black`, ~4 400 UAH)
  3. `BASE` — **Термошкарпетки Summit Merino Socks** (`Basalt / Rust`, ~1 200 UAH)
  4. `MID` — **Фліс-куртка Polartec Pyro** (`Ash / Rust`, ~7 800 UAH)
  5. `MID` — **Утеплені штани-самоскиди Bivouac Primaloft** (`Obsidian`, ~10 400 UAH)
  6. `SHELL` — **Куртка-хардшелл Couloir 3L Pro** (`Charcoal / Basalt`, ~19 800 UAH)
  7. `INSULATION` — **Експедиційний пуховик Magma 800 Down** *(одягнений поверх мембрани в таборі)* (`Basalt / Charcoal`, ~23 500 UAH)
  8. `ACCESSORIES` — **Шапка-біні Ridge Ribbed Beanie** (`Charcoal`, ~2 400 UAH)
  9. `ACCESSORIES` — **Рукавиці-краги Talus 3L Mittens** (`Basalt Black`, ~4 200 UAH)
  10. `FOOTWEAR` — **Зимові черевики Glacier Vibram** (`Basalt Black`, ~17 900 UAH)

### В. Сцена 3 — «Сніжний кулуар · Сходження/Спуск» (туман, скелі, сноуборд/лижі)
- **Сцена:** Сходження/спуск у вузькому засніженому кулуарі в густому тумані, спорядження на рюкзаку.
- **Персонаж (`SUBJECT 03` — Фрірайдер у кулуарі, повний зріст + гірський комплект):**
  1. `BASE` — **Термокофта Merino Core 260 Top** + **Термоштани** + **Термошкарпетки Summit**
  2. `MID` — **Фліс-куртка Polartec Pyro** (`Moss / Ash`, ~7 800 UAH)
  3. `SHELL` — **Куртка-хардшелл Couloir 3L Pro** (`Moss Olive`, ~19 800 UAH)
  4. `SHELL` — **Напівкомбінезон Piste 3L Bib** (`Basalt / Moss Olive`, ~14 600 UAH)
  5. `ACCESSORIES` — **Фрірайд-шолом Vertex Alpine** (`Basalt Matte`, ~6 400 UAH)
  6. `ACCESSORIES` — **Маска-ґоґли Sutura Frost Goggles** (`Smoked Mirror`, ~5 900 UAH)
  7. `ACCESSORIES` — **Лавинний рюкзак Ridge 28L Ski/Board** (`Basalt Black`, ~11 200 UAH)
  8. `ACCESSORIES` — **Рукавиці-краги Talus 3L Mittens** (`Basalt Black`, ~4 200 UAH)
  9. `FOOTWEAR` — **Зимові черевики Glacier Vibram** (`Basalt Black`, ~17 900 UAH)

---

## 5. План генерації зображень (Asset Pipeline)

1. **3 головні кампейн-сцени (Lookbook):**
   - `look-07-equus-night.webp` — жінка на білому коні вночі перед панельками в нашому білому комплекті (`Calce 3L`, `Nivis Hood`, `Alabaster Wide`).
   - `look-08-heli-camp.webp` — сутінки, лісова галявина, гелікоптер, низьке металеве кільце-кострище, альпіністи навколо вогню в нашому табірному екіпі (`Magma 800`, `Bivouac`, `Glacier`).
   - `look-09-couloir-mist.webp` — сніжний кулуар у тумані, райдер у `Couloir 3L Pro` (`Moss Olive`), `Piste 3L Bib` та з рюкзаком `Ridge 28L`.
2. **3 портрети персонажів у повний зріст (`Full-Body Subject Portraits`):**
   - `subject-01-equus-full.webp` (та сама жінка з коня, у повний зріст)
   - `subject-02-camp-full.webp` (альпініст із табору біля гелікоптера, у повний зріст)
   - `subject-03-couloir-full.webp` (райдер із кулуара, у повний зріст)
3. **Продуктові картки (`Product Shots`):**
   - Окремі чисті фото кожного з ~16 товарів колекції на єдиному темному/архівному фоні в естетиці `CORPUS TERRAE`.
