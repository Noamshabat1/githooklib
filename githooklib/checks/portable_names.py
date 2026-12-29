"""Stop a commit with file names that don't work on every system."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import PurePosixPath

from ..context import GitHookContext
from ..git import Git
from ..git_hook import HookResult, fail, hook

_NOT_ON_WINDOWS = re.compile(r'[<>:"|?*\\\x00-\x1f]|[ .]$')
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", re.IGNORECASE)


@hook()
def portable_names(context: GitHookContext) -> HookResult | None:
    """Look for names that Windows refuses, and names that differ only in capital letters.

    Windows and macOS take ``Logo.png`` and ``logo.png`` for one file, so one of them is lost.
    """
    found = [f"{file}: Windows can't have this name" for file in context.files if _is_refused(file)]
    spellings: dict[str, set[str]] = {}
    for file in Git.find(context.project_root).tracked():
        for path in _with_folders(file):
            spellings.setdefault(path.casefold(), set()).add(path)
    alike = {
        " and ".join(sorted(spellings[path.casefold()]))
        for file in context.files
        for path in _with_folders(file)
        if len(spellings.get(path.casefold(), ())) > 1
    }
    found += [f"{names}: only capital letters differ" for names in sorted(alike)]
    return fail("\n".join(["Names that don't work everywhere:", *found])) if found else None


def _is_refused(file: str) -> bool:
    parts = PurePosixPath(file).parts
    return any(_NOT_ON_WINDOWS.search(part) or _RESERVED.fullmatch(part) for part in parts)


def _with_folders(file: str) -> Iterator[str]:
    path = PurePosixPath(file)
    yield file
    yield from (str(folder) for folder in path.parents if folder.name)
