# Changelog

## 2.2.0

Hooks and configuration files from before go on working.

### New

- Six built-in checks: `secrets`, `debug-leftovers`, `broken-links`, `portable-names`, `protected-branches`, and `branch-names`.
- A comment such as `githooklib: allow secrets` lets one line pass.
- `shared` uses hooks from another repository, at one full commit. `githooklib pin` finds that commit and shows what it would run.
- `run --json` prints the result for editors and build servers.
- `init` adds the checks that a project had through pre-commit, and looks for leaked secrets from the start.

## 2.1.0

Hooks and configuration files from 2.0 and 1.x go on working.

### New

- `.githooklib.local.yaml` holds one person's own steps and notifications, and `skip` leaves out shared steps.
- `run --since main` checks what a branch changed, for build servers and before a pull request.
- `env` sets environment variables for a step.
- The `whitespace` check tidies the ends of lines and files.
- Hooks that a project adds later are installed by themselves, for everyone who ran `githooklib install` without naming hooks.

### Better

- After a merge conflict, only what the merge itself changed is checked, and not all that came in.
- `private-keys` looks for a key and not only for its first line, so code that reads keys passes.
- `init` also finds `ruff format`, and says which of the project's tools aren't installed.
- `init` writes the step that runs the tests before a push as a comment, because it can take long.
- `large-files` and `merge-conflicts` are quicker in large projects.
- The next commit says when an earlier run was cut off and left copies of your files.
- Notifications leave out the colour codes of tools.
- An email password is never sent to a server without encryption.
- An installed hook no longer seems outdated when the same Python is started under another name.

## 2.0.0

Rewritten from the ground up. Hooks and configuration files from 1.x go on working. Run `githooklib install` once to update the installed scripts.

### Now works

- `commit-msg` hooks get the commit message. In 1.0.2 the example refused every commit.
- `pre-push` hooks get what Git sends, and are about the commits being pushed.
- The settings file: chains, parallel steps, file patterns, search folders, and the cache were read and never used.
- Two hooks for the same Git hook.
- Subfolders, other worktrees, and file names with spaces or in any language.
- Desktop notifications without setting up email too.

### Safer

- Unstaged changes never end up in a commit when a formatter stages a file.
- A hook that was there before is kept and runs first. `install` used to overwrite it, and `uninstall` used to delete it.
- A mistake in the settings file, or in a hook file, stops the commit and says what is wrong.
- Text from tools can no longer reach PowerShell or AppleScript as code.

### New

- `githooklib init` makes a working hook, with steps for the tools the project uses.
- Steps with `run` and `use`, five built-in checks, `restage`, `exclude`, `cwd`, and `with`.
- `@hook` for a hook that is one function.
- `run --all-files` and `--files`, and `GITHOOKLIB_SKIP`.
- Hooks find the tools of the project's virtual environment, also from an editor.

### Changed

- Python 3.10 is the oldest version. 1.0.2 said 3.8 and didn't start there.
- PyYAML is the only dependency on Python 3.11 and newer.
- What a hook prints is shown when it fails, or with `--verbose`.
- A step that changes files and doesn't stage them stops the commit.
- An example whose tool isn't installed stops the commit. It used to pass without checking.
- `file_patterns` under a Git hook in the settings file now does what it says.
- The settings file is looked for in the repository's top folder only.
- Server hooks such as `pre-receive` are no longer listed. They never ran.
- Only names imported from `githooklib`, `githooklib.command`, `githooklib.context`, `githooklib.git_hook`, and `githooklib.logger` are for others to use. The rest of the inside is new.

## 1.0.2, 1.0.1, 1.0.0 - January 15, 2026

File patterns, command timeouts, six example hooks, and settings for chains, caching, and notifications.
