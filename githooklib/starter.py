"""Write a first configuration that fits the project it is for."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from .command import find_program, tool_environment

_PYTHON = ("pyproject.toml", "setup.cfg", "tox.ini", "*requirements*.txt", "Pipfile")
_NODE = ("package.json",)
_GO = ("go.mod",)


@dataclass(frozen=True)
class Tool:
    """A tool that gets a step when the project uses it.

    Attributes:
        name: what to call it in messages.
        program: what has to be there to run it.
        hook: the Git hook its step goes in.
        step: the step, as lines of the configuration file.
        named_in: files that name the tool when the project uses it.
        settings: files that only a project using the tool has.
        mention: a pattern for how those files name it, when that isn't just ``name``.
    """

    name: str
    program: str
    hook: str
    step: str
    named_in: tuple[str, ...] = ()
    settings: tuple[str, ...] = ()
    mention: str = ""

    def is_used_in(self, root: Path) -> bool:
        """Tell whether the project uses this tool."""
        if any(_files(root, self.settings)):
            return True
        word = re.compile(rf"(?<![\w-])(?:{self.mention or re.escape(self.name)})(?![\w-])")
        return any(word.search(_text(file)) for file in _files(root, self.named_in))

    def is_installed_for(self, root: Path) -> bool:
        """Tell whether the tool could run now."""
        return find_program(self.program, root, tool_environment().get("PATH")) is not None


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
    Tool(
        "ruff format",
        "ruff",
        "pre-commit",
        _fixer("ruff format --quiet", "*.py"),
        (*_PYTHON, ".pre-commit-config.yaml", "Makefile", "justfile", "scripts/*"),
        mention=r"ruff[ -]format|tool\.ruff\.format",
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
# What runs in each Git hook. To see it at work now: githooklib run pre-commit --all-files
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

_LATER = """
  # Take out the # signs to run the tests before each push:
"""


def starter_config(tools: Mapping[Tool, bool]) -> str:
    """Return a first configuration, with a step for each tool.

    A step is written as a comment when its tool isn't installed, and so are the tests: in many
    projects they take too long to start with.
    """
    text = _TOP
    for tool, installed in tools.items():
        if tool.hook == "pre-commit":
            step = _indented(tool.step)
            text += "\n" + (step if installed else _as_comment(step, 6))
    if text == _TOP:
        text += _EXAMPLE
    later = [tool for tool in tools if tool.hook != "pre-commit"]
    if later:
        text += _LATER
    for hook in dict.fromkeys(tool.hook for tool in later):
        steps = "\n".join(_indented(tool.step) for tool in later if tool.hook == hook)
        text += _as_comment(f"  {hook}:\n    steps:\n{steps}", 2)
    return text


def tools_named_in(root: Path) -> dict[Tool, bool]:
    """Return the tools the project uses, each with whether it is installed."""
    return {tool: tool.is_installed_for(root) for tool in TOOLS if tool.is_used_in(root)}


def _as_comment(lines: str, column: int) -> str:
    """Put a # at that column of every line, so that taking it out leaves valid YAML."""
    return "".join(
        f"{line[:column]}# {line[column:]}" if line.strip() else line
        for line in lines.splitlines(keepends=True)
    )


def _indented(step: str) -> str:
    first, *others = step.splitlines()
    return "".join([f"      - {first}\n", *(f"        {line}\n" for line in others)])


def _files(root: Path, patterns: Iterable[str]) -> list[Path]:
    return [file for pattern in patterns for file in root.glob(pattern) if file.is_file()]


def _text(file: Path) -> str:
    return file.read_text(encoding="utf-8", errors="replace")


__all__ = ["TOOLS", "Tool", "starter_config", "tools_named_in"]
