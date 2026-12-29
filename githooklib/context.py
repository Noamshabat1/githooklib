"""What a hook knows about the Git operation it runs in."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from .command import CommandExecutor, CommandResult
from .names import HOOKS_WITH_STDIN
from .patterns import select

_SCISSORS = "# ------------------------ >8 ------------------------"


@dataclass
class GitHookContext:
    """The Git operation a hook runs in.

    Attributes:
        hook_name: the Git hook, such as ``pre-commit``.
        argv: the hook's name, then the arguments Git gave it.
        project_root: the repository's top folder.
        stdin_lines: the lines Git sent, for the hooks that get any (``pre-push``).
        files: the existing files to check: changed, and fitting this hook's own patterns.
        changed_files: every changed file, deleted ones included.
    """

    hook_name: str
    argv: list[str]
    project_root: Path = field(default_factory=Path.cwd)
    stdin_lines: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)

    @property
    def args(self) -> list[str]:
        """The arguments Git gave the hook."""
        return self.argv[1:]

    @property
    def message_file(self) -> Path:
        """The file with the commit message, for the hooks about messages."""
        if self.args:
            return self.project_root / self.args[0]
        from .git import Git

        return Git.find(self.project_root).git_dir / "COMMIT_EDITMSG"

    @property
    def commit_message(self) -> str:
        """The commit message, without the comment lines Git removes from it."""
        text = self.message_file.read_text(encoding="utf-8", errors="replace")
        lines = text.split(_SCISSORS)[0].splitlines()
        return "\n".join(line for line in lines if not line.startswith("#")).strip()

    def get_changed_files(self) -> list[str]:
        """Return every changed file, deleted ones included."""
        return list(self.changed_files)

    def path(self, file: str) -> Path:
        """Return the full path of one of ``files``."""
        return self.project_root / file

    def run(self, command: str | Sequence[str], timeout: float | None = None) -> CommandResult:
        """Run a command in the repository's top folder and return its result."""
        return CommandExecutor().run(command, cwd=self.project_root, timeout=timeout)

    def narrowed(self, files: Sequence[str], exclude: Sequence[str]) -> GitHookContext:
        """Return the same context with only the files that fit the patterns."""
        return replace(self, files=select(self.files, files, exclude))

    @classmethod
    def from_argv(cls, hook_name: str) -> GitHookContext:
        """Build the context for a hook file that is run directly, as ``python my_hook.py``."""
        from .changes import changed_files, existing
        from .git import Git

        git = Git.find()
        lines: list[str] = []
        if hook_name in HOOKS_WITH_STDIN and not sys.stdin.isatty():
            lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
        context = cls(hook_name, sys.argv, git.root, lines)
        context.changed_files = changed_files(git, context, by_hand=not lines)
        context.files = existing(git.root, context.changed_files)
        return context


__all__ = ["GitHookContext"]
