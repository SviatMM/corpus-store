# Поточний стан навчання

**Учень:** Святослав (ціль — Strong Junior / Junior+ Python Backend Developer).
**Проєкт:** **CORPUS TERRAE** (`src/`, 21 таблиця PostgreSQL 18, Модульний Моноліт + editorial-вітрина `src/static/`).
**Формат:** Top-Down 80/20 (архітектура → патерни → живий код CORPUS TERRAE → інфраструктура), у реальному темпі учня.
**Активний етап:** **Блок 1 — 7 базових шаблонів проєктування Python-бекенду** (DTO, Repository, Service Layer, DI `Depends`, Strategy + Factory, Singleton Config, Idempotency + Transactional Outbox).

## Що підтверджено і закрито

- **Блок 0.1 (Типи систем):** Моноліт vs Модульний Моноліт vs Мікросервіси, Operational Overhead, локальна ACID-транзакція vs Distributed Transactions / Outbox (`Q1` в [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md)).
- **Блок 0.2 (Шарова архітектура):** `Routers → Schemas → Services/Logic → Repositories → PostgreSQL`, роль FastAPI як Transport Layer, правило залежностей і додавання Telegram-бота без переписування бізнес-логіки (`Q2` в [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md)).
- **Ребрендинг і повна інтеграція `CORPUS TERRAE`:** видалено все старе (PEAK), очищено `store_db` (15 моделей / 38 SKU / 5 локацій CORPUS TERRAE + збережено реальний акаунт `hmarasvatoslav@gmail.com`), виправлено розбіжності тарифів доставки (4 000 / 120 UAH), промокодів (`CORPUS10`, `SUTURA500`, `LOT004`, `TERRAE1000`) та JSON-контракту кошика (`product_name`, `unit_price`, `line_total`).

## Одна наступна дія

Закрити перевірочний кейс **Блоку 1** по [src/logic/fulfillment.py](../../src/logic/fulfillment.py) (*додавання 3-го способу отримання «Експрес-кур'єр за 2 год»* — Strategy + Factory + OCP), зафіксувати `Q3` у [INTERVIEW_BANK.md](../../INTERVIEW_BANK.md) і перейти до **Блоку 2.1** (механізми Python під капотом на коді CORPUS TERRAE + Bug-Hunt у `src/reports/summary.py:17`).

## Останнє оновлення

06.12.2026: Повний перехід репозиторію, PostgreSQL `store_db`, API-контракту, тестів і правил Antigravity (`AGENTS.md`, `.agents/skills/corpus-*`) на **CORPUS TERRAE**.

Пов’язані файли: [банк співбесід](../../INTERVIEW_BANK.md), [HANDOFF](../../HANDOFF.md), [план Fast-Track](../../FAST_TRACK_PLAN.md), [довідник знань](../KNOWLEDGE_MAP.md).
