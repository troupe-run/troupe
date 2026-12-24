"""Every copy of the shared test allowance's reader is the same and reads TROUPE_TEST_ALLOWANCE the
same way (load-bound-flakes-sweep design D1), and so is every copy of the other helpers the runner
harnesses share: the per-line wait's failure (D11) and the in-process runner (N7, N8).

The plugin harnesses are self-contained, so each suite has its own copy. These tests read each
copy's source rather than importing its module, which would bring in the suite."""

import ast
from collections.abc import Callable

import pytest
from conftest import REPO

COPIES = (
    "packages/troupe/tests/core_allowance.py",
    "plugins/runner-anthropic/tests/anthropic_harness.py",
    "plugins/runner-claude-code/tests/claude_harness.py",
    "plugins/runner-mistralrs/tests/mistralrs_harness.py",
    "plugins/runner-ollama/tests/ollama_harness.py",
    "plugins/runner-openai/tests/openai_harness.py",
    "plugins/runner-scripted/tests/scripted_harness.py",
    "scripts/tests/allowance_shared.py",
)
"""Every module with a copy of the reader. A new copy is added here."""

VARIABLE = "TROUPE_TEST_ALLOWANCE"

HARNESSES = (
    "plugins/runner-anthropic/tests/anthropic_harness.py",
    "plugins/runner-claude-code/tests/claude_harness.py",
    "plugins/runner-ollama/tests/ollama_harness.py",
    "plugins/runner-openai/tests/openai_harness.py",
    "plugins/runner-scripted/tests/scripted_harness.py",
)

SHARED = (
    ("NoLineError", HARNESSES),
    ("no_line", HARNESSES),
    (
        "_InProcess",
        (
            "plugins/runner-anthropic/tests/anthropic_harness.py",
            "plugins/runner-ollama/tests/ollama_harness.py",
        ),
    ),
)
"""Each other helper the harnesses share, and the modules with a copy. A new copy is added here."""


def _source(path: str, name: str = "read_allowance") -> str:
    """The source of the module-level function or class ``name`` in ``path``."""
    text = (REPO / path).read_text(encoding="utf-8")
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef) and node.name == name:
            segment = ast.get_source_segment(text, node)
            assert segment is not None
            return segment
    raise AssertionError(f"{path} has no {name}; add it, or take it out of its list of copies")


def _reader(path: str) -> Callable[[], float]:
    """``path``'s copy of the reader, as a function."""
    namespace: dict[str, object] = {}
    exec(compile(_source(path), path, "exec"), namespace)  # noqa: S102 - the repository's own source
    reader = namespace["read_allowance"]
    assert callable(reader)
    return reader


def test_every_copy_of_the_reader_is_the_same() -> None:
    first = _source(COPIES[0])
    differing = [path for path in COPIES[1:] if _source(path) != first]
    assert differing == [], f"these copies differ from {COPIES[0]}'s: {differing}"


@pytest.mark.parametrize(("name", "paths"), SHARED, ids=[name for name, _ in SHARED])
def test_every_copy_of_each_shared_harness_helper_is_the_same(
    name: str, paths: tuple[str, ...]
) -> None:
    first = _source(paths[0], name)
    differing = [path for path in paths[1:] if _source(path, name) != first]
    assert differing == [], f"these copies of {name} differ from {paths[0]}'s: {differing}"


@pytest.mark.parametrize("path", COPIES)
@pytest.mark.parametrize(
    ("value", "seconds"), [(None, 30.0), ("45", 45.0), ("0.5", 0.5), (" 120 ", 120.0)]
)
def test_each_copy_reads_the_allowance_or_falls_back_to_30_when_unset(
    path: str, value: str | None, seconds: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    if value is None:
        monkeypatch.delenv(VARIABLE, raising=False)
    else:
        monkeypatch.setenv(VARIABLE, value)
    assert _reader(path)() == seconds


@pytest.mark.parametrize("path", COPIES)
@pytest.mark.parametrize("value", ["", "abc", "0", "-1", "nan", "inf", "-inf"])
def test_each_copy_refuses_a_value_that_isnt_a_positive_finite_number(
    path: str, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(VARIABLE, value)
    with pytest.raises(ValueError, match=rf"^{VARIABLE} is {value!r}, but it must be a positive"):
        _reader(path)()


def test_each_copy_is_what_its_module_reads_at_import() -> None:
    """Each module calls its reader at module level, so a bad value fails its suite's collection."""
    for path in COPIES:
        tree = ast.parse((REPO / path).read_text(encoding="utf-8"))
        called = [
            node
            for node in tree.body
            if isinstance(node, ast.Assign | ast.AnnAssign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "read_allowance"
        ]
        assert called, f"{path} has a reader but no module-level `... = read_allowance()`"
