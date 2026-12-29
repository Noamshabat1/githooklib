"""Check the Python files in a commit with flake8."""

import sys

from githooklib import GitHook, GitHookContext, HookResult


class Flake8PreCommit(GitHook):
    @classmethod
    def get_hook_name(cls) -> str:
        return "pre-commit"

    @classmethod
    def get_file_patterns(cls) -> list[str]:
        return ["*.py"]

    def execute(self, context: GitHookContext) -> HookResult:
        result = self.command_executor.python_module("flake8", context.files)
        return HookResult(success=result.success, message=result.output)


if __name__ == "__main__":
    sys.exit(Flake8PreCommit().run())
