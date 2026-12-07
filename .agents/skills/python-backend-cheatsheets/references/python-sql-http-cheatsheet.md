# Шпаргалка Python Backend: Python · HTTP/REST · PostgreSQL 18 · Security

> Компактний 80/20 довідник для розробки та співбесід Strong Junior / Junior+.

## 1. Python 3.12+ — Складність структур даних і шаблони

| Операція | `list` | `dict` / `set` | `collections.deque` |
|---|---|---|---|
| Індексація `a[i]` | `O(1)` | `O(1)` (за ключем) | `O(N)` у середині, `O(1)` з країв |
| Пошук `x in a` | **`O(N)`** | **`O(1)`** avg | `O(N)` |
| Додати в кінець `append` | `O(1)` amortized | `O(1)` avg | `O(1)` |
| Вставка/видалення з початку `pop(0)` | **`O(N)`** | — | **`O(1)`** (`popleft`) |
| Сортування `sorted()` (Timsort) | `O(N log N)` | — | — |

```python
# Точні гроші (НІКОЛИ float!)
from decimal import Decimal, ROUND_HALF_UP

amount = Decimal("4000.00").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

# Час завжди з UTC timezone
from datetime import datetime, timezone

now = datetime.now(timezone.utc)

# Дедуплікація зі збереженням порядку за O(N)
unique_ids = list(dict.fromkeys(raw_ids))

# Constant-time перевірка HMAC / API-ключа
import hmac

is_valid = hmac.compare_digest(actual.encode("utf-8"), expected.encode("utf-8"))
```

## 2. HTTP / REST API — Матриця методів і статус-кодів

| Метод | Безпечний (read-only)? | Ідемпотентний? | Типове застосування |
|---|---|---|---|
| `GET` | Так | Так | Читання ресурсів (НІКОЛИ не змінювати БД на `GET`!) |
| `POST` | Ні | Ні (потрібен `Idempotency-Key`) | Створення замовлення, інвойсу, оплата, логін |
| `PUT` | Ні | Так | Повна заміна ресурсу |
| `PATCH` | Ні | Залежить (зазвичай так) | Часткове оновлення (статус, ціна, заморозка картки) |
| `DELETE` | Ні | Так | Видалення ресурсу (позиція кошика, адреса, сесія) |

| Код | Коли повертати (не плутати на співбесіді!) |
|---|---|
| `200 OK` | Успішне читання або оновлення |
| `201 Created` | Створено новий ресурс (замовлення, товар, інвойс) |
| `204 No Content` | Успішне видалення без тіла відповіді |
| `400 Bad Request` | Порушення бізнес-правила (порожній кошик, прострочений промокод) |
| `401 Unauthorized` | Немає/прострочений/підроблений JWT або `X-Merchant-Key` / HMAC (*хто ти?*) |
| `402 Payment Required` | Банк відхилив оплату (недостатньо коштів, картка заморожена) |
| `403 Forbidden` | Користувач відомий, але роль/власник не має прав (*тобі сюди не можна!*) |
| `404 Not Found` | Ресурс не існує (або прихований чужий ресурс проти IDOR) |
| `409 Conflict` | Конфлікт стану (нестача товару на складі, дубль email/slug, вже оплачено, невалідний перехід стану) |
| `422 Unprocessable Entity` | Помилка валідації схеми Pydantic (неправильний тип, довжина, regex) |
| `429 Too Many Requests` | Перевищено Rate Limit або lockout після невдалих логінів |

## 3. PostgreSQL 18 — Транзакції, Блокування та Індекси

- **Запобігання Deadlock при блокуванні кількох рядків:** завжди сортуй ID в одному канонічному порядку!
  ```sql
  SELECT id, stock_qty, reserved_qty
  FROM inventory
  WHERE location_id = %s AND variant_id = ANY(%s)
  ORDER BY variant_id
  FOR UPDATE;
  ```
- **Воркер черги (Outbox / Jobs):**
  ```sql
  SELECT id, event_type, payload
  FROM outbox_events
  WHERE status = 'pending'
  ORDER BY id
  LIMIT 50
  FOR UPDATE SKIP LOCKED;
  ```
- **Ніколи `FOR UPDATE` на nullable-сторону `LEFT JOIN`** — Postgres кине `FeatureNotSupported`.
- **Індекси 80/20:**
  - `B-Tree` (дефолт): `=`, `<`, `>`, `BETWEEN`, `ORDER BY`, `LIKE 'prefix%'`.
  - **Composite `(a, b)`:** працює для `WHERE a = ?` та `WHERE a = ? AND b = ?`, але НЕ для самого `WHERE b = ?` (правило лівого префікса!).
  - **Partial (`WHERE status = 'pending'`):** мізерний індекс тільки для гарячих активних рядків (`idx_outbox_pending`).
  - **GIN + `pg_trgm` / `tsvector`:** швидкий повнотекстовий пошук по каталогу.
- **Профілювання:** `EXPLAIN (ANALYZE, BUFFERS) SELECT ...` — шукай небажаний `Seq Scan` на великих таблицях і велику кількість `shared hit/read`.

## 4. Безпека Web & API — Мінімальний продакшен-чекліст

1. **SQL Injection:** 100% параметризовані запити (`%s` / `psycopg.sql.Identifier`), нуль f-string у SQL.
2. **XSS:** 0 `.innerHTML`, лише `textContent` / `createElement` + суворий `Content-Security-Policy` + `rel="noopener noreferrer"`.
3. **Auth:** Argon2id (або PBKDF2 ≥ 600k), короткий Access JWT (15–30 хв), Refresh Token Rotation + Reuse Detection, перевірка власника (IDOR) у кожному `GET/PATCH/DELETE` по ID.
4. **Webhooks:** підпис `HMAC-SHA256`, перевірка через `hmac.compare_digest()`, перевірка timestamp-вікна (`±5 хв`), таблиця дедуплікації / ідемпотентна обробка.
5. **Uploads:** перевірка розміру, magic bytes, рандомне ім'я файлу, перевірка `target.resolve().is_relative_to(base.resolve())`.
