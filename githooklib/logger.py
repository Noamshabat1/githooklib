"""The loggers that hooks use to say what they are doing."""

from __future__ import annotations

import logging
import sys
from typing import Any, TextIO

TRACE = 5
SUCCESS = logging.INFO + 1
logging.addLevelName(TRACE, "TRACE")
logging.addLevelName(SUCCESS, "SUCCESS")


class Logger(logging.Logger):
    """A standard logger with two more levels: ``trace`` and ``success``."""

    def success(self, message: str, *args: Any, **kwargs: Any) -> None:
        if self.isEnabledFor(SUCCESS):
            self._log(SUCCESS, message, args, **kwargs)

    def trace(self, message: str, *args: Any, **kwargs: Any) -> None:
        if self.isEnabledFor(TRACE):
            self._log(TRACE, message, args, **kwargs)


class _StdoutHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Write to whatever ``sys.stdout`` is now, so a step's messages stay with that step."""

    @property
    def stream(self) -> TextIO:
        return sys.stdout

    @stream.setter
    def stream(self, _value: TextIO) -> None:
        pass


# A manager of our own keeps these loggers apart from the ones in the project being checked.
_root = Logger("githooklib", logging.INFO)
_root.addHandler(_StdoutHandler())
_manager = logging.Manager(_root)  # type: ignore[arg-type]
_manager.setLoggerClass(Logger)


def get_logger(name: str | None = None, prefix: str | None = None) -> Logger:
    """Return the logger with that name. ``prefix`` is accepted for hooks written for 1.x."""
    del prefix
    return _manager.getLogger(name) if name else _root  # type: ignore[return-value]


def setup_logging(level: int = logging.INFO) -> None:
    """Set the lowest level that hooks print."""
    _root.setLevel(level)


__all__ = ["Logger", "get_logger", "setup_logging", "TRACE", "SUCCESS"]
