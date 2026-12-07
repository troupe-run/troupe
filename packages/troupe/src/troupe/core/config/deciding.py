"""The config decider: whether a command that changes config may happen, and the one batch it
records (spec: commands, config, config-hand-edits; config-decider design D1, D2; Decision
troupe#562).

The boundary is the config stream, folded (``fold``) into ``ConfigState``: config as its whole
history works it out, the history itself (a change made while config has conflicts is checked by
merging it after every head), and the runners installed here, the one clone-local fact the rules
read (design D6).

A command carries the sweep the handler made of the files (``Swept``): the hand edits are a second
command, by the files' unknown author, decided with the person's in one decision and recorded in
one batch (design D1). ``decide`` gives that batch, ``Settled`` first when the stream has forked,
then a ``Config.Changed`` per hand-edited file, then the command's own change, with the effects
around it; or a refusal. It reads no file, lease or clock: what the sweep read is given to it.

``record`` records a decision's emits on the config stream, numbering versions on from config's
and settling a fork with every head as parents; the store's insert stays the last line.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from eventsourcing.utils import get_topic

from troupe.core.config import aggregate
from troupe.core.config.changes import apply, change
from troupe.core.config.kinds import ACTORS, check
from troupe.core.config.merge import Change as MergeChange
from troupe.core.config.merge import Merged, merge
from troupe.core.config.moves import moved_files, refuse_move, renames
from troupe.core.config.projection import file_hash
from troupe.core.config.stream import refuse_conflicts
from troupe.core.config.sweep import Swept
from troupe.core.config.writeback import targets
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore, Recorded, Source
from troupe.core.events.decider import Allowed, Decision, Effect, Emit, LineageRole, Refusal
from troupe.core.events.port import BatchPlan, RecordedEvent
from troupe.core.theatre import THEATRE_DIR

Operation = tuple[Sequence[str], object]


@dataclass(frozen=True)
class ConfigState:
    """The config stream, folded: config as its history works it out, that history, and the
    runners installed here (from ``local``)."""

    merged: Merged
    history: tuple[RecordedEvent, ...]
    installed: frozenset[str]


def fold(history: Sequence[RecordedEvent], installed: Collection[str]) -> ConfigState:
    """The config stream's ``history`` (every event, in the store's order), folded, with the
    runners installed here."""
    return ConfigState(merge(history), tuple(history), frozenset(installed))


@dataclass(frozen=True)
class Change:
    """config set, unset and mv, and init's change: the person's ``operations``, with the sweep."""

    operations: tuple[Operation, ...]
    sweep: Swept = field(default_factory=Swept)


@dataclass(frozen=True)
class Sync:
    """troupe sync (``resolve_all``: it may rewrite every file git merged), and the sync every
    other command that uses config runs first. ``force``: files the sweep couldn't read are
    replaced."""

    sweep: Swept = field(default_factory=Swept)
    resolve_all: bool = False
    force: bool = False


@dataclass(frozen=True)
class Get:
    """config get's record: the sweep's edits, recorded only when config has no conflict or they
    resolve every one; no file is written."""

    sweep: Swept = field(default_factory=Swept)


ConfigCommand = Change | Sync | Get


@dataclass(frozen=True)
class Outcome:
    """What an allowed decision answers: config as the batch leaves it, and what the handler
    writes and reports from it."""

    config: dict[str, Any]
    entries: tuple[dict[str, Any], ...] = ()
    """The command's own change's entries."""
    recorded: bool = False
    """Whether the batch records anything."""
    unrecorded: bool = False
    """config get only: the sweep found hand edits, and config's conflicts keep them from being
    recorded."""
    files: Mapping[str, bytes] = field(default_factory=dict)
    """Every config file's target: a person's written back surgically, troupe's whole."""
    vouched: Mapping[str, frozenset[str]] = field(default_factory=dict)
    """Every hash each file may hold and still be replaced: recorded, or read by the sweep."""
    own: frozenset[str] = frozenset()
    """The files the command's own change writes or removes."""
    resolve_merged: bool = False
    """Whether every file git merged may be rewritten (troupe sync, or a change made while config
    has conflicts); otherwise only those the command's own change writes."""
    writes: bool = False
    """Whether the files are written: false for config get."""


def own_change(state: ConfigState, operations: Sequence[Operation]) -> tuple[list[Any], Any]:
    """The decider's first rows for a command's own change on config as it stands: each rename
    refused unless it's a whole entity to a free name, then the entries (refused as ``change``
    refuses). Returns the entries and the config they leave. The handler asks it for the config a
    sweep of files already moved by hand is worked out against (design D4)."""
    config = state.merged.config
    for path, source in renames(operations):
        refuse_move(config, path, source)
    entries = change(config, operations)
    return entries, apply(config, entries)


def decide(state: ConfigState, command: ConfigCommand) -> Decision:
    """The batch ``command`` records on config as ``state`` holds it, or the refusal (design D2's
    table)."""
    try:
        return _decide(state, command)
    except TroupeError as error:
        return Refusal.of(error)


def _decide(state: ConfigState, command: ConfigCommand) -> Allowed:
    merged, swept = state.merged, command.sweep
    operations = command.operations if isinstance(command, Change) else ()
    if swept.own_first:
        entries, after_own = own_change(state, operations)
        after_edits = merged.config
        after = apply(after_own, swept.entries)
    else:
        after_edits = apply(merged.config, swept.entries)
        for path, source in renames(operations):
            refuse_move(after_edits, path, source)
        entries = change(after_edits, operations)
        after = apply(after_edits, entries)
    ordered = [*entries, *swept.entries] if swept.own_first else [*swept.entries, *entries]
    typed = {tuple(path) for path, _ in operations} or None
    if isinstance(command, Get):
        return _get(state, swept, after)
    if merged.conflicts and not ordered:
        refuse_conflicts(merged)
    # The files first: a write-back that wouldn't read as config says is refused before the rules
    # are checked, as it always was.
    files, vouched, own = _work(merged, swept, after_edits, entries, after)
    recorded = bool(ordered)
    if recorded:
        refuse_unrecordable(state, ordered, typed)
    resolve_all = isinstance(command, Sync) and command.resolve_all
    effects = [
        *(
            Effect("stage", {"path": path, "data": files[path]})
            for path in sorted(own)
            if path in files
        ),
        Effect("still", phase="at-record"),
        Effect("write", phase="after", name="write"),
        Effect("mark", phase="after", name="mark"),
    ]
    own_files = [
        {"path": path, "hash": file_hash(files[path])} if path in files else {"path": path}
        for path in sorted(own)
    ]
    return Allowed(
        emits=_emits(merged, swept, entries, own_files),
        effects=tuple(effects),
        result=Outcome(
            after,
            tuple(entries),
            recorded=recorded,
            files=files,
            vouched=vouched,
            own=own,
            resolve_merged=resolve_all or bool(merged.conflicts),
            writes=True,
        ),
    )


def _get(state: ConfigState, swept: Swept, after: dict[str, Any]) -> Allowed:
    """config get: the sweep's edits recorded when config has no conflict or they resolve every
    one, and no file written; otherwise nothing recorded, and the result says why."""
    merged = state.merged
    if not swept.edits:
        return Allowed(result=Outcome(merged.config))
    if merged.conflicts and not resolves(state, swept.entries):
        return Allowed(result=Outcome(merged.config, unrecorded=True))
    refuse_unrecordable(state, swept.entries)
    return Allowed(
        # No own entries or files: None reads as empty there too.
        emits=_emits(merged, swept, [], []),  # pragma: no mutate
        result=Outcome(after, recorded=True),
    )


def _emits(
    merged: Merged,
    swept: Swept,
    entries: Sequence[dict[str, Any]],
    own_files: Sequence[dict[str, Any]],
) -> tuple[Emit, ...]:
    """The batch: ``Settled`` first when the stream has forked, with the lineage of the change that
    follows it, then the sweep's changes and the command's, in the order the sweep was worked out
    (hand-edit-sweep design D7; config-mv design D5)."""
    stream = aggregate.STREAM
    own = (
        [Emit(stream, "change", {"entries": list(entries), "files": list(own_files)})]
        if entries
        else []
    )
    edits = [
        Emit(
            stream,
            "change",
            {"entries": list(edit.entries), "files": list(edit.files)},
            lineage="file",
            source=Source(path=f"{THEATRE_DIR}/{edit.path}", before=edit.before, after=edit.after),
        )
        for edit in swept.edits
    ]
    changes = [*own, *edits] if swept.own_first else [*edits, *own]
    if not changes:
        return ()
    if len(merged.heads) > 1:
        first: LineageRole = changes[0].lineage
        changes.insert(0, Emit(stream, "settle", {"config": merged.config}, lineage=first))
    return tuple(changes)


def _work(
    merged: Merged,
    swept: Swept,
    after_edits: dict[str, Any],
    entries: Sequence[dict[str, Any]],
    after: dict[str, Any],
) -> tuple[dict[str, bytes], dict[str, frozenset[str]], frozenset[str]]:
    """The files the batch leaves, which bytes each may hold and still be replaced, and which of
    them the command's own change writes (hand-edit-sweep design D6, D7)."""
    readable = swept.read - swept.refused
    vouched = dict(merged.files)
    for path in readable:
        data = swept.seen.get(path)
        if data is not None:
            vouched[path] = vouched.get(path, frozenset()) | {file_hash(data)}
    moved = moved_files([*swept.entries, *entries])
    # No moves here: a hand move's old files are gone, so none is written back from (#671).
    before_files = targets(after_edits, swept.seen, readable)
    files = targets(after, swept.seen, readable, moved)
    changed = {p for p in before_files.keys() | files.keys() if before_files.get(p) != files.get(p)}
    # With no entries of its own, ``after`` is ``after_edits`` and nothing differs.
    return files, vouched, frozenset(changed)


def refuse_unrecordable(
    state: ConfigState,
    entries: Sequence[dict[str, Any]],
    typed: Collection[tuple[str, ...]] | None = None,
) -> None:
    """Refuse a batch whose config breaks a rule, or that leaves a conflict unresolved: it's merged
    as though recorded after every head, and must leave none. ``typed`` are the paths the person
    typed, so a key from inside a value they set isn't repeated (kinds.Typed)."""
    merged = state.merged
    after = apply(merged.config, entries)
    # The actors this change sets or unsets anything under and leaves in config: one on a runner
    # that isn't installed is refused, since its options can't be checked (runner-extras D7).
    touched = {
        str(entry["path"][1])
        for entry in entries
        # A path of two is an unset of a whole actor, which leaves it out of config: "> 2" would
        # touch the same actors.
        if len(entry["path"]) > 1 and entry["path"][0] == ACTORS  # pragma: no mutate
    }
    # actors may not be a group at all, which check refuses with config.invalid: nothing to touch.
    actors = after.get(ACTORS)
    check(
        after,
        touched & set(actors) if isinstance(actors, Mapping) else set(),
        typed,
        installed=state.installed,
    )
    if merged.conflicts:
        # Only its entries are merged: the id, actor, lineage and time are labels nothing reads.
        proposed = MergeChange("proposed", "", {}, "", tuple(entries), ())  # pragma: no mutate
        refuse_conflicts(merge(state.history, extra=proposed))


def resolves(state: ConfigState, entries: Sequence[dict[str, Any]]) -> bool:
    """Whether ``entries`` together resolve every conflict config has."""
    if not entries:
        return False
    try:
        refuse_unrecordable(state, entries)
    except TroupeError as error:
        if error.code == "config.conflict":
            return False
        raise
    return True


def plan_for(state: ConfigState) -> BatchPlan:
    """The plan of any batch on config: the stream's next version, joining no performance's
    chain (design D7)."""
    return BatchPlan(((aggregate.STREAM, state.merged.version + 1, None),))


def record(
    store: EventStore,
    state: ConfigState,
    emits: Sequence[Emit],
    commands: Mapping[LineageRole, Command],
    *,
    checked: BatchPlan | None = None,
) -> list[Recorded]:
    """Record ``emits`` on the config stream in one batch, each with its role's command's lineage
    (and its source), numbered on from config's version; a ``settle`` names every head as its
    parents (config-model design D5). ``checked``: the plan checked before the effects."""
    version = state.merged.version + 1
    events: list[Any] = []
    lineages = []
    for emit in emits:
        if emit.method == "settle":
            events.append(
                aggregate.Config.Settled(
                    originator_id=aggregate.STREAM,
                    originator_version=version,
                    timestamp=aggregate.Config.Settled.create_timestamp(),
                    topic=get_topic(aggregate.Config),
                    state={"config": emit.arguments["config"]},
                )
            )
        elif emit.method == "change":
            events.append(
                aggregate.changed(
                    version, list(emit.arguments["entries"]), list(emit.arguments["files"])
                )
            )
        else:
            raise TypeError(f"config records no {emit.method!r}")
        lineages.append(commands[emit.lineage].lineage(emit.source))
        version += 1
    if not events:
        return []
    return store.record_with_lineages(
        events,
        lineages,
        settling_parents=list(state.merged.heads)
        if any(emit.method == "settle" for emit in emits)
        else None,
        checked=checked,
    )
