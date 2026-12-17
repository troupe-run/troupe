"""check.py's re-run of a failed timing-sensitive test: when it re-runs, how, what it says when a
test fails twice, the record's lines, and that CI's gates are unchanged (spec: quality-check;
rerun-timing-flakes design D3-D5). The re-run in real check runs is in
integration/test_check_rerun_integration.py."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

import check
import shard_pytest
import timing_pytest
import timing_reruns

LATE = timing_pytest.Failure("suite/test_a.py::test_late", "call", True, 830, "late\nby 0.1s")
SLOW = timing_pytest.Failure("suite/test_a.py::test_slow", "teardown", True, None, "slow")
PLAIN = timing_pytest.Failure("suite/test_a.py::test_plain", "call", False, None, "1 != 2")


def report(*failures: timing_pytest.Failure, exitstatus: int = 1) -> timing_pytest.Report:
    return timing_pytest.Report(exitstatus, failures, ())


def test_failures_all_in_marked_tests_re_run_each_test_once_in_order() -> None:
    again = timing_pytest.Failure(LATE.test, "teardown", True, 830, "again")
    decision = check.rerun_decision(1, report(LATE, SLOW, again))

    assert decision == check.Rerun((LATE, SLOW))
    assert isinstance(decision, check.Rerun)
    assert decision.tests == (LATE.test, SLOW.test)


@pytest.mark.parametrize(
    "failures", [(PLAIN,), (LATE, PLAIN), (PLAIN, SLOW)], ids=["alone", "after", "before"]
)
def test_an_unmarked_failure_re_runs_nothing_naming_it(
    failures: tuple[timing_pytest.Failure, ...],
) -> None:
    decision = check.rerun_decision(1, report(*failures))

    assert decision == check.NoRerun(f"{PLAIN.test} isn't marked timing_sensitive")


def test_several_unmarked_failures_are_each_named_once() -> None:
    other = timing_pytest.Failure("suite/test_b.py::test_x", "call", False, None, "x")
    decision = check.rerun_decision(1, report(other, PLAIN, PLAIN))

    assert decision == check.NoRerun(f"{PLAIN.test}, {other.test} aren't marked timing_sensitive")


def test_a_collection_error_re_runs_nothing_even_beside_marked_failures() -> None:
    decision = check.rerun_decision(1, timing_pytest.Report(1, (LATE,), ("suite/test_b.py",)))

    assert decision == check.NoRerun("suite/test_b.py failed to collect")


@pytest.mark.parametrize("code", [2, 3, 4, 5, -9, 137])
def test_an_exit_other_than_failing_tests_re_runs_nothing(code: int) -> None:
    decision = check.rerun_decision(code, report(LATE))

    assert decision == check.NoRerun(f"pytest exited {code}, not with failing tests")


def test_a_report_whose_exit_differs_re_runs_nothing() -> None:
    decision = check.rerun_decision(1, report(LATE, exitstatus=2))

    assert decision == check.NoRerun("its failure report says pytest exited 2")


def test_a_failure_with_no_failing_test_re_runs_nothing() -> None:
    decision = check.rerun_decision(1, report())

    assert decision == check.NoRerun("pytest failed with no failing test to re-run")


def test_a_report_that_cant_be_read_re_runs_nothing_saying_why() -> None:
    decision = check.rerun_decision(1, "r.json couldn't be read: gone")

    assert decision == check.NoRerun(
        "its failure report can't be read: r.json couldn't be read: gone"
    )


def test_the_re_run_is_only_those_tests_in_one_process_with_its_own_report() -> None:
    command = check.rerun_command((LATE.test, SLOW.test), Path("/r/again.json"))

    assert command[0] == check.tool("pytest")
    assert command[1:] == [
        "-n",
        "0",
        timing_pytest.OPTION,
        str(Path("/r/again.json")),
        LATE.test,
        SLOW.test,
    ]


def test_a_test_that_fails_twice_with_an_issue_is_named_with_it() -> None:
    message = check.failed_twice(LATE)

    assert message.startswith(f"check: {LATE.test} failed twice")
    assert "#830" in message
    assert "https://github.com/troupe-run/troupe/issues/830" in message
    assert "gh issue create" not in message


def test_a_test_that_fails_twice_without_an_issue_says_how_to_file_one() -> None:
    message = check.failed_twice(SLOW)

    assert message.startswith(f"check: {SLOW.test} failed twice")
    assert (
        'gh issue create -R troupe-run/troupe --project "troupe roadmap" '
        f'--title "Flaky: {SLOW.test}"'
    ) in message
    assert "timing_sensitive(issue=<n>)" in message


def test_a_passing_re_run_records_a_line_per_test_in_utc() -> None:
    now = datetime(2026, 12, 17, 21, 5, 9, 123, tzinfo=timezone(timedelta(hours=10)))

    lines = check.entries(check.Rerun((LATE, SLOW)), ("troupe_unit",), ("main", "abc", "/w/t"), now)

    assert lines == [
        timing_reruns.Entry(
            "2026-12-17T11:05:09+00:00",
            "main",
            "abc",
            "/w/t",
            LATE.test,
            830,
            "late\nby 0.1s",
            ("troupe_unit",),
        ),
        timing_reruns.Entry(
            "2026-12-17T11:05:09+00:00",
            "main",
            "abc",
            "/w/t",
            SLOW.test,
            None,
            "slow",
            ("troupe_unit",),
        ),
    ]


def test_off_github_actions_the_report_goes_in_the_checks_folder() -> None:
    assert check.timing_report(Path("/f"), {}) == Path("/f") / "timing-report.json"
    assert check.timing_report(Path("/f"), {"GITHUB_ACTIONS": "false"}) == (
        Path("/f") / "timing-report.json"
    )


def test_on_github_actions_there_is_no_report() -> None:
    assert check.timing_report(Path("/f"), {"GITHUB_ACTIONS": "true"}) is None


SHARD = shard_pytest.Shard(1, 2)


@pytest.mark.parametrize(
    "steps",
    [
        lambda report: check.gates(report=report),
        lambda report: check.gates(("docs",), report=report),
        lambda report: check.gates(shard=SHARD, report=report),
        lambda report: check.gates(leg=True, report=report),
        lambda report: check.delivery_gates(report=report),
    ],
    ids=["full", "scoped", "sharded", "leg", "delivery"],
)
def test_on_github_actions_every_gate_is_what_it_was(steps: object) -> None:
    """On CI, main hands the gates no report, and without one they're exactly as before the
    re-run existed; with one, only the tests gate gains the report option."""
    assert callable(steps)
    on_ci = check.timing_report(Path("/f"), {"GITHUB_ACTIONS": "true"})
    plain = dict(steps(on_ci))
    local = dict(steps(Path("/f/r.json")))

    assert not any(timing_pytest.OPTION in command for command in plain.values())
    assert list(plain) == list(local)
    for label, command in plain.items():
        if label != "tests":
            assert local[label] == command
    assert local["tests"] == [
        plain["tests"][0],
        *check.PARALLEL,
        *check.DURATIONS,
        timing_pytest.OPTION,
        str(Path("/f/r.json")),
        *plain["tests"][1 + len(check.PARALLEL) + len(check.DURATIONS) :],
    ]


def test_utc_is_what_the_record_reads_back() -> None:
    [entry] = check.entries(check.Rerun((SLOW,)), (), ("b", "c", "w"), datetime.now(UTC))

    assert timing_reruns.parse(entry.line()) == entry
