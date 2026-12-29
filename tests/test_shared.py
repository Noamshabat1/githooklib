"""Hooks from another repository run only when pinned, downloaded and shown."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import Repo

SHARED = """
hook_search_paths: checks
hooks:
  pre-commit:
    steps:
      - {name: theirs, run: python -V}
"""
CHECK = """
from githooklib import fail, hook
from .words import WORD


@hook("pre-commit", files="*.txt")
def no_todo(context, word=WORD):
    for file in context.files:
        if word in context.path(file).read_text():
            return fail(f"{file} has a {word}")
"""


@pytest.fixture
def library(tmp_path: Path) -> Repo:
    library = Repo.create(tmp_path / "library")
    library.write(".githooklib.shared.yaml", SHARED)
    library.write("checks/no_todo.py", CHECK)
    library.write("checks/words.py", 'WORD = "TODO"\n')
    library.git("add", ".")
    library.commit("one")
    library.git("tag", "--annotate", "v1", "--message", "v1")
    return library


def _pinned(repo: Repo, version: str = "") -> str:
    """Return the lines that `pin` says to add."""
    output = repo.tool("pin", "../library", *([version] if version else []))
    return output[output.index("shared:") :]


def _commit(repo: Repo, text: str, fails: bool = False) -> str:
    repo.write("a.txt", text)
    repo.git("add", ".")
    return repo.commit(fails=fails)


def test_pin_shows_what_would_run_and_runs_nothing(repo: Repo, library: Repo) -> None:
    library.write("checks/loud.py", "raise SystemExit('this ran')\n")
    library.git("add", ".")
    library.commit("two")
    output = repo.tool("pin", "../library")
    assert "pre-commit: python -V" in output
    assert "loud.py" in output
    assert "this ran" not in output
    assert library.git("rev-parse", "HEAD").strip() in output
    assert not (repo.path / ".githooklib.yaml").exists()


def test_a_version_is_turned_into_its_commit(repo: Repo, library: Repo) -> None:
    commit = library.git("rev-parse", "HEAD").strip()
    library.write("new.txt", "new")
    library.git("add", ".")
    library.commit("two")
    assert f"commit: {commit}  # v1" in _pinned(repo, "v1")
    assert commit not in _pinned(repo, "main")
    assert f"commit: {commit}" in _pinned(repo, commit)
    assert "no version called v9" in repo.tool("pin", "../library", "v9", fails=True)


def test_shared_steps_run_before_the_projects_own(repo: Repo, library: Repo) -> None:
    own = "hooks:\n  pre-commit:\n    steps:\n      - {name: ours, run: python -V}\n"
    repo.config(_pinned(repo, "v1") + own)
    repo.tool("install")
    output = _commit(repo, "fine")
    assert output.index("theirs  ") < output.index("ours  ") < output.index("no-todo  ")
    assert "a.txt has a TODO" in _commit(repo, "TODO", fails=True)


def test_nothing_is_downloaded_during_a_commit(repo: Repo, library: Repo, tmp_path: Path) -> None:
    repo.config(_pinned(repo, "v1"))
    repo.tool("install")
    _commit(repo, "fine")
    other = Repo(tmp_path / "other")
    repo.git("clone", "--quiet", str(repo.path), str(other.path))
    assert "aren't here yet" in other.tool("run", "pre-commit", fails=True)
    output = other.tool("install")
    assert "Got ../library at" in output
    assert "pre-commit: python -V" in output
    assert "Got" not in other.tool("install"), "once is enough"
    assert "theirs" in _commit(other, "fine too")

    library.write(".githooklib.shared.yaml", SHARED.replace("theirs", "newer"))
    library.git("add", ".")
    library.commit("two")
    assert "theirs" in _commit(other, "a new version changes nothing until it is pinned")
    other.config(_pinned(repo))
    assert "aren't here yet" in _commit(other, "pinned", fails=True)


def test_the_same_file_name_in_both(repo: Repo, library: Repo) -> None:
    repo.write("checks/no_todo.py", CHECK.replace("no_todo", "ours").replace("TODO", "FIXME"))
    repo.write("checks/words.py", 'WORD = "FIXME"\n')
    repo.config(_pinned(repo, "v1") + "hook_search_paths: checks\n")
    repo.tool("install")
    assert "a.txt has a TODO" in _commit(repo, "TODO", fails=True)
    assert "a.txt has a FIXME" in _commit(repo, "FIXME", fails=True)


def test_a_shared_check_can_be_used_with_options(repo: Repo, library: Repo) -> None:
    repo.config(
        _pinned(repo, "v1") + "hooks:\n  pre-commit:\n    steps:\n"
        "      - {use: no-todo, with: {word: HACK}}\n"
    )
    repo.tool("install")
    _commit(repo, "TODO")
    assert "has a HACK" in _commit(repo, "HACK", fails=True)


@pytest.mark.parametrize(
    ("lines", "said"),
    [
        ("from: ../library, commit: main", "should be a full commit"),
        ("from: ../library", "githooklib pin ../library"),
        ("commit: abc", "should be the address"),
        ("from: --upload-pack=x, commit: main", "should be the address"),
        ("from: ../library, version: v1", "isn't a setting"),
    ],
)
def test_what_is_not_pinned_is_refused(repo: Repo, lines: str, said: str) -> None:
    repo.config(f"shared:\n  - {{{lines}}}\n")
    assert said in repo.tool("list", fails=True)


def test_what_cannot_be_shared(repo: Repo, library: Repo) -> None:
    library.write(".githooklib.shared.yaml", "notifications: {desktop: {}}\n")
    library.git("add", ".")
    library.commit("two")
    assert "notifications isn't a setting" in repo.tool("pin", "../library", fails=True)
    library.git("rm", "--quiet", ".githooklib.shared.yaml")
    library.commit("three")
    assert "shares no hooks" in repo.tool("pin", "../library", fails=True)
    assert "Couldn't get the shared hooks" in repo.tool("pin", "../nowhere", fails=True)
    assert "Couldn't get the shared hooks" in repo.tool("pin", "ext::sh -c true", fails=True)
