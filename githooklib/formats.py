"""Read TOML on every supported version of Python."""

from __future__ import annotations

import sys
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


def read_toml(text: str) -> dict[str, Any]:
    """Return the content of a TOML file. Raise ``ValueError`` when it isn't valid."""
    content: dict[str, Any] = tomllib.loads(text)
    return content


__all__ = ["read_toml"]
