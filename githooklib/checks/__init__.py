"""The checks that come with githooklib. They need no other tool.

To add one, write a module here with an ``@hook()`` function and list it below.
"""

from __future__ import annotations

from .conventional_commit import conventional_commit
from .data_files import data_files
from .large_files import large_files
from .merge_conflicts import merge_conflicts
from .private_keys import private_keys
from .whitespace import whitespace

BUILT_IN = tuple(
    check.python_hook  # type: ignore[attr-defined]
    for check in (
        merge_conflicts,
        private_keys,
        large_files,
        data_files,
        whitespace,
        conventional_commit,
    )
)

__all__ = ["BUILT_IN"]
