"""A real repository for every test, with real Git running the installed hooks."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

WINDOWS = sys.platform == "win32"


class Repo:
    """A repository in a temporary folder, and the commands a person would type in it."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def create(cls, path: Path) -> Repo:
        path.mkdir(parents=True, exist_ok=True)
        repo = cls(path)
        repo.git("init", "--quiet", "--initial-branch=main")
        return repo

    def git(self, *arguments: str, fails: bool = False, **env: str) -> str:
        """Run Git and return everything it printed."""
        return self._run(["git", *arguments], fails, env)

    def tool(self, *arguments: str, fails: bool = False, cwd: str = "", **env: str) -> str:
        """Run githooklib and return everything it printed."""
        # Like the installed command, and unlike `python -m`, leave the current folder out.
        python = [sys.executable, *(["-P"] if sys.version_info >= (3, 11) else [])]
        return self._run([*python, "-m", "githooklib", *arguments], fails, env, cwd)

    def write(self, name: str, content: str | bytes) -> Path:
        file = self.path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content if isinstance(content, bytes) else content.encode())
        return file

    def read(self, name: str) -> str:
        return (self.path / name).read_bytes().decode()

    def staged(self, name: str) -> str:
        return self.git("show", f":{name}")

    def committed(self, name: str) -> str:
        return self.git("show", f"HEAD:{name}")

    def config(self, text: str) -> None:
        self.write(".githooklib.yaml", text)

    def commit(self, message: str = "change", fails: bool = False, **env: str) -> str:
        """Commit what is staged."""
        return self.git("commit", "-m", message, fails=fails, **env)

    def set_up(self, config: str) -> None:
        """Commit a configuration and install its hooks."""
        self.config(config)
        self.git("add", ".")
        self.commit("set up")
        self.tool("install")

    def log(self) -> list[str]:
        """Return the messages of all commits, newest first."""
        return self.git("log", "--format=%s").splitlines()

    def _run(self, command: list[str], fails: bool, env: dict[str, str], cwd: str = "") -> str:
        result = subprocess.run(
            command,
            cwd=self.path / cwd,
            env={**os.environ, **env},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        output = result.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
        assert (result.returncode != 0) == fails, f"exit code {result.returncode}\n{output}"
        return output


@pytest.fixture(autouse=True)
def _own_git_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the settings of whoever runs the tests out of them."""
    settings = tmp_path / "gitconfig"
    settings.write_text(
        "[user]\n  name = Test\n  email = test@example.com\n"
        "[core]\n  autocrlf = false\n[commit]\n  gpgsign = false\n[push]\n  negotiate = false\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in list(os.environ):
        if name.startswith(("GIT_", "GITHOOKLIB")) and not name.startswith("GIT_CONFIG"):
            monkeypatch.delenv(name)
    for name in ("FORCE_COLOR", "NO_COLOR"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo.create(tmp_path / "project")


def python(code: str) -> str:
    """Return a `run` line for a step that runs this Python code. It can't hold single quotes."""
    assert "'" not in code
    return f"python -c '{code}'"
