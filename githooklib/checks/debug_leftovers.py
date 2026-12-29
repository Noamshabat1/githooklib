"""Stop a commit with code that was only there to look for a bug."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import PurePosixPath

from ..context import GitHookContext
from ..git_hook import HookResult, fail, hook
from ._text import how_to_allow, lines_with

_PYTHON = re.compile(
    rb"^\s*(?:breakpoint\(|(?:import|from) (?:i?pdb|pudb)\b|(?:i?pdb|pudb)\.set_trace\()", re.M
)
# `it.only` makes a test suite leave out every other test, and still pass.
_JAVASCRIPT = re.compile(rb"^\s*(?:debugger\s*(?:;|$)|(?:it|test|describe|context)\.only\()", re.M)
_RUBY = re.compile(rb"^\s*(?:binding\.(?:pry|irb|break)\b|byebug\b)", re.M)

_LEFTOVERS: Mapping[str, re.Pattern[bytes]] = {
    ".py": _PYTHON,
    **dict.fromkeys((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"), _JAVASCRIPT),
    ".rb": _RUBY,
}


@hook(files=[f"*{ending}" for ending in _LEFTOVERS])
def debug_leftovers(context: GitHookContext) -> HookResult | None:
    """Look for breakpoints, and for tests that keep the others from running."""
    found = [
        f"{line}: {line.text.strip()}"
        for file in context.files
        for line in lines_with(
            _LEFTOVERS[PurePosixPath(file).suffix], file, context, "debug-leftovers"
        )
    ]
    if not found:
        return None
    return fail("\n".join(["Left from debugging:", *found, "", how_to_allow("debug-leftovers")]))
