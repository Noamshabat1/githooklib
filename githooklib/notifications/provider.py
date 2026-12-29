"""What every way to send a notification has in common."""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

TIMEOUT_SECONDS = 5


@dataclass(frozen=True)
class Notification:
    """The result of one hook."""

    project: str
    hook_name: str
    success: bool
    details: str = ""

    @property
    def title(self) -> str:
        return f"{self.project}: {self.hook_name} {'passed' if self.success else 'failed'}"


@dataclass(frozen=True)
class Provider:
    """One way to send. ``send`` raises when it can't."""

    name: str
    send: Callable[[Notification, Mapping[str, Any]], None]
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()


def post_json(address: str, content: Mapping[str, Any]) -> None:
    """Post JSON to a web address."""
    if not address.startswith(("https://", "http://")):
        raise ValueError("the address should start with https://")
    request = urllib.request.Request(
        address,
        data=json.dumps(content).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "githooklib"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):
        pass
