"""Keep changes that aren't staged out of the way while a commit is checked.

When a file has both staged and unstaged changes, the commit holds one version and the folder
another. Checking the folder's version gives the wrong answer, and a formatter that stages the
file would put the unstaged changes in the commit. So for such files the staged version is put
in the folder first, and the person's own version comes back afterwards.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .git import Git

_REGULAR_FILES = ("100644", "100755")


@dataclass
class _SavedFile:
    """A file as the person left it. ``original`` is None when they had deleted it."""

    path: Path
    original: bytes | None
    mode: int
    staged: bytes = b""


@contextmanager
def only_staged_content(git: Git, tell: Callable[[str], None]) -> Iterator[None]:
    """Show the staged version of partly staged files, and bring the full version back after.

    A copy of every such file is kept inside ``.git`` until it is back, in case the computer
    stops in between.
    """
    names = _partly_staged(git)
    if not names:
        yield
        return

    copies = backups_folder(git) / f"{datetime.now():%Y-%m-%d-%H%M%S}-{os.getpid()}"
    saved = [_save(git.root / name, copies / str(number)) for number, name in enumerate(names)]
    (copies / "files.json").write_text(json.dumps(names, indent=2), encoding="utf-8")
    try:
        git.restore_staged_version(names)
        for file in saved:
            file.staged = file.path.read_bytes()
        yield
    finally:
        _bring_all_back(dict(zip(names, saved, strict=True)), copies, tell)


def backups_folder(git: Git) -> Path:
    """Return where the copies are kept."""
    return git.own_folder / "unstaged"


def leftover_backups(git: Git) -> list[Path]:
    """Return the copies left by a run that was cut off before it could bring files back."""
    folder = backups_folder(git)
    return sorted(folder.iterdir()) if folder.is_dir() else []


def _partly_staged(git: Git) -> list[str]:
    unstaged = set(git.unstaged())
    if not unstaged:
        return []
    both = [name for name in git.staged("ACMRT") if name in unstaged]
    entries = git.staged_entries(both) if both else {}
    return [
        name
        for name in both
        if entries.get(name, ("",))[0] in _REGULAR_FILES
        and not (git.root / name).is_symlink()
        and not (git.root / name).is_dir()
    ]


def _save(path: Path, copy: Path) -> _SavedFile:
    copy.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return _SavedFile(path, None, 0)
    shutil.copy2(path, copy)
    return _SavedFile(path, copy.read_bytes(), path.stat().st_mode)


def _bring_all_back(
    files: dict[str, _SavedFile], copies: Path, tell: Callable[[str], None]
) -> None:
    not_merged, stuck = [], []
    for name, file in files.items():
        try:
            if not _bring_back(file, copies):
                not_merged.append(name)
        except OSError:
            stuck.append(name)
    if not_merged:
        tell(
            f"A step changed lines you're still working on in {', '.join(not_merged)}. "
            "Your version is in the folder, and the changed one is staged."
        )
    if stuck:
        tell(f"Couldn't write {', '.join(stuck)}. Your version is safe in {copies}.")
    else:
        shutil.rmtree(copies, ignore_errors=True)


def _bring_back(file: _SavedFile, workspace: Path) -> bool:
    """Give the person their version back. Return False if a step's changes didn't fit in it."""
    if file.original is None:
        file.path.unlink(missing_ok=True)
        return True
    content: bytes | None = file.original
    current = file.path.read_bytes() if file.path.is_file() else file.staged
    if current != file.staged:
        content = _merge(file.original, file.staged, current, workspace)
    file.path.parent.mkdir(parents=True, exist_ok=True)
    file.path.write_bytes(file.original if content is None else content)
    file.path.chmod(file.mode)
    return content is not None


def _merge(mine: bytes, before: bytes, after: bytes, workspace: Path) -> bytes | None:
    """Apply what a step changed to the person's version, or return None if they collide."""
    names = []
    for name, content in (("mine", mine), ("before", before), ("after", after)):
        (workspace / name).write_bytes(content)
        names.append(str(workspace / name))
    result = subprocess.run(["git", "merge-file", "-p", *names], capture_output=True, check=False)
    return result.stdout if result.returncode == 0 else None


__all__ = ["only_staged_content", "backups_folder", "leftover_backups"]
