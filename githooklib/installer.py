"""Put the small scripts in Git's hooks folder that start githooklib, and take them out."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from enum import Enum
from pathlib import Path

from .exceptions import InstallError
from .git import Git
from .names import HOOK_NAMES, HOOKS_WITH_STDIN, did_you_mean
from .version import __version__

EARLIER_HOOK_SUFFIX = ".before-githooklib"
_MARK = "# Installed by githooklib"

# Git runs hooks with `sh` on every system, and brings its own on Windows.
_SCRIPT = """#!/bin/sh
{mark} {version}. To remove it: githooklib uninstall {hook}
{earlier}python={python}
package={package}
if [ -x "$python" ] && [ -d "$package" ]; then
  {send}"$python" {flags}-m githooklib hook {hook} "$@"
  exit
fi
if command -v githooklib >/dev/null 2>&1; then
  {send}githooklib hook {hook} "$@"
  exit
fi
echo "The {hook} hook can't find githooklib. It was moved or removed." >&2
echo "Install it again and run: githooklib install" >&2
echo "Or delete this file: $0" >&2
exit 1
"""

_LOCATIONS = re.compile(r"^python='(.*)'\npackage='(.*)'$", re.MULTILINE)

_EARLIER = """# This hook was here first, so it runs first.
if [ -x "$0{suffix}" ]; then
  "$0{suffix}" "$@" || exit $?
fi
"""

# Both hooks need what Git sends, and it can be read only once.
_EARLIER_WITH_INPUT = """# This hook was here first, so it runs first. Both need what Git sends.
input=$(cat)
send() {{ [ -z "$input" ] || printf '%s\\n' "$input"; }}
if [ -x "$0{suffix}" ]; then
  send | "$0{suffix}" "$@" || exit $?
fi
"""


class HookState(Enum):
    """What is in Git's hooks folder under a hook's name."""

    MISSING = "not installed"
    INSTALLED = "installed"
    OUTDATED = "needs an update"
    OTHER = "not from githooklib"


class Installer:
    """Installs and removes hooks in one repository."""

    def __init__(self, git: Git) -> None:
        self._git = git
        self._folder = git.hooks_dir()

    def state(self, hook: str) -> HookState:
        """Return what is installed under this hook's name."""
        script = self._folder / hook
        if not script.is_file():
            return HookState.MISSING
        text = script.read_text(encoding="utf-8", errors="replace")
        if text == self._script(hook, *_locations_in(text)):
            return HookState.INSTALLED
        if _MARK in text or _is_from_1x(text):
            return HookState.OUTDATED
        return HookState.OTHER

    def runs_earlier_hook(self, hook: str) -> bool:
        """Tell whether a hook that was there before still runs first."""
        return self._earlier(hook).is_file()

    def installed(self) -> list[str]:
        """Return the hooks that githooklib put here."""
        ours = (HookState.INSTALLED, HookState.OUTDATED)
        return [hook for hook in HOOK_NAMES if self.state(hook) in ours]

    def install(self, hook: str) -> None:
        """Install a hook. One that is there already is kept, and runs first."""
        _check_name(hook)
        if self._is_shared():
            raise self._shared_folder_error(hook)
        self._folder.mkdir(parents=True, exist_ok=True)
        script, earlier = self._folder / hook, self._earlier(hook)
        if self.state(hook) is HookState.OTHER:
            if earlier.exists():
                raise InstallError(
                    f"{script} isn't from githooklib, and {earlier.name} is there too. "
                    "Keep the one you need under the first name and delete the other."
                )
            script.rename(earlier)
        # Bytes, because `sh` can't read a script with Windows line endings.
        script.write_bytes(self._script(hook).encode("utf-8"))
        script.chmod(0o755)

    def follow_project(self) -> None:
        """From now on, let hooks that the project adds later be installed when a hook runs."""
        self._following.parent.mkdir(parents=True, exist_ok=True)
        self._following.touch()

    def install_added(self, hooks: Iterable[str]) -> list[str]:
        """Install these hooks where they are missing, if everything is to follow the project."""
        if self._is_shared() or not self._following.is_file():
            return []
        added = [hook for hook in hooks if self.state(hook) is HookState.MISSING]
        for hook in added:
            self.install(hook)
        return added

    def uninstall(self, hook: str) -> None:
        """Remove a hook that githooklib installed, and bring back the one before it."""
        _check_name(hook)
        state = self.state(hook)
        script = self._folder / hook
        if state is HookState.MISSING:
            raise InstallError(f"{hook} isn't installed.")
        if state is HookState.OTHER:
            raise InstallError(f"{script} isn't from githooklib, so it was left alone.")
        self._following.unlink(missing_ok=True)  # whoever removes one chooses for themselves
        script.unlink()
        if self.runs_earlier_hook(hook):
            self._earlier(hook).rename(script)

    @property
    def _following(self) -> Path:
        return self._git.common_dir / "githooklib" / "follows-project"

    def _earlier(self, hook: str) -> Path:
        return self._folder / f"{hook}{EARLIER_HOOK_SUFFIX}"

    def _is_shared(self) -> bool:
        """Tell whether other repositories or other people use Git's hooks folder too.

        The script holds the path of Python on this computer, so it doesn't belong there.
        """
        return not self._folder.resolve().is_relative_to(self._git.common_dir.resolve())

    def _shared_folder_error(self, hook: str) -> InstallError:
        return InstallError(
            f"Git runs this repository's hooks from {self._folder} (its core.hooksPath setting), "
            "which isn't only for this copy of the repository. "
            f"Add this line to {self._folder / hook} yourself:\n"
            f'  githooklib hook {hook} "$@"\n'
            "Or go back to Git's own folder: git config --unset core.hooksPath"
        )

    def _script(self, hook: str, python: str = "", package: str = "") -> str:
        earlier = send = ""
        if self.runs_earlier_hook(hook):
            both_need_input = hook in HOOKS_WITH_STDIN
            template = _EARLIER_WITH_INPUT if both_need_input else _EARLIER
            earlier = template.format(suffix=EARLIER_HOOK_SUFFIX)
            send = "send | " if both_need_input else ""
        return _SCRIPT.format(
            mark=_MARK,
            version=__version__,
            hook=hook,
            earlier=earlier,
            send=send,
            python=python or _quoted(Path(sys.executable)),
            package=package or _quoted(Path(__file__).parent),
            # Keeps a json.py in the project from being taken for Python's own.
            flags="-P " if sys.version_info >= (3, 11) else "",
        )


def _check_name(hook: str) -> None:
    if hook not in HOOK_NAMES:
        hint = did_you_mean(hook, HOOK_NAMES)
        raise InstallError(f"'{hook}' isn't a Git hook githooklib can run.{hint}")


def _locations_in(script: str) -> tuple[str, str]:
    """Return where an installed script finds Python and githooklib, while both are still there.

    The same Python can have several names, and any of them will do.
    """
    found = _LOCATIONS.search(script)
    if found is None or not all(
        Path(path.replace("'\\''", "'")).exists() for path in found.groups()
    ):
        return "", ""
    return f"'{found[1]}'", f"'{found[2]}'"


def _is_from_1x(text: str) -> bool:
    return '"-m", "githooklib", "run"' in text


def _quoted(path: Path) -> str:
    """Write a path so that `sh` reads it as it is."""
    return "'" + path.as_posix().replace("'", "'\\''") + "'"


__all__ = ["Installer", "HookState", "EARLIER_HOOK_SUFFIX"]
