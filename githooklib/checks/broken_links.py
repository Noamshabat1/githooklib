"""Stop a commit with a Markdown link to a file that isn't there."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from ..context import GitHookContext
from ..git_hook import HookResult, fail, hook
from ._text import how_to_allow, lines_with

_FENCE = re.compile(r"\s*(```|~~~)")
_CODE = re.compile(r"(`+)[^`].*?\1")
# [text](address "title"), ![picture](address) and [name]: address
_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)|^\s{0,3}\[[^\]^]+\]:\s*<?([^\s>]+)")
_ELSEWHERE = re.compile(r"[a-z][a-z0-9+.-]*:|//|#|\{|\$", re.IGNORECASE)
_EVERY_LINE = re.compile(rb"^", re.M)


@hook(files=["*.md", "*.markdown"])
def broken_links(context: GitHookContext) -> HookResult | None:
    """Look for links from Markdown files to files in this repository that don't exist."""
    found = []
    for file in context.files:
        for place, address in _links(context, file):
            path = unquote(re.split(r"[?#]", address, maxsplit=1)[0])
            folder = context.project_root if path.startswith("/") else context.path(file).parent
            if not _is_there(folder / path.lstrip("/")):
                found.append(f"{place}: {address}")
    if not found:
        return None
    return fail("\n".join(["Links to nowhere:", *found, "", how_to_allow("broken-links")]))


def _links(context: GitHookContext, file: str) -> Iterator[tuple[str, str]]:
    """Yield the place and the address of every link to this repository, outside code."""
    in_code = False
    for line in lines_with(_EVERY_LINE, file, context, "broken-links"):
        if _FENCE.match(line.text):
            in_code = not in_code
        elif not in_code:
            for match in _LINK.finditer(_CODE.sub("", line.text)):
                address = match[1] or match[2]
                if not _ELSEWHERE.match(address):
                    yield str(line), address


def _is_there(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:  # an address that can't be a file name
        return False
