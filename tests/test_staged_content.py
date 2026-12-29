"""A commit is checked as it will be, and unstaged work is never lost or committed."""

from __future__ import annotations

import signal
import subprocess
import sys
import time

import pytest
from conftest import WINDOWS, Repo, python

# Stands in for a formatter: it takes spaces off the ends of lines and says nothing.
FORMATTER = """
import pathlib, sys
for name in sys.argv[1:]:
    path = pathlib.Path(name)
    text = path.read_bytes()
    ending = b"\\r\\n" if b"\\r\\n" in text else b"\\n"
    clean = ending.join(line.rstrip() for line in text.split(ending))
    if clean != text:
        path.write_bytes(clean)
"""
FORMAT = """
hooks:
  pre-commit:
    steps:
      - {name: format, run: "python tools/format.py {files}", files: "*.txt", restage: RESTAGE}
"""


@pytest.fixture
def formatted(repo: Repo) -> Repo:
    repo.write("tools/format.py", FORMATTER)
    repo.set_up(FORMAT.replace("RESTAGE", "true"))
    return repo


def test_a_fix_is_part_of_the_commit(formatted: Repo) -> None:
    formatted.write("a.txt", "one  \ntwo\n")
    formatted.git("add", ".")
    assert "fixed" in formatted.commit()
    assert formatted.committed("a.txt") == "one\ntwo\n"
    assert formatted.git("status", "--short") == ""


def test_unstaged_lines_stay_out_of_the_commit_and_in_the_folder(formatted: Repo) -> None:
    lines = "".join(f"line {number}\n" for number in range(20))
    formatted.write("a.txt", "one  \n" + lines)
    formatted.git("add", ".")
    formatted.write("a.txt", "one  \n" + lines + "not ready\n")
    formatted.commit()
    assert formatted.committed("a.txt") == "one\n" + lines
    assert formatted.read("a.txt") == "one\n" + lines + "not ready\n"


def test_when_a_fix_and_unstaged_work_collide_the_work_wins(formatted: Repo) -> None:
    formatted.write("a.txt", "one  \n")
    formatted.git("add", ".")
    formatted.write("a.txt", "one  and more\n")
    assert "Your version is in the folder" in formatted.commit()
    assert formatted.committed("a.txt") == "one\n"
    assert formatted.read("a.txt") == "one  and more\n"


@pytest.mark.parametrize("content", [b"mine\r\n\r\n", b"\x00\xff\x00 no newline", b""])
def test_unstaged_content_comes_back_byte_for_byte(formatted: Repo, content: bytes) -> None:
    file = formatted.write("a.txt", "staged\n")
    formatted.git("add", ".")
    file.write_bytes(content)
    formatted.commit()
    assert file.read_bytes() == content
    assert formatted.committed("a.txt") == "staged\n"


def test_with_windows_line_endings(formatted: Repo) -> None:
    formatted.git("config", "core.autocrlf", "true")
    lines = "".join(f"line {number}\r\n" for number in range(9))
    file = formatted.write("a.txt", "one  \r\n" + lines)
    formatted.git("add", ".")
    file.write_bytes(("one  \r\n" + lines + "mine\r\n").encode())
    formatted.commit()
    assert formatted.committed("a.txt") == "one\n" + lines.replace("\r", "")
    assert file.read_bytes() == ("one\r\n" + lines + "mine\r\n").encode()


def test_a_file_deleted_after_staging_stays_deleted(formatted: Repo) -> None:
    file = formatted.write("a.txt", "staged  \n")
    formatted.git("add", ".")
    file.unlink()
    formatted.commit()
    assert formatted.committed("a.txt") == "staged\n"
    assert not file.exists()


@pytest.mark.skipif(WINDOWS, reason="Windows has no executable bit")
def test_an_unstaged_mode_comes_back(formatted: Repo) -> None:
    file = formatted.write("a.txt", "staged\n")
    formatted.git("add", ".")
    file.chmod(0o755)
    formatted.commit()
    assert file.stat().st_mode & 0o777 == 0o755


def test_work_comes_back_when_a_step_fails(repo: Repo) -> None:
    check = python('import sys; sys.exit("secret" in open("a.txt").read())')
    repo.write("a.txt", "secret\n")
    repo.set_up(f"hooks:\n  pre-commit:\n    steps:\n      - run: {check}\n")
    repo.write("a.txt", "secret again\n")
    repo.git("add", ".")
    repo.write("a.txt", "clean\n")
    repo.commit(fails=True)
    assert repo.read("a.txt") == "clean\n"
    assert not list((repo.path / ".git/githooklib/unstaged").iterdir())


@pytest.mark.skipif(WINDOWS, reason="Windows can't ask a program to stop politely")
def test_work_comes_back_when_the_run_is_stopped(repo: Repo) -> None:
    wait = python('import time; open("started", "w"); time.sleep(60)')
    repo.write("a.txt", "a\n")
    repo.set_up(f"hooks:\n  pre-commit:\n    steps:\n      - run: {wait}\n")
    repo.write("a.txt", "staged\n")
    repo.git("add", "a.txt")
    repo.write("a.txt", "mine\n")
    run = subprocess.Popen(
        [sys.executable, "-m", "githooklib", "hook", "pre-commit"], cwd=repo.path
    )
    deadline = time.time() + 20
    while not (repo.path / "started").exists() and time.time() < deadline:
        time.sleep(0.05)
    assert repo.read("a.txt") == "staged\n"
    run.send_signal(signal.SIGTERM)
    assert run.wait(timeout=20) == 130
    assert repo.read("a.txt") == "mine\n"


def test_copies_from_a_run_that_was_cut_off_are_mentioned(formatted: Repo) -> None:
    formatted.write(".git/githooklib/unstaged/2026-01-01/files.json", "[]")
    formatted.write("a.txt", "a\n")
    formatted.git("add", ".")
    assert "it left copies of your files in" in formatted.commit()


def test_changing_a_file_without_restage_stops_the_commit(repo: Repo) -> None:
    repo.write("tools/format.py", FORMATTER)
    repo.set_up(FORMAT.replace("RESTAGE", "false"))
    repo.write("a.txt", "one  \n")
    repo.git("add", ".")
    output = repo.commit(fails=True)
    assert "Changed 1 file:\n  a.txt" in output
    assert "restage: true" in output
    assert repo.staged("a.txt") == "one  \n"
    assert repo.read("a.txt") == "one\n"


def test_a_run_by_hand_never_stages_anything(formatted: Repo) -> None:
    formatted.write("a.txt", "one\n")
    formatted.git("add", ".")
    formatted.commit()
    formatted.write("a.txt", "one  \n")
    for arguments in ((), ("--all-files",), ("--files", "a.txt")):
        formatted.write("a.txt", "one and two  \n")
        output = formatted.tool("run", "pre-commit", *arguments, fails=True)
        assert "Changed 1 file" in output
        assert formatted.git("diff", "--cached") == ""


def test_files_are_left_alone_when_no_step_is_about_them(formatted: Repo) -> None:
    file = formatted.write("a.md", "staged\n")
    formatted.git("add", ".")
    file.write_text("mine\n")
    before = file.stat().st_mtime_ns
    formatted.commit()
    assert file.stat().st_mtime_ns == before


def test_commit_all_and_commit_one_file(formatted: Repo) -> None:
    formatted.write("a.txt", "a\n")
    formatted.write("b.txt", "b\n")
    formatted.git("add", ".")
    formatted.commit()
    formatted.write("a.txt", "a2  \n")
    formatted.write("b.txt", "b2  \n")
    formatted.git("commit", "-m", "one", "b.txt")
    assert formatted.committed("b.txt") == "b2\n"
    assert formatted.committed("a.txt") == "a\n"
    assert formatted.read("a.txt") == "a2  \n"
    formatted.git("commit", "--all", "-m", "all")
    assert formatted.committed("a.txt") == "a2\n"


@pytest.mark.parametrize("name", ["שלום.txt", "two words.txt", "-rf.txt", "it's.txt", "#.txt"])
def test_any_file_name(formatted: Repo, name: str) -> None:
    formatted.write(name, "one  \n")
    formatted.git("add", ".")
    formatted.commit()
    assert formatted.committed(name) == "one\n"


@pytest.mark.skipif(WINDOWS, reason="Windows doesn't allow this name")
def test_a_file_name_with_a_newline(formatted: Repo) -> None:
    formatted.write("two\nlines.txt", "one  \n")
    formatted.git("add", ".")
    formatted.commit()
    assert formatted.committed("two\nlines.txt") == "one\n"


@pytest.mark.skipif(WINDOWS, reason="needs rights that a Windows user usually lacks")
def test_links_are_left_alone(formatted: Repo) -> None:
    formatted.write("a.txt", "one\n")
    (formatted.path / "link.txt").symlink_to("a.txt")
    formatted.git("add", ".")
    (formatted.path / "link.txt").unlink()
    (formatted.path / "link.txt").symlink_to("tools/format.py")
    formatted.commit()
    assert (formatted.path / "link.txt").readlink().as_posix() == "tools/format.py"


def test_a_file_that_is_only_announced(formatted: Repo) -> None:
    """`git add --intent-to-add` lists a file without staging its content."""
    formatted.write("later.txt", "not yet  \n")
    formatted.git("add", "--intent-to-add", "later.txt")
    formatted.write("a.txt", "one  \n")
    formatted.git("add", "a.txt")
    formatted.commit()
    assert formatted.read("later.txt") == "not yet  \n"
    assert formatted.git("ls-tree", "--name-only", "HEAD", "later.txt") == ""


def test_git_commands_in_a_step_dont_touch_this_repository(repo: Repo, tmp_path) -> None:
    """Tests that make their own repositories would otherwise write in the one being committed."""
    repo.write(
        "make_repo.py",
        "import subprocess, tempfile\n"
        "folder = tempfile.mkdtemp()\n"
        "for words in (['init', '-q'], ['commit', '-q', '--allow-empty', '-m', 'inner']):\n"
        "    subprocess.run(['git', *words], cwd=folder, check=True)\n",
    )
    repo.set_up("hooks:\n  pre-commit:\n    steps:\n      - run: python make_repo.py\n")
    repo.git("worktree", "add", "--quiet", str(tmp_path / "other"))
    for place in (repo, Repo(tmp_path / "other")):
        place.write("a.txt", "a")
        place.git("add", ".")
        place.commit("outer")
        assert "inner" not in place.log()
        assert place.git("status", "--short") == ""
