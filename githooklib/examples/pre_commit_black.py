"""Format the Python files in a commit with Black, and commit them formatted."""

import sys

from githooklib import GitHook, GitHookContext, HookResult


class BlackPreCommit(GitHook):
    @classmethod
    def get_hook_name(cls) -> str:
        return "pre-commit"

    @classmethod
    def get_file_patterns(cls) -> list[str]:
        return ["*.py"]

    def execute(self, context: GitHookContext) -> HookResult:
        result = self.command_executor.python_module("black", ["--quiet", *context.files])
        if not result.success:
            return HookResult(success=False, message=result.output)

        self.command_executor.run(["git", "add", "--", *context.files])
        return HookResult(success=True, message="Formatted with Black.")


if __name__ == "__main__":
    sys.exit(BlackPreCommit().run())
