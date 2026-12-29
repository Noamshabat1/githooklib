"""Errors whose message is written for the person at the terminal."""


class GithooklibException(Exception):
    """Base of every expected error. It is shown as one message, without a traceback."""


class ConfigurationError(GithooklibException):
    """The configuration file can't be used as it is."""


class HookLoadError(GithooklibException):
    """A Python hook file couldn't be loaded."""


class GitError(GithooklibException):
    """Git refused a command, or there is no repository here."""


class SharedHooksError(GithooklibException):
    """Hooks shared by another repository can't be used."""


class InstallError(GithooklibException):
    """A hook couldn't be installed or removed."""


__all__ = [
    "GithooklibException",
    "ConfigurationError",
    "HookLoadError",
    "GitError",
    "SharedHooksError",
    "InstallError",
]
