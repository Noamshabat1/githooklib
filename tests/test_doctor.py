"""`githooklib doctor` finds what would keep hooks from running."""

from __future__ import annotations

from conftest import Repo


def test_when_all_is_well(repo: Repo) -> None:
    repo.set_up("hooks:\n  pre-commit:\n    steps:\n      - run: python -V\n")
    output = repo.tool("doctor")
    assert "pre-commit is installed" in output
    assert "problem" not in output


def test_what_is_wrong(repo: Repo) -> None:
    repo.config("hooks:\n  pre-commit:\n    steps:\n      - run: no-such-tool\n")
    repo.write(".git/githooklib/unstaged/2026-01-01/files.json", "[]")
    output = repo.tool("doctor", fails=True)
    assert "githooklib install pre-commit" in output
    assert "no-such-tool wasn't found" in output
    assert "left copies of your files" in output


def test_without_hooks_and_with_a_broken_file(repo: Repo) -> None:
    assert "githooklib init" in repo.tool("doctor", fails=True)
    repo.config("hoks: 1\n")
    assert "Did you mean 'hooks'?" in repo.tool("doctor", fails=True)


def test_commands_of_1x(repo: Repo) -> None:
    repo.config("hooks:\n  pre-commit:\n    steps:\n      - run: python -V\n")
    assert "Installed" in repo.tool("enable", "pre-commit")
    assert "pre-commit (installed)" in repo.tool("show")
    assert "Removed" in repo.tool("disable", "pre-commit")
