"""The timing plugin in real pytest runs, each in a child process, in one process and with two
xdist workers (spec: quality-check; rerun-timing-flakes design D1, D2)."""

import textwrap
from pathlib import Path

import pytest

import timing_pytest

pytest_plugins = ["pytester"]

SCRIPTS = Path(timing_pytest.__file__).resolve().parent
WORKERS = pytest.mark.parametrize("workers", [(), ("-n", "2")], ids=["one process", "two workers"])


@pytest.fixture(name="suite")
def suite_fixture(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    """A project with one suite, run with the timing plugin and no other of troupe's."""
    monkeypatch.setenv("PYTHONPATH", str(SCRIPTS))
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    pytester.makeini(
        "[pytest]\ntestpaths = suite\n"
        "addopts = -p timing_pytest -p no:cacheprovider --strict-markers\n"
    )
    pytester.mkdir("suite")
    return pytester


def write(suite: pytest.Pytester, name: str, source: str) -> None:
    suite.path.joinpath("suite", name).write_text(textwrap.dedent(source), encoding="utf-8")


def run(suite: pytest.Pytester, *args: str) -> tuple[pytest.RunResult, timing_pytest.Report]:
    path = suite.path / "report.json"
    result = suite.runpytest_subprocess(timing_pytest.OPTION, str(path), *args)
    return result, timing_pytest.read_report(path)


MIXED = """
import pytest


@pytest.mark.timing_sensitive(issue=830)
def test_late():
    assert 0.4 < 0.3, "Ollama sent nothing for 0.3s"


@pytest.mark.timing_sensitive
def test_slow():
    assert False


def test_plain():
    assert 1 == 2


def test_fine():
    pass
"""


@WORKERS
def test_each_failure_is_reported_with_whether_its_test_is_marked_and_its_issue(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    write(suite, "test_a.py", MIXED)

    result, report = run(suite, *workers)

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert report.exitstatus == 1
    assert report.unattributed == ()
    found = {failure.test: failure for failure in report.failures}
    assert set(found) == {
        "suite/test_a.py::test_late",
        "suite/test_a.py::test_slow",
        "suite/test_a.py::test_plain",
    }
    late = found["suite/test_a.py::test_late"]
    assert (late.phase, late.marked, late.issue) == ("call", True, 830)
    assert "Ollama sent nothing for 0.3s" in late.failure
    assert len(late.failure.splitlines()) <= timing_pytest.FAILURE_LINES
    assert (
        found["suite/test_a.py::test_slow"].marked,
        found["suite/test_a.py::test_slow"].issue,
    ) == (
        True,
        None,
    )
    assert found["suite/test_a.py::test_plain"].marked is False


@WORKERS
def test_a_marked_tests_setup_error_is_reported_as_marked(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    write(
        suite,
        "test_a.py",
        """
        import pytest

        pytestmark = pytest.mark.timing_sensitive(issue=7)


        @pytest.fixture
        def watcher():
            raise TimeoutError("no event within 0.25s")


        def test_hears(watcher):
            pass
        """,
    )

    _, report = run(suite, *workers)

    assert [(f.test, f.phase, f.marked, f.issue) for f in report.failures] == [
        ("suite/test_a.py::test_hears", "setup", True, 7)
    ]
    assert "no event within 0.25s" in report.failures[0].failure


@WORKERS
def test_a_collection_error_is_reported_as_unattributed(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    write(suite, "test_a.py", "import no_such_module\n")
    write(suite, "test_b.py", "def test_fine():\n    pass\n")

    result, report = run(suite, *workers)

    assert result.ret != pytest.ExitCode.OK
    assert report.exitstatus == result.ret
    assert report.unattributed == ("suite/test_a.py",)
    assert report.failures == ()


@WORKERS
def test_a_passing_run_reports_no_failures(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    write(suite, "test_a.py", "def test_fine():\n    pass\n")

    result, report = run(suite, *workers)

    assert result.ret == pytest.ExitCode.OK
    assert report == timing_pytest.Report(0, (), ())


@WORKERS
def test_a_malformed_marker_fails_its_modules_collection_naming_it(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    write(
        suite,
        "test_a.py",
        """
        import pytest


        def test_first():
            pass


        @pytest.mark.timing_sensitive(issue="830")
        def test_late():
            pass
        """,
    )

    result, report = run(suite, *workers)

    assert result.ret != pytest.ExitCode.OK
    assert "suite/test_a.py::test_late: timing_sensitive's issue='830'" in result.stdout.str()
    assert report.unattributed == ("suite/test_a.py",)
    assert "passed" not in result.stdout.lines[-1]


def test_without_the_option_nothing_is_written(suite: pytest.Pytester) -> None:
    write(suite, "test_a.py", MIXED)

    result = suite.runpytest_subprocess()

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert not list(suite.path.glob("*.json"))


def test_the_marker_is_registered_for_strict_markers(suite: pytest.Pytester) -> None:
    result = suite.runpytest_subprocess("--markers")

    assert any(line.startswith("@pytest.mark.timing_sensitive") for line in result.outlines)
