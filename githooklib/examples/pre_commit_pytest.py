"""Run the tests before a commit that changes Python files."""

import sys

from githooklib import GitHook, GitHookContext, HookResult


class PytestPreCommit(GitHook):
    @classmethod
    def get_hook_name(cls) -> str:
        return "pre-commit"

    @classmethod
    def get_file_patterns(cls) -> list[str]:
        return ["*.py"]

    def execute(self, context: GitHookContext) -> HookResult:
        result = self.command_executor.python_module("pytest", ["--exitfirst", "--quiet"])
        return HookResult(success=result.success, message=result.output)


if __name__ == "__main__":
    sys.exit(PytestPreCommit().run())
