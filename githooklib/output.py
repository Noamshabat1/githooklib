"""What a run looks like in the terminal."""

from __future__ import annotations

import io
import os
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, TextIO

_COLOURS = {"ok": "32", "fixed": "33", "failed": "31", "skipped": "2", "bold": "1", "dim": "2"}
_step_output: ContextVar[io.StringIO | None] = ContextVar("step_output", default=None)


class Terminal:
    """Prints a hook's progress and result."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream or sys.stdout
        self._live = _is_terminal(self._stream)
        self._coloured = _wants_colour(self._live)
        self._width = 0

    @property
    def coloured(self) -> bool:
        return self._coloured

    def line(self, text: str = "", style: str = "") -> None:
        print(self._paint(text, style), file=self._stream, flush=True)

    def start(self, title: str, step_names: list[str]) -> None:
        self._width = max((len(name) for name in step_names), default=0)
        self.line(title, "bold")

    def running(self, names: list[str]) -> None:
        """Show what is running now, where that can be erased again."""
        if self._live and self._coloured:
            print(
                self._paint(f"  running {', '.join(names)}", "dim"),
                end="",
                file=self._stream,
                flush=True,
            )

    def finished_running(self) -> None:
        if self._live and self._coloured:
            print("\r\x1b[K", end="", file=self._stream, flush=True)

    def result(self, name: str, status: str, note: str) -> None:
        text = f"  {name:<{self._width}}  {self._paint(f'{status:<7}', status)}  {note}"
        self.line(text.rstrip())

    def details(self, name: str, text: str) -> None:
        """Print what a step said, under its name."""
        self.line()
        self.line(name, "bold")
        for line in text.strip("\n").splitlines():
            self.line(f"  {line}".rstrip())

    def _paint(self, text: str, style: str) -> str:
        if not style or not self._coloured or not text:
            return text
        return f"\x1b[{_COLOURS[style]}m{text}\x1b[0m"


class _Router(io.TextIOBase):
    """Stands in for stdout or stderr and sends what a step prints to that step's own record.

    Steps can run at the same time, so one shared record would mix up their lines.
    """

    def __init__(self, real: TextIO) -> None:
        self._real = real

    def write(self, text: str) -> int:
        record = _step_output.get()
        return (self._real if record is None else record).write(text)

    def flush(self) -> None:
        self._real.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


@contextmanager
def separate_step_output() -> Iterator[None]:
    """Let ``record_output`` work until this ends."""
    real = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _Router(real[0]), _Router(real[1])
    try:
        yield
    finally:
        sys.stdout, sys.stderr = real


@contextmanager
def record_output() -> Iterator[io.StringIO]:
    """Collect everything printed in this thread."""
    record = io.StringIO()
    token = _step_output.set(record)
    try:
        yield record
    finally:
        _step_output.reset(token)


def without_styles(text: str) -> str:
    """Take out the codes with which tools colour their text in a terminal."""
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)


def prepare_streams() -> None:
    """Make sure that every file name and message can be written.

    Editors and Git's own terminal on Windows read UTF-8, which isn't what Python writes there.
    """
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding=None if stream.isatty() else "utf-8", errors="replace")


def _is_terminal(stream: TextIO) -> bool:
    return hasattr(stream, "isatty") and stream.isatty()


def _wants_colour(is_terminal: bool) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return is_terminal and os.environ.get("TERM") != "dumb" and _terminal_understands_colour()


def _terminal_understands_colour() -> bool:
    if sys.platform != "win32":
        return True
    import ctypes

    output, mode = ctypes.windll.kernel32.GetStdHandle(-11), ctypes.c_ulong()
    if not ctypes.windll.kernel32.GetConsoleMode(output, ctypes.byref(mode)):
        return False
    return bool(ctypes.windll.kernel32.SetConsoleMode(output, mode.value | 0x0004))


__all__ = ["Terminal", "separate_step_output", "record_output", "prepare_streams", "without_styles"]
