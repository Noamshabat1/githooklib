"""`githooklib init` starts with the tools a project already uses."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
import yaml
from conftest import WINDOWS, Repo

from githooklib.config import parse_config
from githooklib.starter import TOOLS, Tool, starter_config, tools_named_in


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
    """Return the names of the tools that a project uses, with a ? after those not installed."""
    found = tools_named_in(root).items()
    return [tool.name if installed else f"{tool.name}?" for tool, installed in found]


def test_a_tool_has_to_be_named(tmp_path: Path, tools: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    _install(tools, "black", "pytest", "flake8")
    assert _found(root) == []
    (root / "pyproject.toml").write_text('dev = ["black>=24", "pytest-cov", "ruff"]', "utf-8")
    assert _found(root) == ["black", "ruff?"]
    (root / "tests").mkdir()
    (root / "tests/conftest.py").write_text("", "utf-8")
    (root / ".flake8").write_text("", "utf-8")
    assert _found(root) == ["black", "ruff?", "flake8", "pytest"]


def test_ruff_formats_only_where_the_project_does_that(tmp_path: Path, tools: Path) -> None:
    _install(tools, "ruff")
    (tmp_path / "pyproject.toml").write_text('dev = ["ruff"]\n[tool.ruff.lint]\n', "utf-8")
    assert _found(tmp_path) == ["ruff"]
    (tmp_path / "Makefile").write_text("lint:\n\truff format .\n", "utf-8")
    assert _found(tmp_path) == ["ruff", "ruff format"]


def test_node_and_go(tmp_path: Path, tools: Path) -> None:
    root = tmp_path / "project"
    _install(root / "node_modules/.bin", "eslint", "prettier")
    _install(tools, "go", "gofmt")
    (root / "package.json").write_text('{"devDependencies": {"eslint": "9"}}', "utf-8")
    (root / "go.mod").write_text("module x", "utf-8")
    assert _found(root) == ["eslint", "gofmt", "go test"]


def _steps_in(text: str) -> int:
    config = parse_config(yaml.safe_load(text))
    return sum(len(hook.steps) for hook in config.hooks.values())


@pytest.mark.parametrize("chosen", [TOOLS, TOOLS[-1:], TOOLS[:1]])
@pytest.mark.parametrize("installed", [True, False])
def test_what_is_written_can_be_read_back(chosen: tuple[Tool, ...], installed: bool) -> None:
    text = starter_config(dict.fromkeys(chosen, installed))
    on = [
        tool
        for tool in chosen
        if (installed and tool.hook == "pre-commit") or tool.hook == "commit-msg"
    ]
    assert _steps_in(text) == 4 + len(on)

    explained = re.sub(r"(?m)^ +# (Run any|Take out).*\n( +# .*black.*\n( +#   .*\n)+)?", "", text)
    assert _steps_in(re.sub(r"(?m)^( +)# ", r"\1", explained)) == 4 + len(chosen)


def test_init_says_what_it_found(repo: Repo, tmp_path: Path) -> None:
    _install(tmp_path / "tools", "black")
    repo.write("requirements-dev.txt", "black\n")
    repo.write("package.json", '{"devDependencies": {"prettier": "3"}}')
    path = f"{tmp_path / 'tools'}{os.pathsep}{os.environ['PATH']}"
    output = repo.tool("init", PATH=path)
    assert "It has a step for each tool this project uses: black." in output
    assert "those steps are off: prettier." in output
    repo.write("a.py", "a = 1\n")
    repo.git("add", ".")
    assert "black" in repo.commit(PATH=path)
