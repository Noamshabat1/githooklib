"""Stop a commit that holds a password or an access token."""

from __future__ import annotations

import re
from collections.abc import Iterator

from ..context import GitHookContext
from ..git_hook import HookResult, fail, hook
from ._text import Line, how_to_allow, lines_with

# postgres://user:password@host, but not one for this computer, a placeholder or a variable.
_LOGIN_IN_ADDRESS = (
    r"://[^\s:/@'\"<>{}$%*]+:"
    r"(?!(?i:pass|password|passwd|pwd|secret|token|xxx+|changeme|user)@)[^\s:/@'\"<>{}$%*]{4,}"
    r"@(?!(?:[\w-]+\.)*(?:localhost|local|test|invalid|example)\b|(?:[\w-]+\.)*example\.\w+)"
    r"(?!127\.|0\.0\.0\.0)[\w-]+(?:\.[\w-]+)+"
)
# Each kind has the texts it always holds, which are quick to look for, and its whole shape. Only
# shapes that belong to one service are here: guessing at any long text would stop honest commits.
_KINDS = {
    "AWS key": (("AKIA", "ASIA"), r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b(?<!EXAMPLE)"),
    "GitHub token": (
        ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_"),
        r"\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_[A-Za-z0-9_]{60}",
    ),
    "GitLab token": (("glpat-",), r"\bglpat-[\w-]{20}"),
    "Slack token": (("xox",), r"\bxox[abeprs]-[0-9]{6}[0-9A-Za-z-]{14}"),
    "Slack webhook": (
        ("hooks.slack.com",),
        r"hooks\.slack\.com/services/T[A-Z0-9]{8,}/B[A-Z0-9]{8,}/[A-Za-z0-9]{20}",
    ),
    "Stripe key": (("k_live_",), r"\b[rs]k_live_[0-9A-Za-z]{20}"),
    "Google key": (("AIza",), r"\bAIza[0-9A-Za-z_-]{35}"),
    "OpenAI key": (("T3BlbkFJ",), r"\bsk-[\w-]{20,}T3BlbkFJ[\w-]{20}"),
    "Anthropic key": (("sk-ant-",), r"\bsk-ant-[a-z0-9]+-[\w-]{60}"),
    "Hugging Face token": (("hf_",), r"\bhf_[A-Za-z]{34}\b"),
    "npm token": (("npm_",), r"\bnpm_[A-Za-z0-9]{36}\b"),
    "PyPI token": (("pypi-AgE",), r"\bpypi-AgEIcHlwaS5vcmc[\w-]{50}"),
    "SendGrid key": (("SG.",), r"\bSG\.[\w-]{22}\.[\w-]{43}"),
    "Telegram bot token": ((":AA",), r"\b[0-9]{8,10}:AA[\w-]{33}\b"),
    "password in an address": (("://",), _LOGIN_IN_ADDRESS),
}


@hook()
def secrets(context: GitHookContext) -> HookResult | None:
    """Look for access tokens of well-known services, and for passwords in web addresses."""
    found = [f"{line}: {kind}" for file in context.files for line, kind in _found_in(file, context)]
    if not found:
        return None
    # The secret itself isn't shown, because this text can end up in a log or a chat.
    return fail(
        "\n".join(["Take these out before you commit:", *found, "", how_to_allow("secrets")])
    )


def _found_in(file: str, context: GitHookContext) -> Iterator[tuple[Line, str]]:
    content = context.path(file).read_bytes()
    for kind, (hints, shape) in _KINDS.items():
        if any(hint.encode() in content for hint in hints):
            pattern = re.compile(shape.encode())
            yield from ((line, kind) for line in lines_with(pattern, file, context, "secrets"))
