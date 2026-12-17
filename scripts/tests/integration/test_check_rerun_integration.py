"""check.py's tests gate re-runs a failed timing-sensitive test once in real pytest runs, records a
flake in a real repository's git directory, and refuses everything else at once (spec:
quality-check; rerun-timing-flakes design D3-D5).

The re-run's pure parts are in unit/test_check_rerun.py."""

import json
import subprocess
import sys
import textwrap
from datetime import UTC, datetime
from pathlib import Path

import pytest

import check
import timing_pytest
import timing_reruns

SCRIPTS = Path(timing_pytest.__file__).resolve().parent
ROOT = SCRIPTS.parent

FLAKY = """
import pytest
from pathlib import Path

RUNS = Path(__file__).parent / "runs"


def ran(name):
    RUNS.mkdir(exist_ok=True)
    count = len(list(RUNS.glob(name + "-*"))) + 1
    (RUNS / f"{name}-{count}").touch()
    return count


@pytest.mark.timing_sensitive(issue=830)
def test_once():
    assert ran("once") > 1, "Ollama sent nothing for 0.3s"


@pytest.mark.timing_sensitive
def test_always():
    ran("always")
    assert False, "no event within 0.25s"


def test_plain():
    ran("plain")
    assert False


def test_fine():
    ran("fine")
"""


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)
    return result.stdout.strip()


@pytest.fixture(name="project")
def project_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A committed repository whose tests run with the timing plugin and no other of troupe's."""
    monkeypatch.setenv("PYTHONPATH", str(SCRIPTS))
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    root = tmp_path / "project"
    (root / "suite").mkdir(parents=True)
    (root / "tox.ini").write_text(
        "[pytest]\ntestpaths = suite\naddopts = -p timing_pytest -p no:cacheprovider\n",
        encoding="utf-8",
    )
    (root / "suite" / "test_a.py").write_text(textwrap.dedent(FLAKY), encoding="utf-8")
    (root / ".gitignore").write_text("runs/\n.hypothesis/\n__pycache__/\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "work")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "Test")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "add", ".")
    git(root, "commit", "-q", "--no-verify", "-m", "start")
    return root


def the_gate(project: Path, selection: str, report: Path | None) -> list[tuple[str, list[str]]]:
    """The tests gate as check.py builds it, on two workers, over one selection of the suite."""
    command = [check.tool("pytest"), "-n", "2", *check.report_options(report)]
    return [("tests", [*command, f"suite/test_a.py::{selection}"])]


def runs(project: Path, name: str) -> int:
    return len(list((project / "suite" / "runs").glob(f"{name}-*")))


def record(project: Path) -> list[timing_reruns.Entry]:
    return timing_reruns.read(timing_reruns.record_path(project))


def test_a_marked_test_that_fails_once_passes_the_gate_and_is_recorded(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = check.timing_report(tmp_path)

    code = check.run_gates(the_gate(project, "test_once", report), project, ("docs",), None, report)

    assert code == 0
    assert runs(project, "once") == 2
    [entry] = record(project)
    assert (entry.test, entry.issue, entry.branch, entry.scopes) == (
        "suite/test_a.py::test_once",
        830,
        "work",
        ("docs",),
    )
    assert entry.commit == git(project, "rev-parse", "HEAD")
    assert "Ollama sent nothing for 0.3s" in entry.failure
    out = capsys.readouterr().out
    assert "re-running only them, once: suite/test_a.py::test_once" in out
    assert f"recorded in {timing_reruns.record_path(project)}" in out
    assert check.UNCHECKED_CODES not in out  # a scoped run makes no catalogued-codes check
    assert "check: all gates passed" in out
    assert git(project, "status", "--porcelain") == ""


def test_a_flake_in_a_full_check_says_the_catalogued_codes_went_unchecked(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = check.timing_report(tmp_path)

    code = check.run_gates(
        the_gate(project, "test_once", report), project, report=report, full=True
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "a timing flake: recorded in" in out
    assert check.UNCHECKED_CODES in out
    assert "check: all gates passed" in out


def test_a_flake_that_fails_twice_in_a_full_check_says_nothing_of_the_codes(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = check.timing_report(tmp_path)

    code = check.run_gates(
        the_gate(project, "test_always", report), project, report=report, full=True
    )

    assert code == 1
    assert check.UNCHECKED_CODES not in capsys.readouterr().out


def test_a_marked_test_that_fails_twice_refuses_naming_it_and_how_to_file_it(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = check.timing_report(tmp_path)

    code = check.run_gates(the_gate(project, "test_always", report), project, report=report)

    assert code == 1
    assert runs(project, "always") == 2
    out = capsys.readouterr().out
    assert "check: suite/test_a.py::test_always failed twice" in out
    assert '--title "Flaky: suite/test_a.py::test_always"' in out
    assert "check: tests failed (exit 1)" in out
    assert record(project) == []


def test_an_unmarked_failure_refuses_at_once_re_running_nothing(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = check.timing_report(tmp_path)
    gate = the_gate(project, "test_plain", report)
    gate[0][1].append("suite/test_a.py::test_once")

    code = check.run_gates(gate, project, report=report)

    assert code == 1
    assert (runs(project, "plain"), runs(project, "once")) == (1, 1)
    out = capsys.readouterr().out
    assert "check: nothing re-run: suite/test_a.py::test_plain isn't marked timing_sensitive" in out
    assert record(project) == []


def test_on_github_actions_a_marked_failure_refuses_at_once_and_nothing_is_recorded(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    report = check.timing_report(tmp_path)

    code = check.run_gates(the_gate(project, "test_once", report), project, report=report)

    assert report is None
    assert code == 1
    assert runs(project, "once") == 1
    assert record(project) == []
    assert list(tmp_path.glob("*.json")) == []


def test_a_re_run_that_cant_be_recorded_fails_the_gate_naming_the_file(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = timing_reruns.record_path(project)
    path.parent.write_text("in the way", encoding="utf-8")
    report = check.timing_report(tmp_path)

    code = check.run_gates(the_gate(project, "test_once", report), project, report=report)

    assert code == 1
    assert runs(project, "once") == 2
    out = capsys.readouterr().out
    assert "re-run of suite/test_a.py::test_once passed, but couldn't be recorded" in out
    assert str(path) in out


def test_two_worktrees_of_one_clone_record_in_the_same_file(project: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    git(project, "worktree", "add", "-q", "-b", "elsewhere", str(other))
    failure = timing_pytest.Failure("suite/test_a.py::test_once", "call", True, 830, "late")
    rerun = check.Rerun((failure,))
    now = datetime.now(UTC)

    first = check.record(project, rerun, (), now)
    second = check.record(other, rerun, (), now)

    assert first == second == timing_reruns.record_path(other)
    lines = first.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["branch"] for line in lines] == ["work", "elsewhere"]
    assert [json.loads(line)["worktree"] for line in lines] == [str(project), str(other)]


def test_a_re_run_of_one_test_isnt_a_full_run_so_doesnt_check_the_catalogued_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """protocol_guard checks every catalogued code was raised only on a full run; a re-run of a
    few node ids must not fail on codes its tests were never meant to raise (task 1.2)."""
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    test = "scripts/tests/unit/test_shard_pytest.py::test_a_shard_is_read_as_its_index_and_count"
    report = tmp_path / "again.json"

    result = subprocess.run(
        check.rerun_command((test,), report), cwd=ROOT, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stdout[-2000:]
    assert "unexercised" not in result.stdout
    assert timing_pytest.read_report(report) == timing_pytest.Report(0, (), ())


def test_nothing_is_re_run_on_a_failure_that_isnt_the_tests_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def rerun(*args: object) -> int:
        raise AssertionError("re-ran after a gate that isn't the tests")

    monkeypatch.setattr(check, "rerun_flakes", rerun)
    steps = [("ruff lint", [sys.executable, "-c", "raise SystemExit(1)"])]

    assert check.run_gates(steps, tmp_path, report=tmp_path / "r.json") == 1


def test_a_failing_tests_gate_hands_its_code_and_report_to_the_re_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[object, ...]] = []

    def rerun(
        code: int, report: Path, cwd: Path, scopes: tuple[str, ...] = (), full: bool = False
    ) -> int:
        calls.append((code, report, cwd, scopes, full))
        return 0

    monkeypatch.setattr(check, "rerun_flakes", rerun)
    steps = [("tests", [sys.executable, "-c", "raise SystemExit(1)"])]

    assert check.run_gates(steps, tmp_path, ("docs",), report=tmp_path / "r.json") == 0
    assert check.run_gates(steps, tmp_path, report=tmp_path / "r.json", full=True) == 0
    assert calls == [
        (1, tmp_path / "r.json", tmp_path, ("docs",), False),
        (1, tmp_path / "r.json", tmp_path, (), True),
    ]


def test_without_a_report_a_failing_tests_gate_fails_at_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def rerun(*args: object) -> int:
        raise AssertionError("re-ran without a report")

    monkeypatch.setattr(check, "rerun_flakes", rerun)
    steps = [("tests", [sys.executable, "-c", "raise SystemExit(1)"])]

    assert check.run_gates(steps, tmp_path) == 1


def test_the_command_prints_a_repositorys_record_grouped_by_test(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    failure = timing_pytest.Failure("suite/test_a.py::test_once", "call", True, 830, "late")
    now = datetime.now(UTC)
    check.record(project, check.Rerun((failure,)), (), now)
    check.record(project, check.Rerun((failure,)), (), now)

    assert timing_reruns.main(["--since", "1"], root=project, now=now) == 0

    out = capsys.readouterr().out
    assert out.startswith("2 timing-sensitive re-runs of 1 test in the last 1 day, recorded in ")
    assert "   2  suite/test_a.py::test_once" in out


def test_the_command_outside_a_repository_fails_saying_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    assert timing_reruns.main([], root=tmp_path) == 1

    assert capsys.readouterr().err.startswith("timing_reruns: `git rev-parse --git-common-dir`")


def test_a_re_run_that_fails_without_a_failing_test_says_so(
    project: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A re-run that selects nothing (exit 5) fails the gate, and says the first failures stand."""
    real = check.rerun_command
    monkeypatch.setattr(
        check, "rerun_command", lambda tests, report: real(("suite/test_a.py::nothing",), report)
    )
    report = check.timing_report(tmp_path)

    code = check.run_gates(the_gate(project, "test_once", report), project, report=report)

    assert code != 0
    out = capsys.readouterr().out
    assert "re-run of suite/test_a.py::test_once failed (exit " in out
    assert "without a failing test, so the first failures stand" in out
    assert record(project) == []
