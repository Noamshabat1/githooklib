"""Ask for commit messages such as ``fix: handle an empty reply``."""

import re
import sys

from githooklib import GitHook, GitHookContext, HookResult

TYPES = "build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test"
WRITTEN_BY_GIT = ("Merge ", "Revert ", "fixup! ", "squash! ", "amend! ")


class ConventionalCommitMsg(GitHook):
    @classmethod
    def get_hook_name(cls) -> str:
        return "commit-msg"

    def execute(self, context: GitHookContext) -> HookResult:
        first_line = context.commit_message.partition("\n")[0]
        if first_line.startswith(WRITTEN_BY_GIT):
            return HookResult(success=True)
        if re.match(rf"({TYPES})(\([^()]+\))?!?: \S", first_line):
            return HookResult(success=True)
        return HookResult(
            success=False,
            message=f"Start the message with its type, for example `fix: {first_line}`.\n"
            f"Types: {TYPES.replace('|', ', ')}",
        )


if __name__ == "__main__":
    sys.exit(ConventionalCommitMsg().run())
