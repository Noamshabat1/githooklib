"""Post to a Slack channel through an incoming webhook."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .provider import Notification, Provider, post_json

_LONGEST = 2500


def _send(notification: Notification, settings: Mapping[str, Any]) -> None:
    text = _escaped(notification.title)
    if notification.details:
        text += f"\n```{_escaped(notification.details[:_LONGEST])}```"
    post_json(settings["webhook_url"], {"text": text})


def _escaped(text: str) -> str:
    """Write the three characters that Slack reads as its own."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


SLACK = Provider("slack", _send, required=("webhook_url",))
