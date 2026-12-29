"""The Git hooks that can be installed, and how step names are compared."""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable

HOOK_NAMES = (
    "applypatch-msg",
    "pre-applypatch",
    "post-applypatch",
    "pre-commit",
    "pre-merge-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "pre-rebase",
    "post-checkout",
    "post-merge",
    "pre-push",
    "post-rewrite",
    "pre-auto-gc",
)

# Git sends these hooks more information on standard input.
HOOKS_WITH_STDIN = frozenset({"pre-push", "post-rewrite"})

# These run before a commit is made, on the files staged for it.
COMMIT_HOOKS = frozenset({"pre-commit", "pre-merge-commit"})


def step_name(text: str) -> str:
    """Return the one spelling used for a step: ``BlackCheck`` and ``black_check`` match."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", text)
    return re.sub(r"[\s_]+", "-", text.strip()).lower()


def did_you_mean(word: str, known: Iterable[str]) -> str:
    """Return `` Did you mean 'x'?`` for a likely typo, or an empty string."""
    matches = difflib.get_close_matches(word, list(known), n=1)
    return f" Did you mean '{matches[0]}'?" if matches else ""


__all__ = ["HOOK_NAMES", "HOOKS_WITH_STDIN", "COMMIT_HOOKS", "step_name", "did_you_mean"]
