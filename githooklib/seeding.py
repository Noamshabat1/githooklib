"""Copy a ready hook into a project."""

from __future__ import annotations

from pathlib import Path

from .exceptions import GithooklibException
from .names import did_you_mean

_FOLDER = Path(__file__).parent / "examples"


def examples() -> dict[str, str]:
    """Return each example's name with the line that says what it does."""
    files = sorted(file for file in _FOLDER.glob("*.py") if file.stem != "__init__")
    return {file.stem: _summary(file) for file in files}


def seed(name: str, folder: Path) -> Path:
    """Copy an example into a project's hook folder and return the new file."""
    known = examples()
    if name not in known:
        raise GithooklibException(
            f"There is no example '{name}'.{did_you_mean(name, known)} "
            f"There are: {', '.join(known)}."
        )
    target = folder / f"{name}.py"
    if target.exists():
        raise GithooklibException(f"{target.name} is already in {folder}, so it was left alone.")
    folder.mkdir(parents=True, exist_ok=True)
    target.write_bytes((_FOLDER / target.name).read_bytes())
    return target


def _summary(file: Path) -> str:
    return file.read_text(encoding="utf-8").partition("\n")[0].strip('"').replace("``", "`")


__all__ = ["examples", "seed"]
