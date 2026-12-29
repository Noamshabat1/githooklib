"""How a hook is written in Python: a function marked with ``@hook``, or a class."""

from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from inspect import isabstract, signature
from typing import Any

from .command import CommandExecutor
from .context import GitHookContext
from .logger import Logger, get_logger
from .names import step_name


@dataclass
class HookResult:
    """What a hook returns: whether the Git operation may go on, and a message to show."""

    success: bool
    message: str | None = None
    exit_code: int = 0

    def __post_init__(self) -> None:
        if self.success:
            self.exit_code = 0
        elif self.exit_code == 0:
            self.exit_code = 1

    def __bool__(self) -> bool:
        return self.success


def fail(message: str) -> HookResult:
    """Return a result that stops the Git operation and shows why."""
    return HookResult(False, message)


Check = Callable[[GitHookContext], HookResult]


@dataclass(frozen=True)
class PythonHook:
    """A hook found in Python code, whether it was written as a function or as a class.

    Attributes:
        name: what steps and messages call it.
        hook_name: the Git hook it belongs to, or None when it only runs where a step uses it.
        files, exclude: patterns for the files it is about.
        configure: takes the options from the configuration file and returns the check to run.
    """

    name: str
    hook_name: str | None
    files: tuple[str, ...]
    exclude: tuple[str, ...]
    configure: Callable[..., Check]


def hook(
    hook_name: str | None = None,
    *,
    files: str | Sequence[str] = (),
    exclude: str | Sequence[str] = (),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Make a function run in a Git hook.

    The function takes a ``GitHookContext``, then any options with defaults. It returns
    ``fail("why")`` to stop the Git operation, and nothing when all is well.

    Without a hook name, it runs only where a step in the configuration file uses it.
    """

    def mark(function: Callable[..., Any]) -> Callable[..., Any]:
        def configure(**options: Any) -> Check:
            signature(function).bind(None, **options)  # refuse options it doesn't have
            return partial(_call, function, options)

        found = PythonHook(
            name=step_name(function.__name__),
            hook_name=hook_name,
            files=as_patterns(files),
            exclude=as_patterns(exclude),
            configure=configure,
        )
        function.python_hook = found  # type: ignore[attr-defined]
        return function

    return mark


class GitHook(ABC):
    """A hook written as a class, for one that needs to keep something between its methods."""

    logger: Logger = get_logger()
    command_executor = CommandExecutor()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls.logger = get_logger(cls.__name__)

    @classmethod
    @abstractmethod
    def get_hook_name(cls) -> str:
        """Return the Git hook this runs in, such as ``pre-commit``."""

    @classmethod
    def get_file_patterns(cls) -> list[str] | None:
        """Return patterns such as ``["*.py"]``. The hook runs only when a changed file fits one.

        None, or an empty list, runs it every time.
        """
        return None

    @abstractmethod
    def execute(self, context: GitHookContext) -> HookResult:
        """Do the work, and return whether the Git operation may go on."""

    def run(self) -> int:
        """Run this hook by itself and return its exit code."""
        context = GitHookContext.from_argv(self.get_hook_name())
        patterns = as_patterns(self.get_file_patterns())
        if patterns and not context.narrowed(patterns, ()).files:
            return 0
        result = self.execute(context.narrowed(patterns, ()))
        if result.message:
            print(result.message, file=sys.stdout if result.success else sys.stderr)
        return result.exit_code


def python_hooks_in(module: Any) -> list[PythonHook]:
    """Return the hooks a module defines, in the order they are written."""
    found = []
    for value in vars(module).values():
        if getattr(value, "__module__", None) != module.__name__:
            continue
        marked = getattr(value, "python_hook", None)
        if isinstance(marked, PythonHook):
            found.append(marked)
        elif isinstance(value, type) and issubclass(value, GitHook) and not isabstract(value):
            found.append(_from_class(value))
    return list(dict.fromkeys(found))


def as_patterns(value: str | Sequence[str] | None) -> tuple[str, ...]:
    """Return patterns as a tuple, whether one was given or several."""
    return (value,) if isinstance(value, str) else tuple(value or ())


def _from_class(cls: type[GitHook]) -> PythonHook:
    def configure(**options: Any) -> Check:
        return cls(**options).execute

    return PythonHook(
        name=step_name(cls.__name__),
        hook_name=cls.get_hook_name(),
        files=as_patterns(cls.get_file_patterns()),
        exclude=(),
        configure=configure,
    )


def _call(function: Callable[..., Any], options: dict[str, Any], context: Any) -> HookResult:
    """Call a hook function and turn what it returns into a result."""
    returned = function(context, **options)
    if returned is None:
        return HookResult(True)
    if isinstance(returned, HookResult):
        return returned
    raise TypeError(
        f"{function.__name__} returned {returned!r}. Return fail('why') to stop, or nothing."
    )


__all__ = [
    "GitHook",
    "HookResult",
    "PythonHook",
    "Check",
    "hook",
    "fail",
    "as_patterns",
    "python_hooks_in",
]
