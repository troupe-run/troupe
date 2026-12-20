"""How who answers and whether they hold the role are passed along, from the command to the record
(role-holders design D2, D3, D5): each piece the handlers hand on, checked where it's handed on."""

import asyncio
from typing import Any, cast
from uuid import UUID

import pytest

from troupe.core.client import messages as m
from troupe.core.events.decider import HOLDER, Emit
from troupe.core.identity import Identity
from troupe.core.runs import answer as answering
from troupe.core.runs import flow, gate, handling
from troupe.core.runs.resume import Answerer, Paused

RUN = "6c1e2a3b-0000-4000-8000-000000000001"
ADA = Identity(kind="human", id="ada@example.com", source="env")


class Stop(Exception):  # noqa: N818 - a sentinel that ends the call where the test has seen enough
    pass


def test_checked_record_hands_record_the_plan_ready_checked_and_the_given_holder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan, recorded = object(), cast("dict[str, Any]", {})

    def record(*args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        recorded["args"], recorded["kwargs"] = args, kwargs

    monkeypatch.setattr(handling, "recordable", lambda *_: plan)
    monkeypatch.setattr(handling, "record", record)
    store = cast("Any", object())
    ready, write = handling.checked_record(store, (), cast("Any", {}), {HOLDER.name: False})
    ready()
    write({"apply": ["a.txt"]})
    assert recorded["kwargs"] == {"checked": plan}
    assert recorded["args"][2] == {"apply": ["a.txt"], HOLDER.name: False}


def test_an_approval_with_no_holder_is_a_bug_naming_its_role() -> None:
    emit = Emit(UUID(RUN), "approve_changes", {}, approved_as="qa")
    with pytest.raises(TypeError, match=r"^an approval as qa with no holder: Emit"):
        handling._approval(emit, "qa", cast("Any", None), {}, "2026-12-20T00:00:00.000Z")


@pytest.mark.parametrize(
    ("command", "request_type", "result_type", "approve"),
    [
        (gate._approve, m.ApproveRequest, m.AcceptResult, True),
        (gate._reject, m.RejectRequest, m.DiscardResult, False),
    ],
    ids=["approve", "reject"],
)
def test_approve_and_reject_hand_the_handler_their_announcer_and_who_answers(
    monkeypatch: pytest.MonkeyPatch,
    command: Any,  # noqa: ANN401
    request_type: Any,  # noqa: ANN401
    result_type: Any,  # noqa: ANN401
    *,
    approve: bool,
) -> None:
    seen: dict[str, Any] = {}

    def answer(*args: Any, **kwargs: Any) -> object:  # noqa: ANN401
        seen["args"], seen["kwargs"] = args, kwargs
        return object.__new__(result_type)

    monkeypatch.setattr(handling, "answer", answer)
    request = request_type(run=RUN, override=True)
    announce, read = (lambda _: None), cast("Any", object())
    extra = {"read": read} if approve else {}
    command(request, "session", "backends", announce, **extra)
    assert seen["args"] == (request, "session", "backends", announce)
    who = seen["kwargs"].pop("holder")
    verb = "approve" if approve else "reject"
    assert (who.func, who.keywords) == (gate.answerer, {"override": True, "command": verb})
    assert seen["kwargs"] == {"approve": approve, **extra}
    assert seen["kwargs"]["approve"] is approve


def test_an_answer_is_decided_with_who_answers_their_config_and_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Paused] = {}
    recording = object()

    async def carry_on_paused(paused: Paused, *_: object) -> object:
        seen["paused"] = paused
        raise Stop

    monkeypatch.setattr(answering, "carry_on_paused", carry_on_paused)
    monkeypatch.setattr(answering, "machine_recording", lambda _: recording)
    request = m.AnswerRequest(run=RUN, value="yes", reason="fine", override=True)
    with pytest.raises(Stop):
        asyncio.run(answering.answer(request, cast("Any", None), cast("Any", None)))
    paused = seen["paused"]
    assert paused.identify is True
    ref = cast("Any", object())
    config: dict[str, Any] = {"people": {}}
    decided = paused.command(ref, Answerer(ADA, config))
    assert decided == flow.Answer(
        ref, "yes", False, ADA, cast("Any", recording), "fine", config, override=True
    )
    assert decided.ref is ref
    assert decided.recording is recording
    assert decided.override is True
