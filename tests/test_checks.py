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


def _made_up(start: str, length: int) -> str:
    """Return something shaped like a token. In one piece, it would look like a leak here too."""
    return start + ("aB3dE6gH9k" * 10)[:length]


TOKENS = {
    "AWS key": "AKIA" + "Q3EGXY7ZP2MNB4TR",
    "GitHub token": _made_up("ghp_", 36),
    "GitLab token": _made_up("glpat-", 20),
    "Slack token": "xoxb-" + "123456789012-abcdefghijkl",
    "Slack webhook": "https://hooks.slack.com/services/" + "T0AB12CD3/B0AB12CD3/" + "a1" * 12,
    "Stripe key": _made_up("sk_live_", 24),
    "Google key": _made_up("AIza", 35),
    "OpenAI key": _made_up("sk-proj-", 20) + "T3BlbkFJ" + "a1" * 10,
    "Anthropic key": _made_up("sk-ant-api03-", 90),
    "Hugging Face token": "hf_" + "abcdefghijklmnopqrstuvwxyzABCDEFGH",
    "npm token": _made_up("npm_", 36),
    "PyPI token": _made_up("pypi-AgEIcHlwaS5vcmc", 60),
    "SendGrid key": _made_up("SG.", 22) + "." + "a1" * 21 + "b",
    "Telegram bot token": "1234567890" + ":AA" + "a1" * 16 + "b",
    "password in an address": "postgres://app:" + "hunter22" + "@db.acme.io/main",
}


@pytest.mark.parametrize("kind", TOKENS)
def test_secrets(repo: Repo, kind: str) -> None:
    output = _check(repo, "secrets", {"a.py": f'x = 1\nkey = "{TOKENS[kind]}"\n'}, fails=True)
    assert f"a.py:2: {kind}" in output
    assert TOKENS[kind] not in output, "a log is no place for a secret either"


def test_what_only_looks_like_a_secret(repo: Repo) -> None:
    fine = """
aws = "AKIAIOSFODNN7EXAMPLE"
local = "postgres://postgres:postgres@localhost:5432/db"
docker = "redis://default:whatever@redis:6379"
placeholder = "https://user:password@api.acme.io"
variable = "https://me:${TOKEN}@api.acme.io"
example = "https://me:abcdef@www.example.com"
short = "ghp_abc"
"""
    allowed = f"key = '{TOKENS['Stripe key']}'  # githooklib: allow secrets\n"
    binary = b"\0" + TOKENS["Stripe key"].encode()
    _check(repo, "secrets", {"a.py": fine + allowed, "b.bin": binary}, fails=False)
    other = f"key = '{TOKENS['Stripe key']}'  # githooklib: allow debug-leftovers\n"
    assert "githooklib: allow secrets" in _check(repo, "secrets", {"c.py": other}, fails=True)


def test_debug_leftovers(repo: Repo) -> None:
    fine = {
        "a.py": "# breakpoint()\ntext = 'import pdb'\nmy_breakpoint()\n",
        "b.ts": "const x = {\n  debugger: false,\n};\n",
        "c.txt": "breakpoint()\n",
    }
    _check(repo, "debug-leftovers", fine, fails=False)
    left = {
        "d.py": "def f():\n    breakpoint()\n    import pdb; pdb.set_trace()\n",
        "e.test.js": "debugger;\nit.only('works', () => {});\n",
        "f.rb": "binding.pry\n",
    }
    output = _check(repo, "debug-leftovers", left, fails=True)
    for place in ("d.py:2", "d.py:3", "e.test.js:1", "e.test.js:2", "f.rb:1"):
        assert f"  {place}: " in output


def test_broken_links(repo: Repo) -> None:
    fine = """
[here](docs/a%20b.md#part) [top](/docs/) ![x](<docs/a%20b.md>) [web](https://example.com/x)
[mail](mailto:a@example.com) [part](#part) `[code](nope.md)` [ref]

[ref]: docs/a%20b.md "A title"

```md
[in code](nope.md)
```
[made later](build/out.html) <!-- githooklib: allow broken-links -->
"""
    _check(repo, "broken-links", {"docs/a b.md": "[up](../README.md)", "README.md": fine}, False)
    broken = "[a](gone.md)\n\n[b]: ./gone/too.md\n[c](/docs/gone.md 'title')\n"
    output = _check(repo, "broken-links", {"docs/c.md": broken}, fails=True)
    for found in ("docs/c.md:1: gone.md", "docs/c.md:3: ./gone/too.md", "docs/c.md:4: /docs/gone"):
        assert found in output


def test_portable_names(repo: Repo) -> None:
    _check(repo, "portable-names", {"src/console.py": "x", "a/b.txt": "x"}, fails=False)
    # Not every system can hold both folders, so Git is told about the second without making it.
    blob = repo.git("hash-object", "-w", "src/console.py").strip()
    repo.git("update-index", "--add", "--cacheinfo", f"100644,{blob},A/c.txt")
    from githooklib import GitHookContext
    from githooklib.checks.portable_names import portable_names

    names = ["A/c.txt", "src/aux.py", "what?.txt", "src/console.py"]
    result = portable_names(GitHookContext("pre-commit", [], repo.path, files=names))
    assert result is not None and result.message is not None
    assert "A and a: only capital letters differ" in result.message
    assert "src/aux.py: Windows" in result.message
    assert "what?.txt: Windows" in result.message
    assert "console" not in result.message


def test_protected_branches(repo: Repo, tmp_path) -> None:
    text = "hooks:\n  {}:\n    steps:\n      - use: protected-branches\n"
    repo.config(text.format("pre-commit"))
    repo.tool("install")
    repo.git("add", ".")
    repo.commit("the first commit has to go somewhere")
    repo.tool("run", "pre-commit", "--all-files")
    repo.write("a.txt", "a")
    repo.git("add", ".")
    assert "git switch --create" in repo.commit(fails=True)
    repo.git("switch", "--quiet", "--create", "side")
    repo.commit()

    Repo.create(tmp_path / "remote")
    repo.git("remote", "add", "origin", str(tmp_path / "remote"))
    repo.config(
        text.format("pre-push").replace("branches\n", "branches\n        with: {branches: prod}\n")
    )
    repo.tool("install")
    repo.git("push", "origin", "side:side")
    assert "Pushes don't go straight to prod" in repo.git("push", "origin", "side:prod", fails=True)


def test_branch_names(repo: Repo) -> None:
    step = "      - {use: branch-names, with: {pattern: '(feature|fix)/.+'}}\n"
    repo.set_up("hooks:\n  pre-commit:\n    steps:\n" + step)
    repo.write("a.txt", "a")
    repo.git("add", ".")
    repo.commit("on main")
    repo.write("a.txt", "b")
    repo.git("add", ".")
    repo.git("switch", "--quiet", "--create", "stuff")
    assert "git branch --move" in repo.commit(fails=True)
    repo.git("branch", "--move", "fix/stuff")
    repo.commit()
    repo.config("hooks:\n  pre-commit:\n    steps:\n      - use: branch-names\n")
    assert "missing a required argument: 'pattern'" in repo.tool("list", fails=True)
