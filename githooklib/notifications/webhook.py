"""Post the result as JSON to any web address."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .provider import Notification, Provider, post_json


def _send(notification: Notification, settings: Mapping[str, Any]) -> None:
    content = {
        "project": notification.project,
        "hook_name": notification.hook_name,
        "success": notification.success,
        "message": notification.title,
        "details": notification.details,
    }
    post_json(settings["webhook_url"], content)


WEBHOOK = Provider("webhook", _send, required=("webhook_url",))
