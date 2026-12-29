"""The checks that come with githooklib. They need no other tool.

To add one, write a function with ``@hook()`` in a module here and list it below.
"""

from __future__ import annotations

from .branches import branch_names, protected_branches
from .broken_links import broken_links
from .conventional_commit import conventional_commit
from .data_files import data_files
from .debug_leftovers import debug_leftovers
from .large_files import large_files
from .merge_conflicts import merge_conflicts
from .portable_names import portable_names
from .private_keys import private_keys
from .secrets import secrets
from .whitespace import whitespace

BUILT_IN = tuple(
    check.python_hook  # type: ignore[attr-defined]
    for check in (
        merge_conflicts,
        private_keys,
        secrets,
        large_files,
        data_files,
        whitespace,
        debug_leftovers,
        broken_links,
        portable_names,
        protected_branches,
        branch_names,
        conventional_commit,
    )
)

__all__ = ["BUILT_IN"]
