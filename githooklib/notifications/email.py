"""Send the result by email."""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Mapping
from email.message import EmailMessage
from typing import Any

from .provider import TIMEOUT_SECONDS, Notification, Provider

_ENCRYPTED_FROM_THE_START = 465


def _send(notification: Notification, settings: Mapping[str, Any]) -> None:
    to = settings["email_to"]
    username = settings.get("smtp_username")
    message = EmailMessage()
    message["Subject"] = notification.title
    message["From"] = settings.get("email_from") or username
    message["To"] = to if isinstance(to, str) else ", ".join(to)
    message.set_content(notification.details or notification.title)

    port = int(settings.get("smtp_port") or 587)
    with _connect(settings["smtp_server"], port) as server:
        if username and not isinstance(server.sock, ssl.SSLSocket):
            raise RuntimeError("the server has no encryption, so the password wasn't sent")
        if username:
            server.login(username, settings.get("smtp_password") or "")
        server.send_message(message)


def _connect(host: str, port: int) -> smtplib.SMTP:
    if port == _ENCRYPTED_FROM_THE_START:
        context = ssl.create_default_context()
        return smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=context)
    server = smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
    server.ehlo()
    if server.has_extn("starttls"):
        server.starttls(context=ssl.create_default_context())
    return server


EMAIL = Provider(
    "email",
    _send,
    required=("smtp_server", "email_to"),
    optional=("smtp_port", "smtp_username", "smtp_password", "email_from"),
)
