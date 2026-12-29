"""Stop a commit with a JSON, YAML or TOML file that can't be read."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import PurePosixPath

from ..context import GitHookContext
from ..formats import read_toml
from ..git_hook import HookResult, fail, hook


def _check_yaml(text: str) -> None:
    import yaml

    # Reading the structure only accepts tags that belong to another tool.
    for _event in yaml.parse(text, getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
        pass


_READERS: dict[str, Callable[[str], object]] = {
    ".json": json.loads,
    ".yaml": _check_yaml,
    ".yml": _check_yaml,
    ".toml": read_toml,
}


@hook(files=[f"*{ending}" for ending in _READERS])
def data_files(context: GitHookContext) -> HookResult | None:
    """Look for data files with a mistake in how they are written."""
    found = []
    for file in context.files:
        try:
            _READERS[PurePosixPath(file).suffix](context.path(file).read_text(encoding="utf-8-sig"))
        except Exception as error:  # each reader has its own kind of error
            found.append(f"{file}: {' '.join(str(error).split())}")
    return fail("\n".join(found)) if found else None
