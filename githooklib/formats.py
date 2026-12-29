"""Read YAML and TOML files, and explain mistakes in them."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


def read_settings(file: Path) -> Any:
    """Return the content of a settings file. Raise ``ValueError`` when it can't be read."""
    text = file.read_text(encoding="utf-8-sig")
    if file.suffix != ".toml":
        return read_yaml(text)
    try:
        return read_toml(text)
    except ValueError as error:
        raise ValueError(f"This isn't valid TOML: {error}") from None


def read_toml(text: str) -> dict[str, Any]:
    """Return the content of TOML text. Raise ``ValueError`` when it isn't valid."""
    content: dict[str, Any] = tomllib.loads(text)
    return content


def read_yaml(text: str) -> Any:
    """Return the content of YAML text. Raise ``ValueError`` with the line when it isn't valid."""
    import yaml

    class Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):  # type: ignore[misc]
        """A safe loader that refuses a repeated name. YAML would quietly keep only the last."""

        def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
            seen = set()
            for key_node, _value in node.value:
                key = key_node.value
                if isinstance(key, str) and key in seen:
                    line = key_node.start_mark.line + 1
                    raise ValueError(f"`{key}` is there twice, again on line {line}.")
                seen.add(key if isinstance(key, str) else id(key_node))
            mapping: dict[Any, Any] = super().construct_mapping(node, deep)
            return mapping

    try:
        return yaml.load(text, Loader)  # noqa: S506 - built on the safe loader
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        place = f" on line {mark.line + 1}" if mark else ""
        problem = getattr(error, "problem", None) or error
        hint = _yaml_hint(str(error))
        raise ValueError(f"This isn't valid YAML{place}: {problem}.{hint}") from None


def _yaml_hint(problem: str) -> str:
    """Explain the two YAML mistakes that are easy to make in a settings file."""
    if "alias" in problem:
        return ' Put patterns such as "*.py" in quotes.'
    if "expected ',' or '}'" in problem:
        return " Inside braces, put a command with {files} in quotes."
    return ""


__all__ = ["read_settings", "read_toml", "read_yaml"]
