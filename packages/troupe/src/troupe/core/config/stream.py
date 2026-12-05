"""Reading and recording the config stream (spec: config; config-model design D2 to D5).

``read`` works out config from the stream's whole history (``troupe.core.config.merge``), and
records nothing. Whether a change may be recorded, and the batch it records, is the config
decider's (``troupe.core.config.deciding``; config-decider design D2).
"""

from collections.abc import Sequence

from troupe.core.config import aggregate
from troupe.core.config.merge import Merged, merge
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore


def read(store: EventStore) -> Merged:
    """Config as the stream's history works it out, branches merged. Records nothing."""
    return merge(store.history(aggregate.STREAM))


def config_at(store: EventStore, heads: Sequence[str]) -> Merged:
    """Config as it was at the version ``heads``: the stream's history up to and including those
    events, merged as ``read`` merges the whole (actor-sequences design D7). How a waiting flow's
    later steps use the config its performance started with, whatever changed since. Refused
    with ``config.version-unknown`` when the stream holds no event of that version."""
    history = list(store.history(aggregate.STREAM))
    parents = {record.id: tuple(record.parents) for record in history}
    missing = sorted(head for head in heads if head not in parents)
    if missing:
        raise TroupeError(
            "config.version-unknown",
            problem=f"Config has no version {', '.join(heads)}: the config stream holds no "
            f"event {', '.join(missing)}.",
            fix="Pull or merge the branch that recorded it, so the config stream has it, then "
            "run the command again.",
            details={"heads": list(heads), "missing": missing},
        )
    keep: set[str] = set()
    pending = list(heads)
    while pending:
        event = pending.pop()
        if event in keep:
            continue
        keep.add(event)
        pending.extend(parents.get(event, ()))
    return merge([record for record in history if record.id in keep])


def refuse_conflicts(merged: Merged) -> None:
    """Refuse with ``config.conflict`` when config has any conflict, naming each and the fix."""
    if not merged.conflicts:
        return
    listed = " ".join(f"({n}) {c.describe()}." for n, c in enumerate(merged.conflicts, start=1))
    raise TroupeError(
        "config.conflict",
        problem=f"Branches' config changes conflict, so config can't be used until they're "
        f"resolved: {listed}",
        fix="Resolve each with one troupe config set (or unset) that sets every value named "
        "above. troupe config get shows both sides.",
        details={
            "conflicts": [
                {
                    "paths": [list(path) for path in conflict.paths],
                    "changes": [c.change for c in conflict.changes],
                    **({"rule": conflict.rule} if conflict.rule is not None else {}),
                }
                for conflict in merged.conflicts
            ]
        },
    )
