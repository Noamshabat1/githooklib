# githooklib

A Python framework for creating, managing, and installing Git hooks, with automatic discovery and a simple command line.

[![Tests](https://github.com/Noamshabat1/githooklib/actions/workflows/tests.yml/badge.svg)](https://github.com/Noamshabat1/githooklib/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey.svg)](#requirements)

```text
$ git commit -m "Add search"
pre-commit
  merge-conflicts  ok       0.0s
  private-keys     ok       0.0s
  black            fixed    0.2s  1 file
  flake8           failed   0.2s
  no-breakpoints   skipped  an earlier step failed

flake8
  search.py:1:1: F401 'os' imported but unused

The commit was stopped. To commit anyway, add --no-verify.
```

## Features

- **Your way:** write hooks in Python, or list commands in one file. Both run together.
- **Only what matters:** a hook runs when files that match its patterns change.
- **Safe with half-staged files:** a file is checked as it will be committed. Its unstaged lines are set aside and brought back.
- **Hook chaining:** steps run in order, or side by side.
- **Fast:** on Linux it adds about 0.15 seconds to a commit, in a small project and in one with 30,000 files. A step can remember the files that already passed.
- **Keeps what you have:** a hook that was there before goes on running, and comes back when you uninstall.
- **Yours and the team's:** a personal file adds steps, or leaves some out, only for you.
- **Ready checks:** leaked secrets, broken links, debug leftovers, protected branches, and more, with nothing else to install.
- **Shared between projects:** keep your team's hooks in one repository, and use them in the others at a fixed version.
- **Notifications:** desktop, Slack, email, or any webhook.
- **The same on every system:** Windows, Linux, and macOS, with no shell scripts to write.

## Installation

```bash
pip install git+https://github.com/Noamshabat1/githooklib
```

PyPI has an earlier version under the same name, so install this one from GitHub.

## Quick Start

In your repository, run:

```bash
githooklib init
```

That's a working hook. It stops commits with merge conflicts, leaked keys, or very large files, and it adds a step for each tool your project already uses, such as Black, Ruff, or ESLint. Now make it yours.

### 1. Create a hook

```python
# githooks/pre_commit.py
from githooklib import GitHook, HookResult, GitHookContext


class PreCommitHook(GitHook):
    @classmethod
    def get_hook_name(cls) -> str:
        return "pre-commit"

    @classmethod
    def get_file_patterns(cls):
        return ["*.py"]  # Only run when Python files change

    def execute(self, context: GitHookContext) -> HookResult:
        result = self.command_executor.run(["pytest", "-x"])

        if not result.success:
            return HookResult(success=False, message=result.output)

        return HookResult(success=True, message="All tests passed!")
```

A small hook can be a function:

```python
# githooks/no_breakpoints.py
from githooklib import fail, hook


@hook("pre-commit", files="*.py", exclude="githooks/*")
def no_breakpoints(context):
    for file in context.files:
        if "breakpoint()" in context.path(file).read_text(encoding="utf-8"):
            return fail(f"{file} still has a breakpoint()")
```

### 2. Install the hook

```bash
githooklib install
```

Every hook in `githooks` is found by itself, so you do this once in each copy of a project. When someone adds another Git hook later, such as `pre-push`, it is installed the next time a hook runs.

### 3. Use built-in examples

```bash
githooklib seed                    # See the examples
githooklib seed pre_commit_black   # Copy one into githooks
githooklib install
```

## CLI Commands

```bash
githooklib init                    # Make a configuration file and install its hooks
githooklib list                    # Show the hooks and their steps
githooklib install [hook]          # Install one hook, or all of them
githooklib uninstall [hook]        # Remove one, or all of them
githooklib run <hook>              # Run a hook now, on the staged files
githooklib run <hook> --since main # Run it on what your branch changed
githooklib seed [example]          # Add a ready hook
githooklib pin <address> [version] # Use hooks from another repository
githooklib doctor                  # Look for reasons why hooks wouldn't run
```

`run` also takes `--all-files`, `--files a.py b.py`, `--verbose`, `--no-cache`, and `--json`, which prints the result for another program to read.

To leave steps out of a commit, name them:

```bash
GITHOOKLIB_SKIP=black,pytest git commit      # macOS, Linux, and Git Bash
$env:GITHOOKLIB_SKIP = "black,pytest"        # PowerShell, until you close it
```

## Configuration

`.githooklib.yaml` in the top folder lists commands and checks. They run before the hooks in `githooks`.

```yaml
hooks:
  pre-commit:
    steps:
      - use: merge-conflicts

      - run: black --quiet {files}
        files: "*.py"
        restage: true

      - run: npx eslint {files}
        files: ["*.js", "*.ts"]
        exclude: "vendor/**"

  commit-msg:
    steps:
      - use: conventional-commit

  pre-push:
    steps:
      - run: python -m pytest
        files: "*.py"
        timeout: 300
```

A step has one of these:

| Setting | What it does |
| --- | --- |
| `run` | A command. `{files}` becomes the matching files, and `{args}` what Git gave the hook. It runs without a shell, so it works the same everywhere. |
| `use` | A built-in check, or one of your own Python hooks by name. |

And any of these:

| Setting | What it does |
| --- | --- |
| `files`, `exclude` | Patterns. `*` matches any text, folders included, and `**/` matches any folders or none. |
| `restage` | Put the step's changes to the files in the commit. Without it, a step that changes files stops the commit. |
| `parallel` | Run beside the parallel steps next to it. |
| `continue_on_failure` | Run the steps after this one even if it fails. The commit is still stopped. |
| `cache` | Leave out files that passed before and haven't changed. |
| `timeout` | Stop the step after this many seconds. |
| `cwd` | Run the command in this folder. `{files}` then holds the files in it, as paths from there. |
| `env` | Environment variables for the command, such as `{NODE_ENV: test}`. |
| `with` | Options for the check in `use`. |
| `name` | What to call the step. |

A mistake in the file stops the commit and says what to fix, so a typo never turns a check off.

### Built-in checks

| Check | Stops a commit with |
| --- | --- |
| `merge-conflicts` | conflict marks left in a file |
| `private-keys` | an SSH, TLS, or PGP private key |
| `secrets` | an access token of GitHub, AWS, Slack, Stripe, and other services, or a password in an address |
| `large-files` | a file over 1000 KB. Change it with `with: {max_kb: 500}` |
| `data-files` | a JSON, YAML, or TOML file that can't be read |
| `whitespace` | spaces at the end of a line, or no line break at the end of a file. With `restage: true` it fixes them |
| `debug-leftovers` | `breakpoint()`, `debugger`, `binding.pry`, or a test marked `.only`, in Python, JavaScript, TypeScript, and Ruby |
| `broken-links` | a Markdown link to a file that isn't there |
| `portable-names` | a file name that Windows refuses, or two that differ only in capital letters |
| `protected-branches` | a commit made on `main` or `master`. In `pre-push`, a push to them. Choose others with `with: {branches: [main, release]}` |
| `branch-names` | a branch whose name doesn't fit `with: {pattern: "(feature\|fix)/.+"}` |
| `conventional-commit` | a message that isn't like `fix: handle an empty reply`. For `commit-msg` |

When `secrets`, `debug-leftovers`, or `broken-links` stops a line that is right as it is, say so in a comment on that line:

```text
key = "sk_live_..."  # githooklib: allow secrets
```

For a whole file, name it under the step's `exclude`.

### Your own settings

`.githooklib.local.yaml` is only for you. Add it to `.gitignore`. It takes the same settings, its steps run after the shared ones, and `skip` leaves out steps by name:

```yaml
skip: [eslint, pytest]

hooks:
  pre-commit:
    steps:
      - run: codespell {files}

notifications:
  on_success: true
  desktop: {}
```

### Hooks for several projects

Put the hooks in a repository of their own, and list them in `.githooklib.shared.yaml` there:

```yaml
# .githooklib.shared.yaml
hook_search_paths: checks

hooks:
  pre-commit:
    steps:
      - use: secrets
      - use: no-todo
```

```python
# checks/no_todo.py
from githooklib import fail, hook


@hook(files="*.py")
def no_todo(context, word="TODO"):
    for file in context.files:
        if word in context.path(file).read_text(encoding="utf-8"):
            return fail(f"{file} still has a {word}")
```

In each project, ask for the lines to add:

```bash
githooklib pin https://github.com/you/hooks v1.0
```

It shows every command and Python file that would run, and prints the `shared` part for `.githooklib.yaml`:

```yaml
shared:
  - from: https://github.com/you/hooks
    commit: 0123456789abcdef0123456789abcdef01234567  # v1.0
```

Then run `githooklib install`. The shared steps run before the project's own, and `use` finds the shared checks too.

- **It can't change by itself:** a project names one full commit, because a version name can be moved to other code.
- **Nothing is downloaded during a commit:** only `githooklib install` does that, and it lists what the new commit runs.
- **It runs as you do:** use only repositories you trust, as with any package.

Python files that import each other there do it with a dot, as in `from .words import WORD`.

### Hook chaining

Steps run in order and stop at the first failure. Parallel steps that follow each other run together, and `use` puts your Python hooks in the chain:

```yaml
hooks:
  pre-commit:
    steps:
      - run: black --quiet {files}
        files: "*.py"
        restage: true

      - run: flake8 {files}
        files: "*.py"
        cache: true
        parallel: true

      - use: no_breakpoints
        parallel: true
```

### Notifications

```yaml
notifications:
  on_success: false
  desktop: {}
  slack:
    webhook_url: $SLACK_WEBHOOK
  webhook:
    webhook_url: https://example.com/hooks
  email:
    smtp_server: smtp.example.com
    smtp_username: me@example.com
    smtp_password: $SMTP_PASSWORD
    email_to: [team@example.com]
```

A value such as `$SLACK_WEBHOOK` is read from that environment variable, so secrets stay out of the file. A notification that can't be sent never stops a commit.

## On a build server

Hooks can be skipped, and someone may not have them yet, so run the same checks where everyone's code goes. With GitHub Actions:

```yml
# .github/workflows/checks.yml
name: Checks
on: pull_request
jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - run: pip install git+https://github.com/Noamshabat1/githooklib
      - run: githooklib run pre-commit --since origin/${{ github.base_ref }}
```

Install the tools your steps use there too. To check every file, use `--all-files` instead of `--since`.

## Is it for you?

It's a good fit when your project has Python around, when you often commit part of a file, or when you want to write a check in a few lines of Python.

Another tool may fit better when:

- **You want your tools installed for you:** githooklib runs the ones you have. [pre-commit](https://github.com/pre-commit/pre-commit) downloads each one, and has many ready hooks.
- **Nobody on the team has Python:** [lefthook](https://github.com/evilmartians/lefthook) is a single program, and [husky](https://github.com/typicode/husky) comes with npm.
- **Your steps are shell lines with `&&` or `|`:** steps run without a shell. Use one step for each command, or a Python hook.

You can try it beside pre-commit: `githooklib install` keeps pre-commit's hook and runs it first, and `githooklib init` adds a step for each check of pre-commit's own that githooklib has too.

## API Reference

### GitHook

| Name | What it is |
| --- | --- |
| `get_hook_name()` | The Git hook, such as `pre-commit` or `pre-push`. |
| `get_file_patterns()` | Patterns such as `["*.py"]`. Leave it out to always run. |
| `execute(context)` | Do the work and return a `HookResult`. |
| `self.command_executor` | `run([...], timeout=300)`, `python([...])`, and `python_module("black", [...])`. They return a result with `success`, `exit_code`, `stdout`, `stderr`, and `output`, and don't raise. |
| `self.logger` | `info`, `success`, `warning`, `error`. Shown when the hook fails, or with `--verbose`. |

A class can take options in `__init__`, and `@hook` functions can take them after `context`. Set them with `with` in the configuration.

### GitHookContext

| Name | What it is |
| --- | --- |
| `files` | The changed files that match the hook's patterns and still exist. |
| `get_changed_files()` | Every changed file, deleted ones included. |
| `path(file)` | The full path of a file. |
| `run(command, timeout=None)` | Run a command in the top folder. |
| `commit_message`, `message_file` | For `commit-msg` and `prepare-commit-msg`. |
| `hook_name`, `argv`, `stdin_lines`, `project_root` | What Git gave the hook. |

### HookResult

`HookResult(success, message=None, exit_code=0)`. `fail("why")` is short for a result that stops.

## Built-in Examples

- `pre_commit_black`: format with Black
- `pre_commit_isort`: sort imports with isort
- `pre_commit_flake8`: check with flake8
- `pre_commit_pytest`: run the tests before a commit
- `pre_push_coverage`: ask for a minimum of test coverage before a push
- `commit_msg_conventional`: ask for conventional commit messages

## Troubleshooting

```bash
githooklib doctor                     # What would keep hooks from running
githooklib run pre-commit --verbose   # What every step printed
```

If your terminal doesn't know the command `githooklib`, write `python -m githooklib` instead.

If a run is cut off by a crash or a power failure while your unstaged lines were set aside, a copy of them is in `.git/githooklib/unstaged`. The next commit and `doctor` tell you.

After a merge conflict, `{files}` holds only what the merge itself changed, and not files that came in as someone else committed them.

## Coming from 1.x

Your hooks and your configuration file go on working. Run `githooklib install` once. The [changelog](CHANGELOG.md) says what changed.

## Requirements

- Python 3.10 or newer
- Git

## Contributing

```bash
pip install -e ".[dev]"
githooklib install
python -m pytest --numprocesses auto
```

A new built-in check is one file in `githooklib/checks`, and a new way to notify is one file in `githooklib/notifications`. `python benchmarks/commit_time.py` measures what githooklib adds to a commit.

## Credits

Noam Shabat ([@Noamshabat1](https://github.com/Noamshabat1)) and [danielnachumdev](https://github.com/danielnachumdev) started githooklib together. This version is Noam's continuation.

MIT licensed. See [LICENSE](LICENSE).
