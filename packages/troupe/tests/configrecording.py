"""Recording config in tests without the files step: one batch, decided by the config decider over
the stream as it stands, recorded through it (config-decider design D10).

A change seeded here records the files the caller names (none by default), not those config set
would write: the caller writes the files itself if it needs them (``projection.flush``)."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from troupe.core import interim
from troupe.core.config import aggregate, deciding
from troupe.core.config.sweep import Swept
from troupe.core.events import Command, EventStore, Recorded, Unknown
from troupe.core.events.decider import LineageRole, refuse_unless_allowed

Operations = Sequence[tuple[Sequence[str], object]]


def record_change(
    store: EventStore,
    operations: Operations = (),
    *,
    command: Command | None = None,
    files: Sequence[Mapping[str, Any]] = (),
    sweep: Swept | None = None,
) -> list[Recorded]:
    """Decide ``operations``, with ``sweep``'s hand edits when given, as config set (or, with no
    operations, sync) would, refused as it would be, and record the batch: the command's change by
    ``command`` (by default, a CLI command of the store's identity) naming ``files``, and the hand
    edits by the unknown author."""
    state = deciding.fold(store.history(aggregate.STREAM), interim.installed_here())
    swept = sweep if sweep is not None else Swept()
    asked: deciding.ConfigCommand = (
        deciding.Change(tuple(operations), swept) if operations else deciding.Sync(swept)
    )
    decided = refuse_unless_allowed(deciding.decide(state, asked))
    emits = [
        replace(emit, arguments={**emit.arguments, "files": list(files)})
        if emit.method == "change" and emit.lineage == "command"
        else emit
        for emit in decided.emits
    ]
    roles = {emit.lineage for emit in emits}
    commands: dict[LineageRole, Command] = {}
    if "command" in roles:
        commands["command"] = command if command is not None else store.command(via="cli")
    if "file" in roles:
        commands["file"] = store.command(via="file", actor=Unknown())
    return deciding.record(store, state, emits, commands)
