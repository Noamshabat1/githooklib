"""Every question githooklib asks Git."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .exceptions import GitError

_LOCATION_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_PREFIX")
_FEW_FILES = 50
_DIFF = ("diff", "--name-only", "-z", "--no-ext-diff", "--no-renames", "--ignore-submodules=dirty")


@dataclass(frozen=True)
class Git:
    """One repository. Paths go in and come out relative to ``root``, with forward slashes."""

    root: Path
    git_dir: Path
    common_dir: Path

    @classmethod
    def find(cls, start: Path | None = None) -> Git:
        """Find the repository that a folder belongs to."""
        start = start or Path.cwd()
        output = _run(
            start, "rev-parse", "--show-toplevel", "--absolute-git-dir", "--git-common-dir"
        )
        root, git_dir, common_dir = os.fsdecode(output).splitlines()
        # Git gives the last one relative to where it was asked.
        return cls(Path(root), Path(git_dir), (start / common_dir).resolve())

    def run(self, *arguments: str, stdin: bytes | None = None) -> bytes:
        """Run Git in the repository's top folder and return what it printed."""
        return _run(self.root, *arguments, stdin=stdin)

    def text(self, *arguments: str) -> str:
        """Run Git and return its answer as text, or an empty string when it has none."""
        try:
            return os.fsdecode(self.run(*arguments)).strip()
        except GitError:
            return ""

    # Which files

    def staged(self, kinds: str = "", against: str = "") -> list[str]:
        """Return the files staged with other content than the last commit, or ``against``, has.

        ``kinds`` keeps only these kinds of change, as ``ACM``.
        """
        only = [f"--diff-filter={kinds}"] if kinds else []
        commit = [against, "--"] if against else []
        return _paths(self.run(*_DIFF, "--cached", *only, *commit))

    def unstaged(self) -> list[str]:
        """Return the tracked files whose content differs from what is staged."""
        return _paths(self.run(*_DIFF))

    def untracked(self) -> list[str]:
        return _paths(self.run("ls-files", "-z", "--others", "--exclude-standard"))

    def tracked(self) -> list[str]:
        return _paths(self.run("ls-files", "-z"))

    def changed_between(self, old: str, new: str) -> list[str]:
        return _paths(self.run(*_DIFF, old, new, "--"))

    def changed_since_split(self, base: str, tip: str) -> list[str]:
        """Return what ``tip`` changed since it left ``base``, without what ``base`` changed."""
        return _paths(self.run(*_DIFF, f"{base}...{tip}", "--"))

    def changed_since(self, base: str) -> list[str]:
        """Return the tracked files that differ now from where this branch left ``base``."""
        split = self.text("merge-base", base, "HEAD")
        if not split:
            known = self.has_commit(base)
            reason = "shares no commit with this branch" if known else "isn't a commit here"
            raise GitError(f"{base} {reason}. A build server may need to fetch the whole history.")
        return _paths(self.run(*_DIFF, split, "--"))

    def changed_by_new_commits(self, tip: str, remote: str) -> list[str]:
        """Return the files touched by commits that the remote doesn't have yet."""
        known = f"--remotes={remote}" if remote else "--remotes"
        log = ("log", "--name-only", "--format=", "-z", "--no-renames", "--no-ext-diff")
        return _paths(self.run(*log, tip, "--not", known, "--"))

    def has_commit(self, name: str) -> bool:
        return bool(self.text("rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"))

    def being_merged(self) -> list[str]:
        """Return the commits that a merge brings in, while it waits for conflicts to be solved."""
        file = self.git_dir / "MERGE_HEAD"
        return file.read_text(encoding="ascii").split() if file.is_file() else []

    # What is staged

    def staged_entries(self, paths: Iterable[str]) -> dict[str, tuple[str, str]]:
        """Return the file mode and content id that Git holds for each staged path."""
        wanted = set(paths)
        # Naming a few files saves reading a long list in a large repository.
        named = [f":(top,literal){path}" for path in wanted] if len(wanted) <= _FEW_FILES else []
        entries = {}
        for entry in _paths(self.run("ls-files", "-z", "--stage", "--", *named)):
            details, path = entry.split("\t", 1)
            if path in wanted:
                mode, blob, _stage = details.split()
                entries[path] = (mode, blob)
        return entries

    def content_sizes(self, blobs: Sequence[str]) -> list[int]:
        """Return the size in bytes of each content id."""
        if not blobs:
            return []
        question = "\n".join(blobs).encode() + b"\n"
        answer = self.run("cat-file", "--batch-check=%(objectsize)", stdin=question)
        return [int(size) if size.isdigit() else 0 for size in answer.split(b"\n")[:-1]]

    # Changing files

    def stage(self, paths: Iterable[str]) -> None:
        """Stage the current content of tracked files."""
        self.run("update-index", "--remove", "-z", "--stdin", stdin=_joined(paths))

    def restore_staged_version(self, paths: Iterable[str]) -> None:
        """Overwrite files with their staged content."""
        self.run("checkout-index", "--force", "-z", "--stdin", stdin=_joined(paths))

    # Hooks

    def hooks_dir(self) -> Path:
        """Return the folder that Git runs hooks from, which ``core.hooksPath`` can move."""
        folder = os.fsdecode(self.run("rev-parse", "--git-path", "hooks")).rstrip("\r\n")
        return self.root / folder

    @property
    def own_folder(self) -> Path:
        """Return the folder inside ``.git`` where githooklib keeps its files."""
        return self.git_dir / "githooklib"


def forget_inherited_location(git: Git) -> None:
    """Drop the variables with which Git tells a hook where its repository is.

    A test suite started by a hook would otherwise run its own Git commands on this repository
    instead of on its temporary ones. They stay when the repository can't be found without them.
    """
    index = os.environ.get("GIT_INDEX_FILE")
    if index is not None:
        # Git gives it relative to the top folder. `git commit -a` uses a temporary one, and
        # hooks have to go on seeing that one.
        absolute = git.root / index
        if absolute.resolve() == (git.git_dir / "index").resolve():
            del os.environ["GIT_INDEX_FILE"]
        else:
            os.environ["GIT_INDEX_FILE"] = str(absolute)

    inherited = {name: os.environ.pop(name) for name in _LOCATION_VARIABLES if name in os.environ}
    if "GIT_DIR" not in inherited and "GIT_WORK_TREE" not in inherited:
        return
    try:
        found = Git.find(git.root)
    except GitError:
        found = None
    if found != git:
        os.environ.update(inherited)


def _run(folder: Path, *arguments: str, stdin: bytes | None = None) -> bytes:
    try:
        result = subprocess.run(
            ["git", *arguments],
            cwd=folder,
            input=stdin if stdin is not None else b"",
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        raise GitError("Git isn't installed, or isn't on PATH.") from None
    if result.returncode != 0:
        reason = result.stderr.decode("utf-8", "replace").strip()
        if "not a git repository" in reason or "must be run in a work tree" in reason:
            raise GitError(f"{folder} isn't inside a Git repository. Run `git init` first.")
        raise GitError(f"git {arguments[0]} failed: {reason}")
    return result.stdout


def _paths(output: bytes) -> list[str]:
    """Read a list that Git separated with zero bytes, so any file name comes out right."""
    names = (os.fsdecode(name.lstrip(b"\n")) for name in output.split(b"\0"))
    return list(dict.fromkeys(name for name in names if name))


def _joined(paths: Iterable[str]) -> bytes:
    return b"".join(os.fsencode(path) + b"\0" for path in paths)


__all__ = ["Git", "forget_inherited_location"]
