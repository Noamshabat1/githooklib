"""Stop a commit that adds a very large file."""

from __future__ import annotations

from ..context import GitHookContext
from ..git import Git
from ..git_hook import HookResult, fail, hook


@hook()
def large_files(context: GitHookContext, max_kb: int = 1000) -> HookResult | None:
    """Look for files over ``max_kb`` kilobytes, by the size Git will store.

    A file kept in Git LFS counts by its small pointer.
    """
    git = Git.find(context.project_root)
    entries = git.staged_entries(context.files)
    sizes = git.content_sizes([blob for _mode, blob in entries.values()])
    found = [
        f"{file} ({size / 1024:.0f} KB)"
        for file, size in zip(entries, sizes, strict=True)
        if size > max_kb * 1024
    ]
    return fail("\n".join([f"Files over {max_kb} KB:", *found])) if found else None
