"""No module may reference a name that is never defined.

A misspelt or forgotten name is invisible until the one code path that uses it runs (and then it is a NameError for the customer, e.g. a depreciation run that only breaks
once an asset has been impaired). Python itself only finds it at run time; this finds it for every shipped source file, so it is caught in the release gate instead.
"""
import ast
from pathlib import Path

import pytest

pyflakes_checker = pytest.importorskip("pyflakes.checker")
pyflakes_messages = pytest.importorskip("pyflakes.messages")

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("velora", "velora_notify", "velora_search", "apps")
SKIP_PARTS = {"node_modules", "build", "dist", "__pycache__", "tests", "fixtures", "mobile", ".venv", "venv"}


def _python_files():
    for top in SOURCES:
        for path in sorted((ROOT / top).rglob("*.py")):
            relative = path.relative_to(ROOT)
            if not SKIP_PARTS.intersection(relative.parts):
                yield path


def test_every_name_used_in_shipped_source_is_defined():
    problems = []
    for path in _python_files():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        except SyntaxError as exc:  # a syntax error is its own, louder failure
            problems.append(f"{path.relative_to(ROOT)}: syntax error: {exc}")
            continue
        for message in pyflakes_checker.Checker(tree, filename=str(path)).messages:
            if isinstance(message, pyflakes_messages.UndefinedName):
                problems.append(f"{path.relative_to(ROOT)}:{message.lineno}: undefined name {message.message_args[0]!r}")
    assert not problems, "undefined names:\n" + "\n".join(problems[:40])
