"""The flow decider for a performance that asks a question (spec: questions, "The flow decider has
an asking phase", "A question is answered once, in its home, by its role's holder"; questions
design D9, D10): what answer, resume, discard, diff and accept may do while an
ask step waits for its answer, and answer's refusal when nothing is asked. ``flow.decide`` hands
an asking performance here, beside ``flow_paused``, whose discard and diff it shares.

Deciding stays pure: who answers, and the clock and zone the answer is read with, come in on the
command, as resume's instant does.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from troupe.core import people
from troupe.core.events.decider import Allowed, Continue, Emit, Refusal
from troupe.core.notices import QUESTION_TIMED_OUT, Notice
from troupe.core.questions import record
from troupe.core.questions.limits import Limit
from troupe.core.runs import acting
from troupe.core.runs.flow import (
    Accept,
    Answer,
    Command,
    Diff,
    Discard,
    FlowState,
    Resume,
    _named,
    settled_whole_refusal,
    step_name,
)
from troupe.core.runs.flow_paused import (
    deadline_route,
    diff_while_waiting,
    discard_paused,
    ends_with,
    exit_taken,
    paused_fix,
    role_of,
    scratch_removed,
    state_said,
    stopped,
)
from troupe.core.runs.projections import RunView
from troupe.core.runs.routes import DONE, TIMEOUT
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
        f"{step_name(asking)}"
    )


def asking(state: FlowState, command: Command) -> Allowed | Refusal:
    """An asking performance: answer carries it on, discard ends it, diff shows its work so far;
    resume is refused with ``performance.asking``, and accept is refused,
    naming answer and discard (D9)."""
    asked = state.latest
    match command:
        case Answer():
            return _answer(state, asked, command)
        case Resume(_, at, now, recording, changes):
            return _resume(state, asked, at, now=now, recording=recording, changes=changes)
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
    """An answer, checked in order: an agent is refused whatever it gives; then someone who
    doesn't hold the question's role, unless they override; then the value (spec: questions,
    "Answering for a role you don't hold needs --override"; role-holders design D3)."""
    question = question_of(asked)
    holder = command.holder
    if holder.kind != "human":
        return Refusal(
            "question.not-a-holder",
            f"An {holder.kind} can't answer for {question.to}: for now, only a person can answer "
            "for a role.",
            "Answer as a person: unset TROUPE_ACTOR, or set it to human:<id>.",
            {"role": question.to, "kind": holder.kind},
        )
    held = people.holds(command.config, holder.id, question.to)
    if not held and not command.override:
        return _not_held(state, question.to, command.config)
    value = _value(state, question, command)
    if isinstance(value, Refusal):
        return value
    by = f"{holder.kind}:{holder.id}"
    return _answered(state, asked, _Answered(value, command.reason, by, command.recommended, held))


def _not_held(state: FlowState, role: str, config: Mapping[str, Any]) -> Refusal:
    """The refusal of an answer for ``role`` from someone who doesn't hold it and didn't give
    ``--override``, naming the role's holders (role-holders design D4)."""
    holders = people.holders(config, role)
    return Refusal(
        "question.not-held",
        f"{state.short} is for {role} ({people.holders_said(role, holders)}); you don't hold "
        f"{role}.",
        "Add --override to answer anyway: roles say whom to ask, and anyone may answer in their "
        "place, recorded as an override.",
        {"role": role, "holders": list(holders)},
    )


@dataclass(frozen=True)
class _Answered:
    """An answer as the ask run records it: the typed value, its reason, who gave it (their
    identity's ``kind:id``), whether it was the recommendation and whether they held the role.
    ``troupe``: it's troupe's, taken after the deadline, so its event carries troupe's lineage
    (question-timeouts D6), and ``holder`` is None: troupe's answer says nothing about holding
    the role, so its event leaves it out (role-holders design D5)."""

    value: values.Value
    reason: str
    by: str
    recommended: bool
    holder: bool | None
    troupe: bool = False


def _answered(state: FlowState, asked: RunView, answer: _Answered) -> Allowed:
    """The answer, the ask run's end with it as output, and the performance's end when that was
    its last step: what an answer and a recommendation taken after the deadline both record. An
    agent's question records only the answer, and its run is carried on as the same run, its
    step re-entered with the ask's output as the call's result (mid-step-ask design D7, D8)."""
    question = question_of(asked)
    run = UUID(asked.run_id)
    output: running.Output = {
        "answer": Shaped(VALUE, answer.value.to_data()),
        "reason": values.TextValue(answer.reason),
        "by": values.TextValue(answer.by),
        "role": values.TextValue(question.to),
    }
    answered = Emit(
        run,
        "answer",
        {
            "answer": answer.value.to_data(),
            "role": question.to,
            "holder": answer.holder,
            "recommended": answer.recommended,
        },
        lineage="troupe" if answer.troupe else "command",
    )
    result: dict[str, Any] = {"run": asked.run_id, "answer": answer.value.to_data()}
    if answer.troupe:
        result["troupeReason"] = answer.reason
    if asked.tool is None:
        return Allowed(
            emits=(answered,),
            then=Continue("re-enter", {"run": asked.run_id, "output": running.output_data(output)}),
            result=result,
        )
    choosable = state.routes.choosable(step_name(asked)) if state.routes is not None else []
    chosen = _chosen(answer) if len(choosable) > 1 else None
    exit_ = str(chosen["exit"]) if chosen is not None else DONE
    ending: dict[str, Any] = {
        "outcome": {"outcome": "succeeded"},
        "output": running.output_data(output),
    }
    if chosen is not None:
        ending |= {"choosable": choosable, "chosen": chosen}
    # Its route may meet a visit limit: the step exits failed then (step-loops design D2).
    exit_, stop = exit_taken(state, asked, exit_)
    result["exit"] = exit_
    emits = [
        answered,
        # Troupe's failed at a visit limit, whoever answered (step-loops design D2).
        Emit(run, "end_tool", stopped(ending, stop), exited_as="troupe" if stop else None),
        *ends_with(state, asked, exit_),
    ]
    return Allowed(
        emits=tuple(emits), then=Continue("carry-on", {"run": asked.run_id}), result=result
    )


def _chosen(answer: _Answered) -> dict[str, Any] | None:
    """The exit an ask step's answer chooses, with its reason (step-exits design D5): yes or no,
    or the one option chosen; config gives a step with exits to choose only those answers."""
    value = answer.value
    picked: str
    if isinstance(value, values.YesNoValue):
        picked = value.value
    elif isinstance(value, values.ChoiceValue) and len(value.chosen) == 1:
        picked = value.chosen[0]
    else:
        return None
    return {"exit": picked, "reason": answer.reason}


def deadline_text(until: datetime) -> str:
    """A question's deadline as troupe's own record writes it: the instant with the offset it was
    recorded with, to the minute, such as ``2026-12-07 09:00+11:00``. A record, so it doesn't
    change with the reader's zone (question-timeouts design D6)."""
    offset = until.strftime("%z")
    return f"{until:%Y-%m-%d %H:%M}{offset[:3]}:{offset[3:]}"


def _resume(
    state: FlowState,
    asked: RunView,
    at: datetime,
    *,
    now: bool,
    recording: Callable[[], values.Recording] | None,
    changes: Mapping[str, Any] | None = None,
) -> Allowed | Refusal:
    """Resume on a question (spec: question-limits, "Resume before a question's deadline is
    refused", "After the deadline, resume can take the recommendation", "After the deadline, resume
    can fail the step"; question-timeouts design D6). ``--now`` never cuts a question short."""
    question = question_of(asked)
    limit = question.limit
    if limit is None or not limit.overdue(at):
        return _not_yet(state, asked, limit, now=now)
    until = deadline_text(limit.until)
    if limit.settings.on_timeout in (None, "fail"):
        # An ask step's deadline takes its timeout exit (step-exits D9), as a limit that fails.
        return _fails(
            state, asked, limit, None, f"no answer by {until}; the step exited timeout", changes
        )
    recommendation = question.recommendation
    if recommendation is None:  # config refused it, and recording raised: a fault
        raise TypeError(f"run {asked.run_id}'s limit takes a recommendation it doesn't have")
    if recording is None:
        raise TypeError("resume decides a question's recommendation with a recording")
    try:
        # As `troupe answer --recommended` does: a today bound may have moved past it since it
        # was asked (owner, 2026-12-08, on #709).
        values.check(
            question.answer,
            recommendation.answer,
            field="recommendation.answer",
            recording=recording(),
        )
    except values.Refused as refused:
        return _fails(
            state,
            asked,
            limit,
            f"its time limit takes the recommendation, but the recommendation {refused.problem} "
            f"now (it takes {refused.valid}), so",
            f"no answer by {until}; the recommendation no longer fits, so the step exited timeout",
            changes,
        )
    reason = f"no answer by {until}; took the recommendation"
    by = f"system:{acting.troupe_actor().id}"
    return _answered(
        state, asked, _Answered(recommendation.answer, reason, by, True, None, troupe=True)
    )


def _fails(
    state: FlowState,
    asked: RunView,
    limit: Limit,
    cause: str | None,
    reason: str,
    changes: Mapping[str, Any] | None = None,
) -> Allowed:
    """troupe's ``question.timed-out`` notice, saying ``cause``, if any, then what the step's
    ``timeout`` exit does, then the ask run's failed end, and the performance's when that exit
    ends it: what resume records after the deadline when the limit fails the step, or would take a
    recommendation that no longer fits (question-timeouts D6; step-exits D9). Resume then routes
    by the exit the end records. An
    agent's question ends its run with the runner end ``failed`` and ``changes``, its worktree's
    work as resume captured it, so it waits for accept or discard; and removes the scratch
    directory it kept, as discard does (mid-step-ask design D9)."""
    question = question_of(asked)
    route = deadline_route(state, asked)
    said = route.said if cause is None else f"{cause} {route.said}"
    step = step_name(asked)
    which = (
        f"question step {step} asked"
        if asked.tool is not None
        else f"question {asked.name} asked at step {step}"
    )
    notice = Notice(
        QUESTION_TIMED_OUT,
        problem=f"No answer by {deadline_text(limit.until)}, the deadline of the {which} "
        f'("{question.headline}"): {said}.',
        fix=route.fix,
        details={"until": _instant(limit)},
    )
    run = UUID(asked.run_id)
    # The deadline's timeout exit is troupe's, whoever carried the performance on (D4).
    ended = (
        Emit(
            run,
            "end_tool",
            stopped({"outcome": {"outcome": "failed"}, "output": None}, route.stop),
            exited_as="troupe",
        )
        if asked.tool is not None
        else Emit(
            run,
            "end",
            stopped(
                {
                    "outcome": {"outcome": "failed"},
                    "recording": None,
                    "changes": dict(changes) if changes is not None else None,
                    **role_of(state, asked),
                },
                route.stop,
            ),
            exited_as="troupe",
        )
    )
    return Allowed(
        emits=(
            Emit(run, "notice", {"notice": notice.to_data()}, lineage="troupe"),
            ended,
            *route.ends,
        ),
        effects=scratch_removed(asked),
        result={
            "run": asked.run_id,
            "failed": True,
            "exit": TIMEOUT,
            "troupeReason": reason,
            "notice": notice.to_data(),
        },
    )


def _instant(limit: Limit) -> str:
    return str(limit.to_data()["until"])


def _not_yet(state: FlowState, asked: RunView, limit: Limit | None, *, now: bool) -> Refusal:
    """``performance.asking``: a question with no limit, or before its deadline, isn't carried
    on by resume, ``--now`` included."""
    short = state.short
    waits = "it waits for an answer, not a time"
    details: dict[str, Any] = {"performance": state.performance, "run": asked.run_id}
    if limit is not None:
        waits = f"it waits for an answer until its deadline, {deadline_text(limit.until)}"
        details["until"] = _instant(limit)
    if now:
        waits += " (--now doesn't cut a question short)"
    return Refusal(
        "performance.asking",
        f"{_asking_said(state)}: {waits}.",
        f"See the question with troupe question {short}, then answer it: troupe answer "
        f"{short} <value> --reason TEXT.",
        details,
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
    if state.phase == "paused" and state.latest.person is not None:
        from troupe.core.runs import flow_person  # builds on this module (person-steps D4)

        said, fix = f"it {flow_person.waits_said(state.latest)}", paused_fix(state)
    elif state.phase == "paused":
        said, fix = "it's paused on a wait", paused_fix(state)
    else:
        said, fix = state_said(state)
    return Refusal(
        "performance.not-asking",
        f"Performance {state.performance} has no open question: {said}.",
        fix,
        {"performance": state.performance},
    )
