"""The version, and the check that hooks installed by 1.x make before they run."""

from __future__ import annotations

__version__ = "2.1.0"
MINIMUM_COMPATIBLE_VERSION = "1.0.0"


def is_version_compatible(installed_version: str) -> bool:
    """Tell whether a hook installed by that version can still run."""
    try:
        installed, minimum = (
            tuple(int(part) for part in version.split("."))
            for version in (installed_version, MINIMUM_COMPATIBLE_VERSION)
        )
    except ValueError:
        return False
    return installed >= minimum


__all__ = ["__version__", "MINIMUM_COMPATIBLE_VERSION", "is_version_compatible"]
