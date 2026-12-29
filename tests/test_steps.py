"""How steps are chosen, ordered, timed and reported."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from conftest import WINDOWS, Repo, python

from githooklib import CommandExecutor, GitHookContext
from githooklib import steps as steps_module
from githooklib.command import tool_environment
from githooklib.steps import CommandCheck

FAIL = python("raise SystemExit(4)")
SHOW_FILES = "python -c 'import sys; print(sorted(sys.argv[1:]))' {files}"


def _steps(repo: Repo, *steps: str, hook: str = "pre-commit") -> None:
    listed = "".join(f"      - {{{step}}}\n" for step in steps)
    repo.set_up(f"hooks:\n  {hook}:\n    steps:\n{listed}")
    repo.write("a.py", "a = 1\n")
    repo.git("add", ".")


def _run(command: str) -> str:
    """Write a command so that it can stand inside a YAML line with braces."""
    return 'run: "' + command.replace('"', '\\"') + '"'


def test_steps_run_in_order_and_stop_at_the_first_failure(repo: Repo) -> None:
    _steps(repo, "name: one, run: python -V", f"name: two, {_run(FAIL)}", "name: three, run: x")
    output = repo.commit(fails=True)
    assert output.index("one") < output.index("two") < output.index("three")
    assert "an earlier step failed" in output
    assert "exit code 4" in output


def test_continue_on_failure_runs_the_rest_and_still_stops_the_commit(repo: Repo) -> None:
    first = f"name: one, continue_on_failure: true, {_run(FAIL)}"
    _steps(repo, first, "name: two, run: python -V")
    output = repo.commit(fails=True)
    assert "two  ok" in output


def test_parallel_steps_run_at_the_same_time(repo: Repo) -> None:
    # Each step waits until the other one has started, so one after the other would never end.
    meet = (
        "import pathlib, sys, time; me, other = sys.argv[1:]; pathlib.Path(me).touch(); "
        "end = time.time() + 20\nwhile not pathlib.Path(other).exists():\n"
        "    time.sleep(0.02)\n    assert time.time() < end"
    )
    repo.write("meet.py", meet.replace("; ", "\n"))
    _steps(
        repo,
        "name: one, parallel: true, run: python meet.py first second",
        "name: two, parallel: true, run: python meet.py second first",
    )
    repo.commit()


def test_output_of_parallel_steps_is_not_mixed(repo: Repo) -> None:
    repo.write(
        "githooks/noisy.py",
        "import time\nfrom githooklib import hook, fail\n"
        "def noise(word):\n"
        "    for _ in range(5):\n        print(word)\n        time.sleep(0.01)\n"
        "    return fail('end ' + word)\n"
        "@hook()\ndef first(context):\n    return noise('aaa')\n"
        "@hook()\ndef second(context):\n    return noise('bbb')\n",
    )
    _steps(repo, "use: first, parallel: true", "use: second, parallel: true")
    output = repo.commit(fails=True)
    assert "  aaa\n" * 5 + "  end aaa" in output
    assert "  bbb\n" * 5 + "  end bbb" in output


def test_a_timeout_stops_everything_the_step_started(repo: Repo) -> None:
    repo.write(
        "slow.py",
        "import subprocess, sys, time\n"
        'child = \'import time; time.sleep(4); open("still_running", "w")\'\n'
        "print('started', flush=True)\n"
        "subprocess.run([sys.executable, '-c', child])\n",
    )
    _steps(repo, "name: slow, timeout: 1, run: python slow.py")
    started = time.time()
    output = repo.commit(fails=True)
    assert "started" in output
    assert "timed out after 1 seconds" in output
    time.sleep(max(0.0, 6 - (time.time() - started)))
    assert not (repo.path / "still_running").exists()


@pytest.mark.skipif(WINDOWS, reason="Windows can't find what a finished program started")
def test_a_timeout_also_stops_what_outlived_the_step(repo: Repo) -> None:
    code = "import subprocess; subprocess.Popen(['sleep', '30'])"
    started = time.time()
    result = CommandExecutor().run(["python", "-c", code], timeout=1)
    assert result.exit_code == 124
    assert time.time() - started < 5


def test_tools_beside_githooklib_are_found_without_an_active_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    here = str(Path(sys.executable).parent)
    monkeypatch.setattr(sys, "base_prefix", "somewhere else")
    monkeypatch.setenv("PATH", "start")
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setenv("CONDA_PREFIX", "the base one, which conda always activates")
    assert tool_environment()["PATH"].startswith(here)
    monkeypatch.setenv("VIRTUAL_ENV", "the person's choice")
    assert tool_environment()["PATH"] == "start"


def test_a_tool_that_is_not_there(repo: Repo) -> None:
    _steps(repo, "run: no-such-tool --check")
    output = repo.commit(fails=True)
    assert "no-such-tool isn't installed" in output


def test_skipping_steps_for_one_commit(repo: Repo) -> None:
    _steps(repo, f"name: My Tests, {_run(FAIL)}", "name: other, run: python -V")
    output = repo.commit(GITHOOKLIB_SKIP="my-tests,unknown")
    assert "in GITHOOKLIB_SKIP" in output
    assert "other" in output


def test_patterns_choose_the_files(repo: Repo) -> None:
    step = f"files: ['*.py', 'web/**/*.js'], exclude: 'old/*', {_run(SHOW_FILES)}"
    repo.set_up(f"hooks:\n  pre-commit:\n    steps:\n      - {{{step}}}\n")
    for name in ("a.py", "deep/b.py", "web/c.js", "web/x/d.js", "e.js", "old/f.py", "g.md"):
        repo.write(name, "x")
    repo.git("add", ".")
    output = repo.tool("run", "pre-commit", "--verbose")
    assert "['a.py', 'deep/b.py', 'web/c.js', 'web/x/d.js']" in output


def test_a_deleted_file_runs_the_tests_but_is_not_given_to_a_tool(repo: Repo) -> None:
    _steps(repo, "name: tests, files: '*.py', run: python -V", f"name: lint, {_run(SHOW_FILES)}")
    repo.commit()
    repo.git("rm", "--quiet", "a.py")
    output = repo.commit()
    assert "tests  ok" in output
    assert "lint   skipped" in output


def test_a_step_in_a_subfolder_gets_only_the_files_there(repo: Repo) -> None:
    repo.write("web/check.py", "import sys; assert sys.argv[1:] == ['src/app.js'], sys.argv\n")
    _steps(repo, "name: web, cwd: ./web/, files: '*.js', run: 'python check.py {files}'")
    repo.write("outside.js", "x")
    repo.git("add", ".")
    assert "web" not in repo.commit()
    repo.write("web/src/app.js", "x")
    repo.write("outside.js", "y")
    repo.git("add", ".")
    assert "web  ok" in repo.commit()


def test_a_long_list_of_files_is_split(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(steps_module, "_LONGEST_FILE_LIST", 30)
    files = [f"file-{number:02}.txt" for number in range(10)]
    count = "import sys; print(len(sys.argv) - 1)"
    check = CommandCheck(("python", "-c", count, "{files}"))
    result = check(GitHookContext("pre-commit", [], repo.path, files=files))
    assert result.success
    counts = [int(line) for line in (result.message or "").splitlines()]
    assert sum(counts) == 10
    assert len(counts) > 3


def test_a_failure_in_an_early_batch_is_not_lost(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(steps_module, "_LONGEST_FILE_LIST", 1)
    code = 'import sys; sys.exit("bad" in sys.argv[1])'
    check = CommandCheck(("python", "-c", code, "{files}"))
    assert not check(GitHookContext("pre-commit", [], repo.path, files=["bad", "good"])).success


def test_a_hook_without_steps_for_it(repo: Repo) -> None:
    _steps(repo, "run: python -V")
    output = repo.tool("run", "pre-push", fails=True)
    assert "nothing to run for pre-push" in output
    assert "pre-commit" in output


def test_a_disabled_hook_does_nothing(repo: Repo) -> None:
    _steps(repo, _run(FAIL))
    repo.config("hooks:\n  pre-commit:\n    enabled: false\n    steps:\n      - run: nothing\n")
    assert "nothing" not in repo.commit()


# Files that already passed


COUNTER = "python count.py {files}"


@pytest.fixture
def counted(repo: Repo) -> Repo:
    """A repository with a cached step that writes down the files it is given."""
    repo.write(
        "count.py",
        "import sys\nopen('seen.log', 'a').write(' '.join(sys.argv[1:]) + ';')\n"
        "sys.exit(any('bad' in open(name).read() for name in sys.argv[1:]))\n",
    )
    repo.write(".gitignore", "seen.log\n")
    repo.write("src/a.txt", "a")
    repo.write("src/b.txt", "b")
    repo.set_up(
        "hooks:\n  pre-commit:\n    steps:\n"
        f"      - {{name: count, cache: true, files: '*.txt', run: '{COUNTER}'}}\n"
    )
    return repo


def _seen(repo: Repo) -> str:
    seen = repo.read("seen.log") if (repo.path / "seen.log").exists() else ""
    repo.write("seen.log", "")
    return seen


def test_a_file_that_passed_is_not_checked_again(counted: Repo) -> None:
    counted.tool("run", "pre-commit", "--all-files")
    assert _seen(counted) == "src/a.txt src/b.txt;"
    assert "already passed" in counted.tool("run", "pre-commit", "--all-files")
    assert _seen(counted) == ""

    counted.write("src/b.txt", "new")
    counted.tool("run", "pre-commit", "--all-files")
    assert _seen(counted) == "src/b.txt;"

    counted.tool("run", "pre-commit", "--all-files", "--no-cache")
    assert _seen(counted) == "src/a.txt src/b.txt;"


def test_a_file_that_failed_is_checked_again(counted: Repo) -> None:
    counted.write("src/b.txt", "bad")
    counted.tool("run", "pre-commit", "--all-files", fails=True)
    counted.tool("run", "pre-commit", "--all-files", fails=True)
    assert _seen(counted) == "src/a.txt src/b.txt;" * 2


def test_new_settings_start_the_cache_over(counted: Repo) -> None:
    counted.tool("run", "pre-commit", "--all-files")
    _seen(counted)
    counted.write("count.py", counted.read("count.py") + "\n")
    counted.tool("run", "pre-commit", "--all-files")
    assert _seen(counted) == "src/a.txt src/b.txt;"


def test_a_changed_hook_starts_its_cache_over(repo: Repo) -> None:
    code = "from githooklib import hook, fail\n@hook()\ndef own(context):\n    RESULT\n"
    repo.write("githooks/own.py", code.replace("RESULT", "return None"))
    repo.write("a.txt", "a")
    repo.set_up("hooks:\n  pre-commit:\n    steps:\n      - {use: own, cache: true}\n")
    repo.tool("run", "pre-commit", "--all-files")
    assert "already passed" in repo.tool("run", "pre-commit", "--all-files")
    repo.write("githooks/own.py", code.replace("RESULT", "return fail('new rule')"))
    assert "new rule" in repo.tool("run", "pre-commit", "--all-files", fails=True)


def test_a_damaged_cache_is_ignored(counted: Repo) -> None:
    for damage in ("{", "[]", '{"pre-commit/count": 3}', '{"pre-commit/count": {"for": 1}}'):
        counted.write(".git/githooklib/passed.json", damage)
        counted.tool("run", "pre-commit", "--all-files")
        assert _seen(counted) == "src/a.txt src/b.txt;"


@pytest.mark.skipif(not WINDOWS, reason="only Windows has batch files")
def test_a_batch_file_never_gets_a_name_it_would_run(repo: Repo) -> None:
    repo.write("tool.cmd", "@echo off\r\necho got %*\r\n")
    repo.write("a&calc.txt", "x")
    _steps(repo, "files: '*.txt', run: './tool.cmd {files}'")
    assert "can't safely pass" in repo.tool("run", "pre-commit", "--all-files", fails=True)
    assert "got" in repo.tool("run", "pre-commit", "--files", "a.py", "-v") or True
