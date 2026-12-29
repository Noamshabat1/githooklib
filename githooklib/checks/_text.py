"""Read files line by line, for the checks that look inside them."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from ..context import GitHookContext


@dataclass(frozen=True)
class Line:
    """One line of a file. As text it is the place, such as ``src/app.py:12``."""

    file: str
    number: int
    text: str

    def __str__(self) -> str:
        return f"{self.file}:{self.number}"


def lines_with(
    pattern: re.Pattern[bytes], file: str, context: GitHookContext, check: str
) -> Iterator[Line]:
    """Yield the lines of a text file that fit a pattern, without those a comment allows."""
    content = context.path(file).read_bytes()
    # Most files have nothing to find, and this is much quicker than going through the lines.
    if not pattern.search(content) or b"\0" in content:
        return
    for number, line in enumerate(content.splitlines(), 1):
        if pattern.search(line) and _allowing(check).encode() not in line:
            yield Line(file, number, line.decode("utf-8", "replace"))


def how_to_allow(check: str) -> str:
    """Say what to do about a line that is right as it is."""
    return (
        f"If a line is right as it is, put `{_allowing(check)}` in a comment on it. "
        "For a whole file, name it under this step's `exclude`."
    )


def _allowing(check: str) -> str:
    return f"githooklib: allow {check}"
