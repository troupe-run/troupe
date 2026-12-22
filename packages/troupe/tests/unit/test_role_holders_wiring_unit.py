"""How who answers and whether they hold the role are passed along, from the command to the record
(role-holders design D2, D3, D5): each piece the handlers hand on, checked where it's handed on."""

import asyncio
import contextlib
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest

from troupe.core.client import messages as m
from troupe.core.events.decider import HOLDER, Emit
from troupe.core.identity import Identity
from troupe.core.runs import answer as answering
from troupe.core.runs import carry_on, flow, gate, handling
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


# A flow's step before its last, approved: carry_on asks who answers, then records the approval
# with whether they hold the role (role-holders design D3, D5).


def _nothing(*_: object, **__: object) -> None:
    return None


def _quiet(*_: object, **__: object) -> contextlib.nullcontext[None]:
    return contextlib.nullcontext()


@pytest.mark.parametrize("held", [True, False])
def test_letting_a_step_go_on_records_its_approval_with_whether_it_was_held(
    monkeypatch: pytest.MonkeyPatch, *, held: bool
) -> None:
    seen: dict[str, Any] = {}

    def checked_record(*args: Any) -> tuple[object, object]:  # noqa: ANN401
        seen["args"] = args
        return object(), object()

    again = SimpleNamespace(performance="the performance")
    decided = SimpleNamespace(emits=("an emit",))
    command = SimpleNamespace(in_performance=lambda performance: ("command in", performance))
    monkeypatch.setattr(carry_on, "directory_lock", _quiet)
    monkeypatch.setattr(carry_on, "settle_lock", _nothing)
    monkeypatch.setattr(carry_on, "read_state", lambda *_: (again, "local"))
    monkeypatch.setattr(carry_on, "run_checks", _nothing)
    monkeypatch.setattr(carry_on, "refuse_unless_allowed", lambda _: decided)
    monkeypatch.setattr(flow, "decide", _nothing)
    monkeypatch.setattr(carry_on, "Effects", lambda *_: SimpleNamespace(do=None, notice=None))
    monkeypatch.setattr(carry_on, "checked_record", checked_record)
    monkeypatch.setattr(carry_on, "run_effects", _nothing)
    store = object()
    prepared = SimpleNamespace(store=store, session=SimpleNamespace(theatre="t"), backends=None)
    ref = cast("Any", SimpleNamespace(performance="p", run=RUN))
    carry_on._let_go_on(cast("Any", prepared), ref, cast("Any", command), held)
    assert seen["args"] == (
        store,
        ("an emit",),
        ("command in", "the performance"),
        {HOLDER.name: held},
    )


@pytest.mark.parametrize(("override", "overriding"), [(True, True), (None, False)])
@pytest.mark.parametrize("held", [True, False])
def test_carrying_a_flow_on_asks_who_answers_then_lets_it_go_on_with_whether_they_hold_it(
    monkeypatch: pytest.MonkeyPatch, override: bool | None, *, overriding: bool, held: bool
) -> None:
    seen: dict[str, Any] = {}
    store = SimpleNamespace(command=lambda **asked: ("command", asked))

    def answerer(*args: Any, **kwargs: Any) -> tuple[Identity, bool]:  # noqa: ANN401
        seen["answerer"] = (args, kwargs)
        return ADA, held

    def let_go_on(*args: Any) -> None:  # noqa: ANN401
        seen["let go on"] = args
        raise Stop

    async def prepare(*_: object) -> object:
        return prepared

    async def remaining(*_: object) -> object:
        return SimpleNamespace(
            name="release",
            steps={},
            direction="",
            inputs={},
            after=lambda _: ("next", "done"),
            from_=lambda _: [],
        )

    view = SimpleNamespace(run_id=RUN, workspace={"base": "b"}, changes=lambda: {"diff": "d"})
    state = SimpleNamespace(run=lambda _: view, performance="the performance")
    prepared = SimpleNamespace(store=store)
    backends = SimpleNamespace(
        event_store=lambda _: store, artifact_store=lambda _: SimpleNamespace(read=lambda _: b"")
    )
    monkeypatch.setattr(flow, "step_of", lambda _: 1)
    monkeypatch.setattr(flow, "decide", _nothing)
    monkeypatch.setattr(flow, "Approve", _nothing)
    monkeypatch.setattr(gate, "answerer", answerer)
    monkeypatch.setattr(carry_on, "prepare", prepare)
    monkeypatch.setattr(carry_on, "remaining", remaining)
    monkeypatch.setattr(carry_on, "changed_files", lambda _: [])
    monkeypatch.setattr(carry_on, "stopped_says", _quiet)
    monkeypatch.setattr(carry_on, "claim_performance", _quiet)
    monkeypatch.setattr(carry_on, "pinned_ref", lambda *_: "pinned")
    monkeypatch.setattr(carry_on, "read_state", lambda *_: ("fresh", "local"))
    monkeypatch.setattr(carry_on, "checks_for", _nothing)
    monkeypatch.setattr(carry_on, "run_checks", _nothing)
    monkeypatch.setattr(carry_on, "refuse_unless_allowed", _nothing)
    monkeypatch.setattr(carry_on, "_let_go_on", let_go_on)
    request = m.ApproveRequest(run=RUN, reason="fine", override=override)
    session = SimpleNamespace(theatre="t", cancel=SimpleNamespace(requested=False))
    decided = SimpleNamespace(result={"run": RUN, "role": "qa"})
    with pytest.raises(Stop):
        asyncio.run(
            carry_on._carry_on(
                request,
                cast("Any", session),
                cast("Any", None),
                cast("Any", backends),
                cast("Any", None),
                cast("Any", state),
                cast("Any", decided),
            )
        )
    args, kwargs = seen["answerer"]
    assert args == (store, RUN, "qa")
    assert kwargs == {"override": overriding, "command": "approve"}
    assert kwargs["override"] is overriding
    command = ("command", {"via": "cli", "actor": ADA, "reason": "fine"})
    assert seen["let go on"] == (prepared, "pinned", command, held)
    assert seen["let go on"][3] is held
