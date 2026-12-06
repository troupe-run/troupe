"""The flow decider for a performance that asks: the asking phase, and answer, resume, approve,
reject, accept, discard and diff while it asks (spec: questions, "The flow decider has an asking
phase", "Troupe answer records an answer checked against its type", "A question is answered once,
in its home, by its role's holder"; pauses, "Resume is decided by the flow's decider"; questions
design D9, D10). decide is pure, so these need no theatre and no git. Each refusal is built into its
error, which the protocol guard checks against the error catalogue."""

import zoneinfo
from datetime import UTC, datetime
from typing import Any

import pytest

from flow_decider_shared import (
    AT,
    DUE,
    PERF,
    SHORT,
    actor_run,
    allowed,
    emitted,
    named,
    perf,
    refused,
    state,
)
from troupe.core.events.decider import Allowed, Continue, Refusal
from troupe.core.identity import Identity
from troupe.core.runs import flow
from troupe.core.runs.flow import (
    Accept,
    Answer,
    Approve,
    Diff,
    Discard,
    FlowState,
    Reject,
    Resume,
)
from troupe.core.runs.flow_asking import VALUE
from troupe.core.runs.projections import RunView
from troupe_plugin_sdk import values

ADA = Identity(kind="human", id="ada@example.com", source="flag")
BOT = Identity(kind="agent", id="bot", source="env")
SYDNEY = zoneinfo.ZoneInfo("Australia/Sydney")
NOW = values.Recording(datetime(2026, 12, 11, 9, 0, tzinfo=UTC), SYDNEY)
YES_NO = {"type": "yes-no"}
SHIP = "Ship the writer's change to reviewers?"
KEEP_DROP = {
    "type": "choice",
    "options": [
        {"label": "keep", "consequence": "applied to your working tree"},
        {"label": "drop", "consequence": "worktree removed"},
    ],
}


def question(
    answer: dict[str, Any], recommendation: dict[str, Any] | None = None
) -> dict[str, Any]:
    recorded: dict[str, Any] = {"headline": SHIP, "synopsis": "writer changed the CLI's flags."}
    recorded["answer"] = answer
    if recommendation is not None:
        recorded["recommendation"] = recommendation
    return {**recorded, "to": "director", "toSource": "default"}


def ask_run(step: int, asked: dict[str, Any], *, ended: str | None = None) -> RunView:
    run_id = f"{step:08x}-3333-4333-8333-333333333333"
    return RunView(
        run_id,
        started={"step": step, "tool": {"name": "ask", "inputs": {}}},
        ended=None if ended is None else {"outcome": {"outcome": ended}},
        pause={"cue": {"kind": "answer", "question": asked}, "pausedAt": AT},
        performance=PERF,
    )


def asking_flow(
    answer: dict[str, Any] | None = None,
    recommendation: dict[str, Any] | None = None,
    *,
    steps: int = 3,
) -> tuple[FlowState, RunView, RunView]:
    """writer let go on, then an ask, with reviewer to come."""
    writer = actor_run(1, settled="approved")
    ask = ask_run(2, question(answer or YES_NO, recommendation))
    return state([writer, ask], steps=steps), writer, ask


def answer(
    given: values.Given | None,
    *,
    recommended: bool = False,
    holder: Identity = ADA,
    recording: values.Recording = NOW,
) -> Answer:
    return Answer(perf(), given, recommended, holder, recording, "looks fine")


def refusal_of(decision: Allowed | Refusal) -> Refusal:
    refusal = refused(decision)
    refusal.error()  # the protocol guard checks its details against the error catalogue
    return refusal


def answered(decision: Allowed | Refusal) -> dict[str, Any]:
    """The answer the decision records, as its Run.Answered carries it."""
    [(_, method, kwargs), *_] = emitted(allowed(decision))
    assert method == "answer"
    return kwargs


# Folding


def test_an_open_question_folds_to_asking_holding_the_work_before_it() -> None:
    folded, writer, _ = asking_flow()
    assert folded.phase == "asking"
    assert folded.holder == writer
    assert folded.kind == "work"


def test_an_answered_question_is_walked_past_and_never_held() -> None:
    writer = actor_run(1, settled="approved")
    folded = state([writer, ask_run(2, question(YES_NO), ended="succeeded")])
    assert (folded.phase, folded.holder) == ("gone-on", writer)


# Answering (D9, D10)


def test_an_answer_records_it_ends_the_ask_with_its_output_and_carries_on() -> None:
    folded, _, ask = asking_flow()
    decision = allowed(flow.decide(folded, answer("yes")))
    yes = {"type": "yes-no", "value": "yes"}
    assert emitted(decision) == [
        (ask.run_id, "answer", {"answer": yes, "role": "director", "recommended": False}),
        (
            ask.run_id,
            "end_tool",
            {
                "outcome": {"outcome": "succeeded"},
                "output": {
                    "answer": {"shape": VALUE, "data": yes},
                    "reason": {"type": "text", "value": "looks fine"},
                    "by": {"type": "text", "value": "human:ada@example.com"},
                    "role": {"type": "text", "value": "director"},
                },
            },
        ),
    ]
    assert decision.then == Continue("carry-on", {"run": ask.run_id})


def test_answering_a_last_ask_with_nothing_to_land_ends_the_performance() -> None:
    folded, _, _ = asking_flow(steps=2)
    decision = allowed(flow.decide(folded, answer("no")))
    assert emitted(decision)[-1] == (PERF, "end", {"outcome": "completed"})


def test_answering_a_last_ask_with_a_landing_pending_leaves_the_end_to_the_landing() -> None:
    writer = actor_run(1, settled="approved", at_end=True)
    folded = state([writer, ask_run(2, question(YES_NO))], steps=2)
    decision = allowed(flow.decide(folded, answer("yes")))
    assert [method for _, method, _ in emitted(decision)] == ["answer", "end_tool"]


@pytest.mark.parametrize(
    ("declared", "given", "named_in_valid"),
    [
        (YES_NO, "y", ("yes", "no")),
        (KEEP_DROP, "maybe", ("keep", "drop")),
        ({"type": "number", "max": 10}, "12", ("10",)),
        (KEEP_DROP, values.Other("wait for the release"), ("keep", "drop")),
        (KEEP_DROP, ["keep", "drop"], ("only one option",)),
    ],
)
def test_a_value_the_type_doesnt_take_is_refused_naming_whats_valid(
    declared: dict[str, Any], given: values.Given, named_in_valid: tuple[str, ...]
) -> None:
    folded, _, _ = asking_flow(declared)
    refusal = refusal_of(flow.decide(folded, answer(given)))
    assert refusal.code == "question.invalid-answer"
    assert refusal.details["field"].startswith("answer")
    assert all(word in refusal.details["valid"] for word in named_in_valid)
    assert f"troupe answer {SHORT}" in refusal.fix


def test_several_choices_are_recorded_in_the_options_order() -> None:
    several = {
        "type": "choice",
        "several": True,
        "options": [{"label": "Linux"}, {"label": "macOS"}, {"label": "Windows"}],
    }
    folded, _, _ = asking_flow(several)
    recorded = answered(flow.decide(folded, answer(["macOS", "Linux"])))
    assert recorded["answer"]["value"] == ["Linux", "macOS"]


def test_something_else_is_recorded_when_the_choice_allows_it() -> None:
    folded, _, _ = asking_flow({**KEEP_DROP, "other": "allowed"})
    recorded = answered(flow.decide(folded, answer(values.Other("wait for the release"))))
    assert recorded["answer"] == {"type": "choice", "other": "wait for the release"}


def test_a_datetime_without_an_offset_takes_the_answering_machines_zone() -> None:
    folded, _, _ = asking_flow({"type": "datetime"})
    recorded = answered(flow.decide(folded, answer("2026-12-24T09:00")))
    assert recorded["answer"]["value"] == "2026-12-24T09:00:00+11:00"


def test_taking_the_recommendation_records_it_marked_as_recommended() -> None:
    keep = {"answer": {"type": "choice", "value": ["keep"]}, "rationale": "the tests pass"}
    folded, _, _ = asking_flow(KEEP_DROP, keep)
    recorded = answered(flow.decide(folded, answer(None, recommended=True)))
    assert recorded == {"answer": keep["answer"], "role": "director", "recommended": True}


def test_taking_a_recommendation_there_isnt_is_refused() -> None:
    folded, _, ask = asking_flow()
    refusal = refusal_of(flow.decide(folded, answer(None, recommended=True)))
    assert refusal.code == "question.no-recommendation"
    assert refusal.details == {"performance": PERF, "run": ask.run_id}


def test_a_recommendation_a_today_bound_has_since_passed_is_refused_naming_the_bounds() -> None:
    stale = {"answer": {"type": "date", "value": "2026-12-10"}, "rationale": "before the freeze"}
    folded, _, _ = asking_flow({"type": "date", "min": "today"}, stale)
    refusal = refusal_of(flow.decide(folded, answer(None, recommended=True)))
    assert refusal.code == "question.invalid-answer"
    assert "2026-12-11" in refusal.details["valid"]
    assert "2026-12-10" not in str(refusal.details)


def test_an_agent_answering_is_refused_naming_the_role() -> None:
    folded, _, _ = asking_flow()
    refusal = refusal_of(flow.decide(folded, answer("yes", holder=BOT)))
    assert refusal.code == "question.not-a-holder"
    assert refusal.details == {"role": "director", "kind": "agent"}
    assert "only a person holds director" in refusal.problem


def test_the_holder_is_checked_before_the_value() -> None:
    folded, _, _ = asking_flow()
    refusal = refusal_of(flow.decide(folded, answer("maybe", holder=BOT)))
    assert refusal.code == "question.not-a-holder"


# The other commands while asking (D9)


def test_resume_while_asking_is_refused_naming_question_and_answer() -> None:
    folded, _, ask = asking_flow()
    refusal = refusal_of(flow.decide(folded, Resume(perf(), DUE, now=True)))
    assert refusal.code == "performance.asking"
    assert refusal.details == {"performance": PERF, "run": ask.run_id}
    assert f"troupe question {SHORT}" in refusal.fix
    assert f"troupe answer {SHORT}" in refusal.fix


@pytest.mark.parametrize("command", [Approve, Reject])
def test_approve_and_reject_while_asking_are_refused_naming_answer_and_discard(
    command: type[Approve] | type[Reject],
) -> None:
    folded, _, _ = asking_flow()
    refusal = refusal_of(flow.decide(folded, command(perf())))
    assert refusal.code == "gate.no-cue"
    assert f"troupe answer {SHORT}" in refusal.fix
    assert f"troupe discard {SHORT}" in refusal.fix
    assert "resume" not in refusal.fix


def test_accept_while_asking_is_refused_waiting_with_no_instant() -> None:
    folded, _, ask = asking_flow()
    refusal = refusal_of(flow.decide(folded, Accept(perf())))
    assert refusal.code == "performance.waiting"
    assert refusal.details == {"performance": PERF, "run": ask.run_id}
    assert f"troupe answer {SHORT}" in refusal.fix


def test_accept_naming_a_run_of_an_asking_flow_is_settled_whole_naming_answer() -> None:
    folded, writer, _ = asking_flow()
    refusal = refusal_of(flow.decide(folded, Accept(named(writer))))
    assert refusal.code == "performance.settled-whole"
    assert f"troupe answer {SHORT}" in refusal.fix


def test_discard_while_asking_discards_the_work_cancels_the_ask_and_rejects() -> None:
    folded, writer, ask = asking_flow()
    decision = allowed(flow.decide(folded, Discard(perf())))
    assert emitted(decision) == [
        (writer.run_id, "discard_changes", {"whole": True, "unanswered": False}),
        (ask.run_id, "end_tool", {"outcome": {"outcome": "cancelled"}, "output": None}),
        (PERF, "end", {"outcome": "rejected"}),
    ]


def test_diff_while_asking_shows_the_work_so_far() -> None:
    folded, writer, _ = asking_flow()
    decision = allowed(flow.decide(folded, Diff(perf())))
    assert decision.result == {"run": writer.run_id, "diff": f"sha256:{1:064x}"}


def test_diff_of_a_flow_asking_before_any_work_says_there_is_none_so_far() -> None:
    folded = state([ask_run(1, question(YES_NO))], steps=2)
    refusal = refusal_of(flow.decide(folded, Diff(perf())))
    assert refusal.code == "run.not-a-worktree"
    assert "asks director a question at step 1" in refusal.problem
    assert f"troupe answer {SHORT}" in refusal.fix


# Answering a performance that asks nothing (D9)


def _waiting_at_a_gate() -> list[RunView]:
    return [actor_run(1, cue="director")]


def _paused_on_a_wait() -> list[RunView]:
    wait = RunView(
        f"{2:08x}-2222-4222-8222-222222222222",
        started={"step": 2, "tool": {"name": "wait", "inputs": {}}},
        pause={"cue": {"kind": "time", "until": "2026-12-05T14:32:00+11:00"}, "pausedAt": AT},
        performance=PERF,
    )
    return [actor_run(1, settled="approved"), wait]


def _answered_already() -> list[RunView]:
    return [actor_run(1, settled="approved"), ask_run(2, question(YES_NO), ended="succeeded")]


@pytest.mark.parametrize(
    ("runs", "outcome", "names"),
    [
        (_paused_on_a_wait(), None, f"troupe resume {SHORT}"),
        (_waiting_at_a_gate(), None, f"troupe approve {SHORT}"),
        (_answered_already(), None, None),
        ([actor_run(1, settled="accepted")], "completed", "Nothing more can be done"),
    ],
)
def test_answering_a_performance_that_asks_nothing_is_refused_with_its_states_fix(
    runs: list[RunView], outcome: str | None, names: str | None
) -> None:
    refusal = refusal_of(flow.decide(state(runs, outcome=outcome), answer("yes")))
    assert refusal.code == "performance.not-asking"
    assert refusal.details == {"performance": PERF}
    if names is not None:
        assert names in refusal.fix
    assert "troupe answer" not in refusal.fix
