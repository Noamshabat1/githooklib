"""One repository with its configuration and hooks: what every command works on."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .changes import changed_files
from .config import Config, load_config, with_shared_steps
from .context import GitHookContext
from .discovery import load_python_hooks
from .exceptions import GithooklibException
from .git import Git
from .git_hook import PythonHook
from .names import did_you_mean
from .output import Terminal, without_styles
from .runner import HookRunner, RunOptions, StepOutcome, exit_code
from .steps import Step, build_steps, hooks_with_steps

if TYPE_CHECKING:
    from .shared import SharedHooks

_MESSAGE_HOOKS = ("commit-msg", "prepare-commit-msg", "applypatch-msg")


@dataclass(frozen=True)
class Project:
    """A repository, its settings, and the hooks it writes in Python."""

    git: Git
    config: Config
    python_hooks: Sequence[PythonHook]

    @classmethod
    def open(cls, git: Git | None = None) -> Project:
        """Read a repository: this one, or the one the current folder belongs to."""
        git = git or Git.find()
        config = load_config(git.root)
        others = _shared_with(git, config)
        shared_hooks = [hook for other in others for hook in other.python_hooks]
        own_hooks = load_python_hooks(git.root, config.hook_search_paths)
        if others:
            config = with_shared_steps(config, [other.config for other in others])
        return cls(git, config, [*shared_hooks, *own_hooks])

    def hooks(self) -> list[str]:
        """Return the Git hooks that have something to run."""
        return hooks_with_steps(self.config, self.python_hooks)

    def steps(self, hook_name: str) -> list[Step]:
        """Return what runs in a Git hook, in order."""
        return build_steps(hook_name, self.config, self.python_hooks)

    def run_from_git(
        self, hook_name: str, arguments: Sequence[str], lines: Sequence[str], terminal: Terminal
    ) -> int:
        """Run a hook that Git started. Return 0 to let Git go on."""
        steps = self.steps(hook_name)
        if not steps:
            return 0
        context = GitHookContext(hook_name, [hook_name, *arguments], self.git.root, list(lines))
        context.changed_files = changed_files(self.git, context)
        code = exit_code(self._run(context, steps, terminal, RunOptions()))
        if code and hook_name in ("pre-commit", "commit-msg", "pre-merge-commit", "pre-push"):
            what = "push" if hook_name == "pre-push" else "commit"
            terminal.line(f"\nThe {what} was stopped. To {what} anyway, add --no-verify.")
        return code

    def run_by_hand(
        self,
        hook_name: str,
        arguments: Sequence[str],
        files: Sequence[str] | None,
        terminal: Terminal,
        options: RunOptions,
    ) -> list[StepOutcome]:
        """Run a hook that a person or a build server started, on the files they chose."""
        steps = self.steps(hook_name)
        if not steps:
            defined = self.hooks()
            hint = did_you_mean(hook_name, defined)
            there = f" There are steps for: {', '.join(defined)}." if defined else ""
            raise GithooklibException(f"There is nothing to run for {hook_name}.{hint}{there}")
        message_file = self.git.git_dir / "COMMIT_EDITMSG"
        if not arguments and hook_name in _MESSAGE_HOOKS and message_file.is_file():
            arguments = [str(message_file)]  # the last message, so there is one to try it on
        context = GitHookContext(hook_name, [hook_name, *arguments], self.git.root)
        if files is None:
            context.changed_files = changed_files(self.git, context, by_hand=True)
        else:
            context.changed_files = list(files)
            options = replace(options, chosen_files=True)
        return self._run(context, steps, terminal, options)

    def _run(
        self,
        context: GitHookContext,
        steps: Sequence[Step],
        terminal: Terminal,
        options: RunOptions,
    ) -> list[StepOutcome]:
        outcomes = HookRunner(self.git, self.config, terminal, options).run(context, steps)
        if any(outcome.status != "skipped" for outcome in outcomes):
            self._notify(context.hook_name, outcomes, exit_code(outcomes) == 0, terminal)
        return outcomes

    def _notify(
        self, hook_name: str, outcomes: Sequence[StepOutcome], success: bool, terminal: Terminal
    ) -> None:
        wanted = [
            settings.providers
            for settings in self.config.notifications
            if settings.providers and (settings.on_success if success else settings.on_failure)
        ]
        if not wanted:
            return
        # Loaded only here, because it takes longer than many hooks do.
        from .notifications import Notification, send_all

        failed = [outcome for outcome in outcomes if outcome.failed]
        details = "\n\n".join(f"{outcome.step.name}\n{outcome.text}" for outcome in failed)
        details = without_styles(details)
        notification = Notification(self.git.root.name, hook_name, success, details)
        problems = [text for providers in wanted for text in send_all(notification, providers)]
        if problems:
            terminal.line("\n" + "\n".join(problems))


def _shared_with(git: Git, config: Config) -> list[SharedHooks]:
    if not config.shared:
        return []
    from .shared import load

    return [load(git, source) for source in config.shared]


__all__ = ["Project"]
