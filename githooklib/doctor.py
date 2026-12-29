"""Look for reasons why hooks wouldn't run."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .command import find_program, tool_environment
from .config import PERSONAL_NAMES, find_config
from .exceptions import GithooklibException
from .git import Git
from .installer import HookState, Installer
from .project import Project
from .steps import CommandCheck
from .unstaged import leftover_backups


@dataclass(frozen=True)
class Finding:
    """One thing that was looked at. ``fix`` says what to do when it isn't fine."""

    text: str
    fix: str = ""

    @property
    def fine(self) -> bool:
        return not self.fix


def examine() -> Iterator[Finding]:
    """Yield what is fine and what isn't, most basic things first."""
    git = Git.find()
    yield Finding(f"Repository: {git.root}")
    yield from _backups(git)
    try:
        project = Project.open(git)
        hooks = project.hooks()
    except GithooklibException as error:
        yield Finding("The hooks can't be read", str(error))
        return
    if not hooks:
        yield Finding("No hooks are set up", "Run `githooklib init` to start.")
        return
    for look in _LOOKS:
        yield from look(project)


def _backups(git: Git) -> Iterator[Finding]:
    for folder in leftover_backups(git):
        yield Finding(
            f"A run was cut off, and it left copies of your files in {folder}",
            "Compare them with your files, listed in files.json there, then delete the folder.",
        )


def _installed(project: Project) -> Iterator[Finding]:
    installer = Installer(project.git)
    for hook in project.hooks():
        state = installer.state(hook)
        if state is HookState.INSTALLED:
            yield Finding(f"{hook} is installed")
        else:
            yield Finding(f"{hook}: {state.value}", f"Run `githooklib install {hook}`.")


def _personal_file(project: Project) -> Iterator[Finding]:
    file = find_config(project.git.root, PERSONAL_NAMES)
    if file and project.git.text("ls-files", "--", file.name):
        yield Finding(
            f"{file.name} is committed, and it's meant for one person",
            f"Run `git rm --cached {file.name}` and add it to .gitignore.",
        )


def _tools(project: Project) -> Iterator[Finding]:
    path = tool_environment().get("PATH")
    commands: dict[str, str] = {}
    for hook in project.hooks():
        for step in project.steps(hook):
            if isinstance(step.check, CommandCheck):
                folder = project.git.root / (step.check.cwd or "")
                program = step.check.command[0]
                commands.setdefault(program, find_program(program, folder, path) or "")
    for program, place in commands.items():
        if place:
            yield Finding(f"{program}: {place}")
        else:
            yield Finding(f"{program} wasn't found", "Install it, or remove the steps that run it.")


_LOOKS: tuple[Callable[[Project], Iterator[Finding]], ...] = (_installed, _personal_file, _tools)


__all__ = ["Finding", "examine"]
