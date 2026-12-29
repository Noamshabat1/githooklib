"""Write a first configuration that fits the project it is for."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .command import find_program, tool_environment

_PYTHON = ("pyproject.toml", "setup.cfg", "tox.ini", "*requirements*.txt", "Pipfile")
_NODE = ("package.json",)
_GO = ("go.mod",)


@dataclass(frozen=True)
class Tool:
    """A tool that gets a step when the project uses it and it is installed.

    Attributes:
        name: what to call it in messages.
        program: what has to be there to run it.
        hook: the Git hook its step goes in.
        step: the step, as lines of the configuration file.
        named_in: files that name the tool when the project uses it.
        settings: files that only a project using the tool has.
    """

    name: str
    program: str
    hook: str
    step: str
    named_in: tuple[str, ...] = ()
    settings: tuple[str, ...] = ()

    def is_used_in(self, root: Path) -> bool:
        """Tell whether the project uses this tool and could run it now."""
        if find_program(self.program, root, tool_environment().get("PATH")) is None:
            return False
        if any(_files(root, self.settings)):
            return True
        word = re.compile(rf"(?<![\w-]){re.escape(self.name)}(?![\w-])")
        return any(word.search(_text(file)) for file in _files(root, self.named_in))


def _fixer(command: str, files: str) -> str:
    return f'run: {command} {{files}}\nfiles: "{files}"\nrestage: true'


def _linter(command: str, files: str) -> str:
    return f'run: {command} {{files}}\nfiles: "{files}"'


# In the order they should run: what changes files first, then what only looks.
TOOLS = (
    Tool("isort", "isort", "pre-commit", _fixer("isort", "*.py"), _PYTHON, (".isort.cfg",)),
    Tool("black", "black", "pre-commit", _fixer("black --quiet", "*.py"), _PYTHON),
    Tool(
        "ruff",
        "ruff",
        "pre-commit",
        _fixer("ruff check --fix --quiet", "*.py"),
        _PYTHON,
        ("ruff.toml", ".ruff.toml"),
    ),
    Tool("flake8", "flake8", "pre-commit", _linter("flake8", "*.py"), _PYTHON, (".flake8",)),
    Tool(
        "prettier",
        "node_modules/.bin/prettier",
        "pre-commit",
        _fixer("npx --no-install prettier --write --ignore-unknown --log-level warn", "*"),
        _NODE,
        (".prettierrc*", "prettier.config.*"),
    ),
    Tool(
        "eslint",
        "node_modules/.bin/eslint",
        "pre-commit",
        'run: npx --no-install eslint {files}\nfiles: ["*.js", "*.jsx", "*.ts", "*.tsx"]',
        _NODE,
        ("eslint.config.*", ".eslintrc*"),
    ),
    Tool("gofmt", "gofmt", "pre-commit", _fixer("gofmt -w", "*.go"), settings=_GO),
    Tool(
        "pytest",
        "pytest",
        "pre-push",
        'run: python -m pytest\nfiles: ["*.py", "pyproject.toml"]',
        _PYTHON,
        ("pytest.ini", "conftest.py", "tests/conftest.py"),
    ),
    Tool("go test", "go", "pre-push", 'run: go test ./...\nfiles: "*.go"', settings=_GO),
)

_TOP = """\
# What runs in each Git hook. After you add another hook here, run: githooklib install
hooks:
  pre-commit:
    steps:
      - use: merge-conflicts
      - use: private-keys
      - use: large-files
"""

_EXAMPLE = """
      # Run any tool on the files you're committing. For example:
      # - run: black {files}
      #   files: "*.py"
      #   restage: true
"""


def starter_config(tools: Iterable[Tool]) -> str:
    """Return a first configuration, with steps for these tools."""
    tools = list(tools)
    text = _TOP
    for tool in tools:
        if tool.hook == "pre-commit":
            text += "\n" + _indented(tool.step)
    if text == _TOP:
        text += _EXAMPLE
    for hook in dict.fromkeys(tool.hook for tool in tools if tool.hook != "pre-commit"):
        steps = "\n".join(_indented(tool.step) for tool in tools if tool.hook == hook)
        text += f"\n  {hook}:\n    steps:\n{steps}"
    return text


def tools_used_in(root: Path) -> list[Tool]:
    """Return the tools that the project already uses."""
    return [tool for tool in TOOLS if tool.is_used_in(root)]


def _indented(step: str) -> str:
    first, *others = step.splitlines()
    return "".join([f"      - {first}\n", *(f"        {line}\n" for line in others)])


def _files(root: Path, patterns: Iterable[str]) -> list[Path]:
    return [file for pattern in patterns for file in root.glob(pattern) if file.is_file()]


def _text(file: Path) -> str:
    return file.read_text(encoding="utf-8", errors="replace")


__all__ = ["TOOLS", "Tool", "starter_config", "tools_used_in"]
