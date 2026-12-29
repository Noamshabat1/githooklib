"""Rules about the branch that a commit or a push goes to."""

from __future__ import annotations

import re
from collections.abc import Sequence

from ..context import GitHookContext
from ..git import Git
from ..git_hook import HookResult, fail, hook

_MAIN = ("main", "master")


@hook()
def protected_branches(
    context: GitHookContext, branches: Sequence[str] = _MAIN
) -> HookResult | None:
    """Refuse a commit made on one of these branches, or a push to it."""
    names = [branches] if isinstance(branches, str) else branches
    found = [branch for branch in _branches(context) if branch in names]
    if not found:
        return None
    what = "Pushes" if context.hook_name == "pre-push" else "Commits"
    return fail(
        f"{what} don't go straight to {found[0]} in this project.\n"
        "Take your changes to a new branch: git switch --create my-change"
    )


@hook()
def branch_names(context: GitHookContext, pattern: str) -> HookResult | None:
    """Ask for branch names that fit a regular expression. ``main`` and ``master`` always do."""
    for branch in _branches(context):
        if branch not in _MAIN and not re.fullmatch(pattern, branch):
            return fail(
                f"The name of the branch {branch} doesn't fit {pattern}\n"
                "Give it another one: git branch --move new-name"
            )
    return None


def _branches(context: GitHookContext) -> list[str]:
    """Return the branches that something goes to now.

    On a build server nothing does, so checking all files on ``main`` there is fine.
    """
    if context.hook_name == "pre-push":
        remote = [line.split()[2] for line in context.stdin_lines]
        return [
            name.removeprefix("refs/heads/") for name in remote if name.startswith("refs/heads/")
        ]
    git = Git.find(context.project_root)
    if not git.staged() or not git.has_commit("HEAD"):
        return []  # the first commit of a repository has to go somewhere
    branch = git.text("symbolic-ref", "--quiet", "--short", "HEAD")
    return [branch] if branch else []
