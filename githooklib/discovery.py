"""Find the hooks that a project writes in Python."""

from __future__ import annotations

import importlib
import importlib.util
import sys
import traceback
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType

from .exceptions import HookLoadError
from .git_hook import PythonHook, python_hooks_in


def find_hook_files(root: Path, folders: Sequence[str]) -> list[Path]:
    """Return ``*_hook.py`` in the top folder, then the Python files in the hook folders.

    Tests can live beside the hooks they test, so those are left out.
    """
    files = sorted(root.glob("*_hook.py"))
    for folder in folders:
        files += sorted((root / folder).glob("*.py"))
    others = ("__init__.py", "conftest.py")
    return [
        file
        for file in dict.fromkeys(files)
        if file.name not in others and not file.name.startswith("test_")
    ]


def load_python_hooks(root: Path, folders: Sequence[str], package: str = "") -> list[PythonHook]:
    """Load a project's hook files and return the hooks in them, in file order.

    Files from another repository go in a ``package`` of their own, because their names can be
    the same as the project's.
    """
    files = find_hook_files(root, folders)
    if not files:
        return []
    if package:
        holder = ModuleType(package)
        holder.__path__ = [str(root)]
        sys.modules[package] = holder
    with _importing_from(root):
        return [hook for file in files for hook in python_hooks_in(_load(root, file, package))]


@contextmanager
def _importing_from(root: Path) -> Iterator[None]:
    """Let hook files import each other, without leaving compiled files in the project.

    The project's folder goes last afterwards, so a file of its own called ``json.py`` isn't
    taken for Python's.
    """
    folder = str(root)
    write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, folder)
    try:
        yield
    finally:
        sys.dont_write_bytecode = write_bytecode
        sys.path.remove(folder)
        sys.path.append(folder)


def _load(root: Path, file: Path, package: str) -> ModuleType:
    try:
        return _import(root, file, package)
    except (KeyboardInterrupt, GeneratorExit):
        raise
    except BaseException as error:  # a hook file may even call sys.exit() when it is loaded
        raise HookLoadError(_explain(root, file, error)) from error


def _import(root: Path, file: Path, package: str) -> ModuleType:
    parts = file.with_suffix("").relative_to(root).parts if file.is_relative_to(root) else ()
    if parts and not any("." in part for part in parts):
        return importlib.import_module(".".join([package, *parts] if package else parts))
    spec = importlib.util.spec_from_file_location(file.stem, file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _explain(root: Path, file: Path, error: BaseException) -> str:
    shown = file.relative_to(root).as_posix() if file.is_relative_to(root) else str(file)
    if isinstance(error, SyntaxError) and error.lineno:
        line: int | None = error.lineno
    else:
        frames = traceback.extract_tb(error.__traceback__)
        line = next((f.lineno for f in reversed(frames) if Path(f.filename) == file), None)
    place = f" (line {line})" if line else ""
    reason = error.msg if isinstance(error, SyntaxError) else error
    return f"{shown}{place} couldn't be loaded. {type(error).__name__}: {reason}"


__all__ = ["find_hook_files", "load_python_hooks"]
