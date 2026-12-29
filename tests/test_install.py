"""Hooks go in and come out without harming anything that was there."""

from __future__ import annotations

import os
import sys

import pytest
from conftest import WINDOWS, Repo

PASS = "hooks:\n  pre-commit:\n    steps:\n      - {name: mine, run: python -V}\n"
SCRIPT_FROM_1X = """#!/usr/bin/env python3
import subprocess, sys
subprocess.run(["python", "-u", "-m", "githooklib", "run", "pre-commit"])
"""


def _put_hook(repo: Repo, name: str, script: str) -> None:
    file = repo.write(f".git/hooks/{name}", f"#!/bin/sh\n{script}\n")
    file.chmod(0o755)


def test_a_hook_that_was_there_runs_first_and_comes_back(repo: Repo) -> None:
    _put_hook(repo, "pre-commit", "echo earlier hook")
    repo.config(PASS)
    assert "runs first" in repo.tool("install")

    repo.git("add", ".")
    output = repo.commit()
    assert output.index("earlier hook") < output.index("mine")
    assert "the hook that was here before" in repo.tool("list")

    assert "is back" in repo.tool("uninstall")
    assert "echo earlier hook" in repo.read(".git/hooks/pre-commit")
    assert "earlier hook" in repo.git("commit", "--allow-empty", "-m", "again")


def test_installing_again_keeps_the_earlier_hook(repo: Repo) -> None:
    _put_hook(repo, "pre-commit", "echo earlier hook")
    repo.config(PASS)
    repo.tool("install")
    repo.tool("install")
    repo.git("add", ".")
    assert repo.commit().count("earlier hook") == 1


def test_an_earlier_hook_can_still_stop_the_commit(repo: Repo) -> None:
    _put_hook(repo, "pre-commit", "exit 3")
    repo.config(PASS)
    repo.tool("install")
    repo.git("add", ".")
    assert "mine" not in repo.commit(fails=True)


def test_both_push_hooks_get_what_git_sends(repo: Repo, tmp_path) -> None:
    Repo.create(tmp_path / "remote").git("config", "receive.denyCurrentBranch", "ignore")
    repo.git("remote", "add", "origin", str(tmp_path / "remote"))
    _put_hook(repo, "pre-push", 'while read a b c d; do echo "earlier saw $a for $1"; done')
    repo.config('hooks:\n  pre-push:\n    steps:\n      - {name: mine, run: "python -V {files}"}\n')
    repo.tool("install")
    repo.write("a.txt", "a")
    repo.git("add", ".")
    repo.commit()
    output = repo.git("push", "origin", "main")
    assert "earlier saw refs/heads/main for origin" in output
    assert "mine" in output


def test_a_hook_from_1x_is_replaced(repo: Repo) -> None:
    repo.write(".git/hooks/pre-commit", SCRIPT_FROM_1X)
    repo.config(PASS)
    assert "needs an update" in repo.tool("list")
    assert "Run `githooklib install` to update" in repo.tool("run", "pre-commit")
    assert "runs first" not in repo.tool("install")
    assert "(installed)" in repo.tool("list")


def test_uninstall_leaves_other_hooks_alone(repo: Repo) -> None:
    _put_hook(repo, "pre-commit", "echo not yours")
    assert "left alone" in repo.tool("uninstall", "pre-commit", fails=True)
    assert "No hooks from githooklib" in repo.tool("uninstall")
    assert "not yours" in repo.read(".git/hooks/pre-commit")


def test_a_missing_hooks_folder_is_made(repo: Repo) -> None:
    for file in (repo.path / ".git/hooks").iterdir():
        file.unlink()
    (repo.path / ".git/hooks").rmdir()
    repo.config(PASS)
    repo.tool("install")
    repo.git("add", ".")
    assert "mine" in repo.commit()


def test_hooks_work_in_a_submodule(repo: Repo, tmp_path) -> None:
    inner = Repo.create(tmp_path / "inner")
    inner.write("a.txt", "a")
    inner.git("add", ".")
    inner.commit()
    allow = ("-c", "protocol.file.allow=always")
    repo.git(*allow, "submodule", "--quiet", "add", inner.path.as_posix(), "part")
    part = Repo(repo.path / "part")
    part.set_up(PASS)
    part.write("b.txt", "b")
    part.git("add", ".")
    assert "mine" in part.commit()

    repo.set_up("hooks:\n  pre-commit:\n    steps:\n      - use: private-keys\n")
    part.write("c.txt", "c")
    part.git("add", ".")
    part.commit()
    repo.git("add", ".")
    assert "private-keys" in repo.commit()


def test_hooks_work_in_another_worktree(repo: Repo, tmp_path) -> None:
    repo.set_up(PASS)
    repo.git("worktree", "add", "--quiet", str(tmp_path / "other"))
    other = Repo(tmp_path / "other")
    assert "(installed)" in other.tool("list")
    other.write("a.txt", "a")
    other.git("add", ".")
    assert "mine" in other.commit()


@pytest.mark.parametrize("inside", [True, False])
def test_a_shared_hooks_folder_is_left_alone(repo: Repo, tmp_path, inside: bool) -> None:
    folder = ".husky" if inside else (tmp_path / "shared").as_posix()
    repo.git("config", "core.hooksPath", folder)
    repo.config(PASS)
    output = repo.tool("install", fails=True)
    assert 'githooklib hook pre-commit "$@"' in output
    assert not (repo.path / folder / "pre-commit").exists()


def test_a_name_that_is_not_a_hook(repo: Repo) -> None:
    repo.config(PASS)
    assert "Did you mean 'pre-commit'?" in repo.tool("install", "precommit", fails=True)


def test_a_moved_python_is_explained(repo: Repo) -> None:
    repo.set_up(PASS)
    script = repo.read(".git/hooks/pre-commit")
    broken = script.replace("python='", "python='/gone").replace("command -v", "false")
    repo.write(".git/hooks/pre-commit", broken)
    repo.write("a.txt", "a")
    repo.git("add", ".")
    output = repo.commit(fails=True)
    assert "can't find githooklib" in output
    assert "githooklib install" in output


def test_a_folder_with_spaces_and_quotes(tmp_path) -> None:
    repo = Repo.create(tmp_path / "it's my שלום project")
    repo.set_up(PASS)
    repo.write("a.txt", "a")
    repo.git("add", ".")
    assert "mine" in repo.commit()


def test_a_module_in_the_project_is_not_taken_for_pythons_own(repo: Repo) -> None:
    if sys.version_info < (3, 11):
        pytest.skip("Python 3.10 has no way to leave the current folder out")
    repo.write("json.py", "raise SystemExit('the wrong json')\n")
    repo.set_up(PASS)
    repo.write("a.txt", "a")
    repo.git("add", ".")
    assert "mine" in repo.commit()


@pytest.mark.skipif(WINDOWS, reason="Windows has no executable bit")
def test_the_script_can_be_run(repo: Repo) -> None:
    repo.config(PASS)
    repo.tool("install")
    assert os.access(repo.path / ".git/hooks/pre-commit", os.X_OK)
    assert b"\r" not in (repo.path / ".git/hooks/pre-commit").read_bytes()
