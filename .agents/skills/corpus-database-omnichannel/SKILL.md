---
name: corpus-database-omnichannel
description: >-
  Schema, PostgreSQL 18 rules, omnichannel inventory/supply-chain logic, data
  preservation guardrails, and FigJam ER diagram details for CORPUS TERRAE's
  21-table `store_db`. Activate whenever inspecting or modifying `schema.sql`,
  `seed.py`, SQL queries, transactions, stock/supply flows, or the Figma ERD.
---

# CORPUS TERRAE — Омніканальна БД PostgreSQL 18 (21 таблиця) і FigJam ERD

## 1. Підключення, ролі СУБД і захист даних користувача (КРИТИЧНО)
- **Локальна БД (Homebrew PG18):** база `store_db`, Unix-сокет `/tmp` (`User: mac`, superuser), TCP `127.0.0.1:5432` (`scram-sha-256`, наприклад `corpus_app` / `corpus_app_dev_pass`).
- **Docker БД (OrbStack PG18):** порт `127.0.0.1:5433`, база `store_db`, superuser `postgres` / `postgres_dev_super`, застосунок `api` підключається під least-privilege роллю `corpus_app` (`NOSUPERUSER`, лише DML; DDL робить одноразовий контейнер `migrate`).
- **Ролі СУБД (`src/db/roles.sql`):** `corpus_app` (DML-only для бекенду), `corpus_readonly` (`SELECT`-only для аналітики).
- **ЗАБОРОНЕНО робити `DROP DATABASE` / `TRUNCATE users`:** у локальній `store_db` живуть реальні акаунти користувача (`hmarasvatoslav@gmail.com` + збережена адреса) та його замовлення.
- Усі зміни схеми — тільки неруйнівні (`CREATE TABLE IF NOT EXISTS`, `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`).

## 2. Карта всіх 25 фізичних таблиць (`src/db/schema.sql`, 3NF, 26 індексів)
1. **Користувачі (3):** `users` (роздільне ПІБ, `role`: `customer|manager|merchandiser|admin`, `customer_tier`: `standard|vip`, `location_id` FK для менеджерів, `failed_login_attempts`/`locked_until`), `refresh_tokens` (атомарна ротація `FOR UPDATE`, `revoked_at`), `addresses` (ref-коди НП, роздільне ПІБ/телефон отримувача).
2. **Каталог, Колекції (M:N), Lookbook і PIM (8):** `categories` (5 категорій), `products` (`status`: `draft|in_review|published|archived`, `created_by_user_id`), `product_variants` (SKU, залишки в `inventory`), `product_images` (`/static/assets/images/ct-*.png` + `/uploads/`), `collections` (`status`: `draft|in_review|published|archived`, `release_at`), `collection_products` (`M:N`), `lookbooks` (6 образів), `lookbook_products` (`M:N`).
3. **Склад і 4 фізичні простори (3):** `locations`, `inventory`, `stock_transfers`.
4. **Постачальники (3):** `suppliers`, `purchase_orders`, `purchase_order_items`.
5. **Замовлення, оплата, фіскалізація і події (8):** `cart_items`, `promo_codes`, `orders`, `order_items`, `shipments`, `payments`, `fiscal_receipts`, `outbox_events`.
- **Демо-генератор:** `src/db/seed_demo_data.py` (`make seed-demo` / `make docker-seed-demo`) неруйнівно додає 35 українських покупців і ~72 історичні замовлення.

## 3. SQL-пастки та бізнес-правила
- **Онлайн-доставка (`delivery`):** резервується/списується зі складу `WH-KYIV-HUB`. Безкоштовно від 4 000 UAH, інакше 120 UAH.
- **Самовивіз (`pickup`):** завжди 0 UAH, резервується строго в обраному просторі. При нестачі — `ConflictError` (`HTTP 409`).
- **Пастка PostgreSQL `FOR UPDATE`:** НІКОЛИ не писати `LEFT JOIN inventory ... FOR UPDATE OF inv`. Блокувати окремим запитом: `SELECT variant_id, stock_qty, reserved_qty FROM inventory WHERE location_id = %s AND variant_id = ANY(%s) ORDER BY variant_id FOR UPDATE`.
- **Захист від N+1:** пакетні запити `ANY(%s)` + групування в `dict`.

## 4. Логічна ER-діаграма у FigJam
- **URL дошки:** `https://www.figma.com/board/S39cEO4LStL0wJVVW077fY` (`fileKey: S39cEO4LStL0wJVVW077fY`).
- Для конекторів `TABLE` у FigJam завжди використовувати `magnet: 'TOP' | 'BOTTOM' | 'LEFT' | 'RIGHT'`.
