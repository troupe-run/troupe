"""check.py takes ruff's exclusions of delivered Python from the delivery manifest on every run, so
a newly delivered file needs no edit in troupe (spec: python-support; delivered-file-lists design
D1, D4)."""

import json
import shutil
from pathlib import Path

import pytest
from conftest import REPO

import check

LINTERS = ("ruff lint", "ruff format")
FRESH = "scripts/fresh.py"
"""A file infrastructure might deliver next."""


def manifest(root: Path) -> list[str]:
    """The manifest's files, read here rather than through check.py."""
    files = json.loads((root / check.DELIVERY).read_text(encoding="utf-8"))["files"]
    return [str(name) for name in files]


def excluded(steps: list[tuple[str, list[str]]], label: str) -> list[str]:
    """The paths a ruff gate passes to --extend-exclude, in order."""
    command = dict(steps)[label]
    return [command[at + 1] for at, arg in enumerate(command) if arg == "--extend-exclude"]


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A repository holding only a copy of the real manifest."""
    (tmp_path / check.DELIVERY).parent.mkdir(parents=True)
    shutil.copy(REPO / check.DELIVERY, tmp_path / check.DELIVERY)
    return tmp_path


def write(root: Path, text: str) -> None:
    (root / check.DELIVERY).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("label", LINTERS)
def test_each_ruff_gate_excludes_exactly_the_delivered_python(label: str) -> None:
    python = [name for name in manifest(REPO) if name.endswith(".py")]
    assert python, f"{check.DELIVERY} lists no Python file, so this test checks nothing"
    assert excluded(check.gates(), label) == python


@pytest.mark.parametrize("label", LINTERS)
def test_a_newly_delivered_file_is_excluded_with_no_other_edit(copy: Path, label: str) -> None:
    data = json.loads((copy / check.DELIVERY).read_text(encoding="utf-8"))
    data["files"].append(FRESH)
    write(copy, json.dumps(data))
    assert FRESH in excluded(check.gates(root=copy), label)


def test_delivered_files_that_arent_python_are_linted_as_usual(copy: Path) -> None:
    write(copy, json.dumps({"files": [".githooks/pre-commit", FRESH, "scripts/mutation.json"]}))
    assert check.delivered_python(copy) == [FRESH]


def test_the_exclusions_come_before_the_path_ruff_walks() -> None:
    for label in LINTERS:
        command = dict(check.gates())[label]
        assert command[-1] == "."
        assert command.index("--extend-exclude") < len(command) - 1


def test_no_manifest_means_nothing_is_delivered(tmp_path: Path) -> None:
    assert check.delivered_python(tmp_path) == []
    assert excluded(check.gates(root=tmp_path), "ruff lint") == []


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("{not json", "isn't valid JSON"),
        (json.dumps({"files": "scripts/guard.py"}), "`files` is a list of paths"),
        (json.dumps({"files": ["scripts/guard.py", 3]}), "`files` is a list of paths"),
        (json.dumps(["scripts/guard.py"]), "`files` is a list of paths"),
    ],
    ids=["not-json", "files-a-string", "files-not-all-paths", "not-an-object"],
)
def test_an_unreadable_manifest_stops_the_check_naming_it(copy: Path, text: str, says: str) -> None:
    write(copy, text)
    with pytest.raises(SystemExit) as stopped:
        check.gates(root=copy)
    message = str(stopped.value.code)
    assert message.startswith(f"check: {check.DELIVERY}")
    assert says in message
    assert "fix it there, never by hand" in message


def test_a_manifest_that_isnt_text_stops_the_check_naming_it(copy: Path) -> None:
    (copy / check.DELIVERY).write_bytes(b"\xff\xfe\x00")
    with pytest.raises(SystemExit) as stopped:
        check.gates(root=copy)
    assert str(stopped.value.code).startswith(f"check: couldn't read {check.DELIVERY}")


# --- check.py --delivery (spec: python-support; delivered-file-lists design D5) ---------------


def test_delivery_runs_lint_format_mypy_on_scripts_and_the_scripts_scopes_tests() -> None:
    steps = check.delivery_gates()
    assert labels(steps) == ["ruff lint", "ruff format", "mypy --strict scripts", "tests"]
    assert dict(steps)["ruff lint"] == dict(check.gates())["ruff lint"]
    assert dict(steps)["ruff format"] == dict(check.gates())["ruff format"]
    assert dict(steps)["mypy --strict scripts"][1:] == ["scripts"]
    tests = dict(steps)["tests"]
    assert tests[1:] == [*check.PARALLEL, *check.DURATIONS, "-m", check.DELIVERY_SCOPE]


def test_delivery_runs_nothing_that_measures_against_a_base_or_needs_ci() -> None:
    args = [arg for _, command in check.delivery_gates() for arg in command]
    assert check.QUALITY_GATES not in args  # complexity, size, coverage and the audit
    assert "--base" not in args
    assert not [arg for arg in args if arg.startswith("--cov")]
    assert not [arg for arg in args if Path(arg).name == "lint-imports"]


def labels(steps: list[tuple[str, list[str]]]) -> list[str]:
    return [label for label, _ in steps]


@pytest.fixture
def ran(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[list[tuple[str, list[str]]], tuple[str, ...]]]:
    """What main hands run_gates, and a refusal if it turns the hooks on."""
    calls: list[tuple[list[tuple[str, list[str]]], tuple[str, ...]]] = []

    def run_gates(
        steps: list[tuple[str, list[str]]],
        cwd: Path,
        scopes: tuple[str, ...] = (),
        report: Path | None = None,
        full: bool = False,
    ) -> int:
        calls.append((steps, scopes))
        fulls.append(full)
        reports.append(report)
        return 0

    def activate(root: Path) -> str | None:
        raise AssertionError("--delivery turned the git hooks on")

    monkeypatch.setattr(check, "run_gates", run_gates)
    monkeypatch.setattr(check, "activate_git_hooks", activate)
    return calls


reports: list[Path | None] = []
"""The failure report main hands each run_gates call, beside the steps `ran` records."""

fulls: list[bool] = []
"""Whether main told each run_gates call its tests gate is a full run: never for a delivery,
whose tests are one scope's."""


def test_delivery_runs_its_gates_unscoped_and_leaves_the_hooks_alone(
    ran: list[tuple[list[tuple[str, list[str]]], tuple[str, ...]]],
) -> None:
    reports.clear()
    fulls.clear()
    assert check.main(["--delivery"]) == 0
    [report] = reports
    assert ran == [(check.delivery_gates(report=report), ())]
    assert fulls == [False]


@pytest.mark.parametrize(
    ("argv", "flag"),
    [
        (["--delivery", "--scope", "docs"], "--scope"),
        (["--delivery", "--base", "abc123"], "--base"),
    ],
)
def test_delivery_with_a_scope_or_base_is_refused_naming_both(
    ran: list[tuple[list[tuple[str, list[str]]], tuple[str, ...]]], argv: list[str], flag: str
) -> None:
    with pytest.raises(SystemExit) as refused:
        check.main(argv)
    message = str(refused.value.code)
    assert "--delivery" in message
    assert flag in message
    assert ran == []


def test_delivery_stops_when_check_paths_no_longer_declares_its_scope(
    tmp_path: Path, ran: list[tuple[list[tuple[str, list[str]]], tuple[str, ...]]]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        check.main(["--delivery"], root=tmp_path)
    assert f"`{check.DELIVERY_SCOPE}`" in str(stopped.value.code)
    assert ran == []
