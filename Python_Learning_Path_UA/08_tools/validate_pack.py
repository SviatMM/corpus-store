"""Read-only перевірка структури пакета. Не оцінює знання учня чи повноту курсу."""

import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def outside_fences(text):
    lines = []
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker:
            value = marker.group(1)
            if fence is None:
                fence = value
            elif value[0] == fence[0] and len(value) >= len(fence):
                fence = None
            lines.append("")
        else:
            lines.append(line if fence is None else "")
    return "\n".join(lines), fence


def anchors(text):
    body, _ = outside_fences(text)
    result = set(re.findall(r'<a\s+id=["\']([^"\']+)["\']', body))
    seen = Counter()
    for heading in re.findall(r"^#{1,6}\s+(.+)$", body, flags=re.MULTILINE):
        clean = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", heading)
        clean = re.sub(r"<[^>]+>", "", clean).strip().lower()
        slug = "".join(
            char for char in clean if char.isalnum() or char in " _-"
        ).replace(" ", "-")
        index = seen[slug]
        seen[slug] += 1
        result.add(slug if index == 0 else f"{slug}-{index}")
    return result


def cycle_errors(graph):
    visited, active = set(), set()
    errors = []

    def visit(node, trail):
        if node in active:
            errors.append("Цикл передумов: " + " -> ".join(trail + [node]))
            return
        if node in visited:
            return
        active.add(node)
        for required in graph.get(node, []):
            visit(required, trail + [node])
        active.remove(node)
        visited.add(node)

    for node in graph:
        visit(node, [])
    return errors


def validate(root=ROOT):
    root = root.resolve()
    errors = []
    markdown = sorted(root.rglob("*.md"))
    text_by_path = {
        path.resolve(): path.read_text(encoding="utf-8") for path in markdown
    }
    anchors_by_path = {path: anchors(text) for path, text in text_by_path.items()}
    relative_count = 0
    external_count = 0
    for path, text in text_by_path.items():
        rel = path.relative_to(root).as_posix()
        if re.search(r"\[\[(?:K|G|P|C|S)\d{2}[^\]]*\]\]", text):
            errors.append(f"{rel}: нерозгорнуте внутрішнє посилання")
        body, fence = outside_fences(text)
        if fence:
            errors.append(f"{rel}: незакритий блок коду")
        for target in re.findall(r"\[[^\]\n]*\]\(([^)\n]+)\)", body):
            target = target.strip().strip("<>")
            parts = urlsplit(target)
            if parts.scheme or parts.netloc:
                external_count += 1
                continue
            relative_count += 1
            resolved = (
                (path.parent / unquote(parts.path)).resolve() if parts.path else path
            )
            if not resolved.is_relative_to(root):
                errors.append(f"{rel}: посилання виходить за пакет: {target}")
                continue
            if not resolved.exists():
                errors.append(f"{rel}: відсутня ціль: {target}")
            elif parts.fragment and resolved.suffix == ".md":
                if unquote(parts.fragment) not in anchors_by_path.get(resolved, set()):
                    errors.append(f"{rel}: відсутній якір: {target}")
    python_files = sorted(root.rglob("*.py"))
    for path in python_files:
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeError) as error:
            errors.append(f"{path.relative_to(root)}: {error}")
    json_files = sorted(root.rglob("*.json"))
    for path in json_files:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeError) as error:
            errors.append(f"{path.relative_to(root)}: {error}")
    try:
        curriculum = json.loads(
            (root / "08_tools/curriculum.json").read_text(encoding="utf-8")
        )
        steps = curriculum["steps"]
        goals = curriculum["goals"]
        topics = curriculum["topics"]
        for name, entries in (("кроків", steps), ("цілей", goals), ("тем", topics)):
            counts = Counter(entry["id"] for entry in entries)
            for ident, count in counts.items():
                if count != 1:
                    errors.append(f"Дубль ID {name}: {ident}")
        known_steps = {entry["id"] for entry in steps}
        known_topics = {entry["id"] for entry in topics}
        known_goals = {entry["id"]: entry for entry in goals}
        graph = {}
        assigned = []
        for goal in goals:
            path = root / goal["path"]
            if not path.exists():
                errors.append(f"Відсутній план {goal['id']}")
            assigned.extend(goal["steps"])
            for step in goal["steps"]:
                if step not in known_steps or not step.startswith(goal["id"] + "-"):
                    errors.append(f"Некоректний крок у цілі {goal['id']}: {step}")
        if Counter(assigned) != Counter(known_steps):
            errors.append("Список кроків цілей не збігається з реєстром кроків")
        for step in steps:
            ident = step["id"]
            graph[ident] = list(step["prerequisites"])
            for required in step["prerequisites"]:
                if required not in known_steps:
                    errors.append(f"{ident}: невідома передумова {required}")
            for topic in step["topics"]:
                if topic not in known_topics:
                    errors.append(f"{ident}: невідома тема {topic}")
            goal = known_goals.get(ident[:3])
            if goal and ident.lower() not in anchors_by_path.get(
                (root / goal["path"]).resolve(), set()
            ):
                errors.append(f"{ident}: немає якоря у плані")
        errors.extend(cycle_errors(graph))
        combined = {key: list(value) for key, value in graph.items()}
        for dep in curriculum["conditional_dependencies"]:
            if dep["step"] not in known_steps or not dep.get("when"):
                errors.append(f"Некоректна умовна передумова: {dep}")
                continue
            for required in dep["requires"]:
                if required not in known_steps:
                    errors.append(f"Невідома умовна передумова: {required}")
                combined[dep["step"]].append(required)
        errors.extend(cycle_errors(combined))
        for topic in topics:
            path = (root / topic["path"]).resolve()
            if not path.exists() or topic["first"] not in known_steps:
                errors.append(f"Некоректна тема {topic['id']}")
            if not {"first", "next", "deep"}.issubset(anchors_by_path.get(path, set())):
                errors.append(f"{topic['id']}: відсутні рівні first / next / deep")
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as error:
        errors.append(f"Некоректні метадані: {error}")
        goals, steps, topics = [], [], []
    return {
        "ok": not errors,
        "counts": {
            "markdown_files": len(markdown),
            "python_files": len(python_files),
            "json_files": len(json_files),
            "relative_links": relative_count,
            "external_links_not_fetched": external_count,
            "goals": len(goals),
            "steps": len(steps),
            "topics": len(topics),
        },
        "errors": errors,
        "limits": "Лише структура, внутрішні посилання, граф передумов і синтаксис .py/JSON. Зовнішні URL не перевіряються мережею; знання учня не оцінюються.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Машиночитаний результат")
    args = parser.parse_args()
    result = validate()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("Структура: " + ("OK" if result["ok"] else "ПОМИЛКИ"))
        for key, value in result["counts"].items():
            print(f"{key}: {value}")
        for error in result["errors"]:
            print(error)
        print(result["limits"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
