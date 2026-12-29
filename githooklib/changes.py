"""Which files each Git hook is about."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from .context import GitHookContext
from .git import Git


def changed_files(git: Git, context: GitHookContext, by_hand: bool = False) -> list[str]:
    """Return the files that the Git operation changes, deleted ones included.

    ``by_hand`` is for a hook that Git didn't start. With nothing staged it then looks at every
    file with uncommitted changes, so there is something to try the hook on.
    """
    if by_hand and context.hook_name in ("pre-push", "post-rewrite"):
        return _not_pushed_yet(git)
    if by_hand:
        return git.staged() or [*git.unstaged(), *git.untracked()]
    return _SOURCES.get(context.hook_name, _staged)(git, context)


def existing(root: Path, paths: Iterable[str]) -> list[str]:
    """Return the paths that are files now, leaving out deleted files and submodules."""
    return [path for path in paths if (root / path).is_file()]


def without_merged(git: Git, paths: Sequence[str]) -> list[str]:
    """After a merge conflict, leave out files that come in whole from the other side.

    Someone else already committed those. What stays is what this merge itself makes: files
    changed on both sides, and conflicts solved by hand. Outside a merge, everything stays.
    """
    ours = set(paths)
    for commit in git.being_merged():
        ours &= set(git.staged(against=commit))
    return [path for path in paths if path in ours]


def _staged(git: Git, _context: GitHookContext) -> list[str]:
    return git.staged()


def _pushed(git: Git, context: GitHookContext) -> list[str]:
    remote = context.args[0] if context.args else ""
    files: list[str] = []
    for line in context.stdin_lines:
        _local_name, local, _remote_name, on_remote = line.split()
        if _is_no_commit(local):
            continue  # the branch is being deleted
        if not _is_no_commit(on_remote) and git.text("merge-base", on_remote, local):
            files += git.changed_since_split(on_remote, local)
        else:
            files += git.changed_by_new_commits(local, _remote_filter(git, remote))
    return list(dict.fromkeys(files))


def _is_no_commit(commit: str) -> bool:
    """Tell whether Git means "nothing here", which it writes as zeros."""
    return set(commit) == {"0"}


def _remote_filter(git: Git, remote: str) -> str:
    """Return the remote's name, or an empty string for a push to a bare address."""
    return remote if remote in git.text("remote").splitlines() else ""


def _not_pushed_yet(git: Git) -> list[str]:
    if not git.has_commit("HEAD"):
        return []
    if git.text("merge-base", "@{push}", "HEAD"):
        return git.changed_since_split("@{push}", "HEAD")
    return git.changed_by_new_commits("HEAD", "")


def _committed(git: Git, _context: GitHookContext) -> list[str]:
    if git.has_commit("HEAD~1"):
        return git.changed_between("HEAD~1", "HEAD")
    return git.tracked()


def _checked_out(git: Git, context: GitHookContext) -> list[str]:
    if len(context.args) < 2 or _is_no_commit(context.args[0]):
        return git.tracked()
    return git.changed_between(context.args[0], context.args[1])


def _merged(git: Git, _context: GitHookContext) -> list[str]:
    return git.changed_between("ORIG_HEAD", "HEAD") if git.has_commit("ORIG_HEAD") else []


def _rewritten(git: Git, context: GitHookContext) -> list[str]:
    pairs = [line.split()[:2] for line in context.stdin_lines]
    files = [file for old, new in pairs for file in git.changed_between(old, new)]
    return list(dict.fromkeys(files))


_SOURCES: dict[str, Callable[[Git, GitHookContext], list[str]]] = {
    "pre-push": _pushed,
    "post-commit": _committed,
    "post-checkout": _checked_out,
    "post-merge": _merged,
    "post-rewrite": _rewritten,
}


__all__ = ["changed_files", "existing", "without_merged"]
