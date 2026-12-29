"""Tell someone how a hook went, outside the terminal.

To add a way to send, write a module here with a ``Provider`` and list it below.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..exceptions import ConfigurationError
from ..names import did_you_mean
from .desktop import DESKTOP
from .email import EMAIL
from .provider import Notification, Provider
from .slack import SLACK
from .webhook import WEBHOOK

PROVIDERS: dict[str, Provider] = {
    provider.name: provider for provider in (DESKTOP, SLACK, WEBHOOK, EMAIL)
}
_VARIABLE = re.compile(r"\$(?:(\w+)|\{(\w+)\})")


def check_settings(name: str, settings: Mapping[str, Any]) -> None:
    """Refuse a provider that doesn't exist, or settings it can't work with."""
    provider = PROVIDERS.get(name)
    if provider is None:
        hint = did_you_mean(str(name), PROVIDERS)
        raise ConfigurationError(
            f"notifications.{name} isn't a way to send githooklib knows.{hint}"
        )
    known = (*provider.required, *provider.optional)
    for key in settings:
        if key not in known:
            hint = did_you_mean(str(key), known)
            raise ConfigurationError(f"notifications.{name}.{key} isn't a setting.{hint}")
    for key in provider.required:
        if not settings.get(key):
            raise ConfigurationError(f"notifications.{name} needs {key}.")


def send_all(notification: Notification, providers: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Send through every provider at once. Return what went wrong, if anything did."""
    if not providers:
        return []

    def send(name: str) -> str | None:
        try:
            PROVIDERS[name].send(notification, _with_variables(providers[name]))
        except Exception as error:  # a message that can't be sent never stops a commit
            return f"Couldn't send the {name} notification: {error}"
        return None

    with ThreadPoolExecutor(len(providers)) as pool:
        return [problem for problem in pool.map(send, providers) if problem]


def _with_variables(settings: Mapping[str, Any]) -> dict[str, Any]:
    """Replace a value such as ``$SLACK_URL`` with that environment variable.

    Addresses with a key in them, and passwords, don't belong in a file that is committed.
    """
    filled = {}
    for key, value in settings.items():
        variable = _VARIABLE.fullmatch(value) if isinstance(value, str) else None
        if variable:
            name = variable[1] or variable[2]
            if not os.environ.get(name):
                raise ConfigurationError(f"the environment variable {name} isn't set")
        filled[key] = os.environ[name] if variable else value
    return filled


__all__ = ["Notification", "Provider", "PROVIDERS", "check_settings", "send_all"]
