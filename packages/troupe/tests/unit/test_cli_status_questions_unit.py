"""Status, ``status <run>`` and logs showing questions, through the CLI against a stand-in core:
open questions listed first, before open landing conflicts and runs, a waiting performance's line
naming who it waits for, and an ask run's question then its answer (spec: questions, "Status lists
open questions first", "Logs show the question and its answer"; question-limits, "Status shows an
open question's limit", "Logs show a question that timed out"; questions design D13;
question-timeouts D9)."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cli_core_stand_in import StandIn, stand_in
from troupe.cli.render import render_pause, render_question
from troupe.core.client import messages as m
from troupe.core.client.messages import LogsResult, StatusResult
from troupe.core.exit_codes import ExitCode

ASK_RUN_ID = "5e1c2a3b-0000-4000-8000-00000000000a"
WAIT_RUN_ID = "5e1c2a3b-0000-4000-8000-00000000000b"
ASKING = "7a1c0d2e-0000-4000-8000-00000000000a"
PAUSED = "7a1c0d2e-0000-4000-8000-00000000000b"
CONFLICTED_RUN = "6b2d1e3f-0000-4000-8000-00000000000c"
LANDED = "5c3e2f4a-0000-4000-8000-00000000000d"
AT = "2026-12-05T03:22:00.000Z"
ANSWERED_AT = "2026-12-05T03:30:00.000Z"
UNTIL = "2099-12-05T14:32:00+11:00"
HEADLINE = "Ship the writer's change to reviewers?"
SHAPE = "https://troupe.run/protocol/question.schema.json#/$defs/headline"
QUESTION = {
    "headline": HEADLINE,
    "synopsis": "writer changed the CLI's flags.",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
ADA = {"kind": "human", "id": "ada@example.com", "source": "env"}
ASK_RUN: dict[str, Any] = {
    "runId": ASK_RUN_ID,
    "performanceId": ASKING,
    "step": "confirm",
    "seq": 1,
    "state": "waiting",
    "startedBy": ADA,
    "startedAt": AT,
    "events": 0,
    "tool": {"name": "ask", "inputs": {"headline": {"shape": SHAPE, "data": HEADLINE}}},
    "pause": {"cue": {"kind": "answer", "question": QUESTION}, "pausedAt": AT},
}
WAIT_RUN: dict[str, Any] = {
    "runId": WAIT_RUN_ID,
    "performanceId": PAUSED,
    "step": "pause",
    "seq": 1,
    "state": "waiting",
    "startedBy": ADA,
    "startedAt": AT,
    "events": 0,
    "tool": {"name": "wait", "inputs": {"for": {"type": "duration", "value": 600}}},
    "pause": {"cue": {"kind": "time", "until": UNTIL}, "pausedAt": AT},
}
OPEN_QUESTION = {
    "performance": ASKING,
    "run": ASK_RUN_ID,
    "performed": {"kind": "flow", "name": "review"},
    "step": "confirm",
    "seq": 1,
    "steps": 2,
    "to": "director",
    "holders": [],
    "yours": True,
    "headline": HEADLINE,
    "askedAt": AT,
}
CUE = {
    "performanceId": LANDED,
    "run": CONFLICTED_RUN,
    "performed": {"kind": "flow", "name": "post"},
    "role": "director",
    "files": ["NOTES.md"],
    "holders": [],
    "yours": True,
    "raisedAt": AT,
}
ANSWERED: dict[str, Any] = {
    "by": ADA,
    "at": ANSWERED_AT,
    "role": "director",
    "answer": {"type": "yes-no", "value": "yes"},
    "reason": "looks fine",
    "holder": True,
    "recommended": False,
}


@pytest.fixture
def core(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StandIn:
    return stand_in(monkeypatch, tmp_path)


def _performance(run: dict[str, Any], name: str, cue: dict[str, Any]) -> dict[str, Any]:
    return {
        "performanceId": run["performanceId"],
        "performed": {"kind": "flow", "name": name},
        "steps": 2,
        "state": "waiting",
        "step": run["step"],
        "seq": 1,
        "runs": [run["runId"]],
        "cue": {"step": run["step"], "seq": 1, "tool": run["tool"]["name"], **cue},
    }


def _status(questions: list[dict[str, Any]]) -> StatusResult:
    answer = {"kind": "answer", "to": "director", "headline": HEADLINE}
    return StatusResult.from_data(
        {
            "runs": [ASK_RUN, WAIT_RUN],
            "performances": [
                _performance(ASK_RUN, "review", answer),
                _performance(WAIT_RUN, "release", {"kind": "time", "until": UNTIL}),
            ],
            "questions": questions,
            "cues": [CUE],
            "notices": [],
        }
    )


# Requirement: Status lists open questions first


def test_status_lists_a_question_before_a_landing_conflict_a_wait_and_the_runs(
    core: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The reader's clock decides whether the wait is still to come, so it's held at the pause,
    # before UNTIL, rather than left on the wall clock, which one day passes UNTIL (#768).
    paused_at = datetime.fromisoformat(AT)
    monkeypatch.setattr(
        "troupe.cli.render._reader_now", lambda now: now if now is not None else paused_at
    )
    core.reply("status", _status([OPEN_QUESTION]))
    ran = core.run("status")
    assert ran.code == ExitCode.OK
    out = ran.out
    assert out[0] == f'{ASKING[:8]}  review  step confirm asks director: "{HEADLINE}"'
    assert out[1].startswith(f"{LANDED[:8]}  post  waiting for director: the landing conflicts in")
    asking = next(line for line in out if line.startswith(ASKING))
    assert asking.endswith("review  step confirm (ask): waiting for an answer from director")
    paused = next(line for line in out if line.startswith(PAUSED))
    assert "step pause (wait): waiting until " in paused
    assert out.index(asking) > 1
    assert out.index(paused) > 1


def test_status_with_nothing_asked_lists_no_questions(core: StandIn) -> None:
    core.reply("status", _status([]))
    out = core.run("status").out
    assert not any(" asks director: " in line for line in out)
    assert out[0].startswith(f"{LANDED[:8]}  post  waiting for director")


def test_an_open_questions_line_names_its_performance_flow_step_role_and_headline() -> None:
    assert render_question(OPEN_QUESTION) == (
        f'{ASKING[:8]}  review  step confirm asks director: "{HEADLINE}"'
    )


# Requirement: Logs show the question and its answer


def test_an_ask_runs_pause_shows_the_question_then_the_answer_who_role_and_why() -> None:
    answered = {**ASK_RUN, "pause": {**ASK_RUN["pause"], "answered": ANSWERED}}
    assert render_pause(answered) == [
        f'  asked director: "{HEADLINE}" at {AT}',
        f"  answered yes by ada@example.com, as director, at {ANSWERED_AT}: looks fine",
    ]


def test_an_answer_from_someone_who_didnt_hold_the_role_is_shown_as_an_override() -> None:
    # spec: questions, "Logs of an override"; role-holders design D6.
    overridden = {**ANSWERED, "role": "qa", "holder": False}
    answered = {**ASK_RUN, "pause": {**ASK_RUN["pause"], "answered": overridden}}
    assert render_pause(answered)[1] == (
        f"  answered yes by ada@example.com, for qa, as an override, at {ANSWERED_AT}: looks fine"
    )


def test_taking_the_recommendation_is_said_and_an_open_question_shows_no_answer() -> None:
    taken = {**ANSWERED, "recommended": True}
    answered = {**ASK_RUN, "pause": {**ASK_RUN["pause"], "answered": taken}}
    assert ", as director, the recommendation, at " in render_pause(answered)[1]
    assert render_pause(ASK_RUN) == [f'  asked director: "{HEADLINE}" at {AT}']


def test_status_of_an_ask_run_shows_its_question_and_answer(core: StandIn) -> None:
    answered = {
        **ASK_RUN,
        "state": "ended",
        "outcome": "succeeded",
        "endedAt": ANSWERED_AT,
        "pause": {**ASK_RUN["pause"], "answered": ANSWERED},
    }
    performance = {
        **{k: v for k, v in _performance(ASK_RUN, "review", {}).items() if k != "cue"},
        "steps": 1,
        "state": "ended",
        "outcome": "completed",
    }
    core.reply(
        "status",
        StatusResult.from_data(
            {
                "runs": [answered],
                "performances": [performance],
                "questions": [],
                "cues": [],
                "notices": [],
            }
        ),
    )
    out = core.run("status", ASK_RUN_ID[:8]).out
    assert f'  asked director: "{HEADLINE}" at {AT}' in out
    assert any(line.startswith("  answered yes by ada@example.com, as director") for line in out)


def test_logs_of_an_answered_question_show_it_then_the_answer(core: StandIn) -> None:
    answered = {
        **ASK_RUN,
        "state": "ended",
        "outcome": "succeeded",
        "endedAt": ANSWERED_AT,
        "pause": {**ASK_RUN["pause"], "answered": ANSWERED},
    }
    core.reply("logs", LogsResult.from_data({"run": answered, "log": [], "notices": []}))
    out = core.run("logs", ASK_RUN_ID[:8]).out
    asked = out.index(f'  asked director: "{HEADLINE}" at {AT}')
    assert out[asked + 1].startswith("  answered yes by ada@example.com, as director, at ")


# Requirement: Status shows an open question's limit (question-timeouts design D9)

SYDNEY_10 = datetime(2026, 12, 7, 10, 0, tzinfo=ZoneInfo("Australia/Sydney"))
DEADLINE = "2026-12-07T09:00:00+11:00"


def _limited(on_timeout: str, *, overdue: bool) -> dict[str, Any]:
    return {**OPEN_QUESTION, "until": DEADLINE, "onTimeout": on_timeout, "overdue": overdue}


def test_an_overdue_question_ends_its_line_with_what_resume_does() -> None:
    line = render_question(_limited("recommendation", overdue=True), SYDNEY_10)
    assert line.endswith(" (overdue since 09:00: resume takes the recommendation)")
    assert line.startswith(f'{ASKING[:8]}  review  step confirm asks director: "{HEADLINE}" (')


def test_a_question_before_its_deadline_ends_its_line_with_until_and_then() -> None:
    at_8 = SYDNEY_10 - timedelta(hours=2)
    line = render_question(_limited("recommendation", overdue=False), at_8)
    assert line.endswith(" (until 09:00, then takes the recommendation)")
    assert render_question(_limited("fail", overdue=False), at_8).endswith(
        " (until 09:00, then fails the step)"
    )


def test_a_deadline_on_another_day_is_shown_with_its_date() -> None:
    line = render_question(_limited("fail", overdue=True), SYDNEY_10 + timedelta(days=1))
    assert line.endswith(" (overdue since 2026-12-07 09:00: resume fails the step)")


def test_status_prints_the_limit_on_the_questions_line(core: StandIn) -> None:
    core.reply("status", _status([_limited("fail", overdue=True)]))
    [first, *_] = core.run("status").out
    assert first.endswith(": resume fails the step)")
    assert "(overdue since " in first


# Requirement: Logs show a question that timed out


def test_troupes_answer_is_shown_with_its_reason_and_the_recommendation() -> None:
    # troupe's own answer records no holder, so it's shown for its role, neither as a holder's
    # nor as an override (spec: questions, "troupe's own answer records no holder").
    troupe = {
        **{key: value for key, value in ANSWERED.items() if key != "holder"},
        "by": {"kind": "system", "id": "core@studio"},
        "recommended": True,
        "reason": "no answer by 2026-12-07 09:00+11:00; took the recommendation",
    }
    assert m.AnsweredData.from_data(troupe).to_data() == troupe  # the shape troupe records
    answered = {**ASK_RUN, "pause": {**ASK_RUN["pause"], "answered": troupe}}
    assert render_pause(answered)[1] == (
        f"  answered yes by core@studio, for director, the recommendation, at {ANSWERED_AT}: "
        "no answer by 2026-12-07 09:00+11:00; took the recommendation"
    )
