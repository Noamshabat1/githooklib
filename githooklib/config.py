"""Read and check the configuration file, ``.githooklib.yaml``.

Next to it can be ``.githooklib.local.yaml``, with what one person adds or leaves out for
themselves. It holds the same settings, and goes on top of the shared file.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .command import split_command
from .exceptions import ConfigurationError
from .formats import read_settings
from .git_hook import as_patterns
from .names import HOOK_NAMES, did_you_mean

CONFIG_NAMES = (".githooklib.yaml", ".githooklib.yml", ".githooklib.toml")
SHARED_NAMES = (".githooklib.shared.yaml", ".githooklib.shared.yml", ".githooklib.shared.toml")
PERSONAL_NAMES = (".githooklib.local.yaml", ".githooklib.local.yml", ".githooklib.local.toml")
LOG_LEVELS = ("TRACE", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
FILES = "{files}"
ARGS = "{args}"
# These start another tool, and that one gives a step its name.
_STARTERS = (
    ("python", "-m"),
    ("npx",),
    ("bunx",),
    ("pnpm", "exec"),
    ("yarn", "exec"),
    ("uv", "run"),
    ("uvx",),
    ("poetry", "run"),
)
_VARIABLE = re.compile(r"[A-Za-z_]\w*=")
_SHELL_WORDS = {"&&", "||", "|", ";", ">", ">>", "<", "&"}


@dataclass(frozen=True)
class StepConfig:
    """One step of a hook: a command to ``run``, or a check to ``use``."""

    name: str
    run: tuple[str, ...] = ()
    use: str | None = None
    options: Mapping[str, Any] = field(default_factory=dict)
    files: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    parallel: bool = False
    continue_on_failure: bool = False
    restage: bool = False
    cache: bool = False
    timeout: float | None = None
    cwd: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class HookConfig:
    """What the file says about one Git hook."""

    steps: tuple[StepConfig, ...] = ()
    files: tuple[str, ...] = ()
    enabled: bool = True


@dataclass(frozen=True)
class SharedConfig:
    """Another repository whose hooks this project uses, at one commit."""

    address: str
    commit: str


@dataclass(frozen=True)
class NotificationsConfig:
    """Where to send results, and which. ``providers`` maps each name to its settings."""

    on_failure: bool = True
    on_success: bool = False
    providers: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    """What the shared and the personal file say together.

    ``skip`` holds the names of steps to leave out. ``notifications`` has one entry for each
    file with that part, because whom to tell, and when, differs between a team and a person.
    """

    hooks: Mapping[str, HookConfig] = field(default_factory=dict)
    shared: tuple[SharedConfig, ...] = ()
    skip: tuple[str, ...] = ()
    hook_search_paths: tuple[str, ...] = ("githooks",)
    notifications: tuple[NotificationsConfig, ...] = ()
    max_workers: int = field(default_factory=lambda: min(os.cpu_count() or 4, 8))
    caching_enabled: bool = True
    cache_dir: str | None = None
    log_level: str = "INFO"


class _Section:
    """One part of the file. It hands out each setting once and refuses what is left over."""

    def __init__(self, data: Any, place: str) -> None:
        if not isinstance(data, dict):
            raise ConfigurationError(f"{place or 'The file'} should hold settings, not {data!r}.")
        self._data = dict(data)
        self._place = place
        self._known: list[str] = []

    def at(self, key: object) -> str:
        return f"{self._place}.{key}" if self._place else str(key)

    def has(self, *keys: str) -> bool:
        return any(self._data.get(key) is not None for key in keys)

    def take(self, key: str, kind: type | tuple[type, ...], default: Any, *old_names: str) -> Any:
        """Return a setting, by its name or by one it had in 1.x."""
        self._known.append(key)
        given = [name for name in (key, *old_names) if name in self._data]
        if len(given) > 1:
            raise ConfigurationError(f"{self.at(given[1])} means the same as {key}. Keep one.")
        if not given:
            return default
        value = self._data.pop(given[0])
        if value is None:
            return default
        kinds = kind if isinstance(kind, tuple) else (kind,)
        if not isinstance(value, kinds) or (isinstance(value, bool) and bool not in kinds):
            wanted = " or ".join(_KIND_NAMES[each] for each in kinds)
            raise ConfigurationError(f"{self.at(given[0])} should be {wanted}, not {value!r}.")
        return value

    def take_strings(self, key: str, *old_names: str) -> tuple[str, ...]:
        """Return a setting that is one text or a list of them."""
        value = as_patterns(self.take(key, (str, list), (), *old_names))
        if not all(isinstance(each, str) for each in value):
            raise ConfigurationError(f"{self.at(key)} should hold only text, not {list(value)}.")
        return value

    def rest(self) -> dict[str, Any]:
        """Return every setting not taken yet."""
        left, self._data = self._data, {}
        return left

    def finish(self) -> None:
        """Refuse settings nobody asked for: a typo would otherwise switch a check off."""
        for key in self._data:
            hint = did_you_mean(str(key), self._known)
            raise ConfigurationError(f"{self.at(key)} isn't a setting githooklib knows.{hint}")


_KIND_NAMES = {
    str: "text",
    bool: "true or false",
    int: "a whole number",
    float: "a number",
    list: "a list",
    dict: "a group of settings",
}


def find_config(root: Path, names: Sequence[str] = CONFIG_NAMES) -> Path | None:
    """Return the repository's configuration file, or the personal one, if it has one."""
    found = [root / name for name in names if (root / name).is_file()]
    if len(found) > 1:
        both = " and ".join(file.name for file in found)
        raise ConfigurationError(f"There are two configuration files, {both}. Keep one.")
    return found[0] if found else None


def load_config(root: Path) -> Config:
    """Read the repository's configuration, with the personal one on top.

    Without either file, this returns the defaults.
    """
    config = None
    for names in (CONFIG_NAMES, PERSONAL_NAMES):
        file = find_config(root, names)
        if file is None:
            continue
        try:
            config = parse_config(read_settings(file), config)
        except (ConfigurationError, ValueError) as error:
            raise ConfigurationError(f"{file.name}: {error}") from None
    return config or Config()


def parse_config(data: Any, shared: Config | None = None) -> Config:
    """Turn a file's content into a ``Config``, or say what is wrong with it.

    With ``shared``, the content is one person's own: its steps come after the shared ones, and
    a setting it doesn't mention stays as it is.
    """
    top = _Section(data if data is not None else {}, "")
    before = shared or Config()
    performance = _Section(top.take("performance", dict, {}), "performance")
    all_parallel = performance.take("parallel_execution", bool, False)
    max_workers = performance.take("max_workers", int, before.max_workers)
    if max_workers < 1:
        raise ConfigurationError(f"performance.max_workers should be 1 or more, not {max_workers}.")
    folders = top.take_strings("hook_search_paths")
    notifications = _notifications(top.take("notifications", dict, None))
    config = Config(
        hooks=_added(before.hooks, _hooks(top.take("hooks", dict, {}), all_parallel)),
        shared=(*before.shared, *_shared(top.take("shared", list, []))),
        skip=(*before.skip, *top.take_strings("skip")),
        hook_search_paths=(*(shared.hook_search_paths if shared else ()), *folders)
        or before.hook_search_paths,
        notifications=(*before.notifications, *notifications),
        max_workers=max_workers,
        caching_enabled=performance.take("caching_enabled", bool, before.caching_enabled),
        cache_dir=performance.take("cache_dir", str, before.cache_dir),
        log_level=top.take("log_level", str, before.log_level).upper(),
    )
    if config.log_level not in LOG_LEVELS:
        raise ConfigurationError(f"log_level should be one of {', '.join(LOG_LEVELS)}.")
    performance.finish()
    top.finish()
    return config


def parse_shared(data: Any) -> Config:
    """Turn the content of a file that shares hooks with other projects into a ``Config``.

    Such a file only says what to run. How to run it, and whom to tell, is up to each project.
    """
    settings = _Section(data if data is not None else {}, "")
    known = {key: settings.take(key, object, None) for key in ("hooks", "hook_search_paths")}
    settings.finish()
    return parse_config(known)


def with_shared_steps(config: Config, others: Sequence[Config]) -> Config:
    """Put the steps that other repositories share before the project's own."""
    hooks: dict[str, HookConfig] = {}
    for other in (*others, config):
        hooks = _added(hooks, other.hooks)
    for name, own in config.hooks.items():
        hooks[name] = replace(hooks[name], files=own.files)  # these are about the project's hooks
    return replace(config, hooks=hooks)


def _shared(sources: list[Any]) -> list[SharedConfig]:
    found = []
    for number, source in enumerate(sources, start=1):
        section = _Section(source, f"shared[{number}]")
        address = section.take("from", str, "")
        commit = section.take("commit", str, "").lower()
        section.finish()
        if not address or address.startswith("-"):
            raise ConfigurationError(f"{section.at('from')} should be the address of a repository.")
        if not re.fullmatch("[0-9a-f]{40}", commit):
            raise ConfigurationError(
                f"{section.at('commit')} should be a full commit, because other names can be moved "
                f"to other code. To find it: githooklib pin {address}"
            )
        found.append(SharedConfig(address, commit))
    return found


def _added(
    first: Mapping[str, HookConfig], then: Mapping[str, HookConfig]
) -> dict[str, HookConfig]:
    """Put the steps of one file after those of another."""
    hooks = dict(first)
    for name, later in then.items():
        before = first.get(name, HookConfig())
        steps = [
            replace(step, files=step.files or hook.files)
            for hook in (before, later)
            for step in hook.steps
        ]
        hooks[name] = HookConfig(
            steps=tuple(steps),
            files=before.files or later.files,
            enabled=before.enabled and later.enabled,
        )
    return hooks


def _hooks(data: dict[Any, Any], all_parallel: bool) -> dict[str, HookConfig]:
    hooks = {}
    for name, settings in data.items():
        if name not in HOOK_NAMES:
            hint = did_you_mean(str(name), HOOK_NAMES)
            raise ConfigurationError(f"hooks.{name} isn't a Git hook githooklib can run.{hint}")
        hooks[name] = _hook(_Section(settings or {}, f"hooks.{name}"), all_parallel)
    return hooks


def _hook(section: _Section, all_parallel: bool) -> HookConfig:
    enabled = section.take("enabled", bool, True)
    steps = section.take("steps", list, [])
    if section.has("chain"):
        if steps:
            raise ConfigurationError(f"{section.at('chain')} is the old name for steps. Keep one.")
        # In 1.x the steps were in a list called `chain`, inside a group also called `chain`.
        chain = _Section(section.take("chain", dict, {}), section.at("chain"))
        steps = chain.take("chain", list, []) if chain.take("enabled", bool, True) else []
        chain.finish()
    section.take("settings", dict, {})  # 1.x accepted this and never used it
    hook = HookConfig(
        steps=tuple(
            _step(_Section(step, f"{section.at('steps')}[{number}]"), all_parallel)
            for number, step in enumerate(steps, start=1)
        ),
        files=section.take_strings("files", "file_patterns"),
        enabled=enabled,
    )
    section.finish()
    return hook


def _step(section: _Section, all_parallel: bool) -> StepConfig:
    run = _command(section)
    use = section.take("use", str, None, "hook")
    if bool(run) == bool(use):
        raise ConfigurationError(f"{section.at('run')}: give a step either `run` or `use`.")
    restage = section.take("restage", bool, False)
    step = StepConfig(
        name=section.take("name", str, use or _name_of(run)),
        run=run,
        use=use,
        options=section.take("with", dict, {}),
        files=section.take_strings("files", "file_patterns"),
        exclude=section.take_strings("exclude"),
        parallel=section.take("parallel", bool, all_parallel and not restage),
        continue_on_failure=section.take("continue_on_failure", bool, False),
        restage=restage,
        cache=section.take("cache", bool, False),
        timeout=section.take("timeout", (int, float), None),
        cwd=section.take("cwd", str, None),
        env=_environment(section),
    )
    section.finish()
    _refuse_contradictions(step, section)
    return step


def _refuse_contradictions(step: StepConfig, section: _Section) -> None:
    if step.options and not step.use:
        raise ConfigurationError(f"{section.at('with')} only goes with `use`.")
    for key in ("cwd", "env"):
        if getattr(step, key) and not step.run:
            raise ConfigurationError(f"{section.at(key)} only goes with `run`.")
    if step.cwd and (step.cwd.startswith("/") or ".." in step.cwd.split("/")):
        raise ConfigurationError(f"{section.at('cwd')} should be a folder in the repository.")
    if step.restage and step.parallel:
        raise ConfigurationError(
            f"{section.at('restage')}: a step that changes files can't run beside others. "
            "Remove `parallel`."
        )
    if any(FILES in word and word != FILES for word in step.run):
        raise ConfigurationError(f"{section.at('run')}: put a space before and after {FILES}.")
    if step.cache and step.run and FILES not in step.run:
        raise ConfigurationError(f"{section.at('cache')} needs {FILES} in the command.")
    if step.timeout is not None and step.timeout <= 0:
        raise ConfigurationError(f"{section.at('timeout')} should be more than 0 seconds.")


def _command(section: _Section) -> tuple[str, ...]:
    command = section.take("run", (str, list), (), "command")
    if isinstance(command, list):
        return tuple(str(word) for word in command)
    if not command:
        return ()
    try:
        words = tuple(split_command(command))
    except ValueError as error:
        raise ConfigurationError(f"{section.at('run')}: {error} in {command!r}.") from None
    shell_word = next((word for word in words if word in _SHELL_WORDS), None)
    if shell_word:
        raise ConfigurationError(
            f"{section.at('run')}: `{shell_word}` needs a shell, and steps run without one so "
            "they work on every system. Use one step for each command, or a Python hook."
        )
    if len(words) > 1 and _VARIABLE.match(words[0]):
        name, _equals, value = words[0].partition("=")
        raise ConfigurationError(
            f"{section.at('run')}: write {words[0]} as `env: {{{name}: {value}}}`."
        )
    return words


def _environment(section: _Section) -> dict[str, str]:
    given = section.take("env", dict, {})
    for name, value in given.items():
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ConfigurationError(f"{section.at('env')}.{name} should be text, not {value!r}.")
    return {str(name): str(value) for name, value in given.items()}


def _name_of(command: tuple[str, ...]) -> str:
    """Name a step after its tool: both ``black {files}`` and ``python -m black`` are ``black``."""
    words = [word for word in command if word not in (FILES, ARGS)]
    for starter in _STARTERS:
        if words[: len(starter)] == [*starter] and len(words) > len(starter):
            words = words[len(starter) :]
            while len(words) > 1 and words[0].startswith("-"):
                words = words[1:]  # an option of what starts the tool, such as --no-install
            break
    program = words[0].replace("\\", "/").rsplit("/", 1)[-1] if words else "command"
    # `ruff check` and `npm test` say more than `ruff` and `npm`.
    subcommand = words[1] if len(words) > 1 and re.fullmatch("[a-z][a-z-]*", words[1]) else ""
    return f"{program} {subcommand}".rstrip()


def _notifications(data: dict[str, Any] | None) -> tuple[NotificationsConfig, ...]:
    if data is None:
        return ()
    from .notifications import check_settings

    section = _Section(data, "notifications")
    enabled = section.take("enabled", bool, True)
    on_failure = section.take("on_failure", bool, True)
    on_success = section.take("on_success", bool, False)
    providers = {}
    for name, value in section.rest().items():
        provider = _Section({} if value in (None, True) else value, f"notifications.{name}")
        if provider.take("enabled", bool, True) and enabled:
            providers[name] = provider.rest()
            check_settings(name, providers[name])
    return (NotificationsConfig(on_failure, on_success, providers),)


__all__ = [
    "Config",
    "HookConfig",
    "StepConfig",
    "NotificationsConfig",
    "SharedConfig",
    "CONFIG_NAMES",
    "PERSONAL_NAMES",
    "SHARED_NAMES",
    "FILES",
    "ARGS",
    "find_config",
    "load_config",
    "parse_config",
    "parse_shared",
    "with_shared_steps",
]
