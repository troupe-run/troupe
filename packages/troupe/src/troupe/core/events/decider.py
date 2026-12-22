"""Deciders: how troupe decides whether a command may happen, and what it says when it may not
(spec: commands; Decision troupe#562; actor-sequences design D12).

A command is decided by a pure function over its consistency boundary's recorded events:
``decide(fold(events), command)`` gives the events to record, as data (``Allowed``), or the refusal
with its code, problem and fix (``Refusal``). What only this clone can see (a lease held here,
which clone a performance ran in) is a *check*: it runs before ``decide``, in the command's
handler, and can only refuse, never make a refused command allowed.

``handle`` is the skeleton every handler runs: read and fold, run the checks, decide, run the
checks that need the decision, take the claim and the lock, read, check and decide again inside
them, then run the decision's effects in their phases around one batch that records its events
through the aggregates (whose own guards stay the last line), release the lock, and run what the
decision continues with, still under the claim.

This module knows nothing of runs or performances, so every kind of command can use it.
"""

import contextlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from uuid import UUID

from troupe.core.errors import TroupeError
from troupe.core.events.lineage import ExitApproval, Source

Phase = Literal["before", "at-record", "after"]
"""When an effect runs: ``before`` anything is recorded (a failure refuses the command and records
nothing), ``at-record`` (under the lock, just before the record), or ``after`` the record (a
failure becomes a notice)."""

LineageRole = Literal["command", "troupe", "agent", "file"]
"""Whose lineage an event is recorded with: the command's (a person's, or the CLI's), troupe's own
turn's, the actor's runtime's, or a file's unknown author (a hand edit the sweep read, recorded in
the same batch as the command's own change; config-decider design D2)."""


@dataclass(frozen=True)
class Refusal:
    """A refusal as data: a catalogued error code, its problem and fix, and its details."""

    code: str
    problem: str
    fix: str
    details: Mapping[str, Any] = field(default_factory=dict)
    path: str | None = None

    def error(self) -> TroupeError:
        return TroupeError(
            self.code,
            problem=self.problem,
            fix=self.fix,
            path=self.path,
            details=dict(self.details),
        )

    @staticmethod
    def of(error: TroupeError) -> Refusal:
        return Refusal(error.code, error.problem, error.fix, dict(error.details), error.path)


@dataclass(frozen=True)
class EffectResult:
    """An emit's argument that is the value an effect returned, resolved at record time: an
    accept's files are what applying its diff changed. The handler may also give one before the
    record, from what it knows after deciding: whether the person answering a cue holds its role
    (``HOLDER``; role-holders design D5)."""

    name: str


HOLDER = EffectResult("holder")
"""Whether the person answering a cue holds its role, which the handler gives at record time: a
cue's answer is decided before who answers it is checked (role-holders design D3, D5)."""


@dataclass(frozen=True)
class Emit:
    """One event to record, named as the aggregate method that records it, with its arguments.
    ``approved_as`` puts troupe's landing entry, ``approval_landing``, in this event's lineage
    only. An approval without it is a caller's bug."""

    stream: UUID
    method: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    lineage: LineageRole = "command"
    exited_as: LineageRole | None = None
    """Whose lineage a ``Run.Exited`` this event's end records is recorded with, when it isn't the
    end's own: troupe's, for an exit troupe gave (``failed`` or ``timeout``), as who chose an exit
    is who its lineage names (step-exits design D4). None: the end's."""
    approved_as: str | None = None
    exits: tuple[ExitApproval, ...] = ()
    """The exits on the path of the work this event lands, listed in its lineage before its
    ``approved_as`` approval (``path_approvals.landing_approvals``; step-exits design D12). Empty
    for every other event."""
    approval_landing: Mapping[str, Any] | None = None
    """troupe's landing entry, ``{outcome, files?}``, for an approval ``approved_as`` troupe: it
    has no holder (remove-gates design D6). None for every other approval."""
    source: Source | None = None
    """The file this event was read from, recorded in its lineage: a hand edit's."""
    new: Callable[..., Any] | None = None
    """The aggregate this event starts: its stream is new, and the event is the aggregate's
    construction from ``arguments`` (``method`` unused), not a method of a loaded one (#591)."""


@dataclass(frozen=True)
class Effect:
    """Something outside the store that a decision needs, run by the handler in its ``phase``.
    ``name``: what an emit's ``EffectResult`` calls the value it returns."""

    kind: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    phase: Phase = "before"
    name: str | None = None


@dataclass(frozen=True)
class Continue:
    """What a command goes on to do after its record, still holding its claim, whose result is
    the command's: a resume or an answer carrying a flow on. A failure inside it is its own, not a
    notice."""

    kind: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Allowed:
    """A command decided allowed: the events it records, the effects around them, what it
    continues with, and what it answers (``result``, for a query)."""

    emits: tuple[Emit, ...] = ()
    effects: tuple[Effect, ...] = ()
    then: Continue | None = None
    result: Any = None
    requires: tuple[str, ...] = ()
    """Events that must still be here when the batch is written: a run's config version
    (abandoned-edits design D4)."""


Decision = Allowed | Refusal


class Check[State, Local](Protocol):
    """A precondition only this clone can see. It can refuse; it can't allow."""

    def __call__(self, state: State, local: Local, *, held: bool) -> Refusal | None: ...


def refuse_unless_allowed(decision: Decision) -> Allowed:
    """The decision, raised as its error when it's a refusal."""
    if isinstance(decision, Refusal):
        raise decision.error()
    return decision


def run_checks[State, Local](
    checks: Sequence[Check[State, Local]], state: State, local: Local, *, held: bool
) -> None:
    """Run ``checks`` in order, raising the first refusal."""
    for check in checks:
        refused = check(state, local, held=held)
        if refused is not None:
            raise refused.error()


@dataclass
class Handler[State, Local, Result]:
    """One command's handler: how to read its boundary, its checks, how to decide it, and what
    runs it. ``claim`` and ``lock`` give the context managers held while it runs (the claim is
    held through ``then``; the lock only around the record). ``execute`` runs the decision's
    effects and record, holding both; ``carry_on`` runs its ``then``, holding the claim only."""

    read: Callable[[], tuple[State, Local]]
    decide: Callable[[State], Decision]
    execute: Callable[[State, Allowed], Result]
    checks: Sequence[Check[State, Local]] = ()
    after_decide: Sequence[Callable[[State, Allowed], None]] = ()
    claim: Callable[[State, Allowed], AbstractContextManager[None]] | None = None
    lock: Callable[[State, Allowed], AbstractContextManager[None]] | None = None
    carry_on: Callable[[State, Allowed, Result], Result] | None = None
    pin: Callable[[State, Allowed], Callable[[State], Decision]] | None = None
    """How the decision inside the locks is made for the same target as the first: given the
    first decision, the decide to use again (#553 review r1, R1-1). By default, ``decide``."""
    guard: Callable[[], AbstractContextManager[None]] | None = None
    """Held around the whole command, its first read included, for a boundary that can only be
    read under its lock: config's files, which the sweep reads while another command may be
    writing them (config-decider design D3). With no claim or lock as well, the command is decided
    once, inside it: that decision is already made holding its lock."""

    def handle(self, *, rehearse: Callable[[State, Allowed], Result] | None = None) -> Result:
        """Decide and run the command: refused before anything changes, decided again inside
        its claim and lock, so a race gives a refusal from the same table. With ``rehearse``,
        the decision inside the locks goes to it instead of ``execute``."""
        if self.guard is None:
            return self._handle(rehearse)
        with self.guard():
            return self._handle(rehearse)

    def _handle(self, rehearse: Callable[[State, Allowed], Result] | None) -> Result:
        state, local = self.read()
        run_checks(self.checks, state, local, held=False)
        decided = refuse_unless_allowed(self.decide(state))
        for check in self.after_decide:
            check(state, decided)
        if self.guard is not None and self.claim is None and self.lock is None:
            result = (rehearse or self.execute)(state, decided)
            if rehearse is None and decided.then is not None and self.carry_on is not None:
                return self.carry_on(state, decided, result)
            return result
        again = self.pin(state, decided) if self.pin is not None else self.decide
        with self._held(self.claim, state, decided):
            with self._held(self.lock, state, decided):
                state, local = self.read()
                run_checks(self.checks, state, local, held=self.claim is not None)
                decided = refuse_unless_allowed(again(state))
                result = (rehearse or self.execute)(state, decided)
            if rehearse is None and decided.then is not None and self.carry_on is not None:
                return self.carry_on(state, decided, result)
            return result

    @staticmethod
    @contextlib.contextmanager
    def _held(
        take: Callable[[State, Allowed], AbstractContextManager[None]] | None,
        state: State,
        decided: Allowed,
    ) -> Iterator[None]:
        if take is None:
            yield
            return
        with take(state, decided):
            yield


def run_effects(
    decided: Allowed,
    do: Callable[[Effect], Any],
    record: Callable[[Mapping[str, Any]], None],
    notice: Callable[[Effect, TroupeError], None],
    *,
    ready: Callable[[], None],
) -> dict[str, Any]:
    """Run ``decided``'s effects around its record: ``before`` ones (a failure raises, nothing
    recorded), then ``at-record`` ones, then the record (given the named effects' results), then
    ``after`` ones, each failure going to ``notice``. Returns the named effects' results.
    ``ready``: checked first, raising when the record couldn't go through, so no effect runs
    before a record that would fail (#553 reviews r9, r12). Required, so no caller can skip it."""
    ready()
    results: dict[str, Any] = {}
    for phase in ("before", "at-record"):
        for effect in decided.effects:
            if effect.phase == phase:
                value = do(effect)
                if effect.name is not None:
                    results[effect.name] = value
    record(results)
    for effect in decided.effects:
        if effect.phase == "after":
            try:
                value = do(effect)
            except TroupeError as error:
                notice(effect, error)
            else:
                if effect.name is not None:
                    results[effect.name] = value
    return results


def resolve(arguments: Mapping[str, Any], results: Mapping[str, Any]) -> dict[str, Any]:
    """``arguments`` with every ``EffectResult`` replaced by the value its effect returned."""
    return {
        key: results[value.name] if isinstance(value, EffectResult) else value
        for key, value in arguments.items()
    }
