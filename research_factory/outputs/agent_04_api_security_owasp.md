# Агент #4 · AppSec & OWASP API Top 10 (Blue Team Audit)

> **Лінза:** `C + G + J` (*OWASP API Security Top 10 (2023)*, *Hacking APIs* — Corey Ball, *Cybersecurity Architect's Handbook*, *FastAPI: Modern Python Web Development* — Bill Lubanovic, *FastAPI Security Docs*, *2024 Backend Roadmap*).  
> **Режим:** виключно Blue Team / Defensive AppSec, Read-Only аудит `CORPUS TERRAE` + `CORPUS BANK`.

---

## 1. Концентрат із моєї лінзи (8 інженерних правил Strong Junior → Middle)

1. **Авторизація на рівні об'єкта завжди в SQL, а не «потім у Python» (`API1:2023 BOLA/IDOR`).**  
   За *OWASP API Top 10 (2023)* та *Hacking APIs* (Corey Ball), перевірка власника (`WHERE id = %s AND user_id = %s`) має бути вбудована в сам запит мутації або читання. Повертайте однаковий `404 Not Found` як для неіснуючого ID, так і для чужого ресурсу, щоб не створювати оракул існування записів.
2. **Автентифікація ≠ Авторизація: розділяй `401` і `403`, ізолюй функції за ролями (`API2` + `API5:2023 BFLA`).**  
   За *FastAPI Security Docs* і Lubanovic, ролі варто закріплювати декларативно через `Depends(require_roles(...))` і `HTTPBearer` (щоб схема відображалася в OpenAPI), але **окремо** перевіряти бізнес-межі станів (наприклад, що `merchandiser` не може змінювати ціну вже опублікованого товару).
3. **Refresh Token Rotation без Reuse Detection — це напівзахист (`API2:2023`).**  
   Якщо клієнт повторно пред'являє вже відкликаний (`revoked_at IS NOT NULL`) refresh-токен, це ознака перехоплення сесії. Стандарт OAuth 2.0 Security BCP вимагає не просто повернути `401`, а **негайно відкликати всю сім'ю токенів (`token_family_id`) або всі активні сесії користувача** і залогувати інцидент.
4. **Захист від перебору паролів має два незалежні контури: Per-Account Lockout + IP/Sliding-Window Rate Limiting (`API4:2023`).**  
   Блокування акаунта в БД після 5 спроб зупиняє brute-force одного email, але безсиле проти Password Spraying (1 пароль × 10 000 акаунтів) та DoS на CPU при хешуванні або завантаженні файлів. Rate Limiter на вході (Redis sliding window / reverse proxy) обов'язковий для `/auth/*` і `/media/upload`.
5. **HMAC-вебхуки без прив'язки Timestamp вразливі до Replay Attack (`API8` / `API10:2023`).**  
   За *Cybersecurity Architect's Handbook*, перевірка лише `HMAC(secret, raw_body)` підтверджує автентичність тіла, але не свіжість запиту. Підписувати треба `f"{timestamp}.{raw_body}"` і відхиляти запити старші за ±300 секунд (плюс перевіряти `hmac.compare_digest` у constant-time).
6. **Mass Assignment і Excessive Data Exposure — дві сторони однієї медалі (`API3:2023 BOPLA`).**  
   Вхідні Pydantic-схеми мають працювати за принципом `extra="forbid"` (явний whitelist полів), а вихідні відповіді — обмежуватися строгим `response_model`, щоб випадково не повернути зайві поля БД чи чужі платіжні картки.
7. **Завантаження файлів = недовірений бінарний потік (`API4` + `API8:2023`).**  
   Довіряти `filename` чи заголовку `Content-Type` не можна. Захист складається з 5 шарів: (а) ліміт розміру тіла ще до декодування, (б) генерація серверного UUID-імені, (в) перевірка magic bytes + перекодування зображення, (г) `Path.resolve().is_relative_to(...)` проти Path Traversal, (ґ) `X-Content-Type-Options: nosniff`.
8. **Defense in Depth на рівні інфраструктури: сегментація мереж і Least Privilege (`API8` + `API9:2023`).**  
   За *2024 Backend Roadmap* і *Cybersecurity Architect's Handbook*, патерн Database-per-Service втрачає зміст, якщо всі контейнери сидять в одній Docker-мережі й ходять у БД під superuser. Бази даних повинні жити в `internal: true` мережах без доступу сусідніх сервісів, а `/docs` має вимикатися у `production`.

---

## 2. Глибокий аудит моєї зони коду (перевірені знахідки з `file:line`)

### Що вже реалізовано сильно (добра інженерна база)
- **BOLA/IDOR на замовленнях і адресах:** усі критичні SQL-запити жорстко прив'язані до `user_id` (`src/repositories/order_repo.py:513,646,738,998`; `src/repositories/user_repo.py:293,323`) і повертають уніфікований `404`, не видаючи чужих ID.
- **Захист від Timing Attack і User Enumeration:** `verify_password_dummy()` (`src/core/security.py:83-88`, виклик у `src/services/auth_service.py:53-55`), `hmac.compare_digest()` у `src/core/security.py:79,144`, `src/services/bank_client.py:31` та `bank_service/src/crypto.py:25` (`_authenticate_merchant` у `bank_service/src/service.py:189-214` проходить усіх мерчантів без раннього виходу).
- **Завантаження медіа та Path Traversal:** `src/services/studio_service.py:33-69,179-194` перевіряє magic bytes PNG/JPEG/WebP, строгий `base64.b64decode(..., validate=True)`, ліміт `100B..5MB`, UUID-імена та `target_path.resolve().is_relative_to(UPLOADS_DIR.resolve())`.
- **PCI DSS SAQ-A та HTTP-заголовки:** `bank_service` не зберігає й не логує PAN/CVV (лише `brand`, `last4`, `exp_month`, `exp_year`). У `src/api.py:84-89` і `bank_service/src/bank_api.py:107-122` налаштовані `CSP`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, а CORS у `bank_api.py:77-85` має точний whitelist origin.

### Критичні та високі дефекти (знахідки аудиту)

| Пріоритет | OWASP | Файл і рядки | Суть проблеми та захисний ризик |
|---|---|---|---|
| **HIGH** | `API1` / `API2` / `API5` | `bank_service/src/bank_api.py:148-218`, `bank_service/src/service.py:372-390` | **Відсутня автентифікація клієнтських/адмінських роутів банку:** `/api/v1/dashboard`, `/api/v1/accounts/{id}/topup`, `/api/v1/cards/{id}/freeze`, `/api/v1/events/recent` відкриті без токена. `GET /api/v1/invoices/{id}` повертає список **усіх** клієнтських карток і балансів (`service.py:372-390`), а `POST /pay` списує будь-який `card_id` без перевірки власника. |
| **HIGH** | `API4:2023` | `src/routers/auth.py:17-48`, `src/routers/catalog_studio.py:93-99`, `src/api.py:64-92` | **Нульовий HTTP Rate Limiting:** немає обмеження запитів за IP/ключем на `/auth/login`, `/auth/register`, `/auth/refresh` і `/studio/media/upload`. Per-account lockout (`src/services/auth_service.py:72`) не захищає від password spraying, масової реєстрації чи виснаження диска 5 МБ файлами. |
| **HIGH** | `API8:2023` | `docker-compose.yml:30,74,127,146,158,177,184-185` | **Плоска Docker-мережа та superuser у банку:** усі 5 контейнерів в одній мережі `corpus_net` (`api` має мережевий доступ до `bank-db:5432`, а `bank` — до `db:5432`). Сервіс `bank` ходить у `bank_db` під superuser `bank_admin` (лінія 158) і **не отримує `APP_ENV`** (лінії 157-166), тому перевірка `app_env == "production"` у `bank_service/src/config.py:34` у контейнері не спрацює. |
| **MEDIUM** | `API2:2023` | `src/repositories/user_repo.py:199-215` | **Немає Refresh Token Reuse Detection:** при повторній подачі вже відкликаного токена (`revoked_at is not None`, лінія 206) кидається `401`, але активні токени цього `user_id` не відкликаються — вкрадена сесія лишається живою. |
| **MEDIUM** | `API8` / `API10` | `src/routers/webhooks.py:11-26`, `src/services/bank_client.py:16-31`, `bank_service/src/crypto.py:9-17` | **Неповний захист від Webhook Replay:** банк передає `X-Corpus-Bank-Timestamp` (`bank_service/src/service.py:144`), але він **не включений у HMAC-підпис** (`crypto.py:12`) і **ігнорується** при прийомі вебхука (`webhooks.py:13`). Ідемпотентність у `order_repo.py:846` захищає від подвійного списання `paid`, але старі `declined`-вебхуки можна повторювати безкінечно. |
| **MEDIUM** | `API5:2023` | `src/routers/catalog_studio.py:102-108`, `src/repositories/studio_repo.py:381-409,648-660,761-824` | **Прогалина RBAC `merchandiser` vs `admin`:** `merchandiser` не може змінити *статус* опублікованого товару, але може через `PATCH /api/v1/studio/variants/{id}` (`catalog_studio.py:102`) або `PATCH /products/{id}` напряму змінювати **ціну (`price`) та опис уже опублікованих (live) товарів** без апруву адміністратора. |
| **MEDIUM** | `API2:2023` | `src/core/security.py:17-19` | **Занижена вартість PBKDF2 та довжина пароля:** `_PBKDF2_ITERATIONS = 100_000` (лінія 19) при стандарті OWASP ≥ 600 000 або Argon2id; `MIN_PASSWORD_LENGTH = 6` (лінія 17) нижче рекомендованих 8–12 символів. |
| **LOW** | `API3` / `API8` / `API9` | `src/schemas/*.py`, `src/api.py:57-61`, `bank_service/src/bank_api.py:39-47`, `src/routers/deps.py:12-16` | 1) У DTO немає `ConfigDict(extra="forbid")`; у `StudioVariantUpdate` (`src/schemas/catalog_studio.py:309`) є «мертве» поле `is_active`, яке не пишеться в БД. 2) `/docs` і `/redoc` (`src/api.py:57`) не вимикаються в `production`. 3) `return_url` у `bank_api.py:39-47` дозволяє довільний `https://` домен (ризик Open Redirect). 4) `deps.py:12` використовує сирий `Header()` замість `HTTPBearer`. |

---

## 3. Бібліотека шаблонів і патернів (Python / SQL / HTTP / Security)

### Патерн 1. Timestamp-Bound HMAC Webhook Verification (Anti-Replay)
```python
"""Перевірка HMAC-SHA256 вебхука з прив'язкою до timestamp (±300 с)."""
import hashlib
import hmac
import time


def verify_signed_webhook(
    raw_body: bytes,
    signature_header: str,
    timestamp_header: str,
    secret: str,
    *,
    max_skew_seconds: int = 300,
) -> bool:
    """Перевірити свіжість timestamp і constant-time підпис f'{ts}.{body}'."""
    # 1. Валідуємо формат заголовків і часове вікно проти Replay Attack
    if not signature_header.startswith("sha256=") or not timestamp_header.isdigit():
        return False
    ts = int(timestamp_header)
    if abs(int(time.time()) - ts) > max_skew_seconds:
        return False

    # 2. Рахуємо очікуваний HMAC поверх "<timestamp>.<raw_body>" і звіряємо безпечно
    signed_payload = f"{ts}.".encode("ascii") + raw_body
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())
```
1. **Коли застосовувати:** будь-які server-to-server вебхуки (платежі, доставки, CRM), де перехоплений пакет може бути відправлений повторно.
2. **Коли НЕ застосовувати:** для внутрішніх синхронних викликів із mTLS або публічних idempotent GET-запитів без чутливого стану (зайва складність синхронізації годинників).
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** `bank_service/src/crypto.py` (`sign_webhook_payload`) + `src/routers/webhooks.py` (зчитати `X-Corpus-Bank-Timestamp`) + `src/services/bank_client.py` (`verify_bank_webhook_signature`).

### Патерн 2. Refresh Token Family & Reuse Detection (PostgreSQL + ACID)
```python
"""Атомарна ротація refresh-токена з миттєвим відкликанням сім'ї при reuse."""
from datetime import UTC, datetime
from core.exceptions import UnauthorizedError


def rotate_with_reuse_detection(cur, old_hash: str, new_hash: str, new_exp: datetime) -> int:
    """Перевірити токен під FOR UPDATE; при повторному використанні вбити всю сім'ю."""
    # 1. Блокуємо запис старого токена проти паралельних гонок ротації
    cur.execute(
        """
        SELECT id, user_id, family_id, expires_at, revoked_at
        FROM refresh_tokens
        WHERE token_hash = %s
        FOR UPDATE
        """,
        (old_hash,),
    )
    row = cur.fetchone()
    if row is None:
        raise UnauthorizedError("Refresh-токен недійсний")

    # 2. Якщо токен вже відкликано — це reuse: відкликаємо всю сім'ю в БД
    if row["revoked_at"] is not None:
        cur.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = now()
            WHERE family_id = %s AND revoked_at IS NULL
            """,
            (row["family_id"],),
        )
        raise UnauthorizedError("Виявлено повторне використання токена — сесію скинуто")

    if row["expires_at"] <= datetime.now(UTC):
        raise UnauthorizedError("Термін дії Refresh-токена вийшов")

    # 3. Відкликаємо поточний і випускаємо наступний токен тієї самої сім'ї
    cur.execute("UPDATE refresh_tokens SET revoked_at = now() WHERE id = %s", (row["id"],))
    cur.execute(
        """
        INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at)
        VALUES (%s, %s, %s, %s)
        """,
        (row["user_id"], row["family_id"], new_hash, new_exp),
    )
    return row["user_id"]
```
1. **Коли застосовувати:** у кожній системі з довгоживучими Refresh-токенами (SPA, мобільні клієнти, e-commerce кабінет), де ризик крадіжки токена високий.
2. **Коли НЕ застосовувати:** у простих короткоживучих серверних сесіях на `HttpOnly` cookie без refresh-механізму або там, де клієнт може легально робити паралельні refresh-запити без дедуплікації на фронті (інакше будуть хибні розлогіни).
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** міграція колонки `family_id UUID` у `refresh_tokens` (`src/db/schema.sql`) та оновлення `rotate_refresh_token` у `src/repositories/user_repo.py:185-232`.

### Патерн 3. Strict Pydantic DTO + FastAPI `HTTPBearer` (Anti-Mass Assignment)
```python
"""Базовий строгий DTO проти Mass Assignment і схема Bearer для OpenAPI."""
from typing import Annotated
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict

bearer_scheme = HTTPBearer(auto_error=False)


class StrictDTO(BaseModel):
    """Забороняє невідомі поля в JSON-тілі (захист від API3:2023 Mass Assignment)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def extract_bearer_header(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> str | None:
    """Повернути заголовок Bearer у форматі, сумісному з auth_service."""
    if creds is None:
        return None
    return f"{creds.scheme} {creds.credentials}"
```
1. **Коли застосовувати:** на всіх публічних і приватних write-ендпойнтах (`POST`/`PATCH`/`PUT`), щоб чітко відсікати зайві поля (`role`, `is_admin`, `price`) з кодом `422`.
2. **Коли НЕ застосовувати:** при прийомі вебхуків від сторонніх PSP (Stripe, Нова Пошта), які можуть додавати нові поля в JSON без попередження — там `extra="ignore"` рятує від падінь інтеграції.
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** `src/schemas/auth.py`, `src/schemas/order.py`, `src/schemas/catalog_studio.py` та `src/routers/deps.py:12-16`.

### Патерн 4. Сегментація Docker-мереж (Zero-Trust Database-per-Service)
```yaml
# У docker-compose.yml: 3 ізольовані мережі замість однієї corpus_net
networks:
  store_internal:
    driver: bridge
    internal: true   # Лише db, migrate, api — жодного доступу з bank чи інтернету
  bank_internal:
    driver: bridge
    internal: true   # Лише bank-db, bank — api не бачить bank-db:5432
  service_mesh:
    driver: bridge   # Лише api <-> bank (HTTP :8000 / :8001)
```
1. **Коли застосовувати:** щойно в системі з'являється ≥ 2 сервіси зі своїми БД (мікросервісна межа або PCI-зона).
2. **Коли НЕ застосовувати:** для одноконтейнерного прототипу або локального скрипту з однією БД (створить зайву складність налагодження).
3. **Куди лягає в `CORPUS TERRAE` / `CORPUS BANK`:** `docker-compose.yml:184-185` (плюс окрема `NOSUPERUSER` роль `bank_app` для `bank_db` за аналогією з `corpus_app`).

---

## 4. 5 гострих питань для співбесіди + еталонні відповіді (30–45 сек)

1. **Чим відрізняється BOLA (IDOR) від BFLA в OWASP API Top 10 (2023), і як ви захистили обидва в `CORPUS TERRAE`?**  
   *Еталон (35 сек):* **BOLA** (`API1:2023`) — це доступ до *чужого об'єкта* в межах дозволеної функції (наприклад, покупець А намагається скасувати замовлення покупця Б). Ми блокуємо це прямо в SQL через `WHERE id = %s AND user_id = %s` і повертаємо однаковий `404`. **BFLA** (`API5:2023`) — це виклик *чужої функції* за роллю (наприклад, `merchandiser` викликає `POST /studio/collections/{id}/publish`). Це закривається через `Depends(require_roles("admin"))`, а додатково — бізнес-перевіркою, щоб мерчендайзер не міг міняти ціни вже опублікованих товарів.

2. **Навіщо в `CORPUS TERRAE` існує `verify_password_dummy()` і `hmac.compare_digest()`?**  
   *Еталон (30 сек):* Це захист від **Timing Attacks**. Якщо при невідомому email ми повертаємо `401` за 2 мс, а при існуючому email рахуємо PBKDF2 80 мс, зловмисник за часом відповіді збирає базу реальних email (User Enumeration). `verify_password_dummy` спалює той самий час CPU. А `hmac.compare_digest` порівнює всі байти підпису за константний час, не зупиняючись на першому незбігу, як звичайне `==`.

3. **Як працює Refresh Token Rotation і чому самого `revoked_at` недостатньо?**  
   *Еталон (40 сек):* При кожному `POST /auth/refresh` ми під `FOR UPDATE` позначаємо старий токен відкликаним і видаємо новий. Але якщо зловмисник вкрав токен і встиг оновити його першим, легітимний клієнт прийде зі старим токеном і отримає `401`, поки вкрадена гілка житиме далі. Правильний фікс — **Reuse Detection**: прив'язати токени до `family_id` і при повторному використанні вже відкликаного токена негайно анулювати всю сім'ю, змусивши пройти повний логін.

4. **Як захистити вебхук від `CORPUS BANK`, щоб його не підробили і не відтворили повторно?**  
   *Еталон (35 сек):* Потрібні три рівні: (1) криптографічний підпис **HMAC-SHA256** по сирих байтах тіла, перевірений через `hmac.compare_digest`; (2) **Anti-Replay** — включити `X-Corpus-Bank-Timestamp` у підпис (`ts.raw_body`) і відкидати запити старші за 5 хвилин; (3) **ідемпотентність у БД** під `FOR UPDATE` — звіряти `invoice_id`, `Decimal`-суму та стан замовлення, щоб повторна доставка не списала залишки двічі.

5. **Що означає PCI DSS SAQ-A на практиці в нашій зв'язці `CORPUS TERRAE` + `CORPUS BANK`?**  
   *Еталон (35 сек):* SAQ-A — найлегший рівень сертифікації для магазину: бекенд `CORPUS TERRAE` взагалі не бачить, не приймає і не зберігає реквізити карток (PAN/CVV). Магазин лише створює інвойс через `X-Merchant-Key` і перенаправляє покупця на hosted-сторінку `CORPUS BANK` (`/pay/{invoice_id}`), а підтвердження отримує асинхронно підписаним HMAC-вебхуком. При цьому в `CORPUS BANK` зберігаються лише токенізовані метадані (`brand`, `last4`, термін дії).

---

## 5. Апгрейд AI-вчителя та AI-кодера (для `.agents/skills/`)

1. **Чекліст OWASP API Top 10 у скілі `corpus-backend-architecture`:** додати обов'язкове правило при створенні будь-якого нового роута: перевіряти 5 пунктів — (а) `Depends(require_roles(...))` + state-level RBAC для live-сутностей, (б) `WHERE id = %s AND user_id = %s` для BOLA, (в) `ConfigDict(extra="forbid")` у DTO, (г) `response_model` для виходу, (ґ) чи потрібен Rate Limit.
2. **Правило «Blue Team Webhook & Crypto Gate» у `bank_service/AGENTS.md` і `corpus-ops-and-verify`:** зафіксувати стандарт, що будь-який HMAC-вебхук підписує `timestamp + "." + raw_body`, перевіряє вікно ±300 с, а кожен новий сервіс у `docker-compose.yml` отримує власну `internal: true` мережу для БД і `NOSUPERUSER` роль (без винятків для `bank_db`).
3. **Заборона на «неавтентифіковані демо-роути без прапорця»:** додати правило для AI-кодера — якщо для навчального UI створюються спрощені ендпойнти на кшталт `bank_service` `/topup` чи `/dashboard`, вони мають бути або закриті токеном/сесією, або явно захищені guard-залежністю `if app_env == "production": raise ForbiddenError(...)`, щоб прототипний компроміс ніколи не витік у прод.
4. **Новий тренувальний сценарій у `python-interview-drill` (режим Threat Modeling на 3 хвилини):** перед кожним новим модулем (`notification_service`, Redis Rate Limiter, RMA) давати Святославу коротку задачу: *«Назви 2 вектори атаки з OWASP API Top 10 на цей ендпойнт і 1 захисний інваріант у PostgreSQL/FastAPI ще до написання коду»* — це закріплює мислення Top-Down Security by Design.
