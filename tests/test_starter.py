"""`githooklib init` starts with the tools a project already uses."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml
from conftest import WINDOWS, Repo

from githooklib.config import parse_config
from githooklib.starter import TOOLS, starter_config, tools_used_in


def _install(folder: Path, *names: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        tool = folder / (f"{name}.cmd" if WINDOWS else name)
        tool.write_text("@exit /b 0\n" if WINDOWS else "#!/bin/sh\n", "utf-8")
        tool.chmod(0o755)


@pytest.fixture
def tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty folder that is the only one on PATH."""
    folder = tmp_path / "tools"
    folder.mkdir()
    monkeypatch.setattr("githooklib.starter.tool_environment", lambda: {"PATH": str(folder)})
    return folder


def _found(root: Path) -> list[str]:
    return [tool.name for tool in tools_used_in(root)]


def test_a_tool_has_to_be_named_and_installed(tmp_path: Path, tools: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    _install(tools, "black", "pytest", "flake8")
    assert _found(root) == []
    (root / "pyproject.toml").write_text('dev = ["black>=24", "pytest-cov", "ruff"]', "utf-8")
    assert _found(root) == ["black"]
    (root / "tests").mkdir()
    (root / "tests/conftest.py").write_text("", "utf-8")
    (root / ".flake8").write_text("", "utf-8")
    assert _found(root) == ["black", "flake8", "pytest"]


def test_node_and_go(tmp_path: Path, tools: Path) -> None:
    root = tmp_path / "project"
    _install(root / "node_modules/.bin", "eslint", "prettier")
    _install(tools, "go", "gofmt")
    (root / "package.json").write_text('{"devDependencies": {"eslint": "9"}}', "utf-8")
    (root / "go.mod").write_text("module x", "utf-8")
    assert _found(root) == ["eslint", "gofmt", "go test"]


def test_what_is_written_can_be_read_back() -> None:
    for chosen in ([], TOOLS, TOOLS[-1:], TOOLS[:1]):
        config = parse_config(yaml.safe_load(starter_config(chosen)))
        steps = [step for hook in config.hooks.values() for step in hook.steps]
        assert len(steps) == 3 + len(list(chosen))


def test_init_says_what_it_found(repo: Repo, tmp_path: Path) -> None:
    _install(tmp_path / "tools", "black")
    repo.write("requirements-dev.txt", "black\n")
    path = f"{tmp_path / 'tools'}{os.pathsep}{os.environ['PATH']}"
    output = repo.tool("init", PATH=path)
    assert "It has a step for each tool this project uses: black." in output
    repo.write("a.py", "a = 1\n")
    repo.git("add", ".")
    assert "black" in repo.commit(PATH=path)
