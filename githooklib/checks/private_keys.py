"""Stop a commit that holds a private key."""

from __future__ import annotations

import re

from ..context import GitHookContext
from ..git_hook import HookResult, fail, hook

# The first line alone is often in code that reads keys, so part of the key has to follow it.
_KEY = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----.{0,400}?[A-Za-z0-9+/]{40}", re.DOTALL
)


@hook()
def private_keys(context: GitHookContext) -> HookResult | None:
    """Look for private keys, such as SSH and TLS ones."""
    found = [file for file in context.files if _KEY.search(context.path(file).read_bytes())]
    if not found:
        return None
    return fail(
        "\n".join(["These files hold a private key. Take it out before you commit:", *found])
        + "\nIf it's only for tests, name its file under this step's `exclude`."
    )
