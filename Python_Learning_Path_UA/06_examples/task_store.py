"""G06: SQLite. Демонстрація використовує тільки базу в пам’яті."""

import sqlite3
from pathlib import Path
from typing import Any


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    connection = sqlite3.connect(str(path), isolation_level="DEFERRED")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL CHECK (length(trim(title)) > 0),
            status TEXT NOT NULL CHECK (status IN ('new', 'done'))
        )
    """)
    connection.commit()
    return connection


def validated_task(record: Any) -> tuple[str, str, str]:
    if not isinstance(record, dict):
        raise ValueError("Завдання має бути словником")
    task_id, title, status = record.get("id"), record.get("title"), record.get("status")
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("Потрібний непорожній id")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Потрібний непорожній title")
    if status not in ("new", "done"):
        raise ValueError("Статус має бути new або done")
    return task_id, title, status


def import_tasks(connection: sqlite3.Connection, records: list[dict]) -> int:
    """Однаковий повтор пропускається; конфлікт відкочує весь поточний пакет."""
    if not isinstance(records, list):
        raise ValueError("Очікується список завдань")
    rows = [validated_task(record) for record in records]
    inserted = 0
    with connection:
        for task_id, title, status in rows:
            existing = connection.execute(
                "SELECT title, status FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if existing is not None:
                if existing != (title, status):
                    raise ValueError("Конфлікт даних для наявного id")
                continue
            connection.execute(
                "INSERT INTO tasks (id, title, status) VALUES (?, ?, ?)",
                (task_id, title, status),
            )
            inserted += 1
    return inserted


def list_tasks(connection: sqlite3.Connection) -> list[dict]:
    rows = connection.execute(
        "SELECT id, title, status FROM tasks ORDER BY id"
    ).fetchall()
    return [{"id": row[0], "title": row[1], "status": row[2]} for row in rows]


def set_status(connection: sqlite3.Connection, task_id: str, status: str) -> None:
    if status not in ("new", "done"):
        raise ValueError("Статус має бути new або done")
    with connection:
        cursor = connection.execute(
            "UPDATE tasks SET status = ? WHERE id = ?", (status, task_id)
        )
        if cursor.rowcount != 1:
            raise ValueError("Завдання не знайдено")


if __name__ == "__main__":
    connection = connect()
    try:
        import_tasks(
            connection, [{"id": "T1", "title": "Перевірити звіт", "status": "new"}]
        )
        set_status(connection, "T1", "done")
        print(list_tasks(connection))
    finally:
        connection.close()
