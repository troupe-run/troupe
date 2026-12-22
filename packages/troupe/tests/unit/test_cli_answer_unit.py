"""``troupe answer`` through the CLI against a stand-in core: each form of answer sent as given,
a usage code for each wrong shape, sending nothing, and the carried-on performance exiting as
perform does (spec: questions, "Troupe answer records an answer checked against its type",
"Answering can be rehearsed", "Ctrl-C before an answer is recorded leaves the question open";
questions design D10)."""

from pathlib import Path
from typing import Any

import pytest

from cli_core_stand_in import StandIn, stand_in
from troupe.core.client.messages import AnswerResult
from troupe.core.exit_codes import ExitCode

RUN_ID = "5e1c2a3b-0000-4000-8000-00000000000a"
PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
SHORT = PERFORMANCE[:8]
AT = "2026-12-05T03:22:00.000Z"
HEADLINE = "Ship the writer's change to reviewers?"
SHAPE = "https://troupe.run/protocol/question.schema.json#/$defs/headline"
VALUE = "https://troupe.run/protocol/value.schema.json#/$defs/value"
QUESTION = {
    "headline": HEADLINE,
    "synopsis": "writer changed the CLI's flags.",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
ASKING_RUN: dict[str, Any] = {
    "runId": RUN_ID,
    "performanceId": PERFORMANCE,
    "step": "confirm",
    "seq": 2,
    "state": "waiting",
    "startedBy": {"kind": "human", "id": "ada@example.com", "source": "env"},
    "startedAt": AT,
    "events": 0,
    "tool": {"name": "ask", "inputs": {"headline": {"shape": SHAPE, "data": HEADLINE}}},
    "pause": {"cue": {"kind": "answer", "question": QUESTION}, "pausedAt": AT},
}
ASKING: dict[str, Any] = {
    "performanceId": PERFORMANCE,
    "performed": {"kind": "flow", "name": "review"},
    "steps": 2,
    "state": "waiting",
    "step": "confirm",
    "seq": 2,
    "runs": [RUN_ID],
    "cue": {
        "step": "confirm",
        "seq": 2,
        "tool": "ask",
        "kind": "answer",
        "to": "director",
        "headline": HEADLINE,
    },
}
ANSWERED_RUN: dict[str, Any] = {
    **ASKING_RUN,
    "state": "ended",
    "outcome": "succeeded",
    "endedAt": AT,
    "output": {
        "answer": {"shape": VALUE, "data": {"type": "yes-no", "value": "yes"}},
        "reason": {"type": "text", "value": "looks fine"},
        "by": {"type": "text", "value": "human:ada@example.com"},
        "role": {"type": "text", "value": "director"},
    },
}
COMPLETED = {
    **{key: value for key, value in ASKING.items() if key != "cue"},
    "state": "ended",
    "outcome": "completed",
}


@pytest.fixture
def core(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StandIn:
    return stand_in(monkeypatch, tmp_path)


def _result(run: dict[str, Any], performance: dict[str, Any], *, rehearsed: bool) -> AnswerResult:
    return AnswerResult.from_data(
        {
            "run": RUN_ID,
            "rehearsed": rehearsed,
            "carriedOn": {"run": run, "performance": performance},
        }
    )


# Requirement: Troupe answer records an answer checked against its type


@pytest.mark.parametrize(
    ("given", "sent"),
    [
        (["yes"], {"value": "yes"}),
        (["--", "-3"], {"value": "-3"}),
        (["--choice", "Linux", "--choice", "macOS"], {"choices": ["Linux", "macOS"]}),
        (["--other", "wait for the release"], {"other": "wait for the release"}),
        (["--recommended"], {"recommended": True}),
    ],
    ids=["a value", "a value starting with a dash", "labels", "free text", "the recommendation"],
)
def test_each_form_of_answer_is_sent_as_given_with_its_reason(
    core: StandIn, given: list[str], sent: dict[str, Any]
) -> None:
    core.reply("answer", _result(ANSWERED_RUN, COMPLETED, rehearsed=False))
    ran = core.run("answer", SHORT, "--reason", "looks fine", *given)
    assert ran.code == ExitCode.OK, ran.stderr
    assert core.requests == [("answer", {"run": SHORT, **sent, "reason": "looks fine"})]


def test_override_is_sent_only_when_given(core: StandIn) -> None:
    # spec: questions, "Answering for a role you don't hold needs --override"; design D7.
    core.reply("answer", _result(ANSWERED_RUN, COMPLETED, rehearsed=False))
    ran = core.run("answer", SHORT, "yes", "--reason", "ok", "--override")
    assert ran.code == ExitCode.OK, ran.stderr
    assert core.requests == [
        ("answer", {"run": SHORT, "value": "yes", "reason": "ok", "override": True})
    ]


def test_an_answer_without_a_reason_is_a_usage_error_sending_nothing(core: StandIn) -> None:
    ran = core.run("answer", SHORT, "yes")
    assert ran.code == ExitCode.USAGE
    assert ran.err[0] == "troupe: `troupe answer` needs --reason."
    assert core.requests == []


@pytest.mark.parametrize(
    ("given", "named"),
    [
        (["yes", "--choice", "Keep"], "<value> or --choice"),
        (["--choice", "Keep", "--recommended"], "--choice or --recommended"),
        (["--other", "later", "--recommended"], "--other or --recommended"),
    ],
)
def test_an_answer_given_two_ways_is_a_usage_error_sending_nothing(
    core: StandIn, given: list[str], named: str
) -> None:
    ran = core.run("answer", SHORT, *given, "--reason", "ok")
    assert ran.code == ExitCode.USAGE
    assert ran.err[0] == f"troupe: `troupe answer` takes {named}, not both."
    assert core.requests == []


def test_an_answer_with_no_value_is_a_usage_error_naming_every_form(core: StandIn) -> None:
    ran = core.run("answer", SHORT, "--reason", "ok")
    assert ran.code == ExitCode.USAGE
    assert ran.err[0] == (
        "troupe: `troupe answer` needs one of <value>, --choice, --other or --recommended."
    )
    assert core.requests == []


# Requirement: Answering carries the performance on


def test_an_answer_reaching_another_question_exits_4(core: StandIn) -> None:
    again = {**ASKING_RUN, "runId": "5e1c2a3b-0000-4000-8000-00000000000b"}
    core.reply("answer", _result(again, ASKING, rehearsed=False))
    ran = core.run("answer", SHORT, "yes", "--reason", "ok")
    assert ran.code == ExitCode.WAITING
    assert any(line.endswith(f"troupe question {SHORT}") for line in ran.out)


def test_an_answer_that_discards_exits_1(core: StandIn) -> None:
    # spec: questions, "An answer that discards": its exit's end throws the work away, so the
    # performance ends rejected and answer exits 1.
    exit_ = {"exit": "throw-away", "reason": "not this one", "route": {"end": "discard"}}
    rejected = {**COMPLETED, "outcome": "rejected"}
    core.reply("answer", _result({**ANSWERED_RUN, "exit": exit_}, rejected, rehearsed=False))
    ran = core.run("answer", SHORT, "no", "--reason", "not this one")
    assert ran.code == ExitCode.FAILURE


# Requirement: Answering can be rehearsed


def test_a_rehearsed_answer_at_the_last_step_says_nothing_more_runs(core: StandIn) -> None:
    core.reply("answer", _result(ASKING_RUN, ASKING, rehearsed=True))
    ran = core.run("answer", SHORT, "yes", "--reason", "ok", "--rehearse")
    assert core.requests == [
        ("answer", {"run": SHORT, "value": "yes", "reason": "ok", "rehearse": True})
    ]
    assert ran.code == ExitCode.WOULD_CHANGE
    assert f"answering run {RUN_ID} would carry its performance on:" in ran.out
    assert "nothing more runs" in ran.stdout


# Requirement: Ctrl-C before an answer is recorded leaves the question open


def test_an_answer_cancelled_before_it_was_recorded_says_the_question_is_open(
    core: StandIn,
) -> None:
    core.reply("answer", _result(ASKING_RUN, ASKING, rehearsed=False), presses=1)
    ran = core.run("answer", SHORT, "yes", "--reason", "ok")
    assert ran.code == ExitCode.CANCELLED
    assert "still asks its question" in ran.stderr
