"""Use hooks that another repository shares.

A repository shares what is in its ``.githooklib.shared.yaml``. A project that uses it names the
address and one full commit, so what runs can't change until the project changes that line.

Nothing is downloaded while Git runs a hook. Only ``githooklib install`` does that, because then
a person is there to read what the new commit would run.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .config import SHARED_NAMES, Config, SharedConfig, find_config, parse_shared
from .discovery import find_hook_files, load_python_hooks
from .exceptions import ConfigurationError, SharedHooksError
from .formats import read_settings
from .git import Git
from .git_hook import PythonHook

_PROTOCOLS = "https:ssh:file"
_COMMIT = re.compile(r"\b[0-9a-f]{40}\b")


@dataclass(frozen=True)
class SharedHooks:
    """What one repository shares: steps, and the Python hooks they can use."""

    config: Config
    python_hooks: Sequence[PythonHook]


def is_here(git: Git, source: SharedConfig) -> bool:
    """Tell whether this commit was downloaded already."""
    return _folder(git, source).is_dir()


def download(git: Git, source: SharedConfig) -> None:
    """Get one commit of a repository, into a folder inside ``.git``."""
    folder = _folder(git, source)
    unfinished = folder.with_name(f"{folder.name}.{os.getpid()}")
    unfinished.mkdir(parents=True)
    try:
        _run(unfinished, "init", "--quiet")
        address = _address(git, source.address)
        try:
            _run(unfinished, "fetch", "--quiet", "--depth=1", "--", address, source.commit)
        except SharedHooksError:
            # Not every server gives out a commit that no branch or tag points at.
            _run(unfinished, "fetch", "--quiet", "--tags", "--", address, "+refs/heads/*:refs/x/*")
        _run(unfinished, "checkout", "--quiet", "--detach", source.commit)
        # What stays is only files, so Git never takes this folder for a repository.
        for file in (unfinished / ".git").rglob("*"):
            file.chmod(0o700)  # Windows doesn't delete Git's own files while they are read-only
        shutil.rmtree(unfinished / ".git")
        unfinished.replace(folder)
    finally:
        shutil.rmtree(unfinished, ignore_errors=True)


def describe(git: Git, source: SharedConfig) -> list[str]:
    """Say what a downloaded commit would run, without running any of it."""
    folder = _folder(git, source)
    config = _read(folder, source)
    lines = []
    for name, hook in config.hooks.items():
        for step in hook.steps:
            what = " ".join(step.run) if step.run else f"the check {step.use}"
            lines.append(f"{name}: {what}")
    for file in find_hook_files(folder, config.hook_search_paths):
        lines.append(f"Python code: {file.relative_to(git.common_dir.parent)}")
    return lines or ["nothing"]


def load(git: Git, source: SharedConfig) -> SharedHooks:
    """Read what a downloaded commit shares."""
    folder = _folder(git, source)
    if not folder.is_dir():
        raise SharedHooksError(
            f"This project uses hooks from {source.address} at {source.commit[:7]}, which "
            "aren't here yet. To get them and see what they run: githooklib install"
        )
    config = _read(folder, source)
    package = f"githooklib_shared_{folder.name}"
    return SharedHooks(config, load_python_hooks(folder, config.hook_search_paths, package))


def commit_of(git: Git, address: str, version: str) -> str:
    """Return the full commit that a branch or a tag points at now."""
    if _COMMIT.fullmatch(version):
        return version
    # An annotated tag has a commit of its own, and ^{} stands for the one it marks.
    names = [f"refs/tags/{version}^{{}}", f"refs/tags/{version}", f"refs/heads/{version}"]
    wanted = names if version != "HEAD" else ["HEAD"]
    answer = _run(git.root, "ls-remote", "--", _address(git, address), *wanted)
    found = {name: commit for commit, name in (line.split("\t") for line in answer.splitlines())}
    for name in wanted:
        if name in found:
            return found[name]
    raise SharedHooksError(f"{address} has no version called {version}.")


def _read(folder: Path, source: SharedConfig) -> Config:
    file = find_config(folder, SHARED_NAMES)
    if file is None:
        raise SharedHooksError(f"{source.address} shares no hooks: it has no {SHARED_NAMES[0]}.")
    try:
        return parse_shared(read_settings(file))
    except (ConfigurationError, ValueError) as error:
        raise SharedHooksError(f"{source.address}: {file.name}: {error}") from None


def _folder(git: Git, source: SharedConfig) -> Path:
    # Short, because many programs on Windows can't use a path of more than 260 characters.
    name = hashlib.sha256(f"{source.address} {source.commit}".encode()).hexdigest()[:16]
    return git.common_dir / "githooklib" / "shared" / name


def _address(git: Git, address: str) -> str:
    """Return a folder on this computer as a full path. Other addresses stay as they are."""
    return str((git.root / address).resolve()) if address.startswith(".") else address


def _run(folder: Path, *arguments: str) -> str:
    ours = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    environment = {name: value for name, value in os.environ.items() if name not in ours}
    environment |= {"GIT_ALLOW_PROTOCOL": _PROTOCOLS, "GIT_TERMINAL_PROMPT": "0"}
    result = subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.longPaths=true", *arguments],
        cwd=folder,
        env=environment,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        reason = result.stderr.decode("utf-8", "replace").strip()
        raise SharedHooksError(f"Couldn't get the shared hooks. git {arguments[0]}: {reason}")
    return result.stdout.decode("utf-8", "replace")


__all__ = ["SharedHooks", "is_here", "download", "describe", "load", "commit_of"]
