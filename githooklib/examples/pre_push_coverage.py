"""Before a push, run the tests and ask for a minimum of coverage. Needs pytest-cov."""

import sys

from githooklib import GitHook, GitHookContext, HookResult


class CoveragePrePush(GitHook):
    def __init__(self, min_coverage: int = 80) -> None:
        self.min_coverage = min_coverage

    @classmethod
    def get_hook_name(cls) -> str:
        return "pre-push"

    @classmethod
    def get_file_patterns(cls) -> list[str]:
        return ["*.py"]

    def execute(self, context: GitHookContext) -> HookResult:
        result = self.command_executor.python_module(
            "pytest", ["--quiet", "--cov=.", f"--cov-fail-under={self.min_coverage}"]
        )
        return HookResult(success=result.success, message=result.output)


if __name__ == "__main__":
    sys.exit(CoveragePrePush().run())
