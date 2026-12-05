"""The notices and refusals the text store reports (spec: event-store; design D4, D5, D7;
abandoned-edits design D4). Kept beside store.py so that file stays readable in one or two goes."""

from collections.abc import Sequence
from pathlib import Path

from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.platform.paths import friendly as display
from troupe_store_text.codec import Header
from troupe_store_text.segments import Segment

NOT_DROPPABLE = {
    "committed": "it is committed, and nothing in git is rewritten",
    "shares-segment": "its file holds other events too",
    "parent": "a later event follows it",
    "unknown-event": "no such event is here",
    "remove-failed": "removing its file failed",
}


def not_droppable(
    reason: str, paths: Sequence[Path], *, event: str | None = None, detail: str | None = None
) -> TroupeError:
    where = f" ({', '.join(display(p) for p in paths)})" if paths else ""
    extra = f": {detail}" if detail else ""
    details: dict[str, object] = {"reason": reason, "segments": [str(p) for p in paths]}
    if event is not None:
        details["event"] = event
    fix = (
        "The files named are still there, and their events still read: the latest were removed "
        "first. Once nothing holds them open, the next sync offers to drop what's left."
        if reason == "remove-failed"
        else "Nothing to drop: the events stay recorded."
    )
    return TroupeError(
        "events.not-droppable",
        problem=f"Events can't be dropped: {NOT_DROPPABLE[reason]}{where}{extra}.",
        fix=fix,
        path=str(paths[0].absolute()) if paths else None,
        details=details,
    )


def other_branch(segment: Segment, header: Header) -> Notice:
    details: dict[str, object] = {"session": header.session}
    if header.branch is None:
        made, back = "with no branch checked out (a detached HEAD)", "that commit"
    else:
        made, back = f"on branch {header.branch!r}", repr(header.branch)
        details["branch"] = header.branch
    return Notice(
        "events.other-branch",
        problem=f"Events made {made} and not committed were left out.",
        fix=f"To keep them, switch back to {back} and commit them. If you don't want them, "
        "delete the file.",
        path=str(segment.path.absolute()),
        details=details,
    )


def incomplete_batch(segment: Segment) -> Notice:
    return Notice(
        "events.incomplete-batch",
        problem="This segment ends in a batch whose write was interrupted, so it was left out. "
        "It never took effect.",
        fix="Remove the trailing lines after the last complete batch, or leave them: they are "
        "ignored.",
        path=str(segment.path.absolute()),
        details={"line": segment.lines + 1},
    )


def order_reordered(path: Path, line: int, reason: str) -> Notice:
    return Notice(
        "events.order-rebuilt",
        problem=f"Line {line} of the local order isn't consistent ({reason}): two troupe processes "
        "numbered events at once, before troupe-run/troupe#450 was fixed. The order was rebuilt "
        "and followers start again.",
        fix="Nothing to do: projections are rebuilt from the events.",
        path=str(path.absolute()),
        details={"line": line, "conflict": reason},
    )


def order_repaired(path: Path, repeats: int) -> Notice:
    return Notice(
        "events.order-repaired",
        problem=f"The local order repeated {repeats} line(s), written by two troupe processes at "
        "once before troupe-run/troupe#450 was fixed. They were dropped; every notification id "
        "still names the same event, and followers keep their place.",
        fix="Nothing to do.",
        path=str(path.absolute()),
        details={"repeats": repeats},
    )


def order_rebuilt(path: Path, gone: int) -> Notice:
    return Notice(
        "events.order-rebuilt",
        problem=f"{gone} event(s) in the local order are no longer here (a file was removed, or "
        "a reset dropped them), so the order was rebuilt and followers start again.",
        fix="Nothing to do: projections are rebuilt from the events. Restore the removed file if "
        "it was removed by mistake.",
        path=str(path.absolute()),
        details={"gone": gone},
    )
