"""The tests gate's command behaves in parallel the way run_gates relies on: no tests selected exits
5, a failing test exits 1 and is named, the slowest tests' durations print either way, and a test
past the stall limit has its stack written from inside its worker (spec: quality-check;
parallel-tests design D1-D3; shorten-slow-tests design D4; windows-ci-hang design D1).

Each run is a real pytest with check.py's own PARALLEL and DURATIONS options, in a directory
pytester writes, with the worker count pinned to 2 through xdist's own variable.

Its tests that stay in their own process are in unit/test_check_parallel_unit.py."""

import os
import re
import sys
import time
from pathlib import Path

import pytest
from allowance_shared import ALLOWANCE

import check

pytest_plugins = ["pytester"]


@pytest.fixture
def suite(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "2")
    pytester.makeini("[pytest]\nmarkers =\n    docs: reads the docs\n")
    pytester.makepyfile(
        test_some="def test_passes():\n    pass\n\n\ndef test_fails():\n    assert 1 == 2\n\n\n"
        "def test_also_passes():\n    pass\n"
    )
    return pytester


def gate_command(*args: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        *check.PARALLEL,
        *check.DURATIONS,
        *args,
    ]


def test_a_parallel_run_that_selects_no_tests_exits_no_tests_ran(suite: pytest.Pytester) -> None:
    result = suite.run(*gate_command("-m", "docs"))

    result.stdout.fnmatch_lines(["created: 2/2 workers"])
    assert result.ret == check.NO_TESTS_RAN


def test_a_parallel_run_with_a_failing_test_exits_1_and_names_it(suite: pytest.Pytester) -> None:
    result = suite.run(*gate_command("-rf"))

    result.stdout.fnmatch_lines(["created: 2/2 workers"])
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["FAILED test_some.py::test_fails - assert 1 == 2"])
    result.assert_outcomes(passed=2, failed=1)


def test_a_scoped_check_whose_parallel_tests_gate_selects_nothing_passes_and_says_so(
    suite: pytest.Pytester, capfd: pytest.CaptureFixture[str]
) -> None:
    code = check.run_gates([("tests", gate_command("-m", "docs"))], suite.path, ("docs",))

    output = capfd.readouterr().out
    assert code == 0, output
    assert "created: 2/2 workers" in output
    assert "no test is tagged `docs`, so there was nothing to test" in output


def test_a_parallel_tests_gate_with_a_failing_test_stops_the_check_naming_the_gate(
    suite: pytest.Pytester, capfd: pytest.CaptureFixture[str]
) -> None:
    code = check.run_gates([("tests", gate_command()), ("after", gate_command())], suite.path)

    output = capfd.readouterr().out
    assert code == pytest.ExitCode.TESTS_FAILED
    assert "check: tests failed (exit 1)" in output
    assert "==> after" not in output


def test_a_worker_count_the_environment_names_is_used_even_above_the_cpus(
    suite: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A CI leg whose tests mostly wait sets more workers than its runner has CPUs (spec:
    # quality-check, "A worker count the environment names"; #587).
    count = (os.process_cpu_count() or 1) + 1
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", str(count))
    result = suite.run(*gate_command())

    result.stdout.fnmatch_lines([f"created: {count}/{count} workers"])
    result.assert_outcomes(passed=2, failed=1)


def test_a_parallel_run_that_passes_prints_the_slowest_durations_across_the_workers(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "2")
    pytester.makepyfile(
        test_slow="import time\n\n\ndef test_slowest():\n    time.sleep(0.3)\n\n\n"
        "def test_quick():\n    pass\n"
    )
    result = pytester.run(*gate_command())

    assert result.ret == pytest.ExitCode.OK
    result.stdout.fnmatch_lines(["created: 2/2 workers", "*slowest 25 durations*"])
    # The duration is read, not matched: load can stretch the sleep, never shorten it
    # (load-bound-flakes-sweep D10).
    slowest = [
        float(found[1])
        for line in result.outlines
        if (found := re.match(r"\s*(\d+\.\d+)s call +\S*test_slow\.py::test_slowest\b", line))
    ]
    assert slowest, result.outlines
    assert slowest[0] >= 0.3, result.outlines


def test_a_parallel_run_with_a_failing_test_still_prints_the_slowest_durations(
    suite: pytest.Pytester,
) -> None:
    result = suite.run(*gate_command())

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["*slowest 25 durations*"])
    result.stdout.fnmatch_lines(["FAILED test_some.py::test_fails*"])


STALL_LIMIT = 1
"""The stall limit these tests give pytest, in seconds: short, so a test can pass it quickly."""

SLEEP_LINE = 5
"""The line of the stuck test's sleep in the file _stall_suite writes. A dump that names it was
taken while the test was still sleeping, not after the test had finished."""


def _stall_suite(pytester: pytest.Pytester, sleep: float) -> Path:
    """Write the suite, whose conftest records how long each test's run took (the span the stall
    limit times) to the file returned, one line per test, from whichever worker ran it."""
    pytester.makeini(f"[pytest]\nfaulthandler_timeout = {STALL_LIMIT}\n")
    pytester.makepyfile(
        test_stall=f"import time\n\n\ndef test_stuck_here():\n    time.sleep({sleep})\n\n\n"
        "def test_quick():\n    pass\n"
    )
    took = pytester.path / "took.txt"
    pytester.makeconftest(
        "import time\n\nimport pytest\n\n\n"
        "@pytest.hookimpl(wrapper=True)\n"
        "def pytest_runtest_protocol(item, nextitem):\n"
        "    started = time.monotonic()\n"
        "    try:\n"
        "        return (yield)\n"
        "    finally:\n"
        f"        with open({str(took)!r}, 'a') as took:\n"
        "            took.write(f'{time.monotonic() - started}\\n')\n"
    )
    return took


def test_a_test_past_the_stall_limit_in_a_parallel_run_has_its_stack_in_the_output(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "2")
    _stall_suite(pytester, sleep=STALL_LIMIT + 1.5)
    result = pytester.run(*gate_command())

    output = "\n".join([*result.outlines, *result.errlines])
    assert result.ret == pytest.ExitCode.OK, output
    assert f"Timeout (0:00:0{STALL_LIMIT})!" in output, output
    assert any(
        "test_stall.py" in line and f"line {SLEEP_LINE} in test_stuck_here" in line
        for line in output.splitlines()
    ), output
    result.assert_outcomes(passed=2)


def test_a_parallel_run_with_no_test_past_the_stall_limit_dumps_no_stack(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "2")
    took = _stall_suite(pytester, sleep=0)
    # Load can make even a test that does nothing take past the limit, and then a dump is right.
    # Such a run says nothing, so it's run again, for up to the allowance; a run whose every test
    # took under half the limit decides, and fails at once if it dumped (load-bound-flakes-sweep
    # R19, D10).
    deadline = time.monotonic() + ALLOWANCE
    while True:
        took.unlink(missing_ok=True)
        result = pytester.run(*gate_command())
        output = "\n".join([*result.outlines, *result.errlines])
        assert result.ret == pytest.ExitCode.OK, output
        durations = [float(line) for line in took.read_text().split()]
        assert len(durations) == 2, durations
        if max(durations) < STALL_LIMIT / 2:
            break
        assert time.monotonic() < deadline, (
            f"every run within {ALLOWANCE:g}s had a test take {STALL_LIMIT / 2:g}s or more: "
            f"{durations}"
        )
    assert "Timeout (" not in output, (durations, output)
