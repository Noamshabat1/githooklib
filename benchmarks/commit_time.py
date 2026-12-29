"""Measure what githooklib adds to a commit: python benchmarks/commit_time.py

It makes a small and a large repository in a temporary folder, and commits one changed file
again and again, first without hooks and then with them.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median

COMMITS = 15
CONFIG = """
hooks:
  pre-commit:
    steps:
      - use: merge-conflicts
      - use: private-keys
      - use: large-files
      - {run: "git --version", files: "*.py"}
"""


def run(folder: Path, *command: str) -> None:
    subprocess.run(command, cwd=folder, check=True, capture_output=True)


def make_repository(folder: Path, files: int) -> None:
    for number in range(files):
        file = folder / f"part{number % 200}" / f"file{number}.py"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"value = {number}\n", encoding="utf-8")
    run(folder, "git", "init", "--quiet")
    run(folder, "git", "config", "user.name", "Benchmark")
    run(folder, "git", "config", "user.email", "benchmark@example.com")
    run(folder, "git", "add", ".")
    run(folder, "git", "commit", "--quiet", "--message", "start")


def commit_time(folder: Path) -> float:
    """Return how many milliseconds a commit of one file takes."""
    file = folder / "part0" / "file0.py"
    times = []
    for number in range(COMMITS):
        # The last line stays unstaged, which is the slower case.
        file.write_text(f"value = {time.time()}\n", encoding="utf-8")
        run(folder, "git", "add", "part0/file0.py")
        file.write_text(f"{file.read_text(encoding='utf-8')}later = {number}\n", encoding="utf-8")
        started = time.perf_counter()
        run(folder, "git", "commit", "--quiet", "--message", "change")
        times.append(time.perf_counter() - started)
    return median(times) * 1000


def main() -> None:
    os.environ.setdefault("GIT_CONFIG_NOSYSTEM", "1")
    for files in (100, 30_000):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            folder = Path(temporary)
            make_repository(folder, files)
            without = commit_time(folder)
            (folder / ".githooklib.yaml").write_text(CONFIG, encoding="utf-8")
            run(folder, sys.executable, "-m", "githooklib", "install")
            with_hooks = commit_time(folder)
        print(
            f"{files:>6} files: {without:.0f} ms without hooks, {with_hooks:.0f} ms with four "
            f"steps, so {with_hooks - without:.0f} ms more"
        )


if __name__ == "__main__":
    main()
