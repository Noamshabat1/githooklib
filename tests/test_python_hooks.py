"""Hooks written in Python, in the new way and in the way of 1.x."""

from __future__ import annotations

import pytest
from conftest import Repo

from githooklib import CommandExecutor, GitHookContext, fail, hook
from githooklib.git_hook import python_hooks_in

NO_BREAKPOINTS = """
from githooklib import fail, hook


@hook("pre-commit", files="*.py")
def no_breakpoints(context):
    for file in context.files:
        if "breakpoint()" in context.path(file).read_text(encoding="utf-8"):
            return fail(f"{file} still has a breakpoint()")
"""

# As the README of 1.0.2 taught it, and as `githooklib seed` wrote it.
CLASS_FROM_1X = """
import sys
from typing import List, Optional

from githooklib import GitHook, GitHookContext, HookResult, get_logger
from githooklib.command import CommandExecutor, CommandResult
from githooklib.logger import Logger
from githooks.steps import SHARED

logger = get_logger(__name__, "pre-commit")


class PreCommitHook(GitHook):
    def __init__(self, limit: int = 1) -> None:
        super().__init__()
        self.limit = limit

    @classmethod
    def get_hook_name(cls) -> str:
        return "pre-commit"

    @classmethod
    def get_file_patterns(cls) -> Optional[List[str]]:
        return ["*.py"]

    def execute(self, context: GitHookContext) -> HookResult:
        self.logger.info("Running my hook %s...", SHARED)
        logger.success("changed: %s", context.get_changed_files())
        result = self.command_executor.run(["python", "-c", "print(6 * 7)"], timeout=300)
        module = self.command_executor.python_module("json.tool", ["--help"])
        if not result.success or not module or result.stdout.strip() != "42":
            return HookResult(success=False, message="Tests failed.", exit_code=1)
        if len(context.get_changed_files()) > self.limit:
            return HookResult(success=False, message=f"over {self.limit}", exit_code=3)
        return HookResult(success=True, message="All tests passed!")


__all__ = ["PreCommitHook"]

if __name__ == "__main__":
    sys.exit(PreCommitHook().run())
"""


def _add(repo: Repo, *names: str) -> None:
    for name in names:
        repo.write(name, "x = 1\n")
    repo.git("add", ".")


def test_a_function(repo: Repo) -> None:
    repo.write("githooks/checks.py", NO_BREAKPOINTS)
    repo.tool("install")
    repo.write("app.py", "breakpoint()\n")
    repo.git("add", "app.py")
    output = repo.commit(fails=True)
    assert "no-breakpoints  failed" in output
    assert "app.py still has a breakpoint()" in output
    repo.write("app.py", "pass\n")
    repo.git("add", "app.py")
    repo.commit()


def test_loading_hooks_leaves_nothing_in_the_project(repo: Repo) -> None:
    repo.write("githooks/checks.py", NO_BREAKPOINTS)
    repo.tool("list")
    assert repo.git("status", "--short", "-uall") == "?? githooks/checks.py\n"


def test_a_class_from_1x_works_as_it_is(repo: Repo) -> None:
    repo.write("githooks/pre_commit.py", CLASS_FROM_1X)
    repo.write("githooks/steps/__init__.py", "SHARED = 'shared'\n")
    repo.tool("install", "pre-commit")
    _add(repo, "a.py")
    output = repo.tool("run", "pre-commit", "--debug", "--files", "a.py")
    assert "Running my hook shared..." in output
    assert "changed: ['a.py']" in output
    assert "All tests passed!" in output

    repo.git("reset", "--quiet")
    repo.git("add", "a.py")
    repo.commit()

    _add(repo, "b.py", "c.py")
    assert "over 1" in repo.commit(fails=True)


def test_a_class_run_as_a_file(repo: Repo) -> None:
    import subprocess
    import sys

    repo.write("githooks/pre_commit.py", CLASS_FROM_1X)
    repo.write("githooks/steps/__init__.py", "SHARED = 'shared'\n")
    repo.write("a.py", "x")
    repo.git("add", "a.py")
    code = "import runpy, sys; sys.path.insert(0, '.'); "
    code += "runpy.run_path('githooks/pre_commit.py', run_name='__main__')"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=repo.path, capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert b"All tests passed!" in result.stdout


def test_two_hooks_for_the_same_git_hook(repo: Repo) -> None:
    repo.write("githooks/a.py", NO_BREAKPOINTS)
    repo.write("githooks/b.py", NO_BREAKPOINTS.replace("no_breakpoints", "again"))
    assert "no-breakpoints  *.py\n  again  *.py" in repo.tool("list")


def test_options_from_the_configuration(repo: Repo) -> None:
    repo.write("githooks/pre_commit.py", CLASS_FROM_1X)
    repo.write("githooks/steps/__init__.py", "SHARED = 'shared'\n")
    repo.set_up(
        "hooks:\n  pre-commit:\n    steps:\n"
        "      - {name: mine, use: PreCommitHook, with: {limit: 5}}\n"
    )
    _add(repo, "b.py", "c.py")
    output = repo.commit()
    assert "mine" in output
    assert "pre-commit-hook" not in output  # it runs where it is used, and only there


def test_an_option_that_does_not_exist(repo: Repo) -> None:
    for use in ("large-files", "own"):
        repo.write("githooks/own.py", "from githooklib import hook\n@hook()\ndef own(c, a=1): 0\n")
        steps = f"- {{use: {use}, with: {{size: 5}}}}"
        repo.config(f"hooks:\n  pre-commit:\n    steps:\n      {steps}\n")
        output = repo.tool("list", fails=True)
        assert "size" in output
        assert "Traceback" not in output


def test_a_check_that_does_not_exist(repo: Repo) -> None:
    repo.config("hooks:\n  pre-commit:\n    steps:\n      - use: large-file\n")
    output = repo.tool("list", fails=True)
    assert "Did you mean 'large-files'?" in output


@pytest.mark.parametrize(
    ("code", "said"),
    [
        ("x = 1\nimport nothing_like_this\n", "githooks/bad.py (line 2) couldn't be loaded"),
        ("def broken(:\n", "githooks/bad.py (line 1) couldn't be loaded. SyntaxError"),
        ("raise SystemExit('no')\n", "SystemExit: no"),
    ],
)
def test_a_file_that_cannot_be_loaded_stops_the_commit(repo: Repo, code: str, said: str) -> None:
    repo.set_up("hooks:\n  pre-commit:\n    steps:\n      - run: python -V\n")
    repo.write("githooks/bad.py", code)
    repo.git("add", ".")
    output = repo.commit(fails=True)
    assert said in output
    assert "Traceback" not in output


def test_an_error_inside_a_hook_shows_its_own_lines(repo: Repo) -> None:
    repo.write(
        "githooks/broken.py",
        "from githooklib import hook\n@hook('pre-commit')\ndef broken(context):\n    1 / 0\n",
    )
    repo.write(
        "githooks/wrong.py", "from githooklib import hook\n@hook()\ndef wrong(c): return 1\n"
    )
    repo.tool("install")
    repo.git("add", ".")
    output = repo.commit(fails=True)
    assert "ZeroDivisionError" in output
    assert "broken.py" in output
    assert "runner.py" not in output
    repo.config("hooks:\n  pre-commit:\n    steps:\n      - use: wrong\n")
    assert "Return fail('why') to stop" in repo.commit(fails=True)


def test_sys_exit_in_a_hook_ends_only_that_hook(repo: Repo) -> None:
    code = "import sys\nfrom githooklib import hook\n"
    code += "@hook('pre-commit')\ndef NAME(context): sys.exit(CODE)\n"
    repo.write("githooks/a.py", code.replace("NAME", "fine").replace("CODE", "0"))
    repo.write("githooks/b.py", code.replace("NAME", "bad").replace("CODE", "'the reason'"))
    repo.tool("install")
    repo.git("add", ".")
    output = repo.commit(fails=True)
    assert "fine  ok" in output
    assert "the reason" in output


def test_tests_beside_the_hooks_are_not_loaded(repo: Repo) -> None:
    repo.write("githooks/checks.py", NO_BREAKPOINTS)
    repo.write("githooks/test_checks.py", "raise RuntimeError\n")
    repo.write("githooks/conftest.py", "raise RuntimeError\n")
    assert "no-breakpoints" in repo.tool("list")


def test_hooks_in_other_folders_and_in_the_top_folder(repo: Repo) -> None:
    repo.write("tools/.hooks/one.py", NO_BREAKPOINTS)
    repo.write("top_hook.py", NO_BREAKPOINTS.replace("no_breakpoints", "top"))
    repo.config("hook_search_paths: [tools/.hooks]\n")
    output = repo.tool("list")
    assert "no-breakpoints" in output
    assert "top" in output


def test_a_marked_function_can_be_called_in_a_test(repo: Repo) -> None:
    @hook("pre-commit")
    def small(context: GitHookContext, most: int = 1):
        return fail("too many") if len(context.files) > most else None

    assert small(GitHookContext("pre-commit", [], files=["a"])) is None
    assert not small(GitHookContext("pre-commit", [], files=["a", "b"]))


def test_a_shared_base_class_is_not_a_hook() -> None:
    import types

    module = types.ModuleType("example")
    source = (
        "from githooklib import GitHook, HookResult\n"
        "class Base(GitHook):\n"
        "    @classmethod\n    def get_hook_name(cls): return 'pre-commit'\n"
        "class Real(Base):\n"
        "    def execute(self, context): return HookResult(True)\n"
    )
    exec(source, module.__dict__)
    assert [each.name for each in python_hooks_in(module)] == ["real"]


def test_the_executor_reports_instead_of_raising() -> None:
    run = CommandExecutor().run
    assert run(["no-such-program"]).exit_code == 127
    assert "Command not found" in run("no-such-program").stderr
    assert run("python -c \"print('a b')\"").stdout == "a b\n"
    result = run(["python", "-c", "import time; print(1, flush=True); time.sleep(9)"], timeout=1)
    assert (result.exit_code, result.stdout.strip()) == (124, "1")
    assert run("exit 5", shell=True).exit_code == 5
