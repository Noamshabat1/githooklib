"""The built-in checks and the file patterns."""

from __future__ import annotations

import pytest
from conftest import Repo

from githooklib.patterns import matches, select

START = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
KEY = f"{START}\n{'b3BlbnNzaC1rZXk' * 5}\n"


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
    fine = {
        "a.pub": KEY.replace("PRIVATE", "PUBLIC"),
        "b.txt": "about a PRIVATE KEY",
        "reader.py": f'def is_key(text):\n    return text.startswith("{START}")\n',
    }
    _check(repo, "private-keys", fine, fails=False)
    in_code = f"KEY = {KEY!r}\n"
    locked = KEY.replace("\n", "\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,0A\n\n", 1)
    keys = {"id_test": KEY, "test_login.py": in_code, "locked.pem": locked}
    output = _check(repo, "private-keys", keys, fails=True)
    for name in keys:
        assert f"\n  {name}" in output
    assert "exclude" in output


def test_whitespace(repo: Repo) -> None:
    exact = {"a.patch": "x \n", "b.bin": b"\0 \n\n", "c.txt": "a\n", "empty.txt": ""}
    _check(repo, "whitespace", exact, fails=False)
    messy = {
        "d.py": "a \n\tb\t\n\n\n",
        "e.txt": "a  \r\nb",
        "f.md": "line  \nnext \n  \n",
        "g.txt": "\n\n",
    }
    output = _check(repo, "whitespace", messy, fails=True)
    assert "Changed 4 files" in output
    tidy = {name: repo.read(name) for name in messy}
    assert tidy == {
        "d.py": "a\n\tb\n",
        "e.txt": "a\r\nb\r\n",
        "f.md": "line  \nnext\n",
        "g.txt": "",
    }
    assert {name: repo.read(name).encode() for name in exact} == {
        name: content if isinstance(content, bytes) else content.encode()
        for name, content in exact.items()
    }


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
