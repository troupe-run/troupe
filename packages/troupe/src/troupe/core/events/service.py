"""The event-store service: every event troupe records goes through here (spec: event-store,
lineage, identity; design D1, D6, D8, D9).

A command resolves who is acting before anything is written (a command with no identity fails), and
mints the change id every event that follows from it shares. Each event's lineage is checked against
the schema's rules, and its cause against the store, before the store is called; an invalid one
writes nothing. A reaction to an event inherits that event's change id and names it as its cause.
A fork is settled by an event that names every head and carries the settled state.
"""

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from eventsourcing.domain import Aggregate, DomainEventProtocol
from eventsourcing.persistence import (
    DatetimeAsISO,
    DecimalAsStr,
    IntegrityError,
    JSONTranscoder,
    Mapper,
    StoredEvent,
    UUIDAsHex,
)
from eventsourcing.utils import get_topic

from troupe.core import defaults, strict_json
from troupe.core.errors import TroupeError
from troupe.core.events.lineage import (
    Actor,
    Approval,
    Cause,
    CommandCause,
    EventCause,
    Lineage,
    Source,
    StageLineage,
    VcsState,
    Via,
    lineage_problem,
    performance_problem,
    timestamp,
)
from troupe.core.events.port import BatchPlan, EventRecorder, RecordedEvent, load_store
from troupe.core.events.settling import Settled
from troupe.core.identity import IdentityContext, IdentitySource, resolve_identity
from troupe.core.notices import Notice
from troupe.core.ulid import new_ulid
from troupe.core.vcs import Vcs, load_vcs

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(tz=UTC)


class CanonicalTranscoder(JSONTranscoder):
    """The library's JSON transcoder, writing canonical JSON (sorted keys, no NaN), so troupe's
    events are stored inline and readable in a diff (design D3)."""

    def __init__(self) -> None:
        super().__init__()
        self.encoder = self.encoder.__class__(
            default=self._encode_obj,
            separators=(",", ":"),
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
        )
        for transcoding in (UUIDAsHex(), DecimalAsStr(), DatetimeAsISO()):
            self.register(transcoding)


@dataclass(frozen=True)
class Recorded:
    """A recorded event's notification id, content-hash id, and the time its lineage records."""

    notification_id: int
    event_id: str
    at: str


class EventStore:
    """The theatre's events, read and written with lineage."""

    def __init__(
        self,
        theatre: Path,
        *,
        vcs: Vcs,
        recorder: EventRecorder,
        env: Mapping[str, str] | None = None,
        clock: Clock = utc_now,
        identity_chain: Sequence[str] = defaults.IDENTITY_CHAIN,
        identity_sources: Sequence[tuple[str, IdentitySource]] | None = None,
    ) -> None:
        self.theatre = theatre
        self.vcs = vcs
        self.recorder = recorder
        self.env = os.environ if env is None else env
        self.clock = clock
        self.identity_chain = identity_chain
        self.identity_sources = identity_sources
        self.mapper: Mapper[UUID] = Mapper(transcoder=CanonicalTranscoder())

    @classmethod
    def open(
        cls,
        theatre: Path,
        *,
        vcs: str = "git",
        store: str = "text",
        env: Mapping[str, str] | None = None,
        clock: Clock = utc_now,
    ) -> "EventStore":
        """The theatre's event store, with its VCS adapter and store found by name."""
        adapter = load_vcs(vcs, theatre)
        return cls(
            theatre, vcs=adapter, recorder=load_store(store, theatre, adapter), env=env, clock=clock
        )

    # Commands.

    def identify(self) -> Actor:
        """Who is acting, through the identity chain; fails when nobody can be identified."""
        context = IdentityContext(env=self.env, vcs=self.vcs)
        return resolve_identity(context, chain=self.identity_chain, sources=self.identity_sources)

    def command(
        self,
        *,
        via: Via,
        reason: str | None = None,
        actor: Actor | None = None,
        stage: StageLineage | None = None,
        performance: str | None = None,
    ) -> "Command":
        """Start a command: resolve the actor (unless given, as for an agent troupe runs or an
        unknown hand edit) and mint its change id. Nothing is written yet. ``stage`` is where the
        run this command records ran, when it records one (design D7); ``performance`` is the
        performance the events it records belong to, when they do (performances design D4)."""
        return Command(
            self,
            actor=self.identify() if actor is None else actor,
            via=via,
            reason=reason,
            stage=stage,
            performance=performance,
        )

    def vcs_state(self, source: Source | None = None) -> VcsState:
        return VcsState(
            adapter=self.vcs.name, branch=self.vcs.branch(), head=self.vcs.head(), source=source
        )

    def record_reaction(
        self,
        trigger: str,
        events: Sequence[DomainEventProtocol[UUID]],
        *,
        via: Via,
        actor: Actor | None = None,
        reason: str | None = None,
        approvals: Sequence[Approval] = (),
        performance: str | None = None,
    ) -> list[Recorded]:
        """Record ``events`` in reaction to the event ``trigger``: they carry its change id and
        name it as their cause (design D8). ``approvals`` is filled in only by a gate letting a
        run's work through: keeping it, or letting a flow's step go on (manual-gates design D1,
        actor-sequences design D5); ``performance`` names the performance they belong to
        (performances design D4)."""
        triggered = self.recorder.event(trigger)
        if triggered is None:
            raise _cause_unknown(trigger)
        trigger_lineage = triggered.lineage
        if trigger_lineage is None or not isinstance(trigger_lineage.get("change"), str):
            raise TroupeError(
                "events.cause-unknown",
                problem=f"Event {trigger} has no lineage, so there's no change id to carry on.",
                fix="React only to events troupe recorded.",
                details={"cause": trigger},
            )
        lineage = Lineage(
            actor=self.identify() if actor is None else actor,
            via=via,
            at=timestamp(self.clock()),
            reason=reason,
            change=trigger_lineage["change"],
            cause=EventCause(trigger),
            vcs=self.vcs_state(),
            approvals=tuple(approvals),
            performance=performance,
        )
        return self.record_with_lineage(events, lineage)

    def record_with_lineage(
        self,
        events: Sequence[DomainEventProtocol[UUID]],
        lineage: Lineage,
        *,
        settling_parents: Sequence[str] | None = None,
        requires: Sequence[str] = (),
    ) -> list[Recorded]:
        """Record ``events`` with ``lineage``, checked first: an invalid one writes nothing."""
        return self.record_with_lineages(
            events, [lineage] * len(events), settling_parents=settling_parents, requires=requires
        )

    def record_with_lineages(
        self,
        events: Sequence[DomainEventProtocol[UUID]],
        lineages: Sequence[Lineage],
        *,
        settling_parents: Sequence[str] | None = None,
        requires: Sequence[str] = (),
        checked: BatchPlan | None = None,
    ) -> list[Recorded]:
        """Record ``events``, each with its own lineage, all or nothing: every lineage is checked
        first, and an invalid one writes nothing (hand-edit-sweep design D7: one batch can hold a
        settle, a sweep's hand edits and a person's change, each with its own actor and change).
        ``checked``: the plan a command checked before its effects; the store refuses a batch it
        doesn't cover (#553 review r13, R13-2)."""
        if len(lineages) != len(events):
            msg = "record_with_lineages needs exactly one lineage per event"
            raise ValueError(msg)
        datas = [lineage.to_data() for lineage in lineages]
        for event, lineage, data in zip(events, lineages, datas, strict=True):
            self._check_lineage(lineage, data, performance_problem(get_topic(type(event)), data))
        stored = [self._stored(event, data) for event, data in zip(events, datas, strict=True)]
        try:
            numbers = self.recorder.insert(
                stored, settling_parents=settling_parents, requires=requires, checked=checked
            )
        except IntegrityError as error:
            raise _version_conflict(error) from error
        if not numbers:
            return []
        ordered = self.recorder.notifications(numbers[0], len(numbers), numbers[-1], ())
        at = {n: lineage.at for n, lineage in zip(numbers, lineages, strict=False)}
        return [Recorded(n, record.id, at[n]) for n, record in ordered if n in at]

    def check_record(self, plan: BatchPlan, lineages: Sequence[Lineage]) -> None:
        """Refuse what recording a batch of ``plan``, with these lineages, would refuse, without
        recording: what a command checks before any of its effects run, so none runs before a
        record that would fail (#553 review r12). The store refuses by the same rules as insert."""
        for lineage in lineages:
            self._check_lineage(lineage, lineage.to_data(), None)
        try:
            self.recorder.check(plan)
        except IntegrityError as error:
            raise _version_conflict(error) from error

    def _check_lineage(self, lineage: Lineage, data: dict[str, Any], problem: str | None) -> None:
        problem = lineage_problem(data) or problem
        if problem is not None:
            raise TroupeError(
                "events.lineage-invalid",
                problem=f"An event's lineage isn't valid: {problem}.",
                fix="This is a bug in whatever built the lineage: every event troupe records "
                "must name its actor, via, time, change, cause and VCS state.",
                details={"problem": problem},
            )
        self._check_cause(lineage.cause, lineage.change)

    def _check_cause(self, cause: Cause, change: str) -> None:
        if isinstance(cause, CommandCause):
            if cause.id != change:
                raise TroupeError(
                    "events.lineage-invalid",
                    problem=f"An event's command cause ({cause.id}) isn't its change id "
                    f"({change}).",
                    fix="A command's own events name the command's change id as their cause.",
                    details={"cause": cause.id, "change": change},
                )
            return
        if self.recorder.event(cause.id) is None:
            raise _cause_unknown(cause.id)

    def _stored(self, event: DomainEventProtocol[UUID], lineage: dict[str, Any]) -> StoredEvent:
        """The event as stored: its state with lineage added, and with any field that is None left
        out (spec: protocol; omit-nulls design D4). The library gives every parameter of an event
        method a field, so leaving one out has to happen here; each such parameter defaults to None,
        so the event reads back without it. Nested values are stored as built."""
        stored = self.mapper.to_stored_event(event)
        state = strict_json.loads(stored.state)
        if not isinstance(state, dict):
            msg = "an event's state must be a JSON object"
            raise TypeError(msg)
        state = {key: value for key, value in state.items() if value is not None}
        state["lineage"] = lineage
        return StoredEvent(
            originator_id=stored.originator_id,
            originator_version=stored.originator_version,
            topic=stored.topic,
            state=strict_json.dumps(state).encode("utf-8"),
        )

    # Reads.

    def load(self, stream: UUID) -> Aggregate | None:
        """The stream's current state, from its latest settling event (or its start) to its single
        head. A forked stream, or one missing a parent, is refused. An aggregate that merges its own
        forks reads ``history`` instead (config-model design D5)."""
        aggregate: Aggregate | None = None
        for record in self.recorder.select(stream):
            event = self.mapper.to_domain_event(
                StoredEvent(
                    originator_id=record.stream,
                    originator_version=record.version,
                    topic=record.topic,
                    state=record.state,
                )
            )
            mutate = getattr(event, "mutate")  # noqa: B009 - every stored domain event can mutate
            aggregate = mutate(aggregate)
        return aggregate

    def history(self, stream: UUID) -> list[RecordedEvent]:
        """Every event of the stream, both sides of any fork, in order: how an aggregate that
        merges its own forks reads its stream. Nothing is refused, so such an aggregate checks
        that every parent is here itself (config-model design D5)."""
        return list(self.recorder.history(stream))

    def recordings(self, event: str) -> list[dict[str, Any] | None]:
        """The lineage of every recording of ``event``."""
        return [r.lineage for r in self.recorder.recordings(event)]

    def forks(self) -> list[UUID | str]:
        return self.recorder.forks()

    def chain_lines(self, chain: str) -> list[frozenset[str]]:
        """Each branch's line of a split performance, to fold as that branch alone (#553 r8)."""
        return self.recorder.chains().lines(chain)

    def splits(self) -> frozenset[str]:
        """Every performance whose history isn't one line: its events' chain forked (owner,
        2026-11-30, "B: exact chain"; #553)."""
        return frozenset(self.recorder.chains().split)

    def notices(self) -> list[Notice]:
        return self.recorder.notices()


class Command:
    """One command: an actor, a surface, a reason and a change id shared by all it records."""

    def __init__(
        self,
        store: EventStore,
        *,
        actor: Actor,
        via: Via,
        reason: str | None,
        stage: StageLineage | None = None,
        change: str | None = None,
        performance: str | None = None,
    ) -> None:
        self.store = store
        self.actor = actor
        self.via = via
        self.reason = reason
        self.stage = stage
        self.performance = performance
        self.change = new_ulid() if change is None else change

    def acting_as(self, actor: Actor, *, via: Via) -> "Command":
        """This command, recording as another actor through another surface: the same change id,
        cause, reason, stage and performance. A run's own events are the agent's, through the
        runner, though a person's command records them (perform-status-logs design D8)."""
        return Command(
            self.store,
            actor=actor,
            via=via,
            reason=self.reason,
            stage=self.stage,
            change=self.change,
            performance=self.performance,
        )

    def in_performance(self, performance: str) -> "Command":
        """This command, recording events that belong to ``performance``: the same actor, surface,
        reason, stage and change id (performances design D4)."""
        return Command(
            self.store,
            actor=self.actor,
            via=self.via,
            reason=self.reason,
            stage=self.stage,
            change=self.change,
            performance=performance,
        )

    def lineage(self, source: Source | None = None, approvals: Sequence[Approval] = ()) -> Lineage:
        return Lineage(
            actor=self.actor,
            via=self.via,
            at=timestamp(self.store.clock()),
            reason=self.reason,
            change=self.change,
            cause=CommandCause(self.change),
            vcs=self.store.vcs_state(source),
            approvals=tuple(approvals),
            stage=self.stage,
            performance=self.performance,
        )

    def record(
        self,
        events: Sequence[DomainEventProtocol[UUID]],
        *,
        source: Source | None = None,
        settles: Sequence[str] | None = None,
        requires: Sequence[str] = (),
        approvals: Sequence[Approval] = (),
    ) -> list[Recorded]:
        """Record ``events`` as this command's own, all or nothing. With ``settles``, the first
        event is a settling event whose parents are those heads, every head of its stream, and the
        events after it in that stream follow it: a fork is settled and changed in one batch, as an
        aggregate that merges its own forks does (config-model design D5). ``requires`` names
        events that must still be here when the batch is written (abandoned-edits design D4)."""
        return self.store.record_with_lineage(
            events, self.lineage(source, approvals), settling_parents=settles, requires=requires
        )

    def settle(self, aggregate: Aggregate) -> Recorded:
        """End the fork in ``aggregate``'s stream with ``aggregate`` as the settled state: a
        settling event whose parents are every head (design D6)."""
        heads = self.store.recorder.heads(aggregate.id)
        state = {
            k: v
            for k, v in vars(aggregate).items()
            if k not in ("_id", "_version", "_pending_events")
        }
        settled = Settled(
            originator_id=aggregate.id,
            originator_version=max((h.version for h in heads), default=0) + 1,
            timestamp=Settled.create_timestamp(),
            topic=get_topic(type(aggregate)),
            state=state,
        )
        [recorded] = self.store.record_with_lineage(
            [settled], self.lineage(), settling_parents=[h.id for h in heads]
        )
        return recorded


def _cause_unknown(event: str) -> TroupeError:
    return TroupeError(
        "events.cause-unknown",
        problem=f"An event names {event} as its cause, but no such event is recorded here.",
        fix="Name an event recorded on this branch as the cause.",
        details={"cause": event},
    )


def _version_conflict(error: IntegrityError) -> TroupeError:
    return TroupeError(
        "events.version-conflict",
        problem=f"Another change was recorded first: {error}.",
        fix="Load the latest state and try the command again.",
        details={"reason": str(error)},
    )
