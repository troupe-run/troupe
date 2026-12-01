"""status and logs: runs read back from projections (spec: runs; perform-status-logs design D11 to
D13; watch-event-segments design D6).

Each query rebuilds what it needs from the event store with the folds in projections. A run's state
is derived: ended when its end is recorded, otherwise from its lease in this clone. The lease is
the platform's lock on ``.troupe/local/runs/<id>/``, which perform holds while the run goes and
the OS releases if perform dies, so a lock nobody holds means the run was interrupted, and no lease
at all means it was started in another clone. The OS doesn't promise when it releases a dead
process's lock (Windows), so a held lock whose holder, named in the lease's perform.pid, has ended
means interrupted too (run-test-timing design D4). Nothing is ever recorded for an interrupted run.

Following subscribes through the event store port: the store wakes it when anything is recorded,
whoever wrote it. It has no timer for new events. Its one timer checks the lease, because a perform
that dies writes nothing that could wake it.
"""

import asyncio
import contextlib
import dataclasses
import re
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from troupe.core import defaults, strict_json
from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore, RecordedEvent
from troupe.core.files import replace_file
from troupe.core.notices import Notice
from troupe.core.runs import performance as performance_events
from troupe.core.runs.aggregate import STARTED, TOPICS
from troupe.core.runs.backends import (
    PERFORM_PID_FILE,
    Backends,
    lease_dir,
    performance_lease_dir,
    pid_file,
)
from troupe.core.runs.projections import RunView, fold_runs
from troupe.platform import locks, processes
from troupe.platform.errors import (
    LockAlreadyHeldError,
    LockTimeoutError,
    ProcessStateUnknownError,
)

if TYPE_CHECKING:
    from troupe.core.config.entities import Names

_PAGE = 1000


def lease_state(theatre: Path, run_id: str) -> m.State:
    """running, interrupted or unfinished-elsewhere, for a run with no recorded end."""
    return _held(lease_dir(theatre, run_id))


def performance_running(performance: str) -> TroupeError:
    return TroupeError(
        "performance.running",
        problem=f"Performance {performance} is in use: a perform, or an approve carrying it on, "
        "is driving it, in a step or between two, or another accept or discard is settling it.",
        fix=f"Follow it with troupe logs {performance[:8]} --follow, or wait for it to stop and "
        f"check troupe status {performance[:8]}. To stop it now, press Ctrl-C where it's being "
        "performed.",
        details={"performance": performance},
    )


CLAIM_WAIT_SECONDS = 5.0
"""How long a claim on a performance waits for its lease: long enough to ride over a reader's
probe, and over Windows releasing a lock a little after its holder ends, and far shorter than a
drive, which holds it for minutes (#553 deep review pass 3 P3-2, pass 5)."""


@contextlib.contextmanager
def claim_performance(theatre: Path, performance_id: str) -> Iterator[None]:
    """Hold the performance for the block, by holding its lease's OS lock and nothing else.
    Refused with performance.running while another process (or another command in this one)
    drives or settles it, and with performance.lock-held while the lock is still held by a holder
    that has ended, which the OS releases in a moment. The claimer's pid is in the lease while it
    holds it, and gone once it lets go (owner decision 2026-11-29, "Stop riding; refuse clearly":
    run-test-timing D4 governs how a held lease reads, never taking one)."""
    lease = performance_lease_dir(theatre, performance_id)
    lease.mkdir(parents=True, exist_ok=True)
    with contextlib.ExitStack() as stack:
        if not _take_within(stack, lease, CLAIM_WAIT_SECONDS):
            if _holder_has_ended(lease):
                raise performance_lock_held(performance_id, lease)
            raise performance_running(performance_id)
        with leased_pid(lease):
            yield


def performance_lock_held(performance: str, lease: Path) -> TroupeError:
    try:
        found = _PID_FILE.fullmatch((lease / PERFORM_PID_FILE).read_bytes())
    except OSError:
        found = None
    pid = int(found[1]) if found is not None else 0
    lock = lease / locks.LOCK_FILE_NAME
    return TroupeError(
        "performance.lock-held",
        problem=f"Performance {performance}'s lease is still locked, though the process that "
        f"held it (pid {pid}) has ended: the OS hasn't released its lock yet.",
        fix=f"Try again in a moment. If it goes on, something still has {lock} open: find it "
        "with Resource Monitor's handle search on Windows, or lsof or fuser elsewhere, and "
        "ending that process frees it.",
        path=str(lock),
        details={"performance": performance},
    )


def _take_within(stack: contextlib.ExitStack, lease: Path, seconds: float) -> bool:
    """Take the lease's lock into ``stack`` within ``seconds``; whether it was taken. A holder in
    this same process is waited out too, as another process's is."""
    deadline = time.monotonic() + seconds
    while True:
        remaining = max(0.0, deadline - time.monotonic())
        try:
            stack.enter_context(locks.hold(lease, timeout=remaining, announce_after=seconds))
            return True
        except LockTimeoutError:
            return False
        except LockAlreadyHeldError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(min(0.05, remaining))


@contextlib.contextmanager
def leased_pid(lease: Path) -> Iterator[None]:
    """This process's pid in the lease for the block, cleared before the lease is let go, so the
    next holder never finds it and takes it for a holder that has ended."""
    pid = lease / PERFORM_PID_FILE
    mine = pid_file()
    replace_file(pid, mine)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            if pid.read_bytes() == mine:
                pid.unlink()


def performance_driven(theatre: Path, performance_id: str) -> bool:
    """Whether a perform, or an approve carrying a flow on, is driving the performance in this
    clone now: its lease is held by a process that hasn't ended (#553 deep review F2)."""
    return _held(performance_lease_dir(theatre, performance_id)) == "running"


PROBE_RETRY_SECONDS = 0.25
"""How long a reader looks again at a lease that's locked with no pid in it, before reading it as
running: long enough to outlast another reader's probe."""


def _held(lease: Path) -> m.State:
    """A lease as a reader finds it: running while a live process holds it, interrupted once
    nobody does or its holder has ended, unfinished-elsewhere when this clone has none."""
    if not lease.is_dir():
        return "unfinished-elsewhere"
    deadline = time.monotonic() + PROBE_RETRY_SECONDS
    while True:
        try:
            with locks.hold(lease, timeout=0, announce_after=0):
                return "interrupted"
        except (LockTimeoutError, LockAlreadyHeldError):
            if (lease / PERFORM_PID_FILE).exists() or time.monotonic() >= deadline:
                return "interrupted" if _holder_has_ended(lease) else "running"
            # Held with no pid yet: another reader's probe, which lets go at once, or a holder
            # about to write its pid. Look again before answering (#553 deep review pass 4,
            # P4-3).
            time.sleep(0.02)


_PID_FILE = re.compile(rb"([1-9][0-9]*)\n([^\r\n]+)\n")
"""perform.pid as perform writes it: the pid in ASCII decimal, then its namespace token, each
followed by a line feed."""


def _holder_has_ended(lease: Path) -> bool:
    """Whether the process the lease's perform.pid names has ended (design D4, D5).

    Only a pid proven ended, in this process's pid namespace, says so. A missing, unreadable or
    malformed file, a token that isn't this process's own, no token here, a pid still running, or
    one the OS can't answer for, all say no: the lock stays the authority, so the run reads as
    running, as it did before the pid was recorded. A wrong "interrupted" would let discard remove
    a live run's worktree; a wrong "running" only lasts until the OS releases the lock.
    """
    try:
        data = (lease / PERFORM_PID_FILE).read_bytes()
    except OSError:
        return False
    found = _PID_FILE.fullmatch(data)
    token = processes.namespace_token()
    if found is None or token is None or found[2] != token.encode("utf-8"):
        return False
    try:
        return not processes.is_running(int(found[1]))
    except (ValueError, ProcessStateUnknownError):
        return False


def run_state(view: RunView, theatre: Path) -> m.State:
    return "ended" if view.ended is not None else lease_state(theatre, view.run_id)


def state_notice(run_id: str, state: m.State) -> Notice | None:
    if state == "interrupted":
        return Notice(
            "run.interrupted",
            problem=f"Run {run_id} has no recorded end, and the troupe perform that ran it has "
            "stopped: it was interrupted before it could record how the run ended.",
            fix="Check the run's events and transcript for how far it got, then perform it "
            "again if you need to. Nothing is recorded on its behalf.",
            details={"run": run_id},
        )
    if state == "unfinished-elsewhere":
        return Notice(
            "run.unfinished-elsewhere",
            problem=f"Run {run_id} has no recorded end, and it was started in another clone, so "
            "this one can't tell whether it is still going.",
            fix="Check the clone that started it. If it is still going there, its end arrives "
            "here once it is committed and pulled.",
            details={"run": run_id},
        )
    return None


def _recordings(store: EventStore, topics: tuple[str, ...] = TOPICS) -> Iterator[RecordedEvent]:
    low = 1
    while True:
        page = store.recorder.notifications(low, _PAGE, None, topics)
        if not page:
            return
        for _, recording in page:
            yield recording
        low = page[-1][0] + 1


def refuse_runs_before_performances(store: EventStore) -> None:
    """Refuse a store holding a run recorded before performances, reading only runs' starts: what
    perform checks before it records or runs anything, without folding every run's events
    (performances design D8)."""
    older = [
        str(recording.stream)
        for recording in _recordings(store, (STARTED,))
        if "performance" not in (recording.lineage or {})
    ]
    if older:
        raise _recorded_before_performances(store, older)


def read_runs(store: EventStore) -> dict[str, RunView]:
    """Every run whose start is recorded, in the local order each was first seen. A run whose
    start names no performance was recorded before performances: reading refuses the store, naming
    every such run and how to fix it (performances design D8)."""
    runs = {run_id: view for run_id, view in fold_runs(_recordings(store)).items() if view.visible}
    older = [run_id for run_id, view in runs.items() if view.performance is None]
    if older:
        raise _recorded_before_performances(store, older)
    return runs


def _recorded_before_performances(store: EventStore, older: list[str]) -> TroupeError:
    """run.recorded-before-performances for ``older``: the event files holding their events, split
    into those that hold nothing else (to remove and commit) and those that hold other events too
    (to keep). troupe never removes them itself, and never reads such a run without a performance
    (contributing/releasing.md, "Records an older troupe wrote")."""
    theirs = {UUID(run_id) for run_id in older}
    files: dict[Path, bool] = {}
    """Each file holding one of their events, and whether it holds anything else."""
    others: set[Path] = set()
    for recording in _recordings(store, ()):
        stream = recording.stream
        if isinstance(stream, UUID) and stream in theirs:
            files.setdefault(recording.path, False)
        else:
            others.add(recording.path)
    shown = {path: _relative(store.theatre, path) for path in files}
    remove = sorted(shown[path] for path in files if path not in others)
    keep = sorted(shown[path] for path in files if path in others)
    listed = ", ".join(run_id[:8] for run_id in older)
    removing = (
        f"remove {', '.join(remove)} and commit that, which loses only those runs"
        if remove
        else "no file holds only those runs, so none can be removed without losing other events"
    )
    kept = f" Keep {', '.join(keep)}: each holds other events too." if keep else ""
    return TroupeError(
        "run.recorded-before-performances",
        problem=f"This theatre holds {len(older)} run(s) recorded before performances (troupe "
        f"0.5.0): {listed}. This troupe doesn't read runs from before then, and doesn't change "
        "them.",
        fix="To read them, use a troupe before 0.5 (troupe-run<0.5). To go on without them, "
        f"{removing}.{kept}",
        details={"runs": older, "remove": remove, "keep": keep},
    )


def _relative(theatre: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(theatre.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


Named = tuple[Literal["run", "performance"], str]
"""What a reference names: a run, or a performance, by its full id."""


def performance_runs(performance: str, runs: dict[str, RunView]) -> list[str]:
    """The runs of ``performance``, in step order."""
    mine = [view for view in runs.values() if view.performance == performance]
    mine.sort(key=lambda view: int((view.started or {}).get("step", 1)))
    return [view.run_id for view in mine]


def resolve_ref(ref: str, runs: dict[str, RunView]) -> Named:
    """What ``ref`` names: a run or a performance, by a full id or a prefix of at least 8 hex
    digits matching exactly one of either (actor-sequences design D9)."""
    performances: dict[str, list[str]] = {}
    for run_id, view in runs.items():
        if view.performance is not None:
            performances.setdefault(view.performance, []).append(run_id)
    if ref in runs:
        return "run", ref
    if ref in performances:
        return "performance", ref
    matches = sorted(
        {
            *(run_id for run_id in runs if run_id.startswith(ref)),
            *(performance for performance in performances if performance.startswith(ref)),
        }
    )
    if not matches:
        raise TroupeError(
            "run.not-found",
            problem=f"No run or performance here has an id starting {ref}.",
            fix="Run `troupe status` to list the runs here. A run started in another clone "
            "arrives once it is committed and pulled.",
            details={"run": ref},
        )
    if len(matches) > 1:
        raise TroupeError(
            "run.ambiguous-id",
            problem=f"More than one run or performance has an id starting {ref}: "
            f"{', '.join(matches)}.",
            fix="Give more of the id, enough to match one run or performance.",
            details={"run": ref, "matches": matches},
        )
    [match] = matches
    if match in performances:
        return "performance", match
    return "run", match


@dataclasses.dataclass(frozen=True)
class PerformanceEnd:
    """One end of a performance ended differently on more than one branch: its outcome, when,
    which branch, and the event file it's recorded in (#553 review r3, R3-1; owner,
    2026-11-30)."""

    outcome: str
    at: str
    branch: str | None
    file: Path

    def to_data(self, theatre: Path | None = None) -> dict[str, Any]:
        file = self.file
        if theatre is not None and file.is_relative_to(theatre):
            file = file.relative_to(theatre)
        data: dict[str, Any] = {"outcome": self.outcome, "at": self.at, "file": file.as_posix()}
        if self.branch is not None:
            data["branch"] = self.branch
        return data


@dataclasses.dataclass(frozen=True)
class PerformanceView:
    """A performance as its stream records it: what it performed, how many steps it has, and its
    outcome once it ended; ``split`` with every end, when branches ended it differently."""

    performance_id: str
    performed: dict[str, Any]
    steps: int
    outcome: str | None = None
    ends: tuple[PerformanceEnd, ...] = ()


def performance_ends(store: EventStore, performance: str) -> tuple[PerformanceEnd, ...]:
    """Every end recorded on a performance's stream, in the store's order: more than one only when
    branches that each ended it were merged. Reading them records nothing and picks no winner."""
    found: list[PerformanceEnd] = []
    for record in store.history(UUID(performance)):
        if record.topic != performance_events.ENDED:
            continue
        state = strict_json.loads(record.state)
        if not isinstance(state, dict):
            raise TypeError("a performance event's state is a JSON object")
        lineage = record.lineage or {}
        branch = (lineage.get("vcs") or {}).get("branch")
        found.append(
            PerformanceEnd(
                str(state["outcome"]),
                str(lineage.get("at", "")),
                str(branch) if branch is not None else None,
                Path(record.path),
            )
        )
    return tuple(found)


def read_performances(store: EventStore) -> dict[str, PerformanceView]:
    """Every performance whose start is recorded, by id. One ended differently on more than one
    branch, its stream forked, reads as ``split`` with every end it holds: nothing is recorded,
    no end is picked, and no other performance is affected (owner, 2026-11-30)."""
    found: dict[str, PerformanceView] = {}
    for recording in _recordings(store, performance_events.TOPICS):
        state = strict_json.loads(recording.state)
        if not isinstance(state, dict):
            raise TypeError("a performance event's state is a JSON object")
        key = str(recording.stream)
        if recording.topic == performance_events.STARTED:
            found[key] = PerformanceView(key, dict(state["performed"]), len(state["steps"]))
        elif key in found:
            found[key] = dataclasses.replace(found[key], outcome=str(state["outcome"]))
    for stream in store.forks():
        view = found.get(str(stream))
        if view is not None:
            found[view.performance_id] = split_view(store, view)
    return found


def split_view(store: EventStore, view: PerformanceView) -> PerformanceView:
    """``view``, whose stream forked, read with every end it holds. Its start is one event, so a
    fork of a performance is always of its ends; one that isn't is refused, in troupe's words."""
    from troupe.core.runs.flow import SPLIT

    ends = performance_ends(store, view.performance_id)
    if len(ends) < 2:
        load_performance(store, view.performance_id)  # raises: a fork that isn't of its ends
        raise TypeError(f"performance {view.performance_id}'s fork isn't of its ends")
    return dataclasses.replace(view, outcome=SPLIT, ends=ends)


def read_performance(store: EventStore, performance: str) -> PerformanceView | None:
    """One performance as ``read_performances`` reads it, a fork of its ends included; None when
    its start isn't recorded."""
    if UUID(performance) not in {UUID(str(stream)) for stream in store.forks()}:
        loaded = load_performance(store, performance)
        if not isinstance(loaded, performance_events.Performance):
            return None
        return PerformanceView(
            performance, dict(loaded.performed), len(loaded.steps), loaded.outcome
        )
    started = next(
        (r for r in store.history(UUID(performance)) if r.topic == performance_events.STARTED),
        None,
    )
    if started is None:
        return None
    state = strict_json.loads(started.state)
    if not isinstance(state, dict):
        raise TypeError("a performance event's state is a JSON object")
    view = PerformanceView(performance, dict(state["performed"]), len(state["steps"]))
    return split_view(store, view)


def load_performance(store: EventStore, performance: str) -> object:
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


WENT_ON_FILE = "went-on"
"""In a performance's lease: ``<run id> <change id>`` of the approval by which a person, through
approve in this clone, last let a step's work go on. Written before that approval is recorded,
and matched against the change the record carries, so neither a crash nor another clone's
approval can make it lie. The lease is local and never committed (#553 deep review pass 6,
P6-1)."""


def record_went_on(theatre: Path, performance_id: str, run_id: str, change: str) -> None:
    """Note that approve in this clone is letting ``run_id``'s work go on, by the approval whose
    lineage carries ``change``."""
    lease = performance_lease_dir(theatre, performance_id)
    lease.mkdir(parents=True, exist_ok=True)
    replace_file(lease / WENT_ON_FILE, f"{run_id} {change}".encode("ascii"))


def _went_on_here(performance_id: str, latest: RunView, theatre: Path) -> bool:
    """Whether this clone let ``latest``'s work go on. An approval recorded with the step's end
    (troupe's, or none for a step that changed nothing) came from the clone that ran the step:
    the one with the step's run lease, where perform wrote its pid before the start was
    recorded. A person's approval came from this clone iff went-on names it, run and change."""
    approved = latest.went_on_as
    if approved is None or approved[0] == "troupe":
        return (lease_dir(theatre, latest.run_id) / PERFORM_PID_FILE).exists()
    try:
        noted = (performance_lease_dir(theatre, performance_id) / WENT_ON_FILE).read_bytes()
    except OSError:
        return False
    return noted == f"{latest.run_id} {approved[1]}".encode("ascii")


def going_on_elsewhere(view: PerformanceView, latest: RunView, theatre: Path) -> bool:
    """Whether an open performance, whose latest step ended letting its work go on, is being
    driven in another clone: another clone let that step's work go on, so its next step may be
    going there (#553 deep review pass 4 P4-5, pass 5 P5-3, pass 6 P6-1)."""
    if view.outcome is not None or latest.ended is None:
        return False
    state = (latest.changes() or {}).get("state")
    step = int((latest.started or {}).get("step", 1))
    if not (state == "approved" or (state == "none" and step < view.steps)):
        return False
    return not _went_on_here(view.performance_id, latest, theatre)


def home_here(runs: list[RunView], theatre: Path) -> bool:
    """Whether this clone is the home of the performance whose runs are ``runs``: its step 1 ran
    here, as the pid perform wrote into that run's lease proves (spec: performances)."""
    first = min(runs, key=lambda view: int((view.started or {}).get("step", 1)))
    return (lease_dir(theatre, first.run_id) / PERFORM_PID_FILE).exists()


def performance_summary(
    view: PerformanceView, runs: list[RunView], theatre: Path, store: EventStore | None = None
) -> m.PerformanceSummary:
    """``view`` as status shows it, from its runs in step order: where it is is its end, or what
    its latest run is doing (actor-sequences design D10)."""
    latest = runs[-1]
    step = int((latest.started or {}).get("step", 1))
    from troupe.core.runs import flow

    state: m.PerformanceState
    split = flow.split(view.outcome, runs)
    if split:
        # Its history isn't one line: branches merged with what each left (owner, 2026-11-30).
        state = "split"
    elif view.outcome is not None:
        state = "ended"
    elif performance_driven(theatre, view.performance_id):
        # Between two steps no run is going, but its perform still is (#553 deep review F2).
        state = "running"
    else:
        run = run_state(latest, theatre)
        if run in ("running", "unfinished-elsewhere"):
            state = run
        elif not home_here(runs, theatre):
            # Open, and answered only in its home, which isn't here: whether waiting at its gate
            # or stopped, it's unfinished there (#553 review r3, R3-2).
            state = "unfinished-elsewhere"
        elif (latest.changes() or {}).get("state") == "waiting":
            state = "waiting"
        elif going_on_elsewhere(view, latest, theatre):
            state = "unfinished-elsewhere"
        else:
            state = "interrupted"
    data: dict[str, Any] = {
        "performanceId": view.performance_id,
        "performed": view.performed,
        "steps": view.steps,
        "state": state,
        "step": step,
        "runs": [run.run_id for run in runs],
    }
    if view.outcome is not None:
        data["outcome"] = view.outcome
    if view.ends:
        data["ends"] = [end.to_data(theatre) for end in view.ends]
    if split:
        data["open"] = [
            {
                "run": run.run_id,
                "step": flow.step_of(run),
                "state": flow.open_state(
                    run, run_state(run, theatre) if run.ended is None else None
                ),
            }
            for run in flow.open_runs(runs)
        ]
    settle = _settle_by(store, view, runs, theatre) if store is not None else []
    if settle:
        data["settle"] = settle
    return m.PerformanceSummary.from_data(data)


def _settle_by(
    store: EventStore, view: PerformanceView, runs: list[RunView], theatre: Path
) -> list[str]:
    """What settles a performance's work so far, asked of the decider itself: accept and discard
    naming the performance, each run through its checks and decided, listed when allowed. So it
    names only commands its state allows, by construction (#553 review r2, R2-4)."""
    from troupe.core.events.decider import Allowed
    from troupe.core.runs import flow
    from troupe.core.runs.handling import checks_for, read_state

    state, local = read_state(store, theatre, view.performance_id, runs=runs)
    ref = flow.Ref("performance", view.performance_id)
    allowed: list[str] = []
    for verb, command in (("accept", flow.Accept(ref)), ("discard", flow.Discard(ref))):
        refused = any(check(state, local, held=False) for check in checks_for(ref, verb))
        if not refused and isinstance(flow.decide(state, command), Allowed):
            allowed.append(verb)
    return allowed


def _summary(
    view: RunView, theatre: Path, notices: list[Notice], names: "Names | None" = None
) -> m.RunSummary:
    state = run_state(view, theatre)
    notice = state_notice(view.run_id, state)
    if notice is not None:
        notices.append(notice)
    summary = view.summary(state)
    return _with_name_now(summary, view, names)


def _names(store: EventStore) -> "Names | None":
    """What each actor name at a config version is called now (config-mv design D4). None when
    config's stream can't be read: status and logs read runs, so they still show them, without
    the name now, and every command that uses config says what's wrong with it."""
    from troupe.core.config.stream import read

    try:
        return read(store).names
    except TroupeError:
        return None


def _with_name_now(summary: m.RunSummary, view: RunView, names: "Names | None") -> m.RunSummary:
    """``summary`` with ``actorNow`` when the run's actor was renamed since: the entity its name
    meant at the run's config version, under the name it has now."""
    from troupe.core.config.kinds import ACTORS

    if names is None or view.started is None:
        return summary
    heads = view.started.get("config") or []
    now = names.current(ACTORS, summary.actor, [str(head) for head in heads])
    if now is None or now == summary.actor:
        return summary
    return dataclasses.replace(summary, actor_now=now)


def _status(request: m.StatusRequest, session: Session, backends: Backends) -> m.StatusResult:
    store = backends.event_store(session)
    runs = read_runs(store)
    notices: list[Notice] = []
    cues: list[m.OpenCue] = []
    if request.run is not None:
        # A run alone, or a performance with every step, newest first (actor-sequences D9).
        kind, named = resolve_ref(request.run, runs)
        ids = [named] if kind == "run" else list(reversed(performance_runs(named, runs)))
        chosen = [runs[run_id] for run_id in ids]
    else:
        limit = request.limit or defaults.STATUS_RUNS_LIMIT
        chosen = _newest_performances(runs, limit)
        # Every open cue, whatever the limit, newest first (spec: gates, "Status lists every open
        # cue").
        found = (
            cue
            for view in runs.values()
            if (cue := view.open_cue()) is not None
            and _answerable_here(view, runs, session.theatre, store)
        )
        cues = sorted(found, key=lambda c: c.raised_at, reverse=True)
    names = _names(store)
    summaries = [_summary(view, session.theatre, notices, names) for view in chosen]
    performances = _performances_of(store, chosen, runs, session.theatre)
    notices.extend(split_notice(summary) for summary in performances if summary.state == "split")
    return m.StatusResult(
        runs=summaries,
        performances=performances,
        cues=cues,
        notices=[m.NoticeData.of(n) for n in [*store.notices(), *notices]],
    )


def split_notice(summary: m.PerformanceSummary) -> Notice:
    """Status's notice of a performance split across branches (owner, 2026-11-30)."""

    said = m.split_said(
        summary.outcome if summary.outcome != m.SPLIT else None,
        [end.outcome for end in summary.ends or []],
        [(part.step, part.state) for part in summary.open or []],
    )
    details: dict[str, Any] = {
        "performance": summary.performance_id,
        "open": [part.to_data() for part in summary.open or []],
    }
    if summary.ends:
        details["ends"] = [end.to_data() for end in summary.ends]
    elif summary.outcome is not None:
        details["outcome"] = summary.outcome
    return Notice(
        "performance.split",
        f"Performance {summary.performance_id} is split across branches whose histories were "
        f"merged: {said}. troupe picks none of them.",
        m.split_fix(
            summary.performance_id[:8],
            any(part.state == "running" for part in summary.open or []),
            summary.settle or [],
        ),
        details=details,
    )


def _answerable_here(
    view: RunView,
    runs: dict[str, RunView],
    theatre: Path,
    store: EventStore,
) -> bool:
    """Whether a cue of ``view`` could be answered here, asked of approve's own checks and the
    decider: only in its performance's home, while it's open, one line, and not holding progress
    from elsewhere (#553 review r3, R3-2; review r4; owner, 2026-11-30)."""
    from troupe.core.events.decider import Allowed
    from troupe.core.runs import flow
    from troupe.core.runs.handling import checks_for, read_state

    if view.performance is None:
        return True
    mine = [runs[run_id] for run_id in performance_runs(view.performance, runs)]
    try:
        state, local = read_state(store, theatre, view.performance, runs=mine)
    except TroupeError:
        # Its performance can't be read here (its start not pulled, or forked): its cue can't be
        # answered here, and status still lists everything else (GitHub's review of 2c2d2bf1).
        return False
    ref = flow.Ref("run", view.performance, view.run_id)
    if any(check(state, local, held=False) for check in checks_for(ref, "approve")):
        return False
    return isinstance(flow.decide(state, flow.Approve(ref)), Allowed)


def _newest_performances(runs: dict[str, RunView], limit: int) -> list[RunView]:
    """The runs of the newest ``limit`` performances, newest first, every run of each: the limit
    counts performances, so a flow is never cut part-way (#553, GitHub's review of 5f0472dc)."""
    newest = list(reversed(runs.values()))
    kept = list(dict.fromkeys(view.performance or view.run_id for view in newest))
    wanted = set(kept[:limit])
    return [view for view in newest if (view.performance or view.run_id) in wanted]


def summarise_performance(
    store: EventStore, performance_id: str, theatre: Path
) -> m.PerformanceSummary:
    """The performance ``performance_id`` as status summarises it, read from the store."""
    runs = read_runs(store)
    view = read_performances(store)[performance_id]
    mine = [runs[run_id] for run_id in performance_runs(performance_id, runs)]
    return performance_summary(view, mine, theatre, store)


def _performances_of(
    store: EventStore, chosen: list[RunView], runs: dict[str, RunView], theatre: Path
) -> list[m.PerformanceSummary]:
    """The performances ``chosen`` are steps of, newest first, each with every run it has."""
    recorded = read_performances(store)
    order = list(dict.fromkeys(view.performance for view in chosen if view.performance))
    return [
        performance_summary(
            recorded[performance],
            [runs[run_id] for run_id in performance_runs(performance, runs)],
            theatre,
            store,
        )
        for performance in order
        if performance in recorded
    ]


async def status(
    request: m.StatusRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.StatusResult:
    """One run's summary, or the most recent runs', newest first."""
    del send  # status has no updates
    return await asyncio.to_thread(_status, request, session, backends or Backends())


def _log(store: EventStore, run_id: str) -> RunView:
    [view] = fold_runs(store.history(UUID(run_id)), keep_log=True).values()
    return view


class _Wakeup(threading.Event):
    """A listener for the store's subscription that also wakes a coroutine on ``loop``. The store
    sets it from its own thread."""

    def __init__(self, loop: asyncio.AbstractEventLoop, wake: asyncio.Event) -> None:
        super().__init__()
        self._loop = loop
        self._wake = wake

    def set(self) -> None:
        super().set()
        with contextlib.suppress(RuntimeError):  # the loop has already closed
            self._loop.call_soon_threadsafe(self._wake.set)


async def _woken(wake: asyncio.Event, cancel: asyncio.Event, timeout: float) -> bool:
    """Wait for a wake, a cancel or ``timeout``. Whether it was a wake."""
    waits = [asyncio.ensure_future(wake.wait()), asyncio.ensure_future(cancel.wait())]
    _, pending = await asyncio.wait(waits, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    for waiting in pending:
        waiting.cancel()
    return wake.is_set()


def _once(notices: list[Notice]) -> list[Notice]:
    """Each notice once, by code and path, keeping the first."""
    seen: set[tuple[str, str | None]] = set()
    kept: list[Notice] = []
    for notice in notices:
        if (notice.code, notice.path) not in seen:
            seen.add((notice.code, notice.path))
            kept.append(notice)
    return kept


async def logs(
    request: m.LogsRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.LogsResult:
    """A run's log: its events in seq order and its recorded notices, each in its recorded place.
    With follow, each new entry is sent as it is recorded, until the run ends or stops running.
    Following listens to the store's subscription, which wakes it whenever anything is recorded; a
    wake re-reads the run. Every LOGS_LEASE_CHECK_SECONDS it also checks that the run is still
    running. If the store can only poll, its notice is sent at once. A performance of more than
    one step gives every step's log in step order, and following goes on from step to step
    (actor-sequences design D10).
    """
    backends = backends or Backends()
    store = await asyncio.to_thread(backends.event_store, session)
    runs = await asyncio.to_thread(read_runs, store)
    kind, named = resolve_ref(request.run, runs)
    if kind == "run":
        return await _run_logs(request, session, send, store, named)
    recorded = await asyncio.to_thread(read_performances, store)
    ids = performance_runs(named, runs)
    if named not in recorded or recorded[named].steps == 1:
        return await _run_logs(request, session, send, store, ids[-1])
    return await _performance_logs(request, session, send, store, named)


async def _run_logs(
    request: m.LogsRequest, session: Session, send: Send, store: EventStore, run_id: str
) -> m.LogsResult:
    if not request.follow:
        view = await asyncio.to_thread(_log, store, run_id)
        notices: list[Notice] = []
        names = await asyncio.to_thread(_names, store)
        summary = _summary(view, session.theatre, notices, names)
        return m.LogsResult(
            run=summary,
            log=view.log,
            notices=[m.NoticeData.of(n) for n in [*store.notices(), *notices]],
        )
    cancel = session.cancel.bind()
    wake = asyncio.Event()
    listener = _Wakeup(asyncio.get_running_loop(), wake)
    # Listen before the first read, so nothing recorded between the two is missed.
    await asyncio.to_thread(store.recorder.listen, listener)
    try:
        found = await _polling_notices(store, send)
        view = await _follow_run(store, session.theatre, run_id, send, wake, cancel, 0)
        found.extend(await asyncio.to_thread(store.notices))
    finally:
        await asyncio.to_thread(store.recorder.unlisten, listener)
    notices = []
    names = await asyncio.to_thread(_names, store)
    summary = _summary(view, session.theatre, notices, names)
    return m.LogsResult(
        run=summary,
        log=view.log,
        notices=[m.NoticeData.of(n) for n in _once([*found, *notices])],
    )


async def _polling_notices(store: EventStore, send: Send) -> list[Notice]:
    found = await asyncio.to_thread(store.notices)
    for notice in found:
        if notice.code == "events.subscription-polling":
            send(m.NoticeUpdate(notice=m.NoticeData.of(notice)))
    return found


async def _follow_run(
    store: EventStore,
    theatre: Path,
    run_id: str,
    send: Send,
    wake: asyncio.Event,
    cancel: asyncio.Event,
    sent: int,
) -> RunView:
    """Send the run's entries from ``sent`` on, as they're recorded, until it ends or stops
    running; the run as last read."""
    view = await asyncio.to_thread(_log, store, run_id)
    while True:
        for entry in view.log[sent:]:
            send(entry)
        sent = len(view.log)
        if view.ended is not None or cancel.is_set():
            return view
        if run_state(view, theatre) != "running":
            # One last read: the end may have been recorded as the lease was released.
            view = await asyncio.to_thread(_log, store, run_id)
            for entry in view.log[sent:]:
                send(entry)
            return view
        if await _woken(wake, cancel, defaults.LOGS_LEASE_CHECK_SECONDS):
            wake.clear()  # before reading, so a write during the read wakes the next wait
            view = await asyncio.to_thread(_log, store, run_id)


def _goes_on(store: EventStore, performance: str, view: RunView) -> bool:
    """Whether a performance whose latest run is ``view`` may yet start another step: it has no
    end, and that run ended with work going on to the next step."""
    if read_performances(store)[performance].outcome is not None:
        return False
    return (view.changes() or {}).get("state") in ("approved", "none")


async def _performance_logs(
    request: m.LogsRequest, session: Session, send: Send, store: EventStore, performance: str
) -> m.LogsResult:
    theatre = session.theatre

    def steps() -> list[RunView]:
        found = read_runs(store)
        return [_log(store, run_id) for run_id in performance_runs(performance, found)]

    if not request.follow:
        views = await asyncio.to_thread(steps)
        found: list[Notice] = list(store.notices())
    else:
        cancel = session.cancel.bind()
        wake = asyncio.Event()
        listener = _Wakeup(asyncio.get_running_loop(), wake)
        await asyncio.to_thread(store.recorder.listen, listener)
        try:
            found = await _polling_notices(store, send)
            recorded_steps = (await asyncio.to_thread(read_performances, store))[performance].steps
            index = 0
            while not cancel.is_set():
                views = await asyncio.to_thread(steps)
                if index >= len(views):
                    # The step before ended with its work going on: wait for the next to start
                    # while its perform still drives the performance, and stop once it doesn't
                    # (#553 deep review F6).
                    if not await asyncio.to_thread(_goes_on, store, performance, views[-1]):
                        break
                    if await _woken(wake, cancel, defaults.LOGS_LEASE_CHECK_SECONDS):
                        wake.clear()
                        continue
                    # Not driven any more: one last read, as the next step's start may have
                    # been recorded just now.
                    if not performance_driven(theatre, performance) and len(
                        await asyncio.to_thread(steps)
                    ) == len(views):
                        break
                    continue
                current = views[index]
                started = current.started or {}
                send(
                    m.Started(
                        run_id=current.run_id,
                        performance_id=performance,
                        step=int(started.get("step", index + 1)),
                        steps=recorded_steps,
                        actor=str(started.get("actor")),
                    )
                )
                done = await _follow_run(store, theatre, current.run_id, send, wake, cancel, 0)
                index += 1
                if done.ended is None or not await asyncio.to_thread(
                    _goes_on, store, performance, done
                ):
                    break
            views = await asyncio.to_thread(steps)
            found.extend(await asyncio.to_thread(store.notices))
        finally:
            await asyncio.to_thread(store.recorder.unlisten, listener)
    notices: list[Notice] = []
    names = await asyncio.to_thread(_names, store)
    summaries = [_summary(view, theatre, notices, names) for view in views]
    return m.LogsResult(
        run=summaries[-1],
        log=[entry for view in views for entry in view.log],
        notices=[m.NoticeData.of(n) for n in _once([*found, *notices])],
        steps=summaries if len(summaries) > 1 else None,
    )
