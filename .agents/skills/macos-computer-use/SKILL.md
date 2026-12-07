---
name: macos-computer-use
description: Universal macOS desktop GUI automation toolkit in `tools/computer_use/` (`mac_gui` Swift CLI + `grid_helper.py`) for inspecting windows, capturing shadowless screenshots with screen-coordinate grids, reading Accessibility trees, and driving any macOS app (`Gemini.app`, `NovaStory`, browsers, desktop apps). Activate whenever the user asks to control a native desktop app, click/type on macOS UI, inspect app windows, or run GUI tests via computer use.
---

# macOS Computer Use (`tools/computer_use/`)

Локальний набір інструментів для повного керування десктопними додатками macOS без `cliclick` та без заблокованого `System Events` (`osascript`).

## Ключові файли
- Бінарник: `tools/computer_use/mac_gui` (вихідний код: `tools/computer_use/mac_gui.swift`)
- Координатна сітка: `tools/computer_use/grid_helper.py`
- Довідка: `tools/computer_use/README.md`

## Обов'язковий робочий цикл (ніколи не клікай наосліп!)
1. **Перевір права:**
   ```bash
   ./tools/computer_use/mac_gui doctor
   ```
   - Exit `0` = повний доступ (`Screen Recording` + `Accessibility/PostEvent`).
   - Exit `2` / `3` = немає `Accessibility` для хост-процесу (`Antigravity.app`). **Ніколи не обходь TCC** — попроси користувача ввімкнути `Antigravity` у *System Settings → Privacy & Security → Accessibility*.
2. **Знайди вікно й отримай точні координати:**
   - Або через `ax-tree`: `./tools/computer_use/mac_gui ax-tree <App>` (дає точні `CENTER=(cx,cy)` кнопок/полів).
   - Або через скріншот із сіткою реальних екранних координат:
     ```bash
     python3 tools/computer_use/grid_helper.py --app <App> --out /tmp/app_grid.png --step 50
     ```
     Прочитай `/tmp/app_grid.png` через `read_file` і зчитай реальні `(X, Y)` просто з підписів сітки.
3. **Виконай дію атомарним `batch`:**
   - Для довгого тексту чи кирилиці використовуй `paste "..."` (миттєвий `Cmd+V` зі збереженням і відновленням буфера обміну), для коротких команд — `type "..."`.
   - Додавай `--target <App> --restore`, щоб не ламати фокус користувача, якщо він паралельно працює на Mac.
4. **Верифікуй результат скріншотом:**
   ```bash
   ./tools/computer_use/mac_gui screenshot app:<App> /tmp/app_after.png
   ```
   Завжди перевіряй фінальний скріншот через `read_file` — не стверджуй, що дія спрацювала, без візуального підтвердження.
