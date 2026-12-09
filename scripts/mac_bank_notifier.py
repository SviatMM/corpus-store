"""Локальний слухач подій CORPUS BANK для нативних macOS-сповіщень зі звуком."""

import json
import os
import subprocess
import sys
import time
import urllib.request

APPLESCRIPT_NOTIFY = (
    "on run argv\n"
    "  display notification (item 3 of argv) with title (item 1 of argv) "
    'subtitle (item 2 of argv) sound name "Glass"\n'
    "end run"
)


def send_macos_banner(title: str, subtitle: str, message: str) -> None:
    """Показати нативне системне сповіщення macOS через безпечні аргументи argv."""
    # 1. Передаємо поля сповіщення як окремі argv без будь-якої рядкової інтерполяції
    subprocess.run(
        ["osascript", "-e", APPLESCRIPT_NOTIFY, "--", title, subtitle, message],
        check=False,
    )


def main() -> None:
    """Опитувати CORPUS BANK кожні 2 секунди й показувати нові транзакції на Mac."""
    # 1. Зчитуємо адресу банку із BANK_PUBLIC_URL та налаштовуємо HTTP без проксі
    bank_base_url = os.getenv("BANK_PUBLIC_URL", "http://127.0.0.1:8101").rstrip("/")
    events_url = f"{bank_base_url}/api/v1/events/recent"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    last_id = 0
    initialized = False

    print(f"CORPUS BANK macOS Notifier активний ({events_url}, Ctrl+C для виходу)...")
    while True:
        try:
            # 2. Ініціалізуємо курсор через latest_id без потопу старих сповіщень
            if not initialized:
                init_url = f"{events_url}?latest_only=true"
                with opener.open(init_url, timeout=4) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if "latest_id" in data:
                    last_id = int(data["latest_id"])
                elif data.get("events"):
                    last_id = max(int(ev["id"]) for ev in data["events"])
                initialized = True
                time.sleep(2)
                continue

            # 3. Забираємо нові події після last_id та показуємо банери macOS
            poll_url = f"{events_url}?since_id={last_id}"
            with opener.open(poll_url, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            events = data.get("events", [])
            for ev in events:
                sign = "+" if ev["entry_type"] == "credit" else "−"
                amount = f"{ev['amount']:,.2f} ₴".replace(",", " ")
                bal = f"{ev['balance_after']:,.2f} ₴".replace(",", " ")
                send_macos_banner(
                    "CORPUS BANK",
                    f"{sign}{amount} · Залишок: {bal}",
                    f"{ev['owner_name']}: {ev['description']}",
                )
                print(f"[PUSH] {sign}{amount} | {ev['description']}")
            if events:
                last_id = max(last_id, max(int(ev["id"]) for ev in events))
        except KeyboardInterrupt:
            print("\nNotifier зупинено.")
            sys.exit(0)
        except Exception as exc:  # noqa: BLE001
            print(f"[NOTIFIER ERROR] {exc}", file=sys.stderr, flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
