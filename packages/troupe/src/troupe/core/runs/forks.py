"""What a merge left on a run's or a performance's own stream: reading every end of a run whose
history forked, and refusing to record on a forked stream in troupe's words (#572,
merge-fork-winner design D2, D3, D5; #553 review r3). Split from ``queries``, which reads status
and logs with them; a module of its own only to keep each small enough to review in one read."""

from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore, RecordedEvent
from troupe.core.notices import Notice
from troupe.core.runs import performance as performance_events
from troupe.core.runs.projections import RunView, fold_runs

if TYPE_CHECKING:
    from eventsourcing.domain import Aggregate


def with_forks(store: EventStore, runs: dict[str, RunView]) -> dict[str, RunView]:
    """``runs``, each whose own stream the store reports forked given every end it holds
    (merge-fork-winner design D2): only forked streams are walked."""
    for stream in store.forks():
        view = runs.get(str(stream))
        if view is not None:
            view.ends = run_ends(store.history(UUID(view.run_id)), store.theatre)
    return runs


def run_ends(records: list[RecordedEvent], theatre: Path) -> tuple[dict[str, Any], ...]:
    """Every end of a run's stream, as runEnd data, one per head: the records that head descends
    from, folded alone, give its changes' state, and the head its time, branch and file. Empty
    when the stream has one head, or the run has no changes to hold an end (a theatre run).
    Reading them records nothing and picks no end (#572, merge-fork-winner design D2)."""
    by_id = {record.id: record for record in records}
    parented = {parent for record in records for parent in record.parents}
    heads = [record for record in records if record.id not in parented]
    if len(heads) < 2:
        return ()
    ends: list[dict[str, Any]] = []
    for head in heads:
        line: set[str] = set()
        todo = [head.id]
        while todo:
            event = todo.pop()
            if event in line or event not in by_id:
                continue
            line.add(event)
            todo.extend(by_id[event].parents)
        [view] = fold_runs(record for record in records if record.id in line).values()
        if view.started is None:
            return ()
        changes = view.changes()
        if changes is None:
            return ()
        lineage = head.lineage or {}
        branch = (lineage.get("vcs") or {}).get("branch")
        file = Path(head.path)
        if file.is_relative_to(theatre):
            file = file.relative_to(theatre)
        end: dict[str, Any] = {
            "state": changes["state"],
            "at": str(lineage["at"]),
            "file": file.as_posix(),
        }
        if branch is not None:
            end["branch"] = str(branch)
        ends.append(end)
    return tuple(ends)


def load_performance(store: EventStore, performance: str) -> Aggregate | None:
    """The performance's stream loaded, a fork refused in troupe's words: the store's own fix
    (record a settling event) is no command a person has (#553 review r3, R3-1)."""
    try:
        return store.load(UUID(performance))
    except TroupeError as error:
        if error.code != "events.stream-forked":
            raise
        raise TroupeError(
            "events.stream-forked",
            problem=f"Performance {performance}'s stream forked in a way troupe can't read: "
            "its start, not its ends, differs between branches.",
            fix="Nothing else is affected: every other performance carries on. troupe records "
            "nothing more for this one.",
            path=error.path,
            details=error.details,
        ) from None


def load_run(store: EventStore, run: str) -> Aggregate | None:
    """The run's stream loaded, a fork refused in troupe's words: the store's own fix (record a
    settling event) is no command a person has (#572, merge-fork-winner design D5)."""
    return load_stream(store, UUID(run))


def load_stream(store: EventStore, stream: UUID) -> Aggregate | None:
    """A run's or a performance's stream loaded, for recording on it: a fork is refused in
    troupe's words, naming which it is (#572, merge-fork-winner design D5). A performance's
    stream forks when its branches ended it differently: it's split."""
    try:
        return store.load(stream)
    except TroupeError as error:
        if error.code != "events.stream-forked":
            raise
        history = store.history(stream)
        if history and history[0].topic in performance_events.TOPICS:
            problem = (
                f"Performance {stream} is split across branches whose histories were merged, "
                "and troupe picks none of what they left."
            )
            what = "this performance"
        else:
            problem = (
                f"Run {stream}'s own history forked across branches whose histories were "
                "merged, and troupe picks none of its ends."
            )
            what = "this run"
        raise TroupeError(
            "events.stream-forked",
            problem=problem,
            fix="Nothing else is affected: every other run and performance carries on. troupe "
            f"records nothing more on {what}; your files hold whatever your merge kept.",
            path=error.path,
            details=error.details,
        ) from None


def forked_notice(summary: m.RunSummary, performance: m.PerformanceSummary | None) -> Notice:
    """Status's notice of a run whose own history forked (#572, merge-fork-winner design D3):
    every end, none picked, and what its performance's notice says can still be done."""
    changes = summary.changes
    if changes is None or changes.ends is None:
        raise ValueError(f"run {summary.run_id} isn't forked")
    said = "; ".join(
        f"{end.state} on {end.branch}" if end.branch is not None else f"{end.state} on one"
        for end in changes.ends
    )
    fix = (
        m.split_fix(
            performance.performance_id[:8],
            any(part.state == "running" for part in performance.open or []),
            performance.settle or [],
        )
        if performance is not None
        else m.split_fix("", False, [])
    )
    return Notice(
        "run.forked",
        f"Run {summary.run_id}'s own history forked across branches whose histories were "
        f"merged: {said}. troupe picks none of them.",
        fix,
        details={
            "run": summary.run_id,
            "performance": summary.performance_id,
            "ends": [end.to_data() for end in changes.ends],
        },
    )
