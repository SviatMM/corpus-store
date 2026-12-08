# Поточний стан навчання

**Учень:** Святослав (ціль — Strong Junior / Junior+ Python Backend Developer + впевнена професійна англійська на техспівбесідах).
**Проєкт-портфоліо:** **CORPUS TERRAE × CORPUS BANK** (`v0.6.0` на `main`, `26` таблиць `store_db` + `6` таблиць `bank_db`, `58` маршрутів FastAPI, `147` автотестів, 4 Docker-контейнери, 0 XSS).
**Формат:** Top-Down 80/20 (архітектура → патерни → живий код CORPUS TERRAE → інфраструктура) + **двомовний трек UA + Tech English** (кожне закрите питання фіксується в [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md) українською та у форматі 30–45 сек *EN Spoken Pitch* + *Tech Vocab*).
**Активний етап:** **Блок 1 — 7 базових шаблонів проєктування Python-бекенду** (DTO, Repository, Service Layer, DI `Depends`, Strategy + Factory, Singleton Config, Idempotency + Transactional Outbox).

## Що підтверджено і закрито

- **Блок 0.1 (Типи систем):** Моноліт vs Модульний Моноліт vs Мікросервіси, Operational Overhead, локальна ACID-транзакція vs Distributed Transactions / Outbox (`Q1` UA + EN в [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md)).
- **Блок 0.2 (Шарова архітектура):** `Routers → Schemas → Services/Logic → Repositories → PostgreSQL`, роль FastAPI як Transport Layer, Dependency Rule і додавання Telegram-бота (`Q2` UA + EN в [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md)).
- **Еволюція портфоліо (`v0.1.0 → v0.6.0`):** омніканальний моноліт (26 табл. `store_db`: колекції M:N, Lookbook, PIM Studio, 4-рольовий RBAC, фасети + пагінація, Wishlist, Promo Engine з атомарними лімітами, Аналітика + Звірка з банком) + незалежний мікросервіс `CORPUS BANK` (6 табл. `bank_db`, Double-Entry Ledger, HMAC Webhooks) + P0-аудит і фікси + `147/147` тестів + Git/SemVer/CHANGELOG + оновлений FigJam ERD.

## Одна наступна дія

Закрити перевірочний кейс **Блоку 1** по [src/logic/fulfillment.py](../../src/logic/fulfillment.py) (*додавання 3-го способу отримання «Експрес-кур'єр за 2 год»* — Strategy + Factory + Open/Closed Principle), потренувати коротку відповідь **українською + професійною англійською**, зафіксувати `Q3` у [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md) і перейти до **Блоку 2.1** (Python під капотом на реальних кейсах `v0.5.0`/`v0.6.0` + Bug-Hunt у `src/reports/summary.py:17`).

## Останнє оновлення

07.12.2026: Випущено реліз **`v0.6.0`** (`147` тестів), додано двомовний трек **UA + Tech English** у [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md).

Пов’язані файли: [банк співбесід UA+EN](../../INTERVIEW_BANK.md), [CHANGELOG](../../CHANGELOG.md), [HANDOFF](../../HANDOFF.md), [план Fast-Track](../../FAST_TRACK_PLAN.md), [довідник знань](../KNOWLEDGE_MAP.md).
