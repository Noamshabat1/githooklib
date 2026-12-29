"""Take out spaces at the end of lines, and end every file with one line break."""

from __future__ import annotations

from ..context import GitHookContext
from ..git_hook import hook

# In these, a space at the end of a line means something.
_EXACT = ("*.patch", "*.diff", "*.snap")


@hook(exclude=_EXACT)
def whitespace(context: GitHookContext) -> None:
    """Tidy text files. Two spaces at the end of a Markdown line stay: they break the line."""
    for file in context.files:
        path = context.path(file)
        before = path.read_bytes()
        if path.is_symlink() or b"\0" in before:
            continue
        after = _tidy(before, line_break=b"  " if file.endswith(".md") else None)
        if after != before:
            path.write_bytes(after)


def _tidy(content: bytes, line_break: bytes | None) -> bytes:
    ending = b"\r\n" if b"\r\n" in content else b"\n"
    lines = []
    for line in content.split(b"\n"):
        text = line.removesuffix(b"\r")
        tidy = text.rstrip(b" \t")
        if line_break and tidy and text.endswith(line_break):
            tidy += line_break
        lines.append(tidy + line[len(text) :])
    whole = b"\n".join(lines).rstrip(b"\r\n")
    return whole + ending if whole else b""
