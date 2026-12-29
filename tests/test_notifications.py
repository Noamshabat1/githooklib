"""Notifications really arrive, and never get in the way of a commit."""

from __future__ import annotations

import json
import os
import socketserver
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import WINDOWS, Repo, python

from githooklib.notifications import PROVIDERS, Notification, send_all

FAILED = Notification("project", "pre-commit", False, "lint\n<b>&'\"$(whoami)`x`")


@pytest.fixture
def web() -> Iterator[tuple[str, list[dict[str, object]]]]:
    """A web server that keeps the JSON it is sent."""
    received: list[dict[str, object]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            received.append(json.loads(self.rfile.read(length)))
            self.send_response(500 if self.path == "/broken" else 200)
            self.end_headers()

        def log_message(self, *_arguments: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", received
    server.shutdown()


@pytest.fixture
def mail() -> Iterator[tuple[int, list[str]]]:
    """A mail server that keeps every line it is sent."""
    lines: list[str] = []

    class Handler(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            self.wfile.write(b"220 ready\r\n")
            in_message = False
            for raw in self.rfile:
                line = raw.decode().rstrip("\r\n")
                lines.append(line)
                if in_message:
                    in_message = line != "."
                    if in_message:
                        continue
                reply = {"DATA": "354 go on", "QUIT": "221 bye"}.get(line.upper(), "250 ok")
                in_message = line.upper() == "DATA"
                self.wfile.write(f"{reply}\r\n".encode())
                if line.lower() == "quit":
                    return

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server.server_address[1], lines
        server.shutdown()


def test_webhook_and_slack(web: tuple[str, list[dict[str, object]]]) -> None:
    address, received = web
    assert send_all(FAILED, {"webhook": {"webhook_url": address}}) == []
    assert received[0]["success"] is False
    assert received[0]["details"] == FAILED.details
    assert send_all(FAILED, {"slack": {"webhook_url": address}}) == []
    assert "project: pre-commit failed" in str(received[1]["text"])
    assert "&lt;b&gt;&amp;" in str(received[1]["text"])


def test_email(mail: tuple[int, list[str]]) -> None:
    port, lines = mail
    settings = {
        "smtp_server": "127.0.0.1",
        "smtp_port": port,
        "email_from": "me@example.com",
        "email_to": ["a@example.com", "b@example.com"],
    }
    assert send_all(FAILED, {"email": settings}) == []
    assert "Subject: project: pre-commit failed" in lines
    assert any(line.lower().startswith("rcpt to:<b@example.com>") for line in lines)


def test_a_password_is_never_sent_without_encryption(mail: tuple[int, list[str]]) -> None:
    port, lines = mail
    settings = {
        "smtp_server": "127.0.0.1",
        "smtp_port": port,
        "smtp_username": "me@example.com",
        "smtp_password": "secret",
        "email_to": "a@example.com",
    }
    assert "no encryption" in send_all(FAILED, {"email": settings})[0]
    assert not any("AUTH" in line.upper() for line in lines)


def test_colours_are_left_out(repo: Repo, web: tuple[str, list[dict[str, object]]]) -> None:
    address, received = web
    colourful = python('print(chr(27) + "[31mwrong" + chr(27) + "[0m"); raise SystemExit(1)')
    repo.set_up(
        f"hooks:\n  pre-commit:\n    steps:\n      - run: {json.dumps(colourful)}\n"
        f"        files: '*.txt'\nnotifications:\n  webhook:\n    webhook_url: {address}\n"
    )
    repo.write("a.txt", "a")
    repo.git("add", ".")
    repo.commit(fails=True)
    assert received[0]["details"] == "python\nwrong"


def test_desktop(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows and macOS this shows a real one. Linux servers have no desktop, so a stand-in
    takes the text there."""
    if not WINDOWS and sys.platform != "darwin":
        tool = tmp_path / "bin" / "notify-send"
        tool.parent.mkdir()
        tool.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {tmp_path}/shown\n', "utf-8")
        tool.chmod(0o755)
        monkeypatch.setenv("PATH", f"{tool.parent}{os.pathsep}{os.environ['PATH']}")
    assert send_all(FAILED, {"desktop": {}}) == []
    if (tmp_path / "shown").exists():
        assert (tmp_path / "shown").read_text("utf-8").endswith(FAILED.details + "\n")


def test_a_secret_comes_from_the_environment(
    web: tuple[str, list[dict[str, object]]], monkeypatch: pytest.MonkeyPatch
) -> None:
    address, received = web
    for written in ("$MY_ADDRESS", "${MY_ADDRESS}"):
        settings = {"webhook": {"webhook_url": written}}
        monkeypatch.delenv("MY_ADDRESS", raising=False)
        assert "MY_ADDRESS isn't set" in send_all(FAILED, settings)[0]
        monkeypatch.setenv("MY_ADDRESS", address)
        assert send_all(FAILED, settings) == []
    assert len(received) == 2


def test_only_failures_are_sent_and_a_broken_address_changes_nothing(
    repo: Repo, web: tuple[str, list[dict[str, object]]]
) -> None:
    address, received = web
    repo.set_up(
        "hooks:\n  pre-commit:\n    steps:\n      - use: merge-conflicts\n"
        f"notifications:\n  webhook:\n    webhook_url: {address}/broken\n"
    )
    repo.write("a.txt", "a")
    repo.git("add", ".")
    assert "notification" not in repo.commit()
    assert received == []
    repo.write("a.txt", "<<<<<<< a\n>>>>>>> b\n")
    repo.git("add", ".")
    assert "Couldn't send the webhook notification" in repo.commit(fails=True)
    assert received[0]["hook_name"] == "pre-commit"

    repo.config(repo.read(".githooklib.yaml") + "  on_success: true\n")
    repo.write("a.txt", "fine")
    repo.git("add", ".")
    assert "Couldn't send" in repo.commit()


def test_every_provider_is_listed_under_its_name() -> None:
    assert list(PROVIDERS) == ["desktop", "slack", "webhook", "email"]
