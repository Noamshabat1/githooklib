"""Read and check the configuration file, ``.githooklib.yaml``."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .command import split_command
from .exceptions import ConfigurationError
from .git_hook import as_patterns
from .names import HOOK_NAMES, did_you_mean

CONFIG_NAMES = (".githooklib.yaml", ".githooklib.yml", ".githooklib.toml")
LOG_LEVELS = ("TRACE", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
FILES = "{files}"
ARGS = "{args}"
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


@dataclass(frozen=True)
class HookConfig:
    """What the file says about one Git hook."""

    steps: tuple[StepConfig, ...] = ()
    files: tuple[str, ...] = ()
    enabled: bool = True


@dataclass(frozen=True)
class NotificationsConfig:
    """Where to send results. ``providers`` maps each one's name to its settings."""

    on_failure: bool = True
    on_success: bool = False
    providers: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    """The whole configuration file."""

    hooks: Mapping[str, HookConfig] = field(default_factory=dict)
    hook_search_paths: tuple[str, ...] = ("githooks",)
    notifications: NotificationsConfig = field(default_factory=NotificationsConfig)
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


def find_config(root: Path) -> Path | None:
    """Return the repository's configuration file, if it has one."""
    found = [root / name for name in CONFIG_NAMES if (root / name).is_file()]
    if len(found) > 1:
        names = " and ".join(file.name for file in found)
        raise ConfigurationError(f"There are two configuration files, {names}. Keep one.")
    return found[0] if found else None


def load_config(root: Path) -> Config:
    """Read the repository's configuration, or return the defaults when it has none."""
    file = find_config(root)
    if file is None:
        return Config()
    try:
        return parse_config(_read(file))
    except ConfigurationError as error:
        raise ConfigurationError(f"{file.name}: {error}") from None


def parse_config(data: Any) -> Config:
    """Turn the file's content into a ``Config``, or say what is wrong with it."""
    top = _Section(data if data is not None else {}, "")
    performance = _Section(top.take("performance", dict, {}), "performance")
    all_parallel = performance.take("parallel_execution", bool, False)
    max_workers = performance.take("max_workers", int, Config().max_workers)
    if max_workers < 1:
        raise ConfigurationError(f"performance.max_workers should be 1 or more, not {max_workers}.")
    config = Config(
        hooks=_hooks(top.take("hooks", dict, {}), all_parallel),
        hook_search_paths=top.take_strings("hook_search_paths") or Config.hook_search_paths,
        notifications=_notifications(top.take("notifications", dict, None)),
        max_workers=max_workers,
        caching_enabled=performance.take("caching_enabled", bool, True),
        cache_dir=performance.take("cache_dir", str, None),
        log_level=top.take("log_level", str, "INFO").upper(),
    )
    if config.log_level not in LOG_LEVELS:
        raise ConfigurationError(f"log_level should be one of {', '.join(LOG_LEVELS)}.")
    performance.finish()
    top.finish()
    return config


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
    )
    section.finish()
    _refuse_contradictions(step, section)
    return step


def _refuse_contradictions(step: StepConfig, section: _Section) -> None:
    if step.options and not step.use:
        raise ConfigurationError(f"{section.at('with')} only goes with `use`.")
    if step.cwd and not step.run:
        raise ConfigurationError(f"{section.at('cwd')} only goes with `run`.")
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
    return words


def _name_of(command: tuple[str, ...]) -> str:
    """Name a step after its command: ``black {files}`` is ``black``."""
    words = [word for word in command if word not in (FILES, ARGS)] or ["command"]
    if words[:2] == ["python", "-m"]:
        words = words[2:]
    program = words[0].replace("\\", "/").rsplit("/", 1)[-1]
    # `ruff check` and `npm test` say more than `ruff` and `npm`.
    subcommand = words[1] if len(words) > 1 and re.fullmatch("[a-z][a-z-]*", words[1]) else ""
    return f"{program} {subcommand}".rstrip()


def _notifications(data: dict[str, Any] | None) -> NotificationsConfig:
    if data is None:
        return NotificationsConfig()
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
    return NotificationsConfig(on_failure, on_success, providers)


def _read(file: Path) -> Any:
    text = file.read_text(encoding="utf-8-sig")
    if file.suffix == ".toml":
        return _read_toml(text)
    return _read_yaml(text)


def _read_toml(text: str) -> Any:
    from .formats import read_toml

    try:
        return read_toml(text)
    except ValueError as error:
        raise ConfigurationError(f"This isn't valid TOML: {error}") from None


def _yaml_hint(problem: str) -> str:
    """Explain the two YAML mistakes that are easy to make in this file."""
    if "alias" in problem:
        return ' Put patterns such as "*.py" in quotes.'
    if "expected ',' or '}'" in problem:
        return f" Inside braces, put a command with {FILES} in quotes."
    return ""


def _read_yaml(text: str) -> Any:
    import yaml

    class Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):  # type: ignore[misc]
        """A safe loader that refuses a repeated name. YAML would quietly keep only the last."""

        def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
            seen = set()
            for key_node, _value in node.value:
                key = key_node.value
                if isinstance(key, str) and key in seen:
                    line = key_node.start_mark.line + 1
                    raise ConfigurationError(f"`{key}` is there twice, again on line {line}.")
                seen.add(key if isinstance(key, str) else id(key_node))
            mapping: dict[Any, Any] = super().construct_mapping(node, deep)
            return mapping

    try:
        return yaml.load(text, Loader)  # noqa: S506 - built on the safe loader
    except yaml.YAMLError as error:
        hint = _yaml_hint(str(error))
        mark = getattr(error, "problem_mark", None)
        place = f" on line {mark.line + 1}" if mark else ""
        problem = getattr(error, "problem", None) or error
        raise ConfigurationError(f"This isn't valid YAML{place}: {problem}.{hint}") from None


__all__ = [
    "Config",
    "HookConfig",
    "StepConfig",
    "NotificationsConfig",
    "CONFIG_NAMES",
    "FILES",
    "ARGS",
    "find_config",
    "load_config",
    "parse_config",
]
