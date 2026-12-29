"""What the README shows is what happens."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from conftest import Repo

from githooklib.checks import BUILT_IN
from githooklib.config import StepConfig, parse_config
from githooklib.seeding import examples

README = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")


def _blocks(language: str) -> list[str]:
    return re.findall(rf"```{language}\n(.*?)```", README, re.DOTALL)


def test_the_build_server_example_is_valid() -> None:
    (workflow,) = _blocks("yml")
    steps = yaml.safe_load(workflow)["jobs"]["checks"]["steps"]
    assert "run pre-commit --since" in steps[-1]["run"]


@pytest.mark.parametrize("block", _blocks("yaml"))
def test_every_configuration_is_valid(block: str) -> None:
    parse_config(yaml.safe_load(block))


def _write(repo: Repo, block: str) -> None:
    """Write a block to the file that its first line names."""
    repo.write(block.partition("\n")[0].removeprefix("# "), block)


def test_the_hooks_run_as_they_are_written(repo: Repo) -> None:
    for block in _blocks("python")[:2]:
        _write(repo, block)
    repo.write("test_app.py", "def test_app():\n    assert True\n")
    repo.tool("install")
    repo.git("add", ".")
    output = repo.commit()
    assert "pre-commit-hook  ok" in output
    assert "no-breakpoints   ok" in output

    repo.write("test_app.py", "def test_app():\n    assert False\n")
    repo.git("add", ".")
    assert "1 failed" in repo.commit(fails=True)
    repo.write("test_app.py", "def test_app():\n    if 0: breakpoint()\n")
    repo.git("add", ".")
    assert "test_app.py still has a breakpoint()" in repo.commit(fails=True)


def test_hooks_for_several_projects(repo: Repo, tmp_path: Path) -> None:
    library = Repo.create(tmp_path / "hooks")
    settings, pinned = (block for block in _blocks("yaml") if "shared" in block)
    _write(library, settings)
    _write(library, _blocks("python")[2])
    library.git("add", ".")
    library.commit()
    library.git("tag", "v1.0")

    output = repo.tool("pin", "https://github.com/you/hooks", "v1.0", **_instead_of(library))
    lines = output[output.index("shared:") :]
    assert re.sub("[0-9a-f]{40}", "", lines) == re.sub("[0-9a-f]{40}", "", pinned)
    repo.config(lines)
    repo.tool("install")
    repo.write("a.py", "# TODO\n")
    repo.git("add", ".")
    assert "a.py still has a TODO" in repo.commit(fails=True)


def _instead_of(library: Repo) -> dict[str, str]:
    """Let Git find the made-up address in a folder."""
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{library.path.as_posix()}.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://github.com/you/hooks",
    }


def test_the_example_at_the_top_is_real_output(repo: Repo) -> None:
    pytest.importorskip("black")
    pytest.importorskip("flake8")
    repo.write("githooks/no_breakpoints.py", _blocks("python")[1])
    repo.set_up(
        "hooks:\n  pre-commit:\n    steps:\n"
        "      - use: merge-conflicts\n      - use: private-keys\n"
        "      - {run: 'black --quiet {files}', files: '*.py', restage: true}\n"
        "      - {run: 'flake8 {files}', files: '*.py'}\n"
    )
    repo.write("search.py", "import os\nx=1\n")
    repo.git("add", ".")
    output = repo.commit(fails=True)

    def without_times(text: str) -> list[str]:
        return [re.sub(r"\d\.\ds", "0.0s", line) for line in text.strip().splitlines()]

    shown = _blocks("text")[0].partition("\n")[2]
    assert without_times(output) == without_times(shown)


def test_nothing_is_missing() -> None:
    for check in BUILT_IN:
        assert f"| `{check.name}` |" in README
    for example in examples():
        assert f"- `{example}`:" in README
    for setting in ("run", "use", "with", "skip", "shared", *StepConfig.__dataclass_fields__):
        if setting != "options":
            assert f"`{setting}`" in README, setting
