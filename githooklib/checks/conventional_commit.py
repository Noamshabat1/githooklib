"""Ask for commit messages such as ``fix(api): handle an empty reply``."""

from __future__ import annotations

import re
from collections.abc import Sequence

from ..context import GitHookContext
from ..git_hook import HookResult, fail, hook

_TYPES = (
    "build",
    "chore",
    "ci",
    "docs",
    "feat",
    "fix",
    "perf",
    "refactor",
    "revert",
    "style",
    "test",
)
# Git writes these messages itself.
_FROM_GIT = ("Merge ", "Revert ", "fixup! ", "squash! ", "amend! ")


@hook()
def conventional_commit(
    context: GitHookContext, types: Sequence[str] = _TYPES
) -> HookResult | None:
    """Check the first line of the message against conventionalcommits.org."""
    first_line = context.commit_message.partition("\n")[0]
    if first_line.startswith(_FROM_GIT):
        return None
    if re.match(rf"({'|'.join(map(re.escape, types))})(\([^()]+\))?!?: \S", first_line):
        return None
    return fail(
        f"This message doesn't say what kind of change it is: {first_line!r}\n"
        "Write it as `type: what changed`, for example `fix: handle an empty reply`.\n"
        f"Types: {', '.join(types)}"
    )
