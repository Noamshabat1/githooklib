"""A configuration does what it says, or says what is wrong with it."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import Repo

from githooklib.config import load_config, parse_config
from githooklib.exceptions import ConfigurationError

# What `githooklib init` wrote in 1.0.2, with its example of a chain switched on.
FROM_1X = """
hook_search_paths:
  - githooks
log_level: INFO
performance:
  caching_enabled: true
  parallel_execution: false
  max_workers: 4
notifications:
  enabled: false
  on_failure: true
  on_success: false
  slack:
    enabled: false
  desktop:
    enabled: false
hooks:
  pre-commit:
    enabled: true
    file_patterns:
      - "*.py"
    chain:
      enabled: true
      chain:
        - name: format
          command: ["python", "-V"]
          continue_on_failure: false
        - name: lint
          hook: large-files
          parallel: true
"""


def _steps(step: object) -> dict[str, object]:
    return {"hooks": {"pre-commit": {"steps": [step]}}}


def test_a_file_from_1x_works_as_it_is(repo: Repo) -> None:
    repo.set_up(FROM_1X)
    repo.write("a.py", "x")
    repo.git("add", ".")
    output = repo.commit()
    assert "format" in output
    assert "lint" in output
    repo.write("a.md", "x")
    repo.git("add", ".")
    assert "format" not in repo.commit()


def test_toml_says_the_same_as_yaml(tmp_path: Path) -> None:
    (tmp_path / ".githooklib.toml").write_text(
        '[[hooks.pre-commit.steps]]\nrun = "ruff check {files}"\nfiles = "*.py"\n', "utf-8"
    )
    from_toml = load_config(tmp_path)
    (tmp_path / ".githooklib.toml").unlink()
    (tmp_path / ".githooklib.yaml").write_text(
        "hooks:\n  pre-commit:\n    steps:\n"
        '      - run: ruff check {files}\n        files: "*.py"\n',
        "utf-8",
    )
    assert load_config(tmp_path) == from_toml


def test_an_empty_file_and_empty_parts(tmp_path: Path) -> None:
    (tmp_path / ".githooklib.yaml").write_text("", "utf-8")
    assert load_config(tmp_path) == parse_config({})
    assert parse_config({"hooks": None, "notifications": None}) == parse_config({})
    assert parse_config({"hooks": {"pre-commit": None}}).hooks["pre-commit"].steps == ()


@pytest.mark.parametrize(
    ("command", "words", "name"),
    [
        ("black {files}", ("black", "{files}"), "black"),
        ("ruff check --fix {files}", ("ruff", "check", "--fix", "{files}"), "ruff check"),
        ("python -m pytest -x", ("python", "-m", "pytest", "-x"), "pytest"),
        ("npx --no-install eslint {files}", ("npx", "--no-install", "eslint", "{files}"), "eslint"),
        ("uv run ruff check", ("uv", "run", "ruff", "check"), "ruff check"),
        ("npx", ("npx",), "npx"),
        ("echo \"two words\" 'one'", ("echo", "two words", "one"), "echo"),
        (r"C:\tools\lint.exe {files}", (r"C:\tools\lint.exe", "{files}"), "lint.exe"),
        ("./scripts/check.sh", ("./scripts/check.sh",), "check.sh"),
        (["eslint", "{files}"], ("eslint", "{files}"), "eslint"),
    ],
)
def test_commands_and_their_names(command: object, words: tuple[str, ...], name: str) -> None:
    step = parse_config(_steps({"run": command})).hooks["pre-commit"].steps[0]
    assert (step.run, step.name) == (words, name)


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (["a"], "The file should hold settings"),
        ({"hook": {}}, "Did you mean 'hooks'?"),
        ({"hooks": {"precommit": {}}}, "Did you mean 'pre-commit'?"),
        ({"hooks": {"pre-commit": {"step": []}}}, "Did you mean 'steps'?"),
        (_steps({"run": "x", "restages": True}), "steps[1].restages isn't a setting"),
        (_steps({"name": "x"}), "either `run` or `use`"),
        (_steps({"run": "x", "use": "y"}), "either `run` or `use`"),
        (_steps({"run": "a && b"}), "`&&` needs a shell"),
        (_steps({"run": "a 'b"}), "No closing quotation"),
        (_steps({"run": "a --in={files}"}), "a space before and after {files}"),
        (_steps({"run": "x", "with": {"a": 1}}), "only goes with `use`"),
        (_steps({"use": "x", "cwd": "web"}), "only goes with `run`"),
        (_steps({"use": "x", "env": {"A": "b"}}), "only goes with `run`"),
        (_steps({"run": "x", "env": {"A": ["b"]}}), "env.A should be text"),
        (_steps({"run": "x", "cwd": "../web"}), "a folder in the repository"),
        (_steps({"run": "x", "restage": True, "parallel": True}), "can't run beside others"),
        (_steps({"run": "x", "cache": True}), "needs {files}"),
        (_steps({"run": "x", "timeout": 0}), "more than 0"),
        (_steps({"run": "x", "timeout": True}), "a whole number or a number, not True"),
        (_steps({"run": "x", "parallel": "yes"}), "true or false, not 'yes'"),
        (_steps({"run": "x", "files": [1]}), "only text"),
        (_steps({"run": "x", "command": "y"}), "means the same as run"),
        ({"hooks": {"pre-commit": {"steps": [1], "chain": {}}}}, "old name for steps"),
        ({"performance": {"max_workers": 0}}, "1 or more"),
        ({"log_level": "LOUD"}, "one of TRACE"),
        ({"notifications": {"slak": {}}}, "Did you mean 'slack'?"),
        ({"notifications": {"slack": {}}}, "needs webhook_url"),
        (
            {"notifications": {"email": {"smtp_server": "a", "email_to": "b", "port": 1}}},
            "email.port",
        ),
    ],
)
def test_mistakes_are_explained(data: object, said: str) -> None:
    with pytest.raises(ConfigurationError) as raised:
        parse_config(data)
    assert said in str(raised.value)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("hooks: [", "isn't valid YAML on line"),
        ("hooks:\n  pre-commit:\n    files: *.py\n", 'such as "*.py" in quotes'),
        ("a: {run: black {files}}\n", "Inside braces"),
        ("hooks: {}\nlog_level: INFO\nhooks: {}\n", "`hooks` is there twice, again on line 3"),
    ],
)
def test_mistakes_in_yaml(tmp_path: Path, text: str, said: str) -> None:
    (tmp_path / ".githooklib.yaml").write_text(text, "utf-8")
    with pytest.raises(ConfigurationError) as raised:
        load_config(tmp_path)
    assert said in str(raised.value)
    assert ".githooklib.yaml: " in str(raised.value)


def test_a_broken_configuration_stops_the_commit(repo: Repo) -> None:
    repo.set_up("hooks:\n  pre-commit:\n    steps:\n      - run: python -V\n")
    repo.config("hoks: {}\n")
    repo.git("add", ".")
    assert "Did you mean 'hooks'?" in repo.commit(fails=True)


def test_two_configuration_files(repo: Repo) -> None:
    repo.config("")
    repo.write(".githooklib.toml", "")
    assert "two configuration files" in repo.tool("list", fails=True)


def test_yaml_can_share_settings(tmp_path: Path) -> None:
    (tmp_path / ".githooklib.yaml").write_text(
        "hooks:\n  pre-commit: &checks\n    steps:\n      - run: a\n  pre-push:\n    <<: *checks\n",
        "utf-8",
    )
    hooks = load_config(tmp_path).hooks
    assert hooks["pre-commit"] == hooks["pre-push"]
