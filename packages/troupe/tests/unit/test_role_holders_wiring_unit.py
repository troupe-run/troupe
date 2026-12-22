"""How who answers and whether they hold the role are passed along, from the command to the record
(role-holders design D2, D3, D5): each piece the handlers hand on, checked where it's handed on."""

import asyncio
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest

from troupe.core import people
from troupe.core.client import messages as m
from troupe.core.events.decider import HOLDER, Emit
from troupe.core.identity import Identity
from troupe.core.runs import acting, flow, handling
from troupe.core.runs import answer as answering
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


def test_an_approval_that_isnt_troupes_landing_entry_is_a_bug_naming_its_role() -> None:
    emit = Emit(UUID(RUN), "accept_changes", {}, approved_as="qa")
    with pytest.raises(
        TypeError, match=r"^an approval as qa that isn't troupe's landing entry: Emit"
    ):
        handling._approval(emit, "qa", "2026-12-20T00:00:00.000Z")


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


# A landing conflict's settle: whether the person settling holds its role, by config now
# (remove-gates design D5); anyone may settle it.


def _emit(arguments: dict[str, Any]) -> Emit:
    return Emit(UUID(RUN), "accept_changes", arguments)


@pytest.mark.parametrize("held", [True, False])
def test_a_settle_that_asks_records_whether_the_person_holds_its_role(
    monkeypatch: pytest.MonkeyPatch, *, held: bool
) -> None:
    from troupe.core.config import stream

    asked: list[tuple[object, object, str]] = []

    def holds(config: object, who: object, role: str) -> bool:
        asked.append((config, who, role))
        return held

    config: dict[str, Any] = {"people": {}}
    monkeypatch.setattr(stream, "read", lambda _: SimpleNamespace(config=config))
    monkeypatch.setattr(people, "holds", holds)
    store = cast("Any", SimpleNamespace(identify=lambda: ADA))
    decided = cast("Any", SimpleNamespace(emits=(_emit({"role": "director", "holder": HOLDER}),)))
    assert handling._holder(store, decided) == {HOLDER.name: held}
    assert asked == [(config, ADA.id, "director")]


def test_a_settle_that_asks_nothing_reads_no_config() -> None:
    store = cast("Any", SimpleNamespace(identify=lambda: pytest.fail("read who settles")))
    decided = cast("Any", SimpleNamespace(emits=(_emit({"role": "director"}), _emit({}))))
    assert handling._holder(store, decided) == {}


def test_troupe_s_landing_entry_is_troupe_s_own_with_no_holder() -> None:
    emit = Emit(
        UUID(RUN),
        "accept_changes",
        {},
        approved_as="troupe",
        approval_landing={"outcome": "conflict", "files": ["NOTES.md"]},
    )
    entry = handling._approval(emit, "troupe", "2026-12-20T00:00:00.000Z")
    assert entry.actor == acting.troupe_actor()
    assert entry.role == "troupe"
    assert "holder" not in entry.to_data()
    assert entry.landing == {"outcome": "conflict", "files": ["NOTES.md"]}


@pytest.mark.parametrize("method", ["discard_changes", "end", "exit"])
def test_an_approval_on_an_event_that_lands_no_work_is_a_bug(method: str) -> None:
    # Approvals come only from exits and the landing check (spec: lineage; remove-gates D6).
    emit = Emit(UUID(RUN), method, {}, approved_as="troupe", approval_landing={"outcome": "clean"})
    with pytest.raises(TypeError, match=r"^an approval on an event that lands no work: Emit"):
        handling.record(cast("Any", None), [emit], {}, {})
