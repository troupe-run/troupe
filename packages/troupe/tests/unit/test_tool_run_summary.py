"""A tool's run as the runs projection and the client protocol see it: its summary's tool form,
its pause and resume, its output, the run state ``waiting``, and changes approved to be kept at
the end (spec: client-protocol, "A tool's run's summary names its tool", "A run summary carries
its pause"; runs, "A paused run"; pause-and-resume design D4, D6, D10, D13)."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from client_schemas import check, is_valid
from troupe.core.client import messages as m
from troupe.core.runs import aggregate as a
from troupe.core.runs.projections import fold_runs
from troupe.core.runs.queries import run_state
from troupe_plugin_sdk.messages import ProtocolError

RUN = "5e1c2a3b-0000-4000-8000-00000000000a"
PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
PERSON = {"kind": "human", "id": "ada@example.com", "source": "env"}
TROUPE_LINEAGE = {"actor": {"kind": "unknown"}, "performance": PERFORMANCE}
DURATION = {"type": "duration", "value": 600}
CUE = {"kind": "time", "until": "2026-12-05T14:32:00+11:00"}
OUTPUT = {
    "for": DURATION,
    "due": {"type": "datetime", "value": "2026-12-05T14:32:00+11:00"},
    "resumed": {"type": "datetime", "value": "2026-12-05T14:27:10+11:00"},
    "early": {"type": "yes-no", "value": "yes"},
}
SUMMARY = "run.schema.json#/$defs/summary"
AT = "2026-12-05T03:30:00.000Z"


@dataclass(frozen=True)
class Recorded:
    stream: str
    topic: str
    state: bytes
    lineage: dict[str, Any] | None


def recorded(topic: str, state: dict[str, Any], at: str, **lineage: Any) -> Recorded:  # noqa: ANN401
    return Recorded(
        RUN,
        topic,
        json.dumps(state).encode(),
        {**TROUPE_LINEAGE, "at": at, **lineage},
    )


STARTED = recorded(
    a.STARTED,
    {
        "run_id": RUN,
        "config": ["sha256:" + "b" * 64],
        "step": "wait",
        "seq": 2,
        "tool": {"name": "wait", "inputs": {"for": DURATION}},
    },
    "2026-12-05T03:22:00.000Z",
)
PAUSED = recorded(a.PAUSED, {"cue": CUE}, "2026-12-05T03:22:00.000Z")
RESUMED = recorded(
    a.RESUMED,
    {"early": True},
    "2026-12-05T03:27:10.000Z",
    actor=PERSON,
    reason="the build is green",
)
ENDED = recorded(
    a.ENDED, {"outcome": {"outcome": "succeeded"}, "output": OUTPUT}, "2026-12-05T03:27:10.000Z"
)


def test_a_paused_wait_runs_state_is_waiting_whatever_its_lease(tmp_path: Path) -> None:
    view = fold_runs([STARTED, PAUSED])[RUN]
    assert view.paused
    assert run_state(view, tmp_path) == "waiting"


def test_a_paused_wait_runs_summary_names_its_tool_and_validates(tmp_path: Path) -> None:
    view = fold_runs([STARTED, PAUSED])[RUN]
    summary = view.summary(run_state(view, tmp_path))
    data = summary.to_data()
    assert data["state"] == "waiting"
    assert data["tool"] == {"name": "wait", "inputs": {"for": DURATION}}
    assert data["pause"] == {"cue": CUE, "pausedAt": "2026-12-05T03:22:00.000Z"}
    for absent in ("actor", "runner", "stage", "effectCheck", "workspace", "outcome", "changes"):
        assert absent not in data
    assert view.changes() is None
    check(data, SUMMARY)
    assert m.RunSummary.from_data(data) == summary


def test_a_wait_resumed_early_carries_who_why_and_its_output(tmp_path: Path) -> None:
    view = fold_runs([STARTED, PAUSED, RESUMED, ENDED])[RUN]
    data = view.summary(run_state(view, tmp_path)).to_data()
    assert data["state"] == "ended"
    assert data["outcome"] == "succeeded"
    assert data["pause"]["resumed"] == {
        "by": PERSON,
        "at": "2026-12-05T03:27:10.000Z",
        "early": True,
        "reason": "the build is green",
    }
    assert data["output"] == OUTPUT
    check(data, SUMMARY)
    assert m.RunSummary.from_data(data).to_data() == data


REFUSED = {
    "code": "run.reference-refused",
    "problem": "Step wait's with.for resolved to a value that is out of range.",
    "fix": "Change the step the reference names so its output fits.",
    "details": {
        "step": "wait",
        "input": "for",
        "reference": {"step": "first", "output": "for"},
        "problem": "it is out of range",
        "valid": "a duration of at most 1h",
    },
}


def test_a_tool_run_that_could_not_start_carries_its_error(tmp_path: Path) -> None:
    """A refused reference ends a tool's run could-not-start, and its summary carries the error,
    so the command line can say why (step-references D6; #686 review)."""
    ended = recorded(
        a.ENDED,
        {"outcome": {"outcome": "could-not-start", "error": REFUSED}},
        "2026-12-05T03:22:00.000Z",
    )
    view = fold_runs([STARTED, ended])[RUN]
    data = view.summary(run_state(view, tmp_path)).to_data()
    assert data["outcome"] == "could-not-start"
    assert data["error"] == REFUSED
    assert "output" not in data
    check(data, SUMMARY)
    assert m.RunSummary.from_data(data).to_data() == data


@pytest.mark.parametrize(
    ("label", "change"),
    [
        ("could-not-start with no error", {"outcome": "could-not-start"}),
        ("succeeded with an error", {"outcome": "succeeded", "error": REFUSED}),
        ("cancelled with an error", {"outcome": "cancelled", "error": REFUSED}),
    ],
)
def test_a_tool_runs_error_is_there_exactly_when_it_could_not_start(
    label: str, change: dict[str, Any]
) -> None:
    data = {
        **_tool_summary(),
        "state": "ended",
        "pause": None,
        "endedAt": AT,
        **change,
    }
    data = {key: value for key, value in data.items() if value is not None}
    assert not is_valid(data, SUMMARY), label
    with pytest.raises(ProtocolError):
        m.RunSummary.from_data(data)


def _tool_summary() -> dict[str, Any]:
    return fold_runs([STARTED, PAUSED])[RUN].summary("waiting").to_data()


@pytest.mark.parametrize(
    ("label", "change"),
    [
        ("an actor and a tool", {"actor": "tester"}),
        ("a tool and a workspace", {"workspace": {"kind": "theatre"}}),
        ("a waiting run with no pause", {"pause": None}),
        # #676 review: each of these got past the type's checks, which stopped at the tool.
        ("ended with no outcome or end", {"state": "ended", "pause": None}),
        (
            "running with an outcome and an end",
            {"state": "running", "pause": None, "outcome": "succeeded", "endedAt": AT},
        ),
        ("an error", {"error": {"code": "x.y", "problem": "p", "fix": "f"}}),
        ("a cost", {"cost": {"usd": 1.0, "kind": "reported"}}),
        ("an input named wrongly", {"tool": {"name": "wait", "inputs": {"FOR": DURATION}}}),
        ("an input not typed", {"tool": {"name": "wait", "inputs": {"for": "10m"}}}),
        (
            "an output not typed",
            {
                "state": "ended",
                "pause": None,
                "outcome": "succeeded",
                "endedAt": AT,
                "output": {"due": 42},
            },
        ),
    ],
)
def test_a_tool_summary_breaking_its_form_is_refused_by_schema_and_type(
    label: str, change: dict[str, Any]
) -> None:
    data = {**_tool_summary(), **change}
    data = {key: value for key, value in data.items() if value is not None}
    assert not is_valid(data, SUMMARY), label
    with pytest.raises(ProtocolError):
        m.RunSummary.from_data(data)


def test_a_summary_naming_neither_an_actor_nor_a_tool_is_refused() -> None:
    data = {key: value for key, value in _tool_summary().items() if key != "tool"}
    assert not is_valid(data, SUMMARY)
    with pytest.raises(ProtocolError):
        m.RunSummary.from_data(data)


def test_an_actors_run_that_is_waiting_is_refused() -> None:
    from client_messages_shared import ENDED_SUMMARY

    data = {
        key: value
        for key, value in ENDED_SUMMARY.items()
        if key
        not in (
            "outcome",
            "endedAt",
            "error",
            "transcript",
            "transcriptFormat",
            "stderr",
            "audit",
            "recording",
        )
    }
    data["state"] = "waiting"
    assert not is_valid(data, SUMMARY)
    with pytest.raises(ProtocolError):
        m.RunSummary.from_data(data)


def test_changes_approved_to_keep_at_the_end_read_approved_with_at_end() -> None:
    changes = {"state": "approved", "settledAt": "2026-12-05T03:22:00.000Z", "atEnd": True}
    assert is_valid(changes, "run.schema.json#/$defs/changes")
    assert m.ChangesData.from_data(changes).to_data() == changes
    pending = {**changes, "state": "pending", "worktree": "w", "diff": "sha256:" + "d" * 64}
    del pending["settledAt"]
    assert not is_valid(pending, "run.schema.json#/$defs/changes")
    with pytest.raises(ProtocolError):
        m.ChangesData.from_data(pending)


# perform's updates, status's performance cue, and resume's messages (pause-and-resume D10).

STEP_STARTED = {
    "kind": "started",
    "runId": RUN,
    "performanceId": PERFORMANCE,
    "step": "wait",
    "seq": 2,
    "steps": 3,
    "tool": "wait",
}
PAUSED_UPDATE = {
    "kind": "paused",
    "runId": RUN,
    "performanceId": PERFORMANCE,
    "step": "wait",
    "seq": 2,
    "steps": 3,
    "tool": "wait",
    "cue": CUE,
}


@pytest.mark.parametrize("data", [STEP_STARTED, PAUSED_UPDATE], ids=["started", "paused"])
def test_a_tool_steps_updates_validate_and_round_trip(data: dict[str, Any]) -> None:
    check(data, "perform-update.schema.json")
    assert m.parse_update(m.PerformUpdate, data).to_data() == data


@pytest.mark.parametrize(
    "data",
    [
        {**STEP_STARTED, "actor": "writer"},
        {key: value for key, value in STEP_STARTED.items() if key != "tool"},
        {**STEP_STARTED, "worktree": ".troupe/local/worktrees/x"},
    ],
    ids=["both", "neither", "a tool with a worktree"],
)
def test_a_step_start_naming_both_neither_or_a_tools_worktree_is_refused(
    data: dict[str, Any],
) -> None:
    assert not is_valid(data, "perform-update.schema.json")
    with pytest.raises(ProtocolError):
        m.parse_update(m.PerformUpdate, data)


WAITING = {
    "performanceId": PERFORMANCE,
    "performed": {"kind": "flow", "name": "review"},
    "steps": 3,
    "state": "waiting",
    "step": "wait",
    "seq": 2,
    "runs": [RUN],
    "cue": {
        "step": "wait",
        "seq": 2,
        "tool": "wait",
        "kind": "time",
        "until": "2026-12-05T14:32:00+11:00",
    },
}


def test_a_performance_waiting_on_a_pause_carries_its_cue() -> None:
    check(WAITING, "status-result.schema.json#/$defs/performance")
    assert m.PerformanceSummary.from_data(WAITING).to_data() == WAITING


def test_a_performance_with_a_cue_that_isnt_waiting_is_refused() -> None:
    data = {**WAITING, "state": "running"}
    assert not is_valid(data, "status-result.schema.json#/$defs/performance")
    with pytest.raises(ProtocolError):
        m.PerformanceSummary.from_data(data)


@pytest.mark.parametrize(
    "data",
    [
        {"run": "5e1c2a3b"},
        {"run": "5e1c2a3b", "reason": "on time"},
        {"run": "5e1c2a3b", "now": True, "reason": "the build is green", "rehearse": True},
    ],
)
def test_a_resume_request_validates_and_round_trips(data: dict[str, Any]) -> None:
    check(data, "resume-request.schema.json")
    assert m.ResumeRequest.from_data(data).to_data() == data


def test_resume_now_without_a_reason_is_refused() -> None:
    data = {"run": "5e1c2a3b", "now": True}
    assert not is_valid(data, "resume-request.schema.json")
    with pytest.raises(ProtocolError, match="reason"):
        m.ResumeRequest.from_data(data)


def test_a_split_performances_paused_and_landing_branches_are_said_open() -> None:
    # Neither has an outcome: each is still open, never "settled" (#676 review).
    from troupe.core.client.messages import lines_said

    said = lines_said(
        [("paused", "wait", None), ("landing", "review", None), ("settled", "write", "rejected")]
    )
    assert said == (
        "step wait paused on one; its work waiting to land after step review on one; "
        "rejected on one"
    )


# spec: client-protocol, "A run summary carries its pause"; questions design D13

QUESTION_SHAPE = "https://troupe.run/protocol/question.schema.json#/$defs/"
YES = {"type": "yes-no", "value": "yes"}
QUESTION = {
    "headline": "Ship it?",
    "synopsis": "see the diff",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
ASK_CUE = {"kind": "answer", "question": QUESTION}
ASK_STARTED = recorded(
    a.STARTED,
    {
        "run_id": RUN,
        "config": ["sha256:" + "b" * 64],
        "step": "ask",
        "seq": 1,
        "tool": {
            "name": "ask",
            "inputs": {"headline": {"shape": QUESTION_SHAPE + "headline", "data": "Ship it?"}},
        },
    },
    "2026-12-05T03:22:00.000Z",
)
ASK_PAUSED = recorded(a.PAUSED, {"cue": ASK_CUE}, "2026-12-05T03:22:00.000Z")
ANSWERED = recorded(
    a.ANSWERED,
    {"answer": YES, "role": "director", "holder": True, "recommended": False},
    "2026-12-05T03:40:00.000Z",
    actor=PERSON,
    reason="looks fine",
)
ASK_OUTPUT = {
    "answer": {"shape": "https://troupe.run/protocol/value.schema.json#/$defs/value", "data": YES},
    "reason": {"type": "text", "value": "looks fine"},
    "by": {"type": "text", "value": "human:ada@example.com"},
    "role": {"type": "text", "value": "director"},
}
ASK_ENDED = recorded(
    a.ENDED, {"outcome": {"outcome": "succeeded"}, "output": ASK_OUTPUT}, "2026-12-05T03:40:00.000Z"
)


def test_a_run_waiting_for_an_answer_carries_its_question_and_validates(tmp_path: Path) -> None:
    view = fold_runs([ASK_STARTED, ASK_PAUSED])[RUN]
    assert view.paused
    data = view.summary(run_state(view, tmp_path)).to_data()
    assert data["state"] == "waiting"
    assert data["pause"] == {"cue": ASK_CUE, "pausedAt": "2026-12-05T03:22:00.000Z"}
    check(data, SUMMARY)
    assert m.RunSummary.from_data(data).to_data() == data


def test_an_answered_run_carries_who_when_role_answer_and_why(tmp_path: Path) -> None:
    view = fold_runs([ASK_STARTED, ASK_PAUSED, ANSWERED, ASK_ENDED])[RUN]
    data = view.summary(run_state(view, tmp_path)).to_data()
    assert data["state"] == "ended"
    assert data["pause"]["answered"] == {
        "by": PERSON,
        "at": "2026-12-05T03:40:00.000Z",
        "role": "director",
        "answer": YES,
        "reason": "looks fine",
        "holder": True,
        "recommended": False,
    }
    assert "resumed" not in data["pause"]
    assert data["output"] == ASK_OUTPUT
    check(data, SUMMARY)
    assert m.RunSummary.from_data(data).to_data() == data


@pytest.mark.parametrize(
    ("label", "pause"),
    [
        (
            "an answer after a time cue",
            {
                "cue": CUE,
                "pausedAt": AT,
                "answered": {
                    "by": PERSON,
                    "at": AT,
                    "role": "director",
                    "answer": YES,
                    "reason": "r",
                    "holder": True,
                    "recommended": False,
                },
            },
        ),
        (
            "a resume after an answer cue",
            {"cue": ASK_CUE, "pausedAt": AT, "resumed": {"by": PERSON, "at": AT, "early": False}},
        ),
    ],
)
def test_a_pause_whose_end_doesnt_match_its_cue_is_refused_by_the_type(
    label: str, pause: dict[str, Any]
) -> None:
    with pytest.raises(ProtocolError, match="comes only after"):
        m.PauseData.from_data(pause)


@pytest.mark.parametrize(
    "answered",
    [
        {
            "by": PERSON,
            "at": AT,
            "role": "Reviewer",
            "answer": YES,
            "reason": "r",
            "holder": True,
            "recommended": False,
        },
        {
            "by": PERSON,
            "at": AT,
            "role": "director",
            "answer": YES,
            "reason": "r",
            "holder": True,
            "recommended": 1,
        },
        {
            "by": PERSON,
            "at": AT,
            "role": "director",
            "answer": "yes",
            "reason": "r",
            "holder": True,
            "recommended": False,
        },
        {
            "by": PERSON,
            "at": AT,
            "role": "director",
            "answer": YES,
            "holder": True,
            "recommended": False,
        },
    ],
)
def test_an_answered_that_breaks_its_form_is_refused_by_schema_and_type(
    answered: dict[str, Any],
) -> None:
    pause = {"cue": ASK_CUE, "pausedAt": AT, "answered": answered}
    assert not is_valid(pause, "run.schema.json#/$defs/pause")
    with pytest.raises(ProtocolError):
        m.PauseData.from_data(pause)
