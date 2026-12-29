"""Merges, and what a branch changed."""

from __future__ import annotations

import json

import pytest
from conftest import Repo, python

SHOW = python("import sys; print(chr(10).join(sorted(sys.argv[1:]))); sys.exit(1)")
CONFIG = f"""
hooks:
  pre-commit:
    steps:
      - {{name: names, run: {json.dumps(SHOW + " {files}")}, continue_on_failure: true}}
      - {{name: tests, run: python -V, files: "*.py"}}
"""


@pytest.fixture
def branches(repo: Repo) -> Repo:
    """Two branches that both changed both.txt, and each changed a file of their own."""
    for name in ("both.txt", "mine.txt", "theirs.py"):
        repo.write(name, "1\n2\n3\n4\n5\n6\n7\n")
    repo.git("add", ".")
    repo.commit("start")
    repo.git("switch", "--quiet", "--create", "side")
    repo.write("both.txt", "1\n2\n3\n4\n5\n6\nside\n")
    repo.write("theirs.py", "side\n")
    repo.git("commit", "--quiet", "--all", "--message", "side")
    repo.git("switch", "--quiet", "main")
    repo.write("mine.txt", "main\n")
    return repo


def _files_checked(output: str) -> list[str]:
    details = output.split("\nnames\n")[1].split("\n\n")[0]
    return details.split()


def test_after_a_conflict_only_the_merges_own_work_is_checked(branches: Repo) -> None:
    branches.write("both.txt", "1\n2\n3\n4\n5\n6\nmain\n")
    branches.git("commit", "--quiet", "--all", "--message", "main")
    branches.config(CONFIG)
    branches.tool("install")
    branches.git("merge", "side", fails=True)
    branches.write("both.txt", "solved\n")
    branches.git("add", "both.txt", "theirs.py")
    output = branches.commit(fails=True)
    assert _files_checked(output) == ["both.txt"]
    assert "tests  ok" in output, "code that came in is a reason to run the tests"


def test_what_a_branch_changed(branches: Repo) -> None:
    branches.write("both.txt", "main\n")
    branches.git("commit", "--quiet", "--all", "--message", "main")
    branches.config(CONFIG)
    branches.git("switch", "--quiet", "side")
    branches.write("mine.txt", "not committed yet\n")
    output = branches.tool("run", "pre-commit", "--since", "main", fails=True)
    assert _files_checked(output) == ["both.txt", "mine.txt", "theirs.py"]
    assert "nope isn't a commit here" in branches.tool(
        "run", "pre-commit", "--since", "nope", fails=True
    )
    branches.git("checkout", "--quiet", "--orphan", "apart")
    branches.commit("apart")
    assert "shares no commit" in branches.tool("run", "pre-commit", "--since", "main", fails=True)
