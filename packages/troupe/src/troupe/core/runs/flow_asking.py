"""The flow decider for a performance that asks a question (spec: questions, "The flow decider has
an asking phase", "A question is answered once, in its home, by its role's holder"; questions
design D9, D10): what answer, resume, discard, diff, approve, reject and accept may do while an
ask step waits for its answer, and answer's refusal when nothing is asked. ``flow.decide`` hands
an asking performance here, beside ``flow_paused``, whose discard and diff it shares.

Deciding stays pure: who answers, and the clock and zone the answer is read with, come in on the
command, as resume's instant does.
"""

from typing import Any
from uuid import UUID

from troupe.core.events.decider import Allowed, Continue, Emit, Refusal
from troupe.core.questions import record
from troupe.core.runs.flow import (
    Accept,
    Answer,
    Approve,
    Command,
    Diff,
    Discard,
    FlowState,
    Reject,
    Resume,
    _named,
    _state_of,
    settled_whole_refusal,
    step_of,
)
from troupe.core.runs.flow_paused import (
    diff_while_waiting,
    discard_paused,
    ends_with,
    paused_fix,
    state_said,
)
from troupe.core.runs.projections import RunView
from troupe.core.tools import Shaped, running
from troupe_plugin_sdk import values

VALUE = "https://troupe.run/protocol/value.schema.json#/$defs/value"
"""The shape of the ask tool's ``answer`` output: a typed value."""


def asking_fix(state: FlowState) -> str:
    """What an asking performance allows: see the question, answer it, or discard it."""
    short = state.short
    return (
        f"troupe question {short} shows the question; troupe answer {short} <value> --reason TEXT "
        f"answers it; troupe discard {short} ends it and removes its work."
    )


def question_of(view: RunView) -> record.Question:
    """The question the run ``view`` waits on, as it was recorded."""
    cue = (view.pause or {}).get("cue") or {}
    return record.read(cue["question"])


def _asking_said(state: FlowState) -> str:
    asking = state.latest
    return (
        f"Performance {state.performance} asks {question_of(asking).to} a question at step "
        f"{step_of(asking)}"
    )


def asking(state: FlowState, command: Command) -> Allowed | Refusal:
    """An asking performance: answer carries it on, discard ends it, diff shows its work so far;
    resume is refused with ``performance.asking``, and approve, reject and accept are refused,
    naming answer and discard (D9)."""
    asked = state.latest
    match command:
        case Answer():
            return _answer(state, asked, command)
        case Resume(_):
            short = state.short
            return Refusal(
                "performance.asking",
                f"{_asking_said(state)}: it waits for an answer, not a time.",
                f"See the question with troupe question {short}, then answer it: troupe answer "
                f"{short} <value> --reason TEXT.",
                {"performance": state.performance, "run": asked.run_id},
            )
        case Approve(ref) | Reject(ref):
            view = _named(state, ref)
            return Refusal(
                "gate.no-cue",
                f"{_asking_said(state)}: there's no gate to answer.",
                asking_fix(state),
                {"run": view.run_id, "state": _state_of(view) or "waiting"},
            )
        case Accept(ref) if ref.kind == "run" and state.multi:
            return settled_whole_refusal(state, _named(state, ref), "accept")
        case Discard(ref) if ref.kind == "run" and state.multi:
            return settled_whole_refusal(state, _named(state, ref), "discard")
        case Accept(_):
            return Refusal(
                "performance.waiting",
                f"{_asking_said(state)}: its work is kept when the flow ends, not before.",
                asking_fix(state),
                {"performance": state.performance, "run": asked.run_id},
            )
        case Discard(_):
            return discard_paused(state, asked)
        case Diff(ref):
            return diff_while_waiting(state, ref, _asking_said(state), asking_fix(state))
    raise TypeError(f"no such command: {command!r}")


def _answer(state: FlowState, asked: RunView, command: Answer) -> Allowed | Refusal:
    question = question_of(asked)
    holder = command.holder
    if holder.kind != "human":
        return Refusal(
            "question.not-a-holder",
            f"An {holder.kind} can't answer for {question.to}: until roles config, only a person "
            f"holds {question.to}.",
            "Answer as a person: unset TROUPE_ACTOR, or set it to human:<id>.",
            {"role": question.to, "kind": holder.kind},
        )
    value = _value(state, question, command)
    if isinstance(value, Refusal):
        return value
    run = UUID(asked.run_id)
    output: running.Output = {
        "answer": Shaped(VALUE, value.to_data()),
        "reason": values.TextValue(command.reason),
        "by": values.TextValue(f"{holder.kind}:{holder.id}"),
        "role": values.TextValue(question.to),
    }
    emits = [
        Emit(
            run,
            "answer",
            {"answer": value.to_data(), "role": question.to, "recommended": command.recommended},
        ),
        Emit(
            run,
            "end_tool",
            {"outcome": {"outcome": "succeeded"}, "output": running.output_data(output)},
        ),
        *ends_with(state, asked),
    ]
    return Allowed(
        emits=tuple(emits),
        then=Continue("carry-on", {"run": asked.run_id}),
        result={"run": asked.run_id, "answer": value.to_data()},
    )


def _value(state: FlowState, question: record.Question, command: Answer) -> values.Value | Refusal:
    """The answer as its type reads it with the answering machine's clock and zone, or the
    refusal: no recommendation to take, or a value the type doesn't take (D10)."""
    short = state.short
    try:
        if command.recommended:
            if question.recommendation is None:
                return Refusal(
                    "question.no-recommendation",
                    f"{_asking_said(state)}, with no recommendation to take.",
                    f"Give the answer itself: troupe answer {short} <value> --reason TEXT "
                    f"(troupe question {short} shows what it takes).",
                    {"performance": state.performance, "run": state.latest.run_id},
                )
            taken = question.recommendation.answer
            values.check(question.answer, taken, field="answer", recording=command.recording)
            return taken
        if command.given is None:
            raise TypeError("an answer gives a value, or takes the recommendation")
        return values.parse(
            question.answer, command.given, field="answer", recording=command.recording
        )
    except values.Refused as refused:
        details: dict[str, Any] = {"field": refused.field, "valid": refused.valid}
        return Refusal(
            "question.invalid-answer",
            f"That answer {refused.problem}: valid answers are {refused.valid}.",
            f"Answer with one it takes: troupe answer {short} <value> --reason TEXT (troupe "
            f"question {short} shows the question).",
            details,
        )


def not_asking_refusal(state: FlowState) -> Refusal:
    """answer, or question, naming a performance that asks nothing, with a fix for the state it's
    in (D9): a second answer comes here too, since once answered it asks nothing."""
    if state.phase == "paused":
        said, fix = "it's paused on a wait", paused_fix(state)
    else:
        said, fix = state_said(state)
    return Refusal(
        "performance.not-asking",
        f"Performance {state.performance} has no open question: {said}.",
        fix,
        {"performance": state.performance},
    )
