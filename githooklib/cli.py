"""The ``githooklib`` command."""

from __future__ import annotations

import argparse
import signal
import sys
from collections.abc import Callable, Sequence

from .exceptions import GithooklibException
from .git import Git, forget_inherited_location
from .names import HOOK_NAMES, HOOKS_WITH_STDIN, step_name
from .output import Terminal, prepare_streams
from .version import __version__

INTERRUPTED = 130

# What 1.x called these commands.
_OLD_NAMES = {"show": "list", "status": "list", "enable": "install", "disable": "uninstall"}


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command and return its exit code."""
    prepare_streams()
    words = _modern(list(sys.argv[1:] if arguments is None else arguments))
    terminal = Terminal()
    words, for_the_hook = _split_at_dashes(words)
    options = _parser().parse_args(words)
    options.for_the_hook = for_the_hook
    if options.command is None:
        _parser().print_help()
        return 0
    _treat_every_stop_like_ctrl_c()
    try:
        handler: Callable[[argparse.Namespace, Terminal], int] = options.handler
        return handler(options, terminal)
    except GithooklibException as error:
        print(f"githooklib: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return INTERRUPTED


def _init(options: argparse.Namespace, terminal: Terminal) -> int:
    from .config import CONFIG_NAMES, find_config
    from .starter import starter_config, tools_named_in

    git = Git.find()
    file = find_config(git.root)
    if file:
        terminal.line(f"{file.name} is already here, so it was left as it is.")
    else:
        file = git.root / CONFIG_NAMES[0]
        tools = tools_named_in(git.root)
        file.write_text(starter_config(tools), encoding="utf-8", newline="\n")
        terminal.line(f"Made {file.name}. Your checks go there.")
        before_commits = {tool: here for tool, here in tools.items() if tool.hook == "pre-commit"}
        ready = [tool.name for tool, here in before_commits.items() if here]
        missing = [tool.name for tool, here in before_commits.items() if not here]
        if ready:
            terminal.line(f"It has a step for each tool this project uses: {', '.join(ready)}.")
        if missing:
            terminal.line(f"Not installed here, so those steps are off: {', '.join(missing)}.")
        if any(tool.hook == "pre-push" for tool in tools):
            terminal.line("To run the tests before each push, take out the # signs at its end.")
        if (git.root / ".pre-commit-config.yaml").is_file():
            terminal.line("Has it all you need from pre-commit? Then run `pre-commit uninstall`.")
    return _install(options, terminal)


def _install(options: argparse.Namespace, terminal: Terminal) -> int:
    from .installer import Installer
    from .project import Project

    git = Git.find()
    _get_shared_hooks(git, terminal)
    project = Project.open(git)
    defined = project.hooks()
    chosen = getattr(options, "hooks", None)
    hooks = chosen or defined
    if not hooks:
        raise GithooklibException("There are no hooks to install yet. Run `githooklib init`.")
    installer = Installer(project.git)
    for hook in hooks:
        installer.install(hook)
        text = f"Installed {hook}."
        if installer.runs_earlier_hook(hook):
            text += " The hook that was there is kept, and runs first."
        if hook not in defined:
            text += " It has no steps yet, so it does nothing."
        terminal.line(text)
    if not chosen:
        installer.follow_project()
    return 0


def _get_shared_hooks(git: Git, terminal: Terminal) -> None:
    """Download what the settings name and isn't here yet, and say what it runs."""
    from .config import load_config

    for source in load_config(git.root).shared:
        from .shared import describe, download, is_here

        if not is_here(git, source):
            download(git, source)
            terminal.line(f"Got {source.address} at {source.commit[:7]}. It runs:")
            for line in describe(git, source):
                terminal.line(f"  {line}")


def _pin(options: argparse.Namespace, terminal: Terminal) -> int:
    from .config import SharedConfig
    from .shared import commit_of, describe, download, is_here

    git = Git.find()
    source = SharedConfig(
        options.address, commit_of(git, options.address, options.version or "HEAD")
    )
    if not is_here(git, source):
        download(git, source)
    runs = describe(git, source)
    terminal.line(f"{source.address} at {source.commit[:7]} would run:")
    for line in runs:
        terminal.line(f"  {line}")
    terminal.line("\nTo use it, add this to .githooklib.yaml, then run `githooklib install`:\n")
    version = f"  # {options.version}" if options.version else ""
    terminal.line(f"shared:\n  - from: {source.address}\n    commit: {source.commit}{version}")
    return 0


def _uninstall(options: argparse.Namespace, terminal: Terminal) -> int:
    from .installer import Installer

    installer = Installer(Git.find())
    hooks = options.hooks or installer.installed()
    if not hooks:
        terminal.line("No hooks from githooklib are installed here.")
    for hook in hooks:
        restored = installer.runs_earlier_hook(hook)
        installer.uninstall(hook)
        terminal.line(f"Removed {hook}." + (" The one before it is back." if restored else ""))
    return 0


def _run(options: argparse.Namespace, terminal: Terminal) -> int:
    from .installer import HookState, Installer
    from .project import Project
    from .runner import RunOptions, as_json, exit_code

    if options.json:
        terminal = Terminal(sys.stderr)  # what people read stays out of the report
    project = Project.open()
    if Installer(project.git).state(options.hook) is HookState.OUTDATED:
        terminal.line(f"Run `githooklib install` to update the installed {options.hook} hook.")
    files: list[str] | None
    if options.all_files:
        files = project.git.tracked()
    elif options.since:
        files = project.git.changed_since(options.since)
    else:
        files = _relative(project.git, options.files)
    run_options = RunOptions(by_hand=True, verbose=options.verbose, use_cache=not options.no_cache)
    outcomes = project.run_by_hand(options.hook, options.for_the_hook, files, terminal, run_options)
    if options.json:
        print(as_json(options.hook, outcomes))
    return exit_code(outcomes)


def _hook(options: argparse.Namespace, terminal: Terminal) -> int:
    from .installer import Installer
    from .project import Project

    git = Git.find()
    forget_inherited_location(git)
    lines: list[str] = []
    if options.hook in HOOKS_WITH_STDIN:
        lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
    project = Project.open(git)
    for added in Installer(git).install_added(project.hooks()):
        terminal.line(f"Installed {added}, which this project now has too.")
    return project.run_from_git(options.hook, options.arguments, lines, terminal)


def _list(_options: argparse.Namespace, terminal: Terminal) -> int:
    from .installer import Installer
    from .project import Project

    project = Project.open()
    installer = Installer(project.git)
    skipped = {step_name(name) for name in project.config.skip}
    hooks = list(dict.fromkeys([*project.hooks(), *installer.installed()]))
    if not hooks:
        terminal.line("No hooks yet. Run `githooklib init` to start.")
    for hook in hooks:
        terminal.line(f"{hook} ({installer.state(hook).value})", "bold")
        if installer.runs_earlier_hook(hook):
            terminal.line("  the hook that was here before")
        for step in project.steps(hook):
            about = f"  {', '.join(step.files)}" if step.files else ""
            left_out = " (left out)" if step_name(step.name) in skipped else ""
            terminal.line(f"  {step.name}{left_out}{about}")
    return 0


def _seed(options: argparse.Namespace, terminal: Terminal) -> int:
    from .config import load_config
    from .seeding import examples, seed

    if options.example is None:
        known = examples()
        width = max(map(len, known))
        for name, summary in known.items():
            terminal.line(f"{name:<{width}}  {summary}")
        return 0
    root = Git.find().root
    file = seed(options.example, root / load_config(root).hook_search_paths[0])
    terminal.line(f"Added {file.relative_to(root).as_posix()}. It's yours to change.")
    terminal.line("To install it, run: githooklib install")
    return 0


def _doctor(_options: argparse.Namespace, terminal: Terminal) -> int:
    from .doctor import examine

    problems = 0
    for finding in examine():
        terminal.line(f"{'ok     ' if finding.fine else 'problem'}  {finding.text}")
        if not finding.fine:
            problems += 1
            terminal.line(f"         {finding.fix}")
    return 1 if problems else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="githooklib", description="Git hooks from one file, or written in Python."
    )
    parser.add_argument("--version", action="version", version=f"githooklib {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")

    def add(name: str, handler: Callable[..., int], text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(handler=handler)
        return command

    add("init", _init, "Make a configuration file and install its hooks.")
    command = add("install", _install, "Install hooks, or all of them when none is named.")
    command.add_argument("hooks", nargs="*", metavar="hook")
    command = add("uninstall", _uninstall, "Remove hooks, or all of them when none is named.")
    command.add_argument("hooks", nargs="*", metavar="hook")

    command = add("run", _run, "Run a hook now, on the staged files.")
    command.epilog = "What comes after -- is given to the hook, as Git would."
    command.add_argument("hook", metavar="hook")
    chosen = command.add_mutually_exclusive_group()
    chosen.add_argument("--all-files", action="store_true", help="check every tracked file")
    chosen.add_argument(
        "--since", metavar="branch", help="check what changed since this branch left that one"
    )
    chosen.add_argument("--files", nargs="+", metavar="file", help="check only these files")
    command.add_argument("--json", action="store_true", help="print the result for a program")
    command.add_argument("--no-cache", action="store_true", help="check files that already passed")
    command.add_argument(
        "-v",
        "--verbose",
        "--debug",
        "--trace",
        action="store_true",
        help="show what every step printed",
    )

    command = add("seed", _seed, "Add a ready hook, or see which ones there are.")
    command.add_argument("example", nargs="?")

    command = add("pin", _pin, "Use hooks from another repository, at one commit.")
    command.add_argument("address", help="the address of the repository")
    command.add_argument("version", nargs="?", help="a tag, a branch or a commit")

    add("list", _list, "Show the hooks and their steps.")
    add("doctor", _doctor, "Look for reasons why hooks wouldn't run.")

    # Git runs this one, through the installed script, so it stays out of the help.
    command = commands.add_parser("hook")
    command.set_defaults(handler=_hook)
    command.add_argument("hook", choices=HOOK_NAMES)
    command.add_argument("arguments", nargs=argparse.REMAINDER)
    return parser


def _split_at_dashes(words: list[str]) -> tuple[list[str], list[str]]:
    """Take what follows ``--`` in `run` apart. Not every version of argparse can."""
    if words[:1] != ["run"] or "--" not in words:
        return words, []
    place = words.index("--")
    return words[:place], words[place + 1 :]


def _modern(words: list[str]) -> list[str]:
    """Accept the names and the order of options that worked in 1.x."""
    if words and words[0] in _OLD_NAMES:
        words = [_OLD_NAMES[words[0]], *words[1:]]
    return words


def _relative(git: Git, files: Sequence[str] | None) -> list[str] | None:
    """Turn paths typed in any folder into paths from the repository's top folder."""
    if files is None:
        return None
    from pathlib import Path

    root = git.root.resolve()
    paths = [Path(file).resolve() for file in files]
    for path, typed in zip(paths, files, strict=True):
        if not path.is_file():
            raise GithooklibException(f"There is no file {typed}.")
        if not path.is_relative_to(root):
            raise GithooklibException(f"{typed} isn't in this repository.")
    return [path.relative_to(root).as_posix() for path in paths]


def _treat_every_stop_like_ctrl_c() -> None:
    """Make a closed terminal or a polite kill put files back too, as Ctrl+C does."""

    def stop(_number: int, _frame: object) -> None:
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)


__all__ = ["main"]
