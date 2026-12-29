"""The built-in checks and the file patterns."""

from __future__ import annotations

import pytest
from conftest import Repo

from githooklib.patterns import matches, select

KEY = "-----BEGIN " + "OPENSSH PRIVATE KEY-----\n"


@pytest.mark.parametrize(
    ("path", "pattern", "fits"),
    [
        ("a.py", "*.py", True),
        ("deep/a.py", "*.py", True),
        ("a.pyc", "*.py", False),
        ("src/a.ts", "src/**/*.ts", True),
        ("src/b/c/a.ts", "src/**/*.ts", True),
        ("lib/src/a.ts", "src/**/*.ts", False),
        ("docs/a.md", "docs/**", True),
        ("a1.txt", "a[0-9].txt", True),
        ("ab.txt", "a[!0-9].txt", True),
        ("a[.txt", "a[.txt", True),
        ("a+b.txt", "a+b.txt", True),
        ("A.PY", "*.py", False),
        ("two\nlines.py", "*.py", True),
        ("Dockerfile", "Dockerfile", True),
        ("x/Dockerfile", "**/Dockerfile", True),
    ],
)
def test_patterns(path: str, pattern: str, fits: bool) -> None:
    assert matches(path, [pattern]) is fits


def test_select() -> None:
    assert select(["a.py", "b.md", "old/c.py"], ["*.py"], ["old/*"]) == ["a.py"]
    assert select(["a.py", "b.md"], [], []) == ["a.py", "b.md"]


def _check(repo: Repo, name: str, files: dict[str, str | bytes], fails: bool) -> str:
    repo.config(f"hooks:\n  pre-commit:\n    steps:\n      - use: {name}\n")
    for file, content in files.items():
        repo.write(file, content)
    repo.git("add", ".")
    return repo.tool("run", "pre-commit", fails=fails)


def test_merge_conflicts(repo: Repo) -> None:
    heading = {"a.rst": "Title\n=======\n", "b.bin": b"\x00<<<<<<< "}
    _check(repo, "merge-conflicts", heading, fails=False)
    conflict = "a\n<<<<<<< HEAD\r\nb\n=======\nc\n>>>>>>> side\n"
    assert "c.txt:2" in _check(repo, "merge-conflicts", {"c.txt": conflict}, fails=True)


def test_private_keys(repo: Repo) -> None:
    public = {"a.pub": "-----BEGIN PUBLIC KEY-----\n", "b.txt": "about a PRIVATE KEY"}
    _check(repo, "private-keys", public, fails=False)
    assert "\n  id_test" in _check(repo, "private-keys", {"id_test": KEY}, fails=True)


def test_large_files_go_by_what_git_stores(repo: Repo) -> None:
    _check(repo, "large-files", {"a.txt": "x" * 1_000_000}, fails=False)
    assert "b.txt (1172 KB)" in _check(repo, "large-files", {"b.txt": "x" * 1_200_000}, fails=True)
    repo.git("rm", "--cached", "--quiet", "b.txt")
    # Stands in for Git LFS, which stores a small pointer instead of the content.
    repo.git("config", "filter.small.clean", "echo pointer")
    repo.write(".gitattributes", "b.txt filter=small\n")
    repo.git("add", ".")
    repo.tool("run", "pre-commit")


def test_data_files(repo: Repo) -> None:
    good = {
        "a.json": '{"a": 1}',
        "b.yaml": "a: !Ref thing\n---\nb: 1\n",
        "c.toml": "a = 1\n",
        "d.txt": "{",
        "e.json": '\ufeff{"a": "שלום"}',
    }
    _check(repo, "data-files", good, fails=False)
    bad = {"f.json": "{", "g.yml": "a: [", "h.toml": "a ="}
    output = _check(repo, "data-files", bad, fails=True)
    for name in bad:
        assert f"  {name}: " in output
