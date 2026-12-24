"""Who holds the role a question or a landing conflict waits for, and whether the reader does (spec:
status-and-logs, "Status names the holders of each waiting item's role"; status-holders design D2,
D6).

A query builds one ``Reader``: config as it stands now, since holders are today's, never history's,
and the identity of whoever runs the query. ``Reader.holding`` answers for one role through
``troupe.core.people``, the one place that decides whether an identity holds a role.
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Protocol

from troupe.core import people
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe_plugin_sdk.messages import Message

__all__ = ["Holding", "Reader", "carried_with_waits", "listed", "reader", "with_waits"]


class _Waiting(Protocol):
    """An open question or cue, as status lists it."""

    @property
    def yours(self) -> bool: ...


@dataclass(frozen=True)
class Holding:
    """A role's holders, by handle in handle order, and whether the reader holds it."""

    holders: list[str]
    yours: bool


@dataclass(frozen=True)
class Reader:
    """Whoever runs a query: config now, their identity's raw value (None when the identity chain
    resolves nobody), and the handle of the person it maps to."""

    config: Mapping[str, Any]
    identity: str | None

    @property
    def you(self) -> str | None:
        """The handle of the person the reader maps to; None when they map to none."""
        return None if self.identity is None else people.person_for(self.config, self.identity)

    def holding(self, role: str) -> Holding:
        """``role``'s holders, and whether the reader holds it. When troupe can't tell who they
        are, nothing is theirs once people are configured; with none, ``director`` still is,
        whoever runs troupe, so it reads as before people existed."""
        yours = people.holds(self.config, self.identity, role)
        return Holding(list(people.holders(self.config, role)), yours)

    def step_holding(self, role: str) -> Holding:
        """``holding`` for a person's step of ``role``: with no people configured, anyone may do
        it, so it's the reader's, as ``troupe done`` lets them (person-steps design D2)."""
        if not people.declared(self.config):
            return Holding([], True)
        return self.holding(role)


def reader(store: EventStore) -> Reader:
    """The reader of a query on ``store``. Config that can't be read is read as empty, and an
    identity the chain can't resolve as none, so status still lists everything; the commands that
    act say what's wrong."""
    from troupe.core.config.stream import read

    try:
        config: Mapping[str, Any] = read(store).config
    except TroupeError:
        config = {}
    try:
        identity: str | None = store.identify().id
    except TroupeError:
        identity = None
    return Reader(config, identity)


def listed[T: _Waiting](newest: list[T], mine: bool | None) -> list[T]:
    """Open questions or cues, given newest first, as status lists them: yours first, each part
    still newest first; only yours for ``--mine`` (status-holders design D4)."""
    yours = [item for item in newest if item.yours]
    return yours if mine else yours + [item for item in newest if not item.yours]


def _waits_for(result: m.PerformResult) -> str | None:
    """The role a perform result stops for: its run's question, else the landing conflict its
    run's or its landing's changes wait on; None when it stops for no role."""
    run = result.run
    if run is None:
        return None
    pause = run.pause
    if pause is not None and isinstance(pause.cue, m.AnswerCueData) and run.state == "waiting":
        return str(pause.cue.question["to"])
    step = _step_role(result)
    if step is not None:
        return step
    for summary in (run, result.landing):
        changes = None if summary is None else summary.changes
        if changes is not None and changes.conflict is not None:
            return changes.conflict.role
    return None


def _step_role(result: m.PerformResult) -> str | None:
    """The role of the person's step a perform result waits at; None when it waits at none
    (person-steps design D7)."""
    run = result.run
    pause = None if run is None else run.pause
    if run is not None and pause is not None and isinstance(pause.cue, m.StepCueData):
        return pause.cue.role if run.state == "waiting" else None
    return None


def with_waits(result: m.PerformResult, store: EventStore) -> m.PerformResult:
    """``result`` with the role it stops for, its holders and whether it's the reader's, and the
    reader's person (design D6). A result that stops for no role, a rehearsal's included, is
    returned as it is."""
    role = _waits_for(result)
    if role is None:
        return result
    who = reader(store)
    holding = who.step_holding(role) if _step_role(result) is not None else who.holding(role)
    waits = m.Waits(role=role, holders=holding.holders, yours=holding.yours)
    return replace(result, waits=waits, you=who.you)


async def carried_with_waits(result: Message, session: Session) -> Message:
    """A perform, resume or answer result with ``waits`` on the perform result it is or carries
    on, read from the session's own store (design D6). One that carries nothing on is returned as
    it is."""
    from troupe.core.stores import open_event_store

    carried = getattr(result, "carried_on", None)
    performed = result if isinstance(result, m.PerformResult) else carried
    if not isinstance(performed, m.PerformResult) or _waits_for(performed) is None:
        return result
    store = await asyncio.to_thread(open_event_store, session)
    decorated = await asyncio.to_thread(with_waits, performed, store)
    if isinstance(result, m.PerformResult):
        return decorated
    carrying: Any = result  # an answer or resume result: each has carried_on
    return replace(carrying, carried_on=decorated)  # type: ignore[no-any-return]
