"""Stop a commit that holds a private key."""

from __future__ import annotations

import re

from ..context import GitHookContext
from ..git_hook import HookResult, fail, hook

_KEY = re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")


@hook()
def private_keys(context: GitHookContext) -> HookResult | None:
    """Look for private keys, such as SSH and TLS ones."""
    found = [file for file in context.files if _KEY.search(context.path(file).read_bytes())]
    if not found:
        return None
    return fail(
        "\n".join(["These files hold a private key. Take it out before you commit:", *found])
    )
