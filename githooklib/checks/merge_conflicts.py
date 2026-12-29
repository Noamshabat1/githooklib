"""Stop a commit that still has merge conflict marks in it."""

from __future__ import annotations

from ..context import GitHookContext
from ..git_hook import HookResult, fail, hook

_START = b"<<<<<<< "
_END = b">>>>>>> "


@hook()
def merge_conflicts(context: GitHookContext) -> HookResult | None:
    """Look for merge conflicts that nobody resolved."""
    found = []
    for file in context.files:
        content = context.path(file).read_bytes()
        if _START not in content:
            continue
        lines = content.splitlines()
        starts = [number for number, line in enumerate(lines, 1) if line.startswith(_START)]
        if starts and any(line.startswith(_END) for line in lines):
            found += [f"{file}:{number}" for number in starts]
    return fail("\n".join(["Merge conflicts to resolve:", *found])) if found else None
