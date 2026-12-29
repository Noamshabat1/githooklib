"""Run other programs the same way on Windows, macOS and Linux."""

from __future__ import annotations

import contextlib
import os
import shlex
import shutil
import signal
import subprocess
import sys
import sysconfig
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

NOT_FOUND = 127
NOT_RUNNABLE = 126
TIMED_OUT = 124

_WINDOWS = os.name == "nt"
_BATCH_FILES = (".bat", ".cmd")
_UNSAFE_IN_BATCH_FILES = frozenset('&|<>^%"\n')

_running: set[subprocess.Popen[bytes]] = set()
_running_lock = threading.Lock()


@dataclass
class CommandResult:
    """What a finished command returned. It is true when the command succeeded."""

    success: bool
    exit_code: int
    stdout: str
    stderr: str
    command: list[str]

    def __bool__(self) -> bool:
        return self.success

    @property
    def output(self) -> str:
        """Everything the command printed."""
        return "\n".join(part.strip("\n") for part in (self.stdout, self.stderr) if part)


def split_command(text: str) -> list[str]:
    """Split a command line at spaces, keeping quoted parts whole and backslashes as they are."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=False)
    lexer.whitespace_split = True
    lexer.commenters = ""
    lexer.escape = ""
    return list(lexer)


def tool_environment() -> dict[str, str]:
    """Return the environment for commands, where tools installed beside githooklib are found.

    An editor often runs Git without the project's virtual environment. Its folder is put first
    on PATH then, so ``black`` means the project's black. An environment that is already active
    wins, and one that pipx or uv made only to hold githooklib isn't the project's.
    """
    environment = dict(os.environ)
    environment.setdefault("PYTHONIOENCODING", "utf-8")
    active = environment.get("VIRTUAL_ENV") or environment.get("CONDA_PREFIX") == sys.prefix
    if not active and _is_in_project_environment():
        folders = [str(Path(sys.executable).parent), sysconfig.get_path("scripts")]
        path = [*dict.fromkeys(folders), environment.get("PATH", "")]
        environment["PATH"] = os.pathsep.join(path)
    return environment


def _is_in_project_environment() -> bool:
    def has(name: str) -> bool:
        return (Path(sys.prefix) / name).exists()

    is_environment = sys.prefix != sys.base_prefix or has("conda-meta")
    return is_environment and not has("pipx_metadata.json") and not has("uv-receipt.toml")


def find_program(name: str, cwd: Path | None = None, path: str | None = None) -> str | None:
    """Return the full path of a program, or None when it isn't there."""
    folder, program = os.path.split(name)
    if folder:
        path = str(Path(cwd or Path.cwd()) / folder)
    return shutil.which(program, path=path)


class CommandExecutor:
    """Runs commands and returns a result instead of raising."""

    def run(
        self,
        command: str | Sequence[str],
        cwd: str | Path | None = None,
        capture_output: bool = True,
        check: bool = False,  # accepted for hooks written for 1.x: the result says it all
        text: bool = True,
        shell: bool = False,
        timeout: float | None = None,
        *,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        combine_output: bool = False,
    ) -> CommandResult:
        """Run a command and wait for it.

        A program that isn't there gives exit code 127, and one that runs longer than ``timeout``
        seconds is stopped, with everything it started, and gives 124.
        """
        del check
        words = split_command(command) if isinstance(command, str) and not shell else command
        arguments = [words] if isinstance(words, str) else [str(word) for word in words]
        folder = Path(cwd) if cwd is not None else None
        environment = {**tool_environment(), **(env or {})}

        to_start: str | list[str]
        if shell:
            to_start = " ".join(arguments)
        else:
            program = find_program(arguments[0], folder, environment.get("PATH"))
            if program is None:
                return _not_started(arguments, NOT_FOUND, f"Command not found: {arguments[0]}")
            unsafe = _unsafe_batch_argument(program, arguments[1:])
            if unsafe is not None:
                reason = f"Windows can't safely pass this name to {arguments[0]}: {unsafe}"
                return _not_started(arguments, NOT_RUNNABLE, reason)
            to_start = [program, *arguments[1:]]

        piped = subprocess.PIPE if capture_output else None
        try:
            process = subprocess.Popen(
                to_start,
                cwd=folder,
                env=environment,
                shell=shell,
                stdin=_standard_input(stdin is not None, capture_output),
                stdout=piped,
                stderr=subprocess.STDOUT if capture_output and combine_output else piped,
                # A group of its own lets a timeout stop everything the command started. A command
                # that talks to the person directly has to stay in the terminal's group.
                start_new_session=capture_output and not _WINDOWS,
            )
        except OSError as error:
            reason = f"Couldn't start {arguments[0]}: {error.strerror or error}"
            return _not_started(arguments, NOT_RUNNABLE, reason)
        return _finish(process, arguments, stdin, timeout, text)

    def python(self, cmd: Sequence[str], *args: Any, **kwargs: Any) -> CommandResult:
        """Run Python itself with these arguments. Takes the same options as ``run``."""
        return self.run([sys.executable, *cmd], *args, **kwargs)

    def python_module(
        self, module: str, cmd: Sequence[str], *args: Any, **kwargs: Any
    ) -> CommandResult:
        """Run a Python module, as ``python -m`` does. Takes the same options as ``run``."""
        return self.python(["-m", module, *cmd], *args, **kwargs)


def stop_running_commands() -> None:
    """Stop every command that is still running, with everything it started."""
    with _running_lock:
        processes = list(_running)
    for process in processes:
        _stop(process)


def _not_started(command: list[str], exit_code: int, reason: str) -> CommandResult:
    return CommandResult(False, exit_code, "", reason, command)


def _unsafe_batch_argument(program: str, arguments: Sequence[str]) -> str | None:
    """Return an argument that cmd.exe would read as part of a command, if there is one."""
    if not program.lower().endswith(_BATCH_FILES):
        return None
    return next((each for each in arguments if _UNSAFE_IN_BATCH_FILES & set(each)), None)


def _standard_input(has_input: bool, captured: bool) -> int | None:
    """Return what a command reads: its input, nothing, or the person at the terminal."""
    if has_input:
        return subprocess.PIPE
    return subprocess.DEVNULL if captured else None


def _finish(
    process: subprocess.Popen[bytes],
    command: list[str],
    stdin: str | None,
    timeout: float | None,
    text: bool,
) -> CommandResult:
    timed_out = False
    output: tuple[bytes | None, bytes | None]
    with _running_lock:
        _running.add(process)
    try:
        try:
            output = process.communicate(stdin.encode() if stdin is not None else None, timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _stop(process)
            output = _remaining_output(process)
    except BaseException:
        _stop(process)
        raise
    finally:
        with _running_lock:
            _running.discard(process)

    stdout, stderr = (_decode(part, text) for part in output)
    if timed_out:
        message = f"Command timed out after {timeout:g} seconds"
        stderr = f"{stderr}\n{message}".lstrip("\n") if text else message
        return CommandResult(False, TIMED_OUT, stdout, stderr, command)
    return CommandResult(process.returncode == 0, process.returncode, stdout, stderr, command)


def _remaining_output(process: subprocess.Popen[bytes]) -> tuple[bytes | None, bytes | None]:
    try:
        return process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        return None, None


def _decode(output: bytes | None, text: bool) -> str:
    if not text:
        return output or b""  # type: ignore[return-value]
    return (output or b"").decode("utf-8", "replace").replace("\r\n", "\n")


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Stop a process and the ones it started, which can outlive it."""
    if _WINDOWS:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False
        )
    else:
        _signal_group(process, signal.SIGTERM)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=2)
        _signal_group(process, signal.SIGKILL)
    process.kill()


def _signal_group(process: subprocess.Popen[bytes], number: int) -> None:
    """Signal a command and what it started, but never the group githooklib itself is in."""
    if process.pid == os.getpgrp():
        return
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):
        process.send_signal(number)


__all__ = [
    "CommandExecutor",
    "CommandResult",
    "split_command",
    "find_program",
    "tool_environment",
    "stop_running_commands",
    "NOT_FOUND",
    "NOT_RUNNABLE",
    "TIMED_OUT",
]
