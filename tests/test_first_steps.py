"""What someone new does in the first minute."""

from __future__ import annotations

from conftest import Repo

CONFLICT = "<<<<<<< ours\na\n=======\nb\n>>>>>>> theirs\n"


def test_init_gives_a_working_hook_with_no_other_tool(repo: Repo) -> None:
    output = repo.tool("init")
    assert "Made .githooklib.yaml" in output
    assert "Installed pre-commit" in output

    repo.write("notes.txt", CONFLICT)
    repo.git("add", ".")
    output = repo.commit(fails=True)
    assert "notes.txt:1" in output
    assert "To commit anyway, add --no-verify" in output

    repo.write("notes.txt", "resolved\n")
    repo.git("add", ".")
    repo.commit("resolved")
    assert repo.log() == ["resolved"]


def test_init_keeps_a_configuration_that_is_there(repo: Repo) -> None:
    text = "hooks:\n  commit-msg:\n    steps:\n      - use: conventional-commit\n"
    repo.config(text)
    output = repo.tool("init")
    assert "left as it is" in output
    assert "Installed commit-msg" in output
    assert repo.read(".githooklib.yaml") == text


def test_commands_work_from_a_subfolder(repo: Repo) -> None:
    repo.write("deep/down/file.txt", "x")
    repo.tool("init", cwd="deep/down")
    assert (repo.path / ".githooklib.yaml").is_file()
    assert "large-files" in repo.tool("list", cwd="deep/down")


def test_outside_a_repository_it_says_what_to_do(repo: Repo, tmp_path) -> None:
    (tmp_path / "elsewhere").mkdir()
    output = Repo(tmp_path / "elsewhere").tool("init", fails=True)
    assert "Run `git init` first" in output
    assert "Traceback" not in output


def test_help_works_anywhere(tmp_path) -> None:
    assert "init" in Repo(tmp_path).tool("--help")
    assert "init" in Repo(tmp_path).tool()


def test_list_shows_steps_and_whether_they_are_installed(repo: Repo) -> None:
    assert "githooklib init" in repo.tool("list")
    repo.config("hooks:\n  pre-commit:\n    steps:\n      - {run: 'ruff check', files: '*.py'}\n")
    assert repo.tool("list") == "pre-commit (not installed)\n  ruff check  *.py\n"
    repo.tool("install")
    assert "pre-commit (installed)" in repo.tool("list")


def test_nothing_is_printed_when_no_step_is_about_the_commit(repo: Repo) -> None:
    repo.set_up("hooks:\n  pre-commit:\n    steps:\n      - {run: python -V, files: '*.py'}\n")
    repo.write("a.txt", "a")
    repo.git("add", ".")
    assert "pre-commit" not in repo.commit()
