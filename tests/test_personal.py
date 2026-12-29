"""One person can add steps and leave steps out, without changing what others get."""

from __future__ import annotations

import json
import sys

from conftest import Repo, python

SHARED = """
hooks:
  pre-commit:
    steps:
      - {name: ours, run: python -V}
      - {name: slow, run: python -V}
"""
PERSONAL = ".githooklib.local.yaml"


def _commit_something(repo: Repo) -> str:
    repo.write("a.txt", repo.read("a.txt") + "a" if (repo.path / "a.txt").exists() else "a")
    repo.git("add", "a.txt")
    return repo.commit()


def test_steps_are_added_after_the_shared_ones(repo: Repo) -> None:
    repo.set_up(SHARED)
    repo.write(
        PERSONAL,
        "skip: slow\nhooks:\n"
        "  pre-commit:\n    files: '*.txt'\n    steps:\n      - {name: mine, run: python -V}\n"
        "  post-commit:\n    steps:\n      - {name: after, run: python -V}\n",
    )
    output = _commit_something(repo)
    assert output.index("ours  ok") < output.index("slow  skipped  in your settings")
    assert output.index("slow") < output.index("mine  ok")
    assert "after  ok" in output, "a hook that only this person has is installed too"
    assert "slow (left out)" in repo.tool("list")


def test_only_what_it_mentions_changes(repo: Repo) -> None:
    from githooklib.config import load_config

    repo.config("log_level: DEBUG\nperformance: {max_workers: 2, cache_dir: c}\n" + SHARED)
    shared = load_config(repo.path)
    repo.write(PERSONAL, "performance: {max_workers: 3}\nhook_search_paths: mine\n")
    both = load_config(repo.path)
    assert (both.log_level, both.max_workers, both.cache_dir) == ("DEBUG", 3, "c")
    assert both.hook_search_paths == ("githooks", "mine")
    assert both.hooks == shared.hooks


def test_a_mistake_names_the_file(repo: Repo) -> None:
    repo.config(SHARED)
    repo.write(PERSONAL, "skipp: slow\n")
    output = repo.tool("list", fails=True)
    assert f"{PERSONAL}: skipp isn't a setting githooklib knows. Did you mean 'skip'?" in output


def test_a_hook_can_be_switched_off_for_oneself(repo: Repo) -> None:
    repo.set_up(SHARED)
    repo.write(PERSONAL, "hooks: {pre-commit: {enabled: false}}\n")
    assert "ours" not in _commit_something(repo)


def test_doctor_says_when_it_is_committed(repo: Repo) -> None:
    repo.set_up(SHARED)
    repo.write(PERSONAL, "skip: slow\n")
    assert "problem" not in repo.tool("doctor")
    repo.git("add", PERSONAL)
    assert "meant for one person" in repo.tool("doctor", fails=True)


def test_each_file_says_when_to_notify(repo: Repo, monkeypatch) -> None:
    import githooklib.notifications as notifications
    from githooklib.git import Git
    from githooklib.output import Terminal
    from githooklib.project import Project

    sent: list[str] = []
    monkeypatch.setattr(
        notifications, "send_all", lambda _what, providers: sent.extend(providers) or []
    )
    repo.set_up(SHARED + "notifications: {webhook: {webhook_url: 'https://example.com'}}\n")
    repo.write(PERSONAL, "notifications: {on_success: true, on_failure: false, desktop: {}}\n")
    repo.write("a.txt", "a")
    repo.git("add", "a.txt")
    project = Project.open(Git.find(repo.path))
    assert project.run_from_git("pre-commit", [], [], Terminal()) == 0
    assert sent == ["desktop"]


def test_hooks_added_later_are_installed_for_everyone(repo: Repo) -> None:
    repo.set_up(SHARED)
    repo.config(SHARED + "  commit-msg:\n    steps:\n      - {name: message, run: python -V}\n")
    output = _commit_something(repo)
    assert "Installed commit-msg, which this project now has too." in output
    assert "message  ok" in output
    assert "Installed" not in _commit_something(repo)


def test_whoever_chose_hooks_keeps_that_choice(repo: Repo) -> None:
    both = SHARED + "  commit-msg:\n    steps:\n      - {name: message, run: python -V}\n"
    repo.config(both)
    repo.tool("install", "pre-commit")
    assert "message" not in _commit_something(repo)
    repo.tool("install")
    repo.tool("uninstall", "commit-msg")
    assert "message" not in _commit_something(repo)


def test_nothing_is_added_to_a_shared_hooks_folder(repo: Repo) -> None:
    repo.set_up(SHARED)
    line = '#!/bin/sh\nexec "$PYTHON" -m githooklib hook pre-commit "$@"\n'
    repo.write(".husky/pre-commit", line).chmod(0o755)
    repo.git("config", "core.hooksPath", ".husky")
    repo.config(SHARED + "  commit-msg:\n    steps:\n      - {name: message, run: python -V}\n")
    repo.write("a.txt", "a")
    repo.git("add", "a.txt")
    output = repo.commit(PYTHON=sys.executable)
    assert "ours  ok" in output
    assert "message" not in output


def test_variables_for_a_command(repo: Repo) -> None:
    code = 'import json, os; print(json.dumps([os.environ[x] for x in ("MODE", "N")]))'
    repo.set_up(
        "hooks:\n  pre-commit:\n    steps:\n"
        f"      - run: {json.dumps(python(code))}\n        env: {{MODE: strict, N: 3}}\n"
    )
    assert '["strict", "3"]' in repo.tool("run", "pre-commit", "--verbose")
    repo.config("hooks:\n  pre-commit:\n    steps:\n      - run: MODE=strict python -V\n")
    assert "`env: {MODE: strict}`" in repo.tool("list", fails=True)
