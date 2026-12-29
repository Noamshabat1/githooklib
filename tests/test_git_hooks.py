"""Every kind of Git hook gets the right files, arguments and input from Git."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import Repo, python

SHOW = """
from githooklib import hook

@hook("{hook}")
def show(context):
    print("files:", sorted(context.changed_files))
    print("args:", context.args)
    open("seen.txt", "a").write(repr(sorted(context.changed_files)) + "\\n")
"""


@pytest.fixture
def remote(tmp_path: Path) -> Repo:
    folder = tmp_path / "remote.git"
    repo = Repo.create(tmp_path / "start")
    repo.git("init", "--quiet", "--bare", "--initial-branch=main", str(folder))
    return Repo(folder)


def _show(repo: Repo, hook: str) -> None:
    """Install a hook that writes down which files it was told about."""
    repo.write("githooks/show.py", SHOW.format(hook=hook))
    repo.write(".gitignore", "seen.txt\n")
    repo.git("add", ".")
    repo.git("commit", "--no-verify", "-m", "set up")
    repo.tool("install")


def _save(repo: Repo, name: str) -> None:
    repo.write(name, name)
    repo.git("add", ".")
    repo.commit(f"add {name}")


def _seen(repo: Repo) -> list[str]:
    seen = repo.read("seen.txt").splitlines() if (repo.path / "seen.txt").exists() else []
    repo.write("seen.txt", "")
    return seen


def test_push_is_about_the_commits_the_remote_lacks(repo: Repo, remote: Repo) -> None:
    _show(repo, "pre-push")
    repo.git("remote", "add", "origin", str(remote.path))
    repo.git("push", "--quiet", "--set-upstream", "origin", "main")
    assert _seen(repo) == ["['.gitignore', 'githooks/show.py']"]

    _save(repo, "a.txt")
    _save(repo, "b.txt")
    repo.git("push", "origin", "main")
    assert _seen(repo) == ["['a.txt', 'b.txt']"]

    repo.git("switch", "--quiet", "--create", "side")
    _save(repo, "c.txt")
    repo.git("push", "origin", "side")
    assert _seen(repo) == ["['c.txt']"]

    repo.git("push", "origin", "--delete", "side")
    assert _seen(repo) == ["[]"]


def test_a_forced_push_is_only_about_our_side(repo: Repo, remote: Repo) -> None:
    _show(repo, "pre-push")
    repo.git("remote", "add", "origin", str(remote.path))
    _save(repo, "theirs.txt")
    repo.git("push", "--quiet", "origin", "main")
    _seen(repo)
    repo.git("reset", "--quiet", "--hard", "HEAD~1")
    _save(repo, "ours.txt")
    repo.git("push", "--force", "origin", "main")
    assert _seen(repo) == ["['ours.txt']"]


def test_push_to_an_address_and_unrelated_history(repo: Repo, remote: Repo) -> None:
    _show(repo, "pre-push")
    repo.git("push", "--quiet", str(remote.path), "main")
    assert _seen(repo) == ["['.gitignore', 'githooks/show.py']"]
    repo.git("switch", "--quiet", "--orphan", "fresh")
    repo.write("githooks/show.py", SHOW.format(hook="pre-push"))
    repo.write(".gitignore", "seen.txt\n")
    _save(repo, "new.txt")
    repo.git("push", "--force", str(remote.path), "fresh:main")
    assert "'new.txt'" in _seen(repo)[0]


def test_trying_a_push_hook_by_hand(repo: Repo, remote: Repo) -> None:
    _show(repo, "pre-push")
    repo.git("remote", "add", "origin", str(remote.path))
    repo.tool("run", "pre-push")
    assert _seen(repo) == ["['.gitignore', 'githooks/show.py']"]
    repo.git("push", "--quiet", "--set-upstream", "origin", "main")
    _seen(repo)
    _save(repo, "a.txt")
    repo.tool("run", "pre-push")
    assert _seen(repo) == ["['a.txt']"]


def test_after_a_commit(repo: Repo) -> None:
    _show(repo, "post-commit")
    _save(repo, "a.txt")
    assert _seen(repo) == ["['a.txt']"]


def test_after_the_first_commit(repo: Repo) -> None:
    repo.write("githooks/show.py", SHOW.format(hook="post-commit"))
    repo.tool("install")
    repo.git("add", ".")
    repo.commit()
    assert _seen(repo) == ["['githooks/show.py']"]


def test_after_a_checkout(repo: Repo) -> None:
    _show(repo, "post-checkout")
    repo.git("switch", "--quiet", "--create", "side")
    _save(repo, "a.txt")
    _seen(repo)
    repo.git("switch", "main")
    assert _seen(repo) == ["['a.txt']"]


def test_after_a_merge(repo: Repo) -> None:
    _show(repo, "post-merge")
    repo.git("switch", "--quiet", "--create", "side")
    _save(repo, "a.txt")
    repo.git("switch", "--quiet", "main")
    repo.git("merge", "side")
    assert _seen(repo) == ["['a.txt']"]


def test_after_an_amend(repo: Repo) -> None:
    _show(repo, "post-rewrite")
    _save(repo, "a.txt")
    repo.write("b.txt", "b")
    repo.git("add", ".")
    repo.git("commit", "--amend", "--no-edit")
    assert _seen(repo) == ["['b.txt']"]


def test_files_written_after_a_checkout_are_fine(repo: Repo) -> None:
    write = python('open("lock.txt", "a").write("more")')
    repo.write("lock.txt", "lock")
    repo.set_up(f"hooks:\n  post-checkout:\n    steps:\n      - run: {write}\n")
    repo.git("switch", "--create", "side")
    assert repo.read("lock.txt") == "lockmore"


def test_the_commit_message(repo: Repo) -> None:
    repo.set_up("hooks:\n  commit-msg:\n    steps:\n      - use: conventional-commit\n")
    repo.write("a.txt", "a")
    repo.git("add", ".")
    output = repo.commit("Added a file", fails=True)
    assert "'Added a file'" in output
    assert "for example" in output
    repo.commit("feat(files)!: add a file")
    assert repo.log()[0] == "feat(files)!: add a file"
    repo.git("revert", "--no-edit", "HEAD")


def test_own_types_of_commit(repo: Repo) -> None:
    repo.set_up(
        "hooks:\n  commit-msg:\n    steps:\n"
        "      - {use: conventional-commit, with: {types: [add, change]}}\n"
    )
    repo.git("commit", "--allow-empty", "-m", "add: x")
    output = repo.git("commit", "--allow-empty", "-m", "feat: x", fails=True)
    assert "Types: add, change" in output


def test_a_tool_gets_gits_arguments(repo: Repo) -> None:
    read = "python -c 'import sys; print(open(sys.argv[1]).read())' {args}"
    repo.set_up(f"hooks:\n  commit-msg:\n    steps:\n      - run: {read}\n")
    repo.git("commit", "--allow-empty", "-m", "hello")
    assert "hello" in repo.tool("run", "commit-msg", "-v")
    message = repo.write("other.txt", "from a file")
    assert "from a file" in repo.tool("run", "commit-msg", "-v", "--", str(message))


def test_a_python_hook_reads_and_changes_the_message(repo: Repo) -> None:
    repo.write(
        "githooks/ticket.py",
        "from githooklib import hook\n"
        "@hook('prepare-commit-msg')\n"
        "def ticket(context):\n"
        "    text = context.commit_message\n"
        "    context.message_file.write_text('ABC-1 ' + text, encoding='utf-8')\n",
    )
    repo.tool("install")
    repo.git("commit", "--allow-empty", "-m", "hello")
    assert repo.log() == ["ABC-1 hello"]


def test_a_merge_commit_is_checked(repo: Repo) -> None:
    repo.git("commit", "--allow-empty", "-m", "start")
    repo.set_up(
        "hooks:\n  pre-merge-commit:\n    steps:\n      - use: large-files\n"
        "        with: {max_kb: 1}\n"
    )
    repo.git("switch", "--quiet", "--create", "side")
    _save(repo, "side.txt")
    repo.git("switch", "--quiet", "main")
    repo.write("big.txt", "x" * 3000)
    repo.git("add", ".")
    repo.commit()
    repo.git("switch", "--quiet", "side")
    assert "big.txt (3 KB)" in repo.git("merge", "main", fails=True)
