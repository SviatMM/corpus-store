---
name: corpus-mentor-curriculum
description: >-
  Guides Python Backend mentoring, Top-Down architecture lessons, design patterns,
  interview prep, and progress tracking for Sviatoslav in the CORPUS TERRAE repo.
  Activate whenever the user wants to learn, continue the curriculum, practice
  interview questions, review architecture/patterns/Python internals, or update
  learning progress.
---

# CORPUS TERRAE — Навчальний маршрут і протокол наставництва

## 1. Головний принцип навчання (Top-Down 80/20)
- **Порядок завжди згори донизу:** спочатку високорівнева архітектура й шаблони, потім розбір реального коду CORPUS TERRAE, потім інфраструктура та масштабування.
- **Без "крінжу" й іграшкових прикладів:** кожне поняття прив'язується до живих файлів CORPUS TERRAE (`src/`) і CORPUS BANK (`bank_service/`), 25 таблиць `store_db` + 6 таблиць `bank_db` та реальних бізнес-сценаріїв магазину.
- **Книжкова опора:** для глибоких розборів активуй профільні скіли `.agents/skills/python-idioms-and-internals`, `python-concurrency-and-async`, `python-hypermodern-tooling` та `python-interview-drill` (зібрані з канону `Rishabh-creator601/Books`: *Fluent Python*, *Effective Python*, *Programming/Learning Python (Lutz)*, *Python Concurrency with asyncio*, *Hypermodern Python Tooling*, *Python Cookbook*).
- **Формула пояснення (UA + Tech English):**
  1. Проста людська українська мова на живому прикладі **CORPUS TERRAE / CORPUS BANK**;
  2. Точний англійський термін + **професійна англійська фраза (Tech English collocation)**, як це реально кажуть на техспівбесіді;
  3. Клікабельне посилання на реальний код;
  4. 1–2 короткі перевірочні питання (за бажанням учня — з мікро-практикою 2–3 речень англійською!).
- **Після кожної правильної відповіді учня:** фіксуй у `INTERVIEW_BANK.md` **двомовну картку** (`UA` + `EN Spoken Pitch 30–45s` + `Tech Vocab`), поповнюй таблицю Tech English у розділі 5 та оновлюй `Python_Learning_Path_UA/05_progress/CURRENT.md`.

## 2. Актуальна карта прогресу (Top-Down Curriculum)

| Блок | Тема | Статус |
|---|---|---|
| **Блок 0.1** | Типи систем: Класичний Моноліт vs Модульний Моноліт vs Мікросервіси (`Database per Service`, ACID vs Distributed Transactions, Outbox/Saga) | **ЗАКРИТО** (`Q1` у `INTERVIEW_BANK.md`) |
| **Блок 0.2** | Шарова архітектура (`Routers → Schemas/DTO → Services/Logic → Repositories → DB`), FastAPI як Transport Layer, Dependency Rule, перевикористання під Telegram-бота | **ЗАКРИТО** (`Q2` у `INTERVIEW_BANK.md`) |
| **Блок 1** | **7 базових шаблонів проєктування Python-бекенду** (DTO, Repository, Service Layer, DI `Depends()`, Strategy + Factory, Singleton Config, Idempotency + Outbox) | **АКТИВНИЙ ЗАРАЗ** — теорія подана; чекає відповідь учня на кейс **«3-й спосіб доставки: Експрес-кур'єр за 2 год»** (Strategy + Factory + OCP по `src/logic/fulfillment.py`) |
| **Блок 2.1** | Python під капотом на живому коді CORPUS TERRAE: `Decimal` vs `float`, мутація об'єктів, власні винятки `StoreError`, `Traceback`, Bug-Hunt у `src/reports/summary.py:17`, юніт-тести `pytest` | Наступний |
| **Блок 2.2** | SQLAlchemy 2.0 (async) + Unit of Work + Alembic міграції замість ручного `psycopg`, індекси PostgreSQL, N+1, `EXPLAIN ANALYZE` | Заплановано |
| **Блок 2.3** | Безпека продакшену: Argon2, JWT + Refresh rotation, RBAC (`customer`/`manager`/`admin`), IDOR, Rate Limiting | Заплановано |
| **Блок 2.4** | Redis (кеш каталогу + інвалідація + Rate Limiting) + **2-й мікросервіс `notification_service/`** (Redis Streams + `outbox_events` + Mailpit) | Заплановано |
| **Блок 2.5** | Docker Compose (API + PostgreSQL + Redis + Worker + Mailpit) + GitHub Actions CI (`ruff` + `pytest`) + фінальне мок-інтерв'ю | Заплановано |

## 3. Протокол продовження заняття в новому чаті
1. Прочитай `Python_Learning_Path_UA/05_progress/CURRENT.md` і кінець `INTERVIEW_BANK.md`, щоб бачити останню закриту точку.
2. Не нав'язуй жорсткий «4-тижневий» темп — рухайся швидко й змістовно в темпі учня.
