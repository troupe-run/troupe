"""Each performance's events form one chain (spec: event-store; owner, 2026-11-30, "B: exact chain";
#553): every event naming a performance names its chain parents (``after``), so the store can say,
exactly, which performances two branches each carried on differently.
"""

from collections.abc import Callable, Container, Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from eventsourcing.persistence import IntegrityError, StoredEvent

from troupe.core.errors import TroupeError
from troupe.core.events.port import BatchPlan
from troupe_store_text.codec import Record, chain_of
from troupe_store_text.segments import Segment


class ChainIndex:
    """The chains of the visible events: each performance's heads, each event's chain children,
    and the performances whose chain has ever forked."""

    def __init__(self) -> None:
        self.heads: dict[str, set[str]] = {}
        self._children: dict[str, set[str]] = {}
        self._roots: dict[str, set[str]] = {}
        self._after: dict[str, tuple[str, ...]] = {}
        self._members: dict[str, set[str]] = {}
        self.split: set[str] = set()
        self.hidden: dict[str, dict[str, str]] = {}
        """Each chain's events in segments this branch leaves out: event id, its segment's name."""
        self.dangling: dict[str, dict[str, str]] = {}
        """Each chain's parents (``after``) not here yet: the parent, and an event naming it
        (#553 review r11, R11-3: kept as events are added, not walked on every insert)."""

    def copy(self) -> "ChainIndex":
        """A copy to read outside the store's lock, which the store's next refresh won't change
        under its reader (#553 review r9, R9-3)."""
        other = ChainIndex()
        other.heads = {key: set(value) for key, value in self.heads.items()}
        other._children = {key: set(value) for key, value in self._children.items()}
        other._roots = {key: set(value) for key, value in self._roots.items()}
        other._after = dict(self._after)
        other._members = {key: set(value) for key, value in self._members.items()}
        other.split = set(self.split)
        other.hidden = {key: dict(value) for key, value in self.hidden.items()}
        other.dangling = {key: dict(value) for key, value in self.dangling.items()}
        return other

    def hide(self, chain: str, record: Record, segment: str) -> None:
        """``record``, of ``chain``, is in ``segment``, which this branch leaves out."""
        self.hidden.setdefault(chain, {})[record.id] = segment

    def add(self, chain: str, record: Record) -> None:
        dangling = self.dangling.setdefault(chain, {})
        dangling.pop(record.id, None)
        for parent in record.after:
            if parent not in self._after:
                dangling.setdefault(parent, record.id)
        self._after[record.id] = record.after
        self._members.setdefault(chain, set()).add(record.id)
        heads = self.heads.setdefault(chain, set())
        if not self._children.get(record.id):
            heads.add(record.id)
        if not record.after:
            roots = self._roots.setdefault(chain, set())
            roots.add(record.id)
            if len(roots) > 1:
                self.split.add(chain)
        for parent in record.after:
            children = self._children.setdefault(parent, set())
            children.add(record.id)
            heads.discard(parent)
            if len(children) > 1:
                self.split.add(chain)

    def tips(self, chain: str) -> tuple[str, ...]:
        """What an event recorded now for ``chain`` names as its chain parents: every head."""
        return tuple(sorted(self.heads.get(chain, ())))

    def lines(self, chain: str) -> list[frozenset[str]]:
        """Each branch's line of ``chain``: the events reachable from each of its heads as they
        were before any join (#553 review r8). An event that joins heads (two or more chain
        parents), and every event after it, belongs to no one branch, so it's left out; each line
        is then exactly what one branch recorded, and folds as that branch alone reads."""
        members = self._members.get(chain, set())
        joined = {event for event in members if len(self._after.get(event, ())) > 1}
        frontier = list(joined)
        while frontier:
            for child in self._children.get(frontier.pop(), ()):
                if child in members and child not in joined:
                    joined.add(child)
                    frontier.append(child)
        before = members - joined
        tips = [
            event
            for event in before
            if not any(child in before for child in self._children.get(event, ()))
        ]
        return sorted((self._ancestors(tip) for tip in tips), key=sorted)

    def _ancestors(self, event: str) -> frozenset[str]:
        found = {event}
        frontier = [event]
        while frontier:
            for parent in self._after.get(frontier.pop(), ()):
                if parent not in found:
                    found.add(parent)
                    frontier.append(parent)
        return frozenset(found)


Refused = Callable[[Callable[[str, str], TroupeError]], TroupeError]
"""A refusal, given how the store names a missing parent (the store's own error for one)."""


def _raise(error: TroupeError) -> Refused:
    return lambda missing_parent: error


def plan_of(stored_events: Sequence[StoredEvent], requires: Sequence[str] = ()) -> BatchPlan:
    """The plan of a built batch: each stream's first version, with each chain its events join
    (#553 review r12). A skip or a repeat inside the batch is a caller's bug, not refused
    history: aggregates number their own events."""
    entries: dict[tuple[UUID | str, str | None], tuple[UUID | str, int, str | None]] = {}
    firsts: dict[UUID | str, int] = {}
    last: dict[UUID | str, int] = {}
    for stored in stored_events:
        stream, version = stored.originator_id, stored.originator_version
        if stream in last and version != last[stream] + 1:
            if version <= last[stream]:
                raise IntegrityError(
                    f"stream {stream} version {version} appears twice in one batch"
                )
            # #553 review r11, R11-5: never named as missing history with the wrong start.
            raise TypeError(
                f"A batch skips stream {stream} from version {last[stream]} to {version}."
            )
        firsts.setdefault(stream, version)
        last[stream] = version
        chain = chain_of(stored.state)
        entries.setdefault((stream, chain), (stream, firsts[stream], chain))
    starts = frozenset(
        str(stored.originator_id)
        for stored in stored_events
        if stored.topic.endswith(":Performance.Started") and stored.originator_version == 1
    )
    return BatchPlan(tuple(entries.values()), starts, tuple(requires))


def covered(plan: BatchPlan, checked: BatchPlan | None) -> BatchPlan:
    """``plan``, a built batch's, once a plan checked before its effects covers it: every entry
    of it checked, and every chain the check let it start started (#553 review r13, R13-2). The
    rules are per entry, so a covered batch can't be refused where its check passed; one that
    isn't covered is a caller's bug, recording what it didn't check."""
    if checked is not None and not (
        set(plan.entries) <= set(checked.entries) and plan.starts >= checked.starts
    ):
        raise TypeError(
            f"recording {plan}, which isn't the batch checked before its effects: {checked}"
        )
    return plan


def refuse(
    plan: BatchPlan,
    taken: Mapping[UUID | str, Mapping[int, str]],
    chains: ChainIndex,
    events: Container[str],
    segments: Mapping[str, Segment],
    theatre: Path,
) -> Refused | None:
    """Why a batch of ``plan`` can't be recorded on what's visible here, or None (#553 reviews
    r8, r10, r12). The one rule both a command's check, before its effects, and insert use.

    - Every event it requires is still here (abandoned-edits design D4).
    - No stream's first version is already taken (IntegrityError, as a stale aggregate's is).
    - Each stream's first version is one past its highest visible version (0 or 1 when none is
      visible): it would record past history this branch can't see, and start a second one.
    - Its performance's chain has no event in a segment this branch leaves out, isn't empty
      unless the batch starts it, and names no parent (``after``) that isn't here.
    """
    missing = sorted({event for event in plan.requires if event not in events})
    if missing:
        return _raise(
            TroupeError(
                "events.required-missing",
                problem=f"Events this batch depends on are no longer here: "
                f"{', '.join(missing)}. They were dropped, or their file removed, since "
                "they were read.",
                fix="Run the command again: it reads what's here now.",
                details={"missing": missing},
            )
        )
    firsts: dict[UUID | str, int] = {}
    for stream, version, _ in plan.entries:
        firsts.setdefault(stream, version)
    for stream, version in firsts.items():
        if version in taken.get(stream, {}):
            raise IntegrityError(f"stream {stream} version {version} is already recorded")
    seen: set[str] = set()
    for stream, version, chain in plan.entries:
        if chain is not None and chain not in seen:  # once per chain (#553 review r11, R11-3)
            seen.add(chain)
            refused = _chain_refusal(chain, chains, events, segments, theatre, plan.starts)
            if refused is not None:
                return refused
        if firsts.pop(stream, None) is not None:
            visible = max(taken[stream]) if taken.get(stream) else None
            if version > (visible + 1 if visible is not None else 1):
                return _raise(_gone("stream", stream, visible, version))
    return None


def _chain_refusal(
    chain: str,
    chains: ChainIndex,
    events: Container[str],
    segments: Mapping[str, Segment],
    theatre: Path,
    started: Container[str],
) -> Refused | None:
    hidden = [name for event, name in chains.hidden.get(chain, {}).items() if event not in events]
    if hidden:
        return _raise(_hidden(chain, segments[sorted(hidden)[0]], theatre))
    if chain not in started and not chains.heads.get(chain):
        return _raise(_gone("performance", chain, None, None))
    dangling = sorted(chains.dangling.get(chain, {}).items())
    if dangling:
        parent, child = dangling[0]
        return lambda missing_parent: missing_parent(child, parent)
    return None


def _hidden(chain: str, segment: Segment, theatre: Path) -> TroupeError:
    where = segment.path.relative_to(theatre).as_posix()
    branch = segment.header.branch if segment.header is not None else None
    of = f"branch {branch}" if branch else "another branch"
    switch = f" or switch back to {branch}" if branch else " or switch back to its branch"
    return TroupeError(
        "events.history-not-here",
        problem=f"This batch continues performance {chain}, but some of its events are in "
        f"{where}, a segment of {of} not committed on this one: recording it would start a "
        "second history.",
        fix=f"Commit {where} on this branch (if its branch is gone, commit it here),{switch}.",
        details={"what": "performance", "id": chain, "segment": where}
        | ({"branch": branch} if branch else {}),
    )


def _gone(what: str, key: UUID | str, visible: int | None, version: int | None) -> TroupeError:
    if version is not None:
        has = f"up to version {visible}" if visible is not None else "no events"
        problem = (
            f"This branch has stream {key} {has}, and the batch starts at version {version}: "
            "the versions between aren't here"
        )
    else:
        problem = f"This batch continues performance {key}, but its earlier events aren't here"
    details: dict[str, Any] = {"what": what, "id": str(key)}
    if visible is not None:
        details["visibleVersion"] = visible
    if version is not None:
        details["batchVersion"] = version
    return TroupeError(
        "events.history-not-here",
        problem=f"{problem} (stashed, removed, or committed on another branch and not merged "
        "here): recording it would start a second history.",
        fix="Bring them back: git stash pop, undo the removal, or merge the branch that has "
        "them; then try again.",
        details=details,
    )
