"""Turn a hook's configuration and Python code into the list of steps to run."""

from __future__ import annotations

import os
import posixpath
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from .command import NOT_FOUND, CommandExecutor, CommandResult
from .config import ARGS, FILES, Config, HookConfig, StepConfig
from .context import GitHookContext
from .exceptions import ConfigurationError
from .git_hook import Check, HookResult, PythonHook
from .names import HOOKS_WITH_STDIN, did_you_mean, step_name
from .patterns import select

# Windows allows about 32,000 characters in one command, and 8,000 in a .cmd file such as npx.
_LONGEST_FILE_LIST = 7_000 if os.name == "nt" else 100_000


@dataclass(frozen=True)
class Step:
    """One thing to run in a hook.

    ``check`` does the work, so a new kind of step is a new kind of check and nothing else.
    With a ``folder``, the step is only about the files in it.
    ``identity`` is everything that would make an earlier result out of date.
    """

    name: str
    check: Check
    files: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    folder: str = ""
    needs_files: bool = False
    parallel: bool = False
    continue_on_failure: bool = False
    restage: bool = False
    cache: bool = False
    identity: tuple[Any, ...] = field(default=(), repr=False)

    def narrow(self, context: GitHookContext) -> GitHookContext:
        """Return the context with only this step's files."""
        return replace(context, files=self._mine(context.files))

    def is_about(self, context: GitHookContext) -> bool:
        """Tell whether something this step looks at has changed.

        A step without patterns is about everything, and a deleted file is a change too: the
        tests should run after it.
        """
        if not (self.files or self.exclude or self.folder or self.needs_files):
            return True
        return bool(self._mine(context.changed_files))

    def applies_to(self, context: GitHookContext) -> bool:
        """Tell whether there is anything for this step to do now.

        A step that is given file names also needs files that still exist.
        """
        if self.needs_files and not self.narrow(context).files:
            return False
        return self.is_about(context)

    def _mine(self, paths: Sequence[str]) -> list[str]:
        here = [path for path in paths if path.startswith(self.folder)]
        return select(here, self.files, self.exclude)


@dataclass(frozen=True)
class CommandCheck:
    """Runs a command from the configuration file, more than once if the file list is long."""

    command: tuple[str, ...]
    cwd: str | None = None
    timeout: float | None = None
    env: Mapping[str, str] = field(default_factory=dict)

    def __call__(self, context: GitHookContext) -> HookResult:
        outputs = []
        for files in self._batches(context.files) if FILES in self.command else [[]]:
            result = self._run(context, files)
            outputs.append(result.output)
            if not result:
                return HookResult(False, _explain(result, outputs), max(result.exit_code, 1))
        return HookResult(True, "\n".join(output for output in outputs if output))

    def _run(self, context: GitHookContext, files: Sequence[str]) -> CommandResult:
        placeholders: dict[str, Sequence[str]] = {FILES: files, ARGS: context.args}
        words = [each for word in self.command for each in placeholders.get(word, (word,))]
        lines = "".join(f"{line}\n" for line in context.stdin_lines)
        return CommandExecutor().run(
            words,
            cwd=context.project_root / (self.cwd or ""),
            timeout=self.timeout,
            env=self.env,
            stdin=lines if context.hook_name in HOOKS_WITH_STDIN else None,
            combine_output=True,
        )

    def _batches(self, files: Sequence[str]) -> Iterator[list[str]]:
        batch: list[str] = []
        length = 0
        for file in files:
            name = self._as_argument(file)
            if batch and length + len(name) > _LONGEST_FILE_LIST:
                yield batch
                batch, length = [], 0
            batch.append(name)
            length += len(name) + 3
        yield batch

    def _as_argument(self, file: str) -> str:
        if self.cwd:
            file = os.path.relpath(file, self.cwd).replace(os.sep, "/")
        # A file called "-rf" would otherwise be read as an option.
        return f"./{file}" if file.startswith("-") else file


def build_steps(hook_name: str, config: Config, python_hooks: Sequence[PythonHook]) -> list[Step]:
    """Return the steps of a Git hook: the configured ones, then the project's Python hooks.

    A Python hook that a configured step uses runs there, with that step's options, and not
    a second time at the end.
    """
    hook_config = config.hooks.get(hook_name, HookConfig())
    if not hook_config.enabled:
        return []
    available = _available(python_hooks)
    steps = []
    used = set()
    for step in hook_config.steps:
        if step.use:
            python_hook = _find(step.use, available, hook_name)
            used.add(python_hook)
            steps.append(_python_step(step, python_hook, hook_config))
        else:
            steps.append(_command_step(step, hook_config))
    for python_hook in python_hooks:
        if python_hook.hook_name == hook_name and python_hook not in used:
            step = StepConfig(name=python_hook.name, use=python_hook.name)
            steps.append(_python_step(step, python_hook, hook_config))
    return steps


def hooks_with_steps(config: Config, python_hooks: Sequence[PythonHook]) -> list[str]:
    """Return the Git hooks that have something to run."""
    names = dict.fromkeys([*config.hooks, *(hook.hook_name for hook in python_hooks)])
    return [name for name in names if name and build_steps(name, config, python_hooks)]


def _available(python_hooks: Sequence[PythonHook]) -> dict[str, PythonHook]:
    from .checks import BUILT_IN

    return {hook.name: hook for hook in (*BUILT_IN, *python_hooks)}


def _find(name: str, available: Mapping[str, PythonHook], hook_name: str) -> PythonHook:
    found = available.get(step_name(name))
    if found is None:
        hint = did_you_mean(step_name(name), available)
        raise ConfigurationError(
            f"hooks.{hook_name} uses '{name}', and there is no check with that name.{hint} "
            f"There are: {', '.join(sorted(available))}."
        )
    return found


def _command_step(step: StepConfig, hook_config: HookConfig) -> Step:
    return Step(
        name=step.name,
        check=CommandCheck(step.run, step.cwd, step.timeout, step.env),
        files=step.files or hook_config.files,
        exclude=step.exclude,
        folder=f"{posixpath.normpath(step.cwd)}/" if step.cwd else "",
        needs_files=FILES in step.run,
        parallel=step.parallel,
        continue_on_failure=step.continue_on_failure,
        restage=step.restage,
        cache=step.cache,
        identity=(step.run, step.cwd, sorted(step.env.items())),
    )


def _python_step(step: StepConfig, python_hook: PythonHook, hook_config: HookConfig) -> Step:
    try:
        check = python_hook.configure(**step.options)
    except TypeError as error:
        raise ConfigurationError(f"{step.name}: {error}") from None
    return Step(
        name=step.name,
        check=check,
        files=step.files or python_hook.files or hook_config.files,
        exclude=(*step.exclude, *python_hook.exclude),
        parallel=step.parallel,
        continue_on_failure=step.continue_on_failure,
        restage=step.restage,
        cache=step.cache,
        identity=(python_hook.name, sorted(step.options.items())),
    )


def _explain(result: CommandResult, outputs: Sequence[str]) -> str:
    if result.exit_code == NOT_FOUND and not result.stdout:
        program = result.command[0]
        return f"{program} isn't installed, or isn't on PATH. Install it, or remove this step."
    text = "\n".join(output for output in outputs if output)
    return text or f"{' '.join(result.command[:3])} stopped with exit code {result.exit_code}."


__all__ = ["Step", "CommandCheck", "build_steps", "hooks_with_steps"]
