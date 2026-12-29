"""Remember which files a step already passed, so it can leave them out next time."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Sequence
from typing import Any

from .command import find_program
from .git import Git
from .patterns import matches
from .version import __version__

_LARGEST_SETTINGS_FILE = 1_000_000


class PassedFiles:
    """A record, for each step, of the content of every file that passed it.

    A step starts over when its command changes, when its tool is reinstalled, or when a tracked
    file changes in the top folder, where tools keep settings, or in one of the hook folders.
    """

    def __init__(self, git: Git, folder: str | None, hook_folders: Sequence[str]) -> None:
        self._root = git.root
        self._file = (git.root / folder if folder else git.own_folder) / "passed.json"
        self._git = git
        self._settings_patterns = [f"{folder.strip('/')}/**" for folder in hook_folders]
        self._steps: dict[str, dict[str, Any]] = self._load()
        self._settings: str | None = None

    def not_passed_yet(self, step: str, identity: Sequence[Any], files: Iterable[str]) -> list[str]:
        """Return the files that this step hasn't passed with their current content."""
        passed = self._passed(step, identity)
        return [file for file in files if passed.get(file) != self._digest(file)]

    def add(self, step: str, identity: Sequence[Any], files: Iterable[str]) -> None:
        """Record that these files passed the step as they are now."""
        passed = self._passed(step, identity)
        passed.update((file, self._digest(file)) for file in files)
        self._steps[step] = {"for": self._identity(identity), "files": passed}

    def save(self) -> None:
        """Write the record. Failing to only means that files are checked again."""
        temporary = self._file.with_name(f"{self._file.name}.{os.getpid()}")
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(self._steps), encoding="utf-8")
            temporary.replace(self._file)
        except OSError:
            temporary.unlink(missing_ok=True)

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {
            step: record
            for step, record in data.items()
            if isinstance(record, dict) and isinstance(record.get("files"), dict)
        }

    def _passed(self, step: str, identity: Sequence[Any]) -> dict[str, str]:
        record = self._steps.get(step, {})
        return dict(record["files"]) if record.get("for") == self._identity(identity) else {}

    def _identity(self, identity: Sequence[Any]) -> str:
        command = identity[0] if identity else ()
        tool = find_program(command[0]) if isinstance(command, tuple) and command else None
        installed = os.stat(tool).st_mtime_ns if tool else 0
        return _hash(repr((__version__, identity, installed, self._settings_digest())).encode())

    def _settings_digest(self) -> str:
        if self._settings is None:
            names = [
                name
                for name in self._git.tracked()
                if "/" not in name or matches(name, self._settings_patterns)
            ]
            small = [
                name
                for name in names
                if (self._root / name).is_file()
                and (self._root / name).stat().st_size < _LARGEST_SETTINGS_FILE
            ]
            self._settings = _hash("".join(map(self._digest, small)).encode())
        return self._settings

    def _digest(self, file: str) -> str:
        try:
            return _hash((self._root / file).read_bytes())
        except OSError:
            return ""


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


__all__ = ["PassedFiles"]
