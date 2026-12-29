"""Show a notification on this computer."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from typing import Any

from ..command import CommandExecutor
from .provider import TIMEOUT_SECONDS, Notification, Provider

_LONGEST = 200

# The text reaches each script as data, never as part of the script, because it can hold
# anything a tool printed. Windows shows a notification only for an app it knows, so this one
# comes from PowerShell.
_WINDOWS = r"""
$ErrorActionPreference = 'Stop'
$manager = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$template = $manager::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$texts = $template.GetElementsByTagName('text')
$null = $texts.Item(0).AppendChild($template.CreateTextNode($env:GITHOOKLIB_TITLE))
$null = $texts.Item(1).AppendChild($template.CreateTextNode($env:GITHOOKLIB_DETAILS))
$toast = [Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime]::new($template)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$manager::CreateToastNotifier($app).Show($toast)
"""
_MAC = """on run arguments
display notification (item 2 of arguments) with title (item 1 of arguments)
end run"""


def _send(notification: Notification, _settings: Mapping[str, Any]) -> None:
    title, details = notification.title, notification.details[:_LONGEST]
    env: dict[str, str] = {}
    if sys.platform == "win32":
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS]
        env = {"GITHOOKLIB_TITLE": title, "GITHOOKLIB_DETAILS": details}
    elif sys.platform == "darwin":
        command = ["osascript", "-e", _MAC, title, details]
    else:
        command = ["notify-send", "--app-name=githooklib", "--", title, details]
    # PowerShell can take a few seconds to start.
    result = CommandExecutor().run(command, timeout=TIMEOUT_SECONDS * 3, env=env)
    if not result:
        raise RuntimeError(result.output.strip() or f"{command[0]} failed")


DESKTOP = Provider("desktop", _send)
