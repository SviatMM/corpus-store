"""Факультативна G04-вправа: запускається тільки поточний Python із --version."""

import subprocess
import sys


def python_version() -> str:
    result = subprocess.run(
        [sys.executable, "--version"],
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )
    return (result.stdout or result.stderr).strip()


if __name__ == "__main__":
    print(python_version())
