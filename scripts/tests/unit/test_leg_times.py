"""`check` reports each leg's time against its limit, and warns about a leg over 2/3 of it, without
ever changing its outcome (spec: ci-legs, "`check` reports each leg's time against its limit";
leg-timeouts-from-durations design D2-D4)."""

import json
from pathlib import Path
from typing import Any

import pytest

import leg_times
from runner_capacity import ReadError

LIMITS = '{"ubuntu-latest": 30, "macos-latest": 45, "windows-latest": 45}'
START = "2026-12-25T11:00:00Z"
STEP = {"name": "Check (the same script as local runs)", "started_at": START}


def job(
    name: str, seconds: int, conclusion: str = "success", *, ran: bool = True
) -> dict[str, Any]:
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return {
        "name": name,
        "conclusion": conclusion,
        "started_at": START,
        "completed_at": f"2026-12-25T{11 + hours:02d}:{minutes:02d}:{rest:02d}Z",
        "steps": [STEP] if ran else [],
    }


MACOS = "check (macos-latest, Python 3.15)"
LINUX = "check (ubuntu-latest, Python 3.15)"
WINDOWS_1 = "check (windows-latest, Python 3.15, shard 1/2)"
WINDOWS_2 = "check (windows-latest, Python 3.15, shard 2/2)"


def run(
    tmp_path: Path, jobs: object, limits: str = LIMITS, *, fail: str = ""
) -> tuple[int, str, str]:
    """main()'s exit status, what it printed, and the step summary it wrote."""
    summary = tmp_path / "summary.md"
    asked: list[list[str]] = []

    def gh(args: list[str]) -> str:
        asked.append(args)
        if fail:
            raise ReadError(fail)
        return jobs if isinstance(jobs, str) else json.dumps(jobs)

    printed: list[str] = []
    environ = {"LEG_LIMITS": limits, "GITHUB_STEP_SUMMARY": str(summary)}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("builtins.print", lambda *a, **_: printed.append(" ".join(map(str, a))))
        status = leg_times.main(
            ["--repository", "troupe-run/troupe", "--run-id", "7", "--attempt", "2"], environ, gh
        )
    if asked:
        assert asked == [
            ["api", "repos/troupe-run/troupe/actions/runs/7/attempts/2/jobs?per_page=100"]
        ]
    text = summary.read_text(encoding="utf-8") if summary.exists() else ""
    return status, "\n".join(printed), text


def warnings(printed: str) -> list[str]:
    return [line for line in printed.splitlines() if line.startswith("::warning")]


def test_legs_well_within_their_limits_are_listed_with_no_warning(tmp_path: Path) -> None:
    jobs = {
        "jobs": [
            job(LINUX, 13 * 60),
            job(MACOS, 28 * 60),
            job(WINDOWS_1, 22 * 60),
            job(WINDOWS_2, 20 * 60),
            job("what does it need?", 30),
        ]
    }
    status, printed, summary = run(tmp_path, jobs)
    assert status == 0
    assert warnings(printed) == []
    assert f"| {MACOS} | 28.0 | 45 | 62% | success |" in summary
    assert f"| {LINUX} | 13.0 | 30 | 43% | success |" in summary
    assert f"| {WINDOWS_1} | 22.0 | 45 | 49% | success |" in summary
    assert f"| {WINDOWS_2} | 20.0 | 45 | 44% | success |" in summary
    assert "what does it need?" not in summary


def test_a_leg_over_two_thirds_of_its_limit_is_warned_about_and_the_report_exits_0(
    tmp_path: Path,
) -> None:
    status, printed, summary = run(tmp_path, {"jobs": [job(MACOS, 31 * 60 + 12), job(LINUX, 600)]})
    assert status == 0
    assert warnings(printed) == [
        f"::warning title=Leg near its limit::{MACOS} took 31.2 of 45 min (69%25): over 2/3 of "
        "its limit, so by ci.yml's rule raise the limit to at least 1.5 times the slowest passing "
        "leg, rounded up to 5 minutes, or shard the leg"
    ]
    assert f"| {MACOS} | 31.2 | 45 | 69% | success |" in summary


def test_a_leg_at_exactly_two_thirds_of_its_limit_isnt_warned_about(tmp_path: Path) -> None:
    status, printed, _ = run(tmp_path, {"jobs": [job(MACOS, 30 * 60), job(LINUX, 20 * 60)]})
    assert status == 0
    assert warnings(printed) == []
    _, printed, _ = run(tmp_path, {"jobs": [job(LINUX, 20 * 60 + 1)]})
    assert len(warnings(printed)) == 1


def test_a_leg_cancelled_at_its_limit_shows_it_used_all_of_it(tmp_path: Path) -> None:
    status, printed, summary = run(tmp_path, {"jobs": [job(MACOS, 45 * 60 + 5, "cancelled")]})
    assert status == 0
    assert f"| {MACOS} | 45.1 | 45 | 100% | cancelled |" in summary
    [warning] = warnings(printed)
    assert "took 45.1 of 45 min (100%25)" in warning


def test_a_leg_that_never_got_a_runner_is_left_out(tmp_path: Path) -> None:
    jobs = {"jobs": [job(MACOS, 15 * 60, "cancelled", ran=False), job(LINUX, 600)]}
    status, printed, summary = run(tmp_path, jobs)
    assert status == 0
    assert MACOS not in summary
    assert LINUX in summary
    assert warnings(printed) == []


def test_a_leg_whose_os_has_no_limit_is_listed_and_warned_about(tmp_path: Path) -> None:
    status, printed, summary = run(tmp_path, {"jobs": [job(MACOS, 600)]}, '{"ubuntu-latest": 30}')
    assert status == 0
    assert f"| {MACOS} | 10.0 | none | | success |" in summary
    [warning] = warnings(printed)
    assert warning.startswith("::warning title=Leg with no limit::")
    assert "ran on macos-latest, which LEG_LIMITS gives no limit" in warning


def test_a_read_that_fails_is_a_warning_and_the_report_exits_0(tmp_path: Path) -> None:
    status, printed, summary = run(tmp_path, {}, fail="HTTP 502")
    assert status == 0
    assert warnings(printed) == [
        "::warning title=Leg times not reported::leg times weren't read: HTTP 502"
    ]
    assert summary == ""


@pytest.mark.parametrize(
    ("answer", "named"),
    [
        pytest.param("not json", "isn't JSON", id="not JSON"),
        pytest.param({"total_count": 0}, "no `jobs` list", id="no jobs list"),
        pytest.param(
            {"jobs": ["a job"]}, "'a job', not an object", id="a job that isn't an object"
        ),
        pytest.param(
            {"jobs": [{**job(MACOS, 60), "completed_at": None}]},
            "None, not a timestamp",
            id="an unfinished leg",
        ),
        pytest.param(
            {"jobs": [{**job(MACOS, 60), "started_at": "yesterday"}]},
            "'yesterday' isn't a timestamp",
            id="a time that isn't one",
        ),
    ],
)
def test_an_answer_that_isnt_jobs_is_a_warning_naming_it(
    tmp_path: Path, answer: object, named: str
) -> None:
    status, printed, _ = run(tmp_path, answer)
    assert status == 0
    [warning] = warnings(printed)
    assert warning.startswith("::warning title=Leg times not reported::leg times weren't read")
    assert named in warning


@pytest.mark.parametrize(
    ("limits", "named"),
    [
        pytest.param("", "isn't JSON", id="unset"),
        pytest.param("[30, 45]", "isn't a JSON object", id="a list"),
        pytest.param("{}", "isn't a JSON object", id="empty"),
        pytest.param('{"macos-latest": "45"}', "gives macos-latest '45'", id="a string"),
        pytest.param('{"macos-latest": 0}', "gives macos-latest 0", id="zero"),
        pytest.param('{"macos-latest": 44.5}', "gives macos-latest 44.5", id="a fraction"),
        pytest.param('{"macos-latest": true}', "gives macos-latest True", id="a boolean"),
    ],
)
def test_limits_that_arent_minutes_are_a_warning_naming_them(
    tmp_path: Path, limits: str, named: str
) -> None:
    status, printed, summary = run(tmp_path, {"jobs": [job(MACOS, 60)]}, limits)
    assert status == 0
    [warning] = warnings(printed)
    assert warning.startswith("::warning title=Leg times not reported::leg times weren't reported")
    assert named in warning
    assert summary == ""


def test_a_run_with_no_leg_that_got_a_runner_says_so(tmp_path: Path) -> None:
    _, _, summary = run(tmp_path, {"jobs": [job(MACOS, 900, "cancelled", ran=False)]})
    assert "| no leg got a runner | | | | |" in summary


def test_a_warning_escapes_what_would_end_or_break_its_command() -> None:
    assert leg_times.annotate(("A title", "50% done\nnext\r")) == (
        "::warning title=A title::50%25 done%0Anext%0D"
    )


def test_a_summary_that_cant_be_written_is_a_warning_and_the_report_exits_0(
    tmp_path: Path,
) -> None:
    printed: list[str] = []
    environ = {"LEG_LIMITS": LIMITS, "GITHUB_STEP_SUMMARY": str(tmp_path / "missing" / "s.md")}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("builtins.print", lambda *a, **_: printed.append(" ".join(map(str, a))))
        status = leg_times.main(
            ["--repository", "o/r", "--run-id", "1", "--attempt", "1"],
            environ,
            lambda _: json.dumps({"jobs": [job(LINUX, 600)]}),
        )
    assert status == 0
    [warning] = warnings("\n".join(printed))
    assert warning.startswith("::warning title=Leg times not reported::the step summary")
