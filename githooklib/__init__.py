"""Git hooks from one file, or written in Python."""

from .command import CommandExecutor, CommandResult
from .context import GitHookContext
from .git_hook import GitHook, HookResult, fail, hook
from .logger import SUCCESS, TRACE, Logger, get_logger, setup_logging
from .version import MINIMUM_COMPATIBLE_VERSION, __version__, is_version_compatible

__all__ = [
    "hook",
    "fail",
    "GitHook",
    "GitHookContext",
    "HookResult",
    "CommandExecutor",
    "CommandResult",
    "Logger",
    "get_logger",
    "setup_logging",
    "TRACE",
    "SUCCESS",
    "is_version_compatible",
    "MINIMUM_COMPATIBLE_VERSION",
    "__version__",
]
