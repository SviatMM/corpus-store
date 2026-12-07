# Research Factory — Мультиагентний дослід знань для CORPUS TERRAE × CORPUS BANK

> Готовий пакет для запуску серії незалежних дослідницьких сесій Gemini (на другому ноутбуці або в окремих чатах) за архітектурою **Map-Reduce на 10 перекривних лінзах** (`Rishabh-creator601/Books` + `Refactoring.Guru` + `Cheat Sheets` + еталонний Open-Source E-Commerce).

---

## Чому саме ця структура (і чому вона краща за 10 однакових копій)?

1. **Повне покриття корисної частини `Rishabh-creator601/Books`:** ми проінспектували **усі папки** того репозиторію й витягли не тільки `python_books/`, а й приховані скарби:
   - `Mix-Uncategorized/`: **2 книги по FastAPI** (*FastAPI: Modern Python Web Development* Lubanovic + *Building Python Web APIs with FastAPI*), ***Python Testing with pytest*** (Brian Okken), *Cybersecurity Architect's Handbook*.
   - `ethical_hacking_/`: ***Hacking APIs*** (Corey Ball — золотий стандарт захисту OWASP API Top 10!) та *Python Network Programming*.
   - `goal_kicker_pdfs/`: *SQL*, *Algorithms*, *Git*, *Bash*, *Python*, *JS Notes for Professionals*.
   - `Lang-other/` + `roadmaps/` + `cheatsheets/`: *You Don't Know JS (ES6 + Async/Perf)*, *2024 Backend Roadmap*, шпаргалки.
   - І **жорстко відсіяли 80% шуму** (500 стор. Tkinter GUI з Lutz, PyQT5, ML/DL/RL/CV, Tableau, Quantum, C++, jQuery).
2. **Вбудований захист від ін'єкцій:** кожен агент зобов'язаний дотримуватись [SECURITY_AND_INJECTION_GUARD.md](./SECURITY_AND_INJECTION_GUARD.md) (нуль Prompt Injection, нуль запуску чужих скриптів, нуль вразливого копіпасту SQLi/XSS/pickle/`eval`, тільки Blue Team оборона).
3. **Масштабованість:** можеш запустити всі **10 агентів** або лише ті номери, які зараз найцікавіші (наприклад, `#1, #2, #3, #4, #7`), а потім звести їх одним Агентом `#0`.

---

## Як запускати на іншому ноутбуці (3 прості кроки)

1. Відкрий цей репозиторій (або синхронізуй через Git / iCloud) на другому ноутбуці.
2. Для кожного потрібного номера **`N` від `1` до `10`** відкрий нову сесію Gemini і встав одну фразу:
   > Прочитай `research_factory/SECURITY_AND_INJECTION_GUARD.md`, `research_factory/AGENT_PROMPT_TEMPLATE.md` та `research_factory/MATRIX.md`, виконай завдання **Агента #N** і збережи звіт у його вихідний файл у `research_factory/outputs/`.
3. Коли потрібні звіти лежать у `research_factory/outputs/`, відкрий фінальну сесію і запусти Синтезатора:
   > Прочитай `research_factory/SECURITY_AND_INJECTION_GUARD.md` і `research_factory/SYNTHESIZER_PROMPT.md`, і збери всі звіти з `research_factory/outputs/` у чисті довідники `.agents/skills/`.

---

## Структура папки

```text
research_factory/
├── README.md                       # Ця інструкція
├── SECURITY_AND_INJECTION_GUARD.md # Захист від Prompt Injection, Supply-Chain, SQLi/XSS і правила Blue Team
├── MATRIX.md                       # Повна матриця 10 перекривних лінз (A..J) + фільтр 80/20
├── AGENT_PROMPT_TEMPLATE.md        # Універсальна інструкція для Агентів #1..#10
├── SYNTHESIZER_PROMPT.md           # Інструкція фінального Агента #0 (Map-Reduce злиття без дублів)
└── outputs/                        # Вихідні звіти agent_01..10.md
```
