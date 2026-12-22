"""The flow decider for a performance that asks: the asking phase, and answer, resume, approve,
reject, accept, discard and diff while it asks (spec: questions, "The flow decider has an asking
phase", "Troupe answer records an answer checked against its type", "A question is answered once,
in its home, by its role's holder"; pauses, "Resume is decided by the flow's decider"; questions
design D9, D10). decide is pure, so these need no theatre and no git. Each refusal is built into its
error, which the protocol guard checks against the error catalogue."""

import zoneinfo
from datetime import UTC, datetime, timedelta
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
        started={"step": f"ask{step}", "seq": step, "tool": {"name": "ask", "inputs": {}}},
        ended=None if ended is None else {"outcome": {"outcome": ended}},
        pauses=[{"cue": {"kind": "answer", "question": asked}, "pausedAt": AT}],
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
    config: dict[str, Any] | None = None,
    override: bool = False,
) -> Answer:
    """An answer from ``holder``; with no ``config``, no people are configured, so whoever answers
    holds director, which the questions here are for."""
    return Answer(
        perf(), given, recommended, holder, recording, "looks fine", config or {}, override
    )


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
        (
            ask.run_id,
            "answer",
            {"answer": yes, "role": "director", "holder": True, "recommended": False},
        ),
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
    assert recorded == {
        "answer": keep["answer"],
        "role": "director",
        "holder": True,
        "recommended": True,
    }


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
    assert "for now, only a person can answer for a role" in refusal.problem


def test_the_holder_is_checked_before_the_value() -> None:
    folded, _, _ = asking_flow()
    refusal = refusal_of(flow.decide(folded, answer("maybe", holder=BOT)))
    assert refusal.code == "question.not-a-holder"


# Answering for a role you don't hold (spec: questions, "Answering for a role you don't hold needs
# --override", "An agent can't answer a question"; role-holders design D3, D4)

ADA_PERSON = {"emails": ["ada@example.com"], "roles": ["director"]}
SAM_HOLDS_QA: dict[str, Any] = {
    "roles": {"qa": {"description": "Checks behaviour before release"}},
    "people": {"sam": {"emails": ["sam@example.com"], "roles": ["qa"]}, "ada": ADA_PERSON},
}
SAM = Identity(kind="human", id="sam@example.com", source="vcs")
BOB = Identity(kind="human", id="bob@example.com", source="vcs")


def asking_qa() -> FlowState:
    """writer let go on, then an ask for qa."""
    writer = actor_run(1, settled="approved")
    ask = ask_run(2, {**question(YES_NO), "to": "qa"})
    return state([writer, ask], steps=3)


def test_someone_who_doesnt_hold_the_role_is_refused_naming_its_holders_and_the_flag() -> None:
    refusal = refusal_of(flow.decide(asking_qa(), answer("yes", config=SAM_HOLDS_QA)))
    assert refusal.code == "question.not-held"
    assert refusal.details == {"role": "qa", "holders": ["sam"]}
    assert refusal.problem == f"{SHORT} is for qa (held by sam); you don't hold qa."
    assert refusal.fix == (
        "Add --override to answer anyway: roles say whom to ask, and anyone may answer in their "
        "place, recorded as an override."
    )


def test_with_override_someone_who_doesnt_hold_the_role_is_recorded_as_not_a_holder() -> None:
    decision = flow.decide(asking_qa(), answer("yes", config=SAM_HOLDS_QA, override=True))
    assert answered(decision)["role"] == "qa"
    assert answered(decision)["holder"] is False


def test_a_holder_is_recorded_as_one_with_or_without_override() -> None:
    for override in (False, True):
        given = answer("yes", holder=SAM, config=SAM_HOLDS_QA, override=override)
        assert answered(flow.decide(asking_qa(), given))["holder"] is True


def test_a_role_nobody_holds_is_refused_saying_so() -> None:
    config = {**SAM_HOLDS_QA, "people": {"ada": ADA_PERSON}}
    refusal = refusal_of(flow.decide(asking_qa(), answer("yes", config=config)))
    assert refusal.details == {"role": "qa", "holders": []}
    assert "(nobody holds qa)" in refusal.problem


def test_an_identity_nobody_lists_is_refused_even_for_director_once_people_are_configured() -> None:
    folded, _, _ = asking_flow()
    refusal = refusal_of(flow.decide(folded, answer("yes", holder=BOB, config=SAM_HOLDS_QA)))
    assert refusal.code == "question.not-held"
    assert refusal.details == {"role": "director", "holders": ["ada"]}


def test_with_no_people_whoever_answers_for_director_holds_it() -> None:
    folded, _, _ = asking_flow()
    assert answered(flow.decide(folded, answer("yes", holder=BOB)))["holder"] is True


def test_an_agent_is_refused_even_with_override() -> None:
    given = answer("yes", holder=BOT, config=SAM_HOLDS_QA, override=True)
    assert refusal_of(flow.decide(asking_qa(), given)).code == "question.not-a-holder"


def test_holding_is_checked_after_the_agent_and_before_the_value() -> None:
    assert refusal_of(flow.decide(asking_qa(), answer("maybe", config=SAM_HOLDS_QA))).code == (
        "question.not-held"
    )
    overriding = answer("maybe", config=SAM_HOLDS_QA, override=True)
    assert refusal_of(flow.decide(asking_qa(), overriding)).code == "question.invalid-answer"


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
    assert "asks director a question at step ask1" in refusal.problem
    assert f"troupe answer {SHORT}" in refusal.fix


# Answering a performance that asks nothing (D9)


def _waiting_at_a_gate() -> list[RunView]:
    return [actor_run(1, cue="director")]


def _paused_on_a_wait() -> list[RunView]:
    wait = RunView(
        f"{2:08x}-2222-4222-8222-222222222222",
        started={"step": "wait", "seq": 2, "tool": {"name": "wait", "inputs": {}}},
        pauses=[{"cue": {"kind": "time", "until": "2026-12-05T14:32:00+11:00"}, "pausedAt": AT}],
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


# Resume by a question's limit (spec: question-limits, "Resume before a question's deadline is
# refused", "After the deadline, resume can take the recommendation", "After the deadline, resume
# can fail the step"; question-timeouts design D6)

UNTIL = datetime(2026, 12, 7, 9, 0, tzinfo=SYDNEY)
RECOMMEND_YES = {"answer": {"type": "yes-no", "value": "yes"}, "rationale": "the tests pass"}


def limited(
    on_timeout: str,
    *,
    steps: int = 3,
    answer: dict[str, Any] = YES_NO,
    recommendation: dict[str, Any] = RECOMMEND_YES,
) -> tuple[FlowState, RunView]:
    """writer let go on, then an ask with a limit until UNTIL, with reviewer to come."""
    asked = question(answer, recommendation)
    asked["limit"] = {
        "timeout": 172800,
        "timeoutSource": "step",
        "until": "2026-12-07T09:00:00+11:00",
        "onTimeout": on_timeout,
        "onTimeoutSource": "step",
    }
    ask = ask_run(2, asked)
    return state([actor_run(1, settled="approved"), ask], steps=steps), ask


def resuming(at: datetime) -> Resume:
    """resume at ``at``, its recording that instant in Sydney."""
    return Resume(perf(), at, recording=lambda: values.Recording(at, SYDNEY))


@pytest.mark.parametrize("on_timeout", ["recommendation", "fail"])
@pytest.mark.parametrize("now", [False, True])
def test_resume_a_second_before_the_deadline_is_refused_naming_it(
    on_timeout: str, now: bool
) -> None:
    folded, ask = limited(on_timeout)
    at = UNTIL - timedelta(seconds=1)
    refusal = refusal_of(flow.decide(folded, Resume(perf(), at, now=now)))
    assert refusal.code == "performance.asking"
    assert "until its deadline, 2026-12-07 09:00+11:00" in refusal.problem
    assert ("--now doesn't cut a question short" in refusal.problem) is now
    assert refusal.details == {
        "performance": PERF,
        "run": ask.run_id,
        "until": "2026-12-07T09:00:00+11:00",
    }


@pytest.mark.parametrize("late", [timedelta(0), timedelta(days=3)])
def test_resume_from_the_deadline_on_takes_the_recommendation_as_troupe(late: timedelta) -> None:
    folded, ask = limited("recommendation")
    decision = allowed(flow.decide(folded, resuming(UNTIL + late)))
    assert [(e.method, e.lineage) for e in decision.emits] == [
        ("answer", "troupe"),
        ("end_tool", "command"),
    ]
    assert answered(decision) == {
        "answer": {"type": "yes-no", "value": "yes"},
        "role": "director",
        "holder": None,  # troupe's answer says nothing about holding the role, left out (D5)
        "recommended": True,
    }
    reason = "no answer by 2026-12-07 09:00+11:00; took the recommendation"
    assert decision.result["troupeReason"] == reason
    [_, (_, _, ended)] = emitted(decision)
    output = ended["output"]
    assert output["reason"] == {"type": "text", "value": reason}
    assert output["by"]["value"].startswith("system:core@")
    assert decision.then == Continue("carry-on", {"run": ask.run_id})


def test_taking_the_recommendation_at_the_last_step_ends_the_performance() -> None:
    folded, _ = limited("recommendation", steps=2)
    decision = allowed(flow.decide(folded, resuming(UNTIL)))
    assert [e.method for e in decision.emits] == ["answer", "end_tool", "end"]


def test_resume_after_the_deadline_with_fail_fails_the_step_and_the_performance() -> None:
    folded, _ = limited("fail")
    decision = allowed(flow.decide(folded, Resume(perf(), UNTIL)))
    assert [(e.method, e.lineage) for e in decision.emits] == [
        ("notice", "troupe"),
        ("end_tool", "command"),
        ("end", "command"),
    ]
    [(_, _, noticed), (_, _, ended), (stream, _, over)] = emitted(decision)
    assert noticed["notice"]["code"] == "question.timed-out"
    assert noticed["notice"]["details"] == {"until": "2026-12-07T09:00:00+11:00"}
    assert f"troupe accept {SHORT}" in noticed["notice"]["fix"]
    assert f"troupe discard {SHORT}" in noticed["notice"]["fix"]
    assert ended == {"outcome": {"outcome": "failed"}, "output": None}
    assert (stream, over) == (PERF, {"outcome": "failed"})
    assert decision.then is None
    assert decision.result["failed"] is True


def test_an_answer_after_the_deadline_is_still_the_persons() -> None:
    folded, _ = limited("fail")
    decision = allowed(flow.decide(folded, answer("no")))
    first, *_ = decision.emits
    assert (first.method, first.lineage) == ("answer", "command")
    assert "troupeReason" not in decision.result


# A recommendation that no longer fits after the deadline fails the step (spec: question-limits;
# owner, 2026-12-08)

STALE_DATE = {"answer": {"type": "date", "value": "2026-12-06"}, "rationale": "before the freeze"}


def test_a_recommendation_a_today_bound_has_passed_fails_the_step_as_fail_would() -> None:
    folded, _ = limited(
        "recommendation", answer={"type": "date", "min": "today"}, recommendation=STALE_DATE
    )
    decision = allowed(flow.decide(folded, resuming(UNTIL + timedelta(days=1))))
    assert [(e.method, e.lineage) for e in decision.emits] == [
        ("notice", "troupe"),
        ("end_tool", "command"),
        ("end", "command"),
    ]
    [(_, _, noticed), (_, _, ended), (_, _, over)] = emitted(decision)
    notice = noticed["notice"]
    assert notice["code"] == "question.timed-out"
    assert "takes the recommendation, but the recommendation " in notice["problem"]
    assert "2026-12-08" in notice["problem"]  # what it takes now, as of the resume
    assert f"troupe accept {SHORT}" in notice["fix"]
    assert ended == {"outcome": {"outcome": "failed"}, "output": None}
    assert over == {"outcome": "failed"}
    assert decision.result["troupeReason"] == (
        "no answer by 2026-12-07 09:00+11:00; the recommendation no longer fits, so the time "
        "limit failed the step"
    )


def test_a_recommendation_that_still_fits_is_taken() -> None:
    fits = {"answer": {"type": "date", "value": "2026-12-20"}, "rationale": "after the freeze"}
    folded, _ = limited(
        "recommendation", answer={"type": "date", "min": "today"}, recommendation=fits
    )
    decision = allowed(flow.decide(folded, resuming(UNTIL + timedelta(days=1))))
    assert [e.method for e in decision.emits] == ["answer", "end_tool"]


@pytest.mark.parametrize(
    ("on_timeout", "at", "asks"),
    [
        ("fail", UNTIL, 0),
        ("recommendation", UNTIL - timedelta(seconds=1), 0),
        ("recommendation", UNTIL, 1),
    ],
)
def test_resume_asks_for_the_zone_only_to_check_a_recommendation_it_takes(
    on_timeout: str, at: datetime, asks: int
) -> None:
    folded, _ = limited(on_timeout)
    asked: list[datetime] = []

    def recording() -> values.Recording:
        asked.append(at)
        return values.Recording(at, SYDNEY)

    # Failing the step, or refusing before the deadline, never asks; taking one asks once.
    flow.decide(folded, Resume(perf(), at, recording=recording))
    assert len(asked) == asks
