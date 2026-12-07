---
name: python-backend-cheatsheets
description: >-
  High-density 80/20 engineering cheat sheets and reusable templates for Python
  3.12+, PostgreSQL 18 SQL, HTTP/REST/FastAPI status codes and headers, and
  web/API security (JWT, RBAC, HMAC, PCI DSS). Activate whenever needing quick
  canonical syntax, HTTP status selection, SQL locking/indexing patterns, or
  teaching practical backend conventions.
---

# Python Backend Cheat Sheets & Reusable Templates (80/20)

> Зведена шпаргалка практичних шаблонів (Python + SQL + HTTP/REST + Security),
> натхненна добіркою `cheatsheets/` та *GoalKicker Notes for Professionals*.

## 0. Правило критичного мислення

- Ці шаблони покривають ~90% щоденних бекенд-задач (принцип 80/20), але **це підказки, а не сліпий копіпаст**.
- Якщо конкретна задача виходить за рамки шаблонів нижче — проєктуй рішення свідомо, перевіряючи інваріанти безпеки, ACID і простоти коду.
- За детальними таблицями синтаксису, HTTP-кодів, SQL-запитів і криптографії звертайся до [python-sql-http-cheatsheet.md](./references/python-sql-http-cheatsheet.md).

## 1. Коли активувати цей скіл

1. **Проєктування нового REST-ендпоінта:** вибір точного методу (`GET/POST/PUT/PATCH/DELETE`), статус-коду (`200/201/204/400/401/402/403/404/409/422/429`), ідемпотентності та заголовків безпеки.
2. **Написання складного SQL у PostgreSQL 18:** транзакції, блокування (`FOR UPDATE ORDER BY`, `SKIP LOCKED`), індекси (B-Tree, Partial, Composite, GIN), агрегації, `EXPLAIN ANALYZE`.
3. **Швидкий довідник під час навчання або співбесіди:** перевірити складність структур даних Python (`O(1)` vs `O(N)`), правила UTC-часу, `Decimal`, `hmac.compare_digest` чи Docker/Git команд.
