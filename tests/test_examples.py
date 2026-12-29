"""The hooks that `githooklib seed` adds do what they say, as they are."""

from __future__ import annotations

import subprocess
import sys

import pytest
from conftest import Repo


def _has(module: str) -> bool:
    code = f"import {module}"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, check=False)
    return result.returncode == 0


def _seed(repo: Repo, name: str) -> None:
    assert f"Added githooks/{name}.py" in repo.tool("seed", name)
    repo.tool("install")
    repo.git("add", ".")
    repo.git("commit", "--quiet", "--no-verify", "-m", "chore: set up")


def _try(repo: Repo, content: str, fails: bool) -> str:
    repo.write("test_app.py", content)
    repo.git("add", ".")
    return repo.commit("feat: app", fails=fails)


def test_the_list_says_what_each_one_does(repo: Repo) -> None:
    output = repo.tool("seed")
    assert "pre_commit_black         Format the Python files" in output
    assert len(output.splitlines()) == 6


def test_a_wrong_name_and_a_file_that_is_there(repo: Repo) -> None:
    assert "Did you mean 'pre_commit_black'?" in repo.tool("seed", "pre_commit_blak", fails=True)
    repo.tool("seed", "pre_commit_black")
    repo.write("githooks/pre_commit_black.py", "mine")
    assert "left alone" in repo.tool("seed", "pre_commit_black", fails=True)
    assert repo.read("githooks/pre_commit_black.py") == "mine"


@pytest.mark.skipif(not _has("black"), reason="needs black")
def test_black(repo: Repo) -> None:
    _seed(repo, "pre_commit_black")
    _try(repo, "x=1\n", fails=False)
    assert repo.committed("test_app.py") == "x = 1\n"
    repo.write("test_app.py", "x=2\n" + "\n" * 9)
    repo.git("add", ".")
    repo.write("test_app.py", "x=2\n" + "\n" * 9 + "not_staged = 1\n")
    repo.commit("feat: more")
    assert "not_staged" not in repo.committed("test_app.py")
    assert "not_staged" in repo.read("test_app.py")
    assert "error" in _try(repo, "x = (\n", fails=True)


@pytest.mark.skipif(not _has("isort"), reason="needs isort")
def test_isort(repo: Repo) -> None:
    _seed(repo, "pre_commit_isort")
    _try(repo, "import sys\nimport os\n", fails=False)
    assert repo.committed("test_app.py") == "import os\nimport sys\n"


@pytest.mark.skipif(not _has("flake8"), reason="needs flake8")
def test_flake8(repo: Repo) -> None:
    _seed(repo, "pre_commit_flake8")
    assert "F401" in _try(repo, "import os\n", fails=True)
    _try(repo, "x = 1\n", fails=False)


def test_pytest(repo: Repo) -> None:
    _seed(repo, "pre_commit_pytest")
    assert "1 failed" in _try(repo, "def test_app():\n    assert 0\n", fails=True)
    _try(repo, "def test_app():\n    assert 1\n", fails=False)


@pytest.mark.skipif(not _has("pytest_cov"), reason="needs pytest-cov")
def test_coverage(repo: Repo) -> None:
    _seed(repo, "pre_push_coverage")
    repo.write("app.py", "def a():\n" + "    x = 1\n" * 20)
    repo.write("test_app.py", "import app\n\n\ndef test_app():\n    assert app\n")
    assert "less than fail-under=80" in repo.tool("run", "pre-push", fails=True)
    repo.write("test_app.py", "import app\n\n\ndef test_app():\n    app.a()\n")
    repo.tool("run", "pre-push")


def test_commit_messages(repo: Repo) -> None:
    _seed(repo, "commit_msg_conventional")
    message = "Add a file"
    assert f"`fix: {message}`" in repo.git("commit", "--allow-empty", "-m", message, fails=True)
    repo.write("a.txt", "a")
    repo.git("add", ".")
    repo.commit("feat(api)!: add a file")
    repo.git("revert", "--no-edit", "HEAD")


def test_all_of_them_together(repo: Repo) -> None:
    """In 1.x a second hook for the same Git hook was an error."""
    for name in repo.tool("seed").splitlines():
        repo.tool("seed", name.split()[0])
    output = repo.tool("list")
    for step in ("black-pre-commit", "flake8-pre-commit", "coverage-pre-push"):
        assert step in output
