"""File patterns such as ``*.py`` and ``src/**/*.ts``."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from functools import cache


@cache
def _compile(pattern: str) -> re.Pattern[str]:
    parts = []
    position = 0
    while position < len(pattern):
        if pattern.startswith("**/", position):
            parts.append("(?:.*/)?")
            position += 3
            continue
        character = pattern[position]
        closing = pattern.find("]", position + 2) if character == "[" else -1
        if closing > 0:
            inside = pattern[position + 1 : closing].replace("\\", "\\\\")
            parts.append(f"[^{inside[1:]}]" if inside.startswith("!") else f"[{inside}]")
            position = closing + 1
            continue
        parts.append({"*": ".*", "?": "."}.get(character, re.escape(character)))
        position += 1
    return re.compile("".join(parts), re.DOTALL)


def matches(path: str, patterns: Iterable[str]) -> bool:
    """Tell whether a path, written with forward slashes, fits any of the patterns.

    ``*`` matches any text, folders included, so ``*.py`` finds Python files anywhere.
    ``**/`` also matches no folder at all, so ``src/**/*.py`` finds ``src/app.py``.
    """
    return any(_compile(pattern).fullmatch(path) for pattern in patterns)


def select(paths: Iterable[str], files: Sequence[str], exclude: Sequence[str]) -> list[str]:
    """Return the paths that fit ``files`` (all of them when it is empty) and not ``exclude``."""
    return [
        path for path in paths if (not files or matches(path, files)) and not matches(path, exclude)
    ]


__all__ = ["matches", "select"]
