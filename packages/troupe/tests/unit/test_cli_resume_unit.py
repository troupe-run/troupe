"""troupe resume, and perform reaching a tool step, on the command line, run in-process against a
stand-in core through the parser and dispatcher: the request resume sends, its usage error for
--now without --reason, what it prints and its exit codes (spec: cli; pauses, "Perform exits 4
at a pause", "troupe resume carries a paused performance on"; pause-and-resume design D11)."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cli_core_stand_in import StandIn, stand_in
from troupe.cli.render import cue_said, render_performance_line, when_text
from troupe.core.client.messages import (
    Paused,
    PerformanceSummary,
    PerformResult,
    ResumeResult,
    Started,
)
from troupe.core.exit_codes import ExitCode

RUN_ID = "5e1c2a3b-0000-4000-8000-00000000000a"
PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
SHORT = PERFORMANCE[:8]
AT = "2026-12-05T03:22:00.000Z"
UNTIL = "2026-12-05T14:32:00+11:00"
CUE = {"kind": "time", "until": UNTIL}
DURATION = {"type": "duration", "value": 600}
WAITING_RUN: dict[str, Any] = {
    "runId": RUN_ID,
    "performanceId": PERFORMANCE,
    "step": "pause",
    "seq": 2,
    "tool": {"name": "wait", "inputs": {"for": DURATION}},
    "startedBy": {"kind": "human", "id": "ada@example.com", "source": "vcs"},
    "startedAt": AT,
    "state": "waiting",
    "events": 0,
    "pause": {"cue": CUE, "pausedAt": AT},
}
PERFORMANCE_WAITING: dict[str, Any] = {
    "performanceId": PERFORMANCE,
    "performed": {"kind": "flow", "name": "review"},
    "steps": 3,
    "state": "waiting",
    "step": "pause",
    "seq": 2,
    "runs": [RUN_ID],
    "cue": {"step": "pause", "seq": 2, "tool": "wait", **CUE},
}


@pytest.fixture
def core(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StandIn:
    return stand_in(monkeypatch, tmp_path)


def _paused() -> PerformResult:
    return PerformResult.from_data({"run": WAITING_RUN, "performance": PERFORMANCE_WAITING})


# perform at a pause


def test_perform_reaching_a_wait_names_it_and_exits_4(core: StandIn) -> None:
    started = Started.from_data(
        {
            "kind": "started",
            "runId": RUN_ID,
            "performanceId": PERFORMANCE,
            "step": "pause",
            "seq": 2,
            "visit": 1,
            "steps": 3,
            "tool": "wait",
        }
    )
    paused = Paused.from_data(
        {
            "kind": "paused",
            "runId": RUN_ID,
            "performanceId": PERFORMANCE,
            "step": "pause",
            "seq": 2,
            "steps": 3,
            "tool": "wait",
            "cue": CUE,
        }
    )
    core.reply("perform", _paused(), started, paused)
    ran = core.run("perform", "review")
    assert ran.code == ExitCode.WAITING
    assert any(line.startswith(f"troupe: step pause: run {RUN_ID} starting") for line in ran.err)
    assert any(
        line.startswith("troupe: step pause (wait): waiting until ")
        or line.startswith("troupe: step pause (wait): due since ")
        for line in ran.err
    )
    assert ran.out[0].startswith(f"performance {PERFORMANCE}: step pause (wait): ")
    assert ran.out[0].endswith(f"; `troupe resume {SHORT}` carries it on")
    assert f"`troupe resume {SHORT}`" in ran.stderr
    assert f"`troupe discard {SHORT}`" in ran.stderr


# resume


def _carried(run: dict[str, Any], performance: dict[str, Any] | None = None) -> ResumeResult:
    finished = performance or {**PERFORMANCE_WAITING, "state": "ended", "outcome": "completed"}
    finished = {key: value for key, value in finished.items() if key != "cue"}
    return ResumeResult.from_data(
        {"run": RUN_ID, "rehearsed": False, "carriedOn": {"run": run, "performance": finished}}
    )


def _ended_wait() -> dict[str, Any]:
    return {
        **WAITING_RUN,
        "state": "ended",
        "outcome": "succeeded",
        "endedAt": AT,
        "output": {"for": DURATION},
    }


def test_resume_sends_the_run_and_exits_as_perform(core: StandIn) -> None:
    core.reply("resume", _carried(_ended_wait()))
    ran = core.run("resume", SHORT)
    assert core.requests == [("resume", {"run": SHORT})]
    assert ran.code == ExitCode.OK


def test_resume_now_sends_now_and_its_reason(core: StandIn) -> None:
    core.reply("resume", _carried(_ended_wait()))
    core.run("resume", SHORT, "--now", "--reason", "the build is green")
    assert core.requests == [
        ("resume", {"run": SHORT, "now": True, "reason": "the build is green"})
    ]


def test_resume_now_without_a_reason_is_a_usage_error_sending_nothing(core: StandIn) -> None:
    ran = core.run("resume", SHORT, "--now")
    assert ran.code == ExitCode.USAGE
    assert "--reason" in ran.stderr
    assert core.requests == []


def test_resume_stopping_at_a_second_wait_exits_4(core: StandIn) -> None:
    again = {**WAITING_RUN, "runId": "5e1c2a3b-0000-4000-8000-00000000000b"}
    again |= {"step": "settle", "seq": 3}
    cue = {"step": "settle", "seq": 3, "tool": "wait", **CUE}
    performance = {**PERFORMANCE_WAITING, "step": "settle", "seq": 3, "cue": cue}
    core.reply(
        "resume",
        ResumeResult.from_data(
            {
                "run": RUN_ID,
                "rehearsed": False,
                "carriedOn": {"run": again, "performance": performance},
            }
        ),
    )
    assert core.run("resume", SHORT).code == ExitCode.WAITING


def test_resume_cancelled_before_it_was_recorded_says_so_and_exits_130(core: StandIn) -> None:
    core.reply(
        "resume",
        ResumeResult.from_data(
            {
                "run": RUN_ID,
                "rehearsed": False,
                "carriedOn": {"run": WAITING_RUN, "performance": PERFORMANCE_WAITING},
            }
        ),
        presses=1,
    )
    ran = core.run("resume", SHORT)
    assert ran.code == ExitCode.CANCELLED
    assert "still paused" in ran.stderr


def test_resume_whose_run_is_waiting_with_no_ctrl_c_isn_t_said_to_be_cancelled(
    core: StandIn,
) -> None:
    # An actor's run carried on that paused again mid-step: it waits as perform's would
    # (runner-resume D12), and nothing says resume was cancelled.
    core.reply(
        "resume",
        ResumeResult.from_data(
            {
                "run": RUN_ID,
                "rehearsed": False,
                "carriedOn": {"run": WAITING_RUN, "performance": PERFORMANCE_WAITING},
            }
        ),
    )
    ran = core.run("resume", SHORT)
    assert ran.code == ExitCode.WAITING
    assert "cancelled" not in ran.stderr


def test_resume_reaching_a_conflict_at_the_landing_exits_4_naming_accept_and_discard(
    core: StandIn,
) -> None:
    # spec: landing-check, "The conflict line" (remove-gates D3).
    performance = {
        **{k: v for k, v in PERFORMANCE_WAITING.items() if k != "cue"},
        "step": "write",
        "seq": 1,
        "steps": 2,
        "cue": {"kind": "landing", "step": "write", "seq": 1, "role": "director", "files": ["a"]},
    }
    core.reply(
        "resume",
        ResumeResult.from_data(
            {
                "run": RUN_ID,
                "rehearsed": False,
                "carriedOn": {
                    "run": {**_ended_wait(), "step": "pause", "seq": 2},
                    "performance": performance,
                },
            }
        ),
    )
    ran = core.run("resume", SHORT)
    assert ran.code == ExitCode.WAITING
    assert (
        f"the landing conflicts in a: troupe accept {SHORT} once it applies, or troupe discard "
        f"{SHORT}" in ran.stderr
    )
    assert "approve" not in ran.stderr


def test_resume_rehearsed_at_the_last_step_says_nothing_more_runs(core: StandIn) -> None:
    core.reply(
        "resume",
        ResumeResult.from_data(
            {
                "run": RUN_ID,
                "rehearsed": True,
                "carriedOn": {"run": WAITING_RUN, "performance": PERFORMANCE_WAITING},
            }
        ),
    )
    ran = core.run("resume", SHORT, "--rehearse")
    assert core.requests == [("resume", {"run": SHORT, "rehearse": True})]
    assert ran.code == ExitCode.WOULD_CHANGE
    assert "nothing more runs" in ran.stdout


# The times a waiting performance shows (D11)


def test_a_wait_due_today_shows_the_time_alone() -> None:
    now = datetime.fromisoformat("2026-12-05T14:25:00+11:00")
    assert when_text(UNTIL, now) == "14:32"
    assert cue_said(CUE, now) == "waiting until 14:32"


def test_a_wait_past_due_says_due_since() -> None:
    now = datetime.fromisoformat("2026-12-05T14:40:00+11:00")
    assert cue_said(CUE, now) == "due since 14:32"


def test_a_wait_due_another_day_shows_its_date_in_the_readers_zone() -> None:
    now = datetime.fromisoformat("2026-12-05T09:00:00+00:00")
    assert when_text("2026-12-06T09:00:00+11:00", now) == "22:00"  # today, in UTC
    assert when_text("2026-12-06T20:00:00+11:00", now) == "2026-12-06 09:00"


def test_a_paused_performances_line_names_the_step_tool_and_time() -> None:
    now = datetime.fromisoformat("2026-12-05T14:25:00+11:00")
    line = render_performance_line(PERFORMANCE_WAITING, now)
    assert line == f"{PERFORMANCE}  review  step pause (wait): waiting until 14:32"
    later = now + timedelta(minutes=15)
    assert render_performance_line(PERFORMANCE_WAITING, later).endswith("due since 14:32")


def test_a_performance_paused_mid_step_names_the_actor_that_called_the_tool() -> None:
    # Spec: pauses, "A mid-step wait shown" (runner-resume D12).
    now = datetime.fromisoformat("2026-12-05T14:25:00+11:00")
    tester = {
        **PERFORMANCE_WAITING,
        "performed": {"kind": "actor", "name": "tester"},
        "steps": 1,
        "step": "tester",
        "seq": 1,
        "cue": {"step": "tester", "seq": 1, "actor": "tester", "tool": "wait", **CUE},
    }
    PerformanceSummary.from_data(tester)
    line = render_performance_line(tester, now)
    assert line == f"{PERFORMANCE}  tester  tester called wait: waiting until 14:32"
    # Mid-step in a flow, the line names the step first (flow-steps-map design D5).
    writer = {
        **PERFORMANCE_WAITING,
        "step": "write",
        "seq": 1,
        "cue": {"step": "write", "seq": 1, "actor": "writer", "tool": "wait", **CUE},
    }
    PerformanceSummary.from_data(writer)
    line = render_performance_line(writer, now)
    assert line == f"{PERFORMANCE}  review  step write: writer called wait: waiting until 14:32"


def test_status_of_a_paused_one_step_flow_says_what_it_waits_for(core: StandIn) -> None:
    # A flow of a wait alone: its line names the step, its tool and its time, as a longer
    # flow's does (pauses, "Status shows what a waiting performance waits for"; #676 review).
    from troupe.core.client.messages import StatusResult

    run = {**WAITING_RUN, "seq": 1}
    performance = {
        **PERFORMANCE_WAITING,
        "steps": 1,
        "seq": 1,
        "cue": {"step": "pause", "seq": 1, "tool": "wait", **CUE},
    }
    core.reply(
        "status",
        StatusResult.from_data(
            {
                "runs": [run],
                "questions": [],
                "cues": [],
                "notices": [],
                "performances": [performance],
            }
        ),
    )
    ran = core.run("status")
    assert ran.code == ExitCode.OK
    assert any(
        line.startswith(f"{PERFORMANCE}  review  step pause (wait): ")
        and ("waiting until " in line or "due since " in line)
        for line in ran.out
    ), ran.out
