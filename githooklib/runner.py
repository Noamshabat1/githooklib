"""Run the steps of one Git hook and decide whether the Git operation may go on."""

from __future__ import annotations

import json
import logging
import os
import time
import traceback
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from itertools import groupby

from .cache import PassedFiles
from .changes import existing, without_merged
from .command import stop_running_commands
from .config import Config
from .context import GitHookContext
from .git import Git
from .git_hook import HookResult
from .logger import setup_logging
from .names import COMMIT_HOOKS, step_name
from .output import Terminal, record_output, separate_step_output, without_styles
from .steps import Step
from .unstaged import leftover_backups, only_staged_content

SKIP_VARIABLE = "GITHOOKLIB_SKIP"


@dataclass(frozen=True)
class RunOptions:
    """How this run differs from the one Git would start.

    Attributes:
        by_hand: a person or a build server started it.
        chosen_files: the run is about files someone picked, not about what is staged.
        verbose: show what every step printed, also when it passed.
        use_cache: leave out files that already passed.
    """

    by_hand: bool = False
    chosen_files: bool = False
    verbose: bool = False
    use_cache: bool = True


@dataclass
class StepOutcome:
    """How one step went."""

    step: Step
    status: str
    result: HookResult = field(default_factory=lambda: HookResult(True))
    seconds: float = 0.0
    printed: str = ""
    changed: list[str] = field(default_factory=list)
    note: str = ""

    @property
    def failed(self) -> bool:
        return self.status == "failed"

    @property
    def text(self) -> str:
        """Everything the step had to say."""
        parts = (self.printed.strip("\n"), (self.result.message or "").strip("\n"))
        return "\n".join(part for part in parts if part)


class HookRunner:
    """Runs steps in order, those marked parallel together, and reports on them."""

    def __init__(
        self, git: Git, config: Config, terminal: Terminal, options: RunOptions = RunOptions()
    ) -> None:
        self._git = git
        self._config = config
        self._checks_a_commit = False
        self._terminal = terminal
        self._options = options
        self._cache = (
            PassedFiles(git, config.cache_dir, config.hook_search_paths)
            if config.caching_enabled and options.use_cache
            else None
        )

    def run(self, context: GitHookContext, steps: Sequence[Step]) -> list[StepOutcome]:
        """Run the steps and return how each one went."""
        setup_logging(logging.getLevelName(self._config.log_level))
        self._checks_a_commit = self._is_about_staged_files(context)
        if not self._options.by_hand and not any(step.is_about(context) for step in steps):
            return []  # no step is about these changes, so there is nothing to say
        with self._only_what_is_checked(), separate_step_output():
            # Only now, because a file deleted after it was staged is back here for a while.
            files = existing(context.project_root, context.changed_files)
            if self._checks_a_commit:
                files = without_merged(self._git, files)
            context = replace(context, files=files)
            self._terminal.start(context.hook_name, [step.name for step in steps])
            try:
                outcomes = self._run_all(context, steps)
            except BaseException:
                stop_running_commands()
                raise
        if self._cache:
            self._cache.save()
        self._show_details(outcomes)
        return outcomes

    def _only_what_is_checked(self) -> AbstractContextManager[None]:
        if self._checks_a_commit:
            for folder in leftover_backups(self._git):
                self._terminal.line(
                    f"A run was cut off, and it left copies of your files in {folder}"
                )
            return only_staged_content(self._git, self._terminal.line)
        return nullcontext()

    def _is_about_staged_files(self, context: GitHookContext) -> bool:
        if context.hook_name not in COMMIT_HOOKS or self._options.chosen_files:
            return False
        return not self._options.by_hand or bool(self._git.staged())

    def _run_all(self, context: GitHookContext, steps: Sequence[Step]) -> list[StepOutcome]:
        outcomes: list[StepOutcome] = []
        stopped = False
        skip = _names_to_skip(self._config.skip)
        for group in _groups(steps):
            ready = []
            for step in group:
                reason = _reason_to_skip(step, context, skip, stopped)
                if reason:
                    outcomes.append(StepOutcome(step, "skipped", note=reason))
                    self._show(outcomes[-1])
                else:
                    ready.append(step)
            if not ready:
                continue
            finished = self._run_group(context, ready)
            outcomes += finished
            stopped = stopped or any(
                outcome.failed and not outcome.step.continue_on_failure for outcome in finished
            )
        return outcomes

    def _run_group(self, context: GitHookContext, steps: Sequence[Step]) -> list[StepOutcome]:
        before = _Snapshot(self._git, context)
        self._terminal.running([step.name for step in steps])
        if len(steps) == 1:
            outcomes = [self._run_step(context, steps[0])]
        else:
            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(self._config.max_workers) as pool:
                pending = [pool.submit(self._run_step, context, step) for step in steps]
                try:
                    outcomes = [each.result() for each in pending]
                except BaseException:
                    pool.shutdown(wait=False, cancel_futures=True)
                    stop_running_commands()
                    raise
        # After a checkout or a merge, a step may well be there to write files.
        changed = [] if context.hook_name.startswith("post-") else before.changed()
        self._terminal.finished_running()
        for outcome in outcomes:
            mine = outcome.step.narrow(replace(context, files=changed)).files
            self._settle(outcome, mine)
            if self._cache and outcome.step.cache and not outcome.failed:
                files = outcome.step.narrow(context).files
                self._cache.add(
                    self._cache_key(context, outcome.step), outcome.step.identity, files
                )
            self._show(outcome)
        return outcomes

    def _run_step(self, context: GitHookContext, step: Step) -> StepOutcome:
        mine = step.narrow(context)
        if self._cache and step.cache:
            key = self._cache_key(context, step)
            left = self._cache.not_passed_yet(key, step.identity, mine.files)
            if mine.files and not left:
                return StepOutcome(step, "ok", note="already passed")
            mine = replace(mine, files=left)
        started = time.perf_counter()
        with record_output() as printed:
            try:
                result = step.check(mine)
                if not isinstance(result, HookResult):
                    raise TypeError(f"execute() should return a HookResult, not {result!r}")
            except SystemExit as stop:  # `sys.exit()` in a hook ends that hook and nothing else
                message = str(stop.code) if isinstance(stop.code, str) else None
                result = HookResult(stop.code in (None, 0), message)
            except Exception as error:  # a broken hook must stop the commit, not githooklib
                result = HookResult(False, _short_traceback(error))
        seconds = time.perf_counter() - started
        status = "ok" if result.success else "failed"
        return StepOutcome(step, status, result, seconds, printed.getvalue())

    def _settle(self, outcome: StepOutcome, changed: list[str]) -> None:
        """Decide what it means that the step changed files."""
        outcome.changed = changed
        if not changed or outcome.failed:
            return
        if outcome.step.restage and self._checks_a_commit:
            self._git.stage(changed)
            outcome.status = "fixed"
            return
        outcome.status = "failed"
        advice = "Look at the changes and commit them."
        if self._checks_a_commit:
            advice = "Look at the changes, stage them and commit again."
            advice += " To have that done for you, add `restage: true` to this step."
        outcome.result = HookResult(
            False, "\n".join([f"Changed {_count(changed)}:", *changed, "", advice])
        )

    @staticmethod
    def _cache_key(context: GitHookContext, step: Step) -> str:
        return f"{context.hook_name}/{step.name}"

    def _show(self, outcome: StepOutcome) -> None:
        note = outcome.note or f"{outcome.seconds:.1f}s"
        if outcome.status == "fixed":
            note += f"  {_count(outcome.changed)}"
        self._terminal.result(outcome.step.name, outcome.status, note)

    def _show_details(self, outcomes: Iterable[StepOutcome]) -> None:
        for outcome in outcomes:
            if outcome.text and (outcome.failed or self._options.verbose):
                self._terminal.details(outcome.step.name, outcome.text)


class _Snapshot:
    """What the checked files looked like before a step, to see which ones it changed."""

    def __init__(self, git: Git, context: GitHookContext) -> None:
        self._git = git
        self._before = {file: _signature(git, file) for file in context.files}

    def changed(self) -> list[str]:
        """Return the files with other content than before."""
        touched = [file for file, was in self._before.items() if _signature(self._git, file) != was]
        # A tool may write a file again without changing it, or stage it itself.
        return sorted(set(touched) & set(self._git.unstaged())) if touched else []


def exit_code(outcomes: Iterable[StepOutcome]) -> int:
    """Return what to tell Git: 0 to go on, anything else to stop."""
    failed = [outcome.result.exit_code for outcome in outcomes if outcome.failed]
    return next((code for code in failed if 0 < code < 256), 1) if failed else 0


def as_json(hook_name: str, outcomes: Sequence[StepOutcome]) -> str:
    """Return the result of a run for other programs, such as editors and build servers."""
    steps = [
        {
            "name": outcome.step.name,
            "status": outcome.status,
            "seconds": round(outcome.seconds, 3),
            "changed_files": outcome.changed,
            "output": without_styles(outcome.text),
            "note": outcome.note,
        }
        for outcome in outcomes
    ]
    return json.dumps(
        {"hook": hook_name, "passed": exit_code(outcomes) == 0, "steps": steps}, indent=2
    )


def _groups(steps: Sequence[Step]) -> list[list[Step]]:
    """Put parallel steps that follow each other in one group, and every other step alone."""
    numbered = groupby(enumerate(steps), lambda pair: -1 if pair[1].parallel else pair[0])
    return [[step for _number, step in group] for _key, group in numbered]


def _names_to_skip(configured: Iterable[str]) -> dict[str, str]:
    """Return the steps to leave out, each with where that was said."""
    for_now = os.environ.get(SKIP_VARIABLE, "").split(",")
    return {
        **{step_name(name): "in your settings" for name in configured},
        **{step_name(name): f"in {SKIP_VARIABLE}" for name in for_now if name},
    }


def _reason_to_skip(
    step: Step, context: GitHookContext, skip: Mapping[str, str], stopped: bool
) -> str:
    if stopped:
        return "an earlier step failed"
    if step_name(step.name) in skip:
        return skip[step_name(step.name)]
    return "" if step.applies_to(context) else "no matching files"


def _signature(git: Git, file: str) -> tuple[int, int] | None:
    try:
        status = os.stat(git.root / file)
    except OSError:
        return None
    return status.st_mtime_ns, status.st_size


def _count(files: Sequence[str]) -> str:
    return "1 file" if len(files) == 1 else f"{len(files)} files"


def _short_traceback(error: Exception) -> str:
    """Return an error with only the lines from the hook's own code."""
    here = os.path.dirname(__file__)
    summary = traceback.TracebackException.from_exception(error)
    summary.stack = traceback.StackSummary.from_list(
        [frame for frame in summary.stack if os.path.dirname(frame.filename) != here]
    )
    return "".join(summary.format(chain=False)).strip()


__all__ = ["HookRunner", "RunOptions", "StepOutcome", "exit_code", "as_json", "SKIP_VARIABLE"]
