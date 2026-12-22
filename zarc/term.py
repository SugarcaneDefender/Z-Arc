"""Tiny console helpers: colors and status lines."""

import os
import sys

if os.name == "nt":
    os.system("")  # turns on ANSI color support in the Windows console

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

STYLES = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[91m",
    "green": "\033[92m",
    "yellow": "\033[93m",
    "blue": "\033[94m",
    "magenta": "\033[95m",
    "cyan": "\033[96m",
    "gray": "\033[90m",
    # Softer shades (256-colour; Windows Terminal and the newer console show them)
    "silver": "\033[38;5;250m",
    "offwhite": "\033[38;5;253m",
    "slate": "\033[38;5;246m",
    "lavender": "\033[38;5;183m",
    "sky": "\033[38;5;117m",
    "mint": "\033[38;5;121m",
    "peach": "\033[38;5;223m",
}


def c(text: str, *styles: str) -> str:
    prefix = "".join(STYLES[s] for s in styles)
    return f"{prefix}{text}{STYLES['reset']}"


# Her, him or them, in Z-Arc's own console wording (set by main.py from config; see zarc/pronouns.py).
PRONOUN = ["she"]


def _w(msg) -> str:
    if PRONOUN[0] == "she":
        return msg
    from .pronouns import swap
    return swap(str(msg), PRONOUN[0])


def header(title: str) -> None:
    line = "=" * (len(title) + 4)
    print()
    print(c(line, "magenta"))
    print(c(f"  {_w(title)}", "magenta", "bold"))
    print(c(line, "magenta"))


def ok(msg: str) -> None:
    print(c("[OK] ", "green") + _w(msg))


def info(msg: str) -> None:
    print(c("[..] ", "cyan") + _w(msg))


def warn(msg: str) -> None:
    print(c("[!!] ", "yellow") + _w(msg))


def err(msg: str) -> None:
    print(c("[ERROR] ", "red") + _w(msg))


def ask(prompt: str) -> str:
    return input(c(prompt, "bold"))
