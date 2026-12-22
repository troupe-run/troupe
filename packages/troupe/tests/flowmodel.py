"""A model of a performance's history at the store layer, with no git and no process (#553
reviews r6 and r7; #587's test layers): it drives the real deciders (a step's end, troupe's turn,
the advance between steps, and a person's approve, reject, accept, discard and diff), records
each decision through ``handling.record`` into a real event store on a plain directory, and reads
it back as status does.

What it maps by hand is perform's capture of a step's changes (``captured``, then ``own`` for a
middle step); test_flows_perform.py ties that to real performs. Each history is drawn from a
hypothesis ``DataObject`` or replayed from a list of draws (``Scripted``): the property tests in
integration/test_flow_one_line_property.py draw them, the flows tests at the store layer replay
the states they name.
"""

import re
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from hypothesis import strategies as st

from flowmaps import recorded
from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE
from runtesting import outcome as ran
from storetesting import files_service
from troupe.core.events import EventStore
from troupe.core.events.decider import HOLDER, Allowed, Emit
from troupe.core.runs import flow, flow_stopped, flow_turns, gate, handling, queries
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir
from troupe.core.runs.performance import Performance
from troupe.core.runs.queries import record_went_on
from troupe.core.workspaces import worktree_path

WORKTREE = ".troupe/local/worktrees/"
BASE = "c0ffee" + "0" * 34
HASH = "sha256:" + "d" * 64
SOFAR = "sha256:" + "e" * 64
UNDO = "sha256:" + "f" * 64
CAPTURE_FAILED = {
    "code": "vcs.failed",
    "problem": "git failed",
    "fix": "Check the disk.",
    "details": {"command": "git diff", "exitStatus": 128},
}
OUTCOMES = ("succeeded",) * 5 + ("failed", "cancelled", "could-not-start", "crash")
"""How a step ends, weighted toward going on, so a flow reaches its later steps and gates."""
KINDS = ("work", "work", "nothing", "nothing", "undo", "error")
RARELY = st.sampled_from((False,) * 5 + (True,))
"""Something that stops a flow (Ctrl-C, perform dying), drawn rarely so most flows go on."""
COMMANDS = ("approve", "reject", "accept", "discard", "diff")


@dataclass
class Line:
    """One branch of a performance's history, in its own theatre."""

    path: Path
    performance: str
    steps: int
    person: tuple[bool, ...]
    """For each step, whether a role other than troupe is its gate's first approver (else
    troupe)."""
    work: bool = False
    """Whether the work so far holds changes, for the next step's capture."""
    stops: Any = RARELY
    """How often something stops a flow (Ctrl-C, perform dying): rarely on one line, often on
    the merged test's branches, so they reach a flow stopped on one branch (#553 review r8)."""
    stores: list[EventStore] = field(default_factory=list)
    leases: bool = False
    """Whether this clone writes what perform and approve write here: each run's pid in its lease
    before its start, and went-on when a person lets a step's work go on (read by
    ``handling.read_state``'s home, fault and run states)."""
    checked: bool = True
    """Whether each record is checked to leave one line's shape (the single-line property)."""

    def store(self) -> EventStore:
        if not self.stores:
            self.stores.append(files_service(self.path))
        return self.stores[0]

    def read(self, *, fresh: bool = False) -> tuple[queries.PerformanceView, list[Any]]:
        """The performance and its runs, read as status reads them; ``fresh``: by a new store,
        as another process would, after a merge."""
        store = files_service(self.path) if fresh else self.store()
        runs = queries.read_runs(store)
        view = queries.read_performance(store, self.performance)
        assert view is not None
        mine = [runs[run_id] for run_id in queries.performance_runs(self.performance, runs)]
        return view, mine

    def fold(self, *, fresh: bool = False) -> flow.FlowState:
        """Folded as read_state folds it, a split performance's lines included."""
        view, runs = self.read(fresh=fresh)
        assert runs, "a performance read with no run"
        # perform has stopped: a run with no end is interrupted, in its home (this theatre).
        local = flow.Local(run_states={v.run_id: "interrupted" for v in runs if v.ended is None})
        store = files_service(self.path) if fresh else self.store()
        lines = (
            tuple(
                flow.fold(self.performance, self.steps, outcome, line_runs, local)
                for outcome, line_runs in queries.read_lines(store, self.performance, runs)
            )
            if view.split
            else ()
        )
        forked = frozenset(str(s) for s in store.forks()) if view.split else frozenset()
        return flow.fold(
            self.performance,
            self.steps,
            view.outcome,
            runs,
            local,
            split=view.split,
            lines=lines,
            forked=forked & {run.run_id for run in runs},
        )


def record(line: Line, emits: tuple[Emit, ...], results: dict[str, Any] | None = None) -> None:
    store = line.store()
    command = store.command(via="cli").in_performance(line.performance)
    roles = {"command": command, "agent": command, "troupe": gate.troupe_command(store, command)}
    # A person's answer at a gate: the handler gives whether they hold its role (role-holders
    # design D5); this model's people always do.
    handling.record(store, emits, {HOLDER.name: True, **(results or {})}, roles)
    if line.leases:
        # What settling a run does to its worktree: troupe's keep, accept, discard and reject
        # remove it; letting its work go on keeps it for the next step to build on.
        for emit in emits:
            if emit.method in SETTLED:
                shutil.rmtree(worktree_path(line.path, str(emit.stream)), ignore_errors=True)


SETTLED = ("accept_changes", "discard_changes", "reject_changes")


ONE_LINE_OPEN: dict[str, frozenset[str]] = {
    "rejected": frozenset(),
    "completed": frozenset({"none"}),
    "failed": frozenset({"pending", "none", "uncaptured"}),
    # A timed-out or stopped performance holds its work as a failed one does (step-exits D7, D10).
    "timed-out": frozenset({"pending", "none", "uncaptured"}),
    "stopped": frozenset({"pending", "none", "uncaptured"}),
    "cancelled": frozenset({"pending", "none", "uncaptured"}),
}
"""For each outcome, the changes states its latest run, with an end, may be left open in on one
line. Production doesn't use it (the store's chain says what's split); it documents one line's
shape, and the single-line property asserts it (#553 reviews r5, r6)."""


def one_line_shape(outcome: str | None, runs: Any) -> bool:  # noqa: ANN401
    """Whether ``runs`` have one line's shape: steps 1..k with one run each, every open run below
    the latest ended changing nothing, and the latest one its outcome leaves open."""
    ordered = sorted(runs, key=flow.step_of)
    if [flow.step_of(view) for view in ordered] != list(range(1, len(ordered) + 1)):
        return False
    for view in flow.open_runs(ordered[:-1]):
        if view.ended is None or (view.changes() or {}).get("state") != "none":
            return False
    latest = ordered[-1]
    if outcome is None or latest not in flow.open_runs(ordered[-1:]):
        return True
    allowed = ONE_LINE_OPEN.get(outcome, frozenset())
    return latest.ended is not None and (latest.changes() or {}).get("state") in allowed


def one_line(line: Line) -> None:
    """The property: a single line reads one line, with at most one end, in one line's shape."""
    if not line.checked:
        return
    state = line.fold()
    shown = (state.outcome, [said(v) for v in state.runs])
    assert state.phase != "split", shown
    assert one_line_shape(state.outcome, state.runs), shown
    # Ordered by seq, a line's runs are its performance's path from start (flow-steps-map D9).
    performance = line.store().load(UUID(line.performance))
    assert isinstance(performance, Performance)
    path = [sid for sid, _ in performance.path]
    by_seq = [flow.step_name(view) for view in sorted(state.runs, key=flow.step_of)]
    assert by_seq == path[: len(by_seq)], (by_seq, path)


def said(view: Any) -> tuple[int, Any, bool]:  # noqa: ANN401
    return flow.step_of(view), (view.changes() or {}).get("state"), view.ended is not None


def captured(kind: str, *, built: bool, work_before: bool) -> dict[str, Any] | None:
    """What perform records as a step's changes, as its capture and ``recording._own`` do:
    a built step's work so far beside its own diff."""
    counts = {"added": 1, "modified": 0, "deleted": 0, "leftOut": 0}
    none = {"added": 0, "modified": 0, "deleted": 0, "leftOut": 0}
    if kind == "work":
        return {**counts, "diff": HASH, **({"sofar": SOFAR} if built else {})}
    if kind == "nothing":
        return {**none, **({"sofar": SOFAR} if built and work_before else {})}
    if kind == "undo":
        return {**counts, "diff": UNDO}
    return {"error": CAPTURE_FAILED}


def start(line: Line, step: int, built_on: str | None) -> str:
    run_id = str(uuid4())
    workspace: dict[str, Any] = {
        "kind": "worktree",
        "path": WORKTREE + run_id,
        "base": BASE,
        "dirty": False,
    }
    if built_on is not None:
        workspace["builtOn"] = built_on
    approvers = ["director", "troupe"] if line.person[step - 1] else ["troupe", "director"]
    run = Run(
        run_id=run_id,
        actor=f"actor{step}",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        workspace=workspace,
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step=f"actor{step}",
        seq=step,
        approvers={"value": approvers, "source": "actor"},
    )
    if line.leases:
        # perform makes the step's worktree, built on the step before, whose own it then removes.
        worktree_path(line.path, run_id).mkdir(parents=True)
        if built_on is not None:
            shutil.rmtree(worktree_path(line.path, built_on), ignore_errors=True)
        lease = lease_dir(line.path, run_id)
        lease.mkdir(parents=True)
        (lease / PERFORM_PID_FILE).write_bytes(b"1\nended\n")  # a holder that has ended
    store = line.store()
    store.command(via="cli", performance=line.performance).record(list(run.collect_events()))
    return run_id


def perform_from(line: Line, data: st.DataObject, step: int, built_on: str | None) -> None:
    """perform, or approve carrying on, from ``step``: each step ends, maybe meets troupe's turn,
    then the advance; a crash anywhere stops it, leaving what's recorded."""
    while True:
        run_id = start(line, step, built_on)
        outcome = data.draw(st.sampled_from(OUTCOMES), label=f"step {step} ends")
        if outcome == "crash":
            return one_line(line)
        last = step == line.steps
        kind = data.draw(st.sampled_from(KINDS), label=f"step {step} changes")
        if kind == "undo" and not (step > 1 and line.work):
            kind = "nothing"
        changes = (
            None
            if outcome == "could-not-start"
            else captured(kind, built=step > 1, work_before=line.work)
        )
        if changes is not None and not last and outcome == "succeeded":
            changes = own(changes)
        approvers = ("director", "troupe") if line.person[step - 1] else ("troupe", "director")
        ended = flow_turns.decide_step_end(
            flow_turns.StepEnded(
                performance=line.performance,
                run=run_id,
                actor=f"actor{step}",
                outcome=ran(outcome),
                recording=None,
                changes=changes,
                first=step == 1,
                last=last,
                approvers=approvers,
                cue_patch=b"" if last else None,
            )
        )
        record(line, ended.emits)
        one_line(line)
        if changes is not None and "error" not in changes:
            line.work = kind == "work" or (kind == "nothing" and line.work)
        if (
            last
            and not line.person[step - 1]
            and changes is not None
            and gate.reaches_gate(outcome, changes, last=True, built=step > 1)
        ):
            # troupe's turn follows only a last step that reached its gate (gate.troupes_step).
            troupes_turn(line, data, run_id)
        state = line.fold()
        view = state.run(run_id)
        advance = flow_turns.decide_advance(
            flow_turns.Advance(
                performance=line.performance,
                outcome=outcome,
                state=(view.changes() or {}).get("state"),
                last=last,
                cancelled=data.draw(line.stops, label="Ctrl-C between steps"),
                ended=state.outcome is not None,
            )
        )
        record(line, advance.emits)
        one_line(line)
        if (advance.result or {}).get("move") != "start":
            return None
        if data.draw(line.stops, label="perform dies between steps"):
            return None
        step, built_on = step + 1, run_id


def own(changes: dict[str, Any]) -> dict[str, Any]:
    """``recording._own``: a middle step that succeeded changing nothing records no work so far."""
    if "diff" in changes or "sofar" not in changes:
        return changes
    return {key: value for key, value in changes.items() if key != "sofar"}


def troupes_turn(line: Line, data: st.DataObject, run_id: str) -> None:
    turn = data.draw(st.sampled_from(["keep", "conflict", "crash"]), label="troupe's turn")
    if turn == "crash":
        return
    state = line.fold()
    view = state.run(run_id)
    if turn == "keep":
        decided = flow_turns.decide_troupes_turn(
            view, performance_ended=state.outcome is not None, split=state.phase == "split"
        )
        if decided is not None:
            record(line, decided.emits, {"apply": ["a.txt"]})
    elif (view.changes() or {}).get("state") == "pending":
        passed = flow_turns.decide_troupes_pass(view, ["a.txt"], "director", b"")
        record(line, passed.emits)
    one_line(line)


SETTLES = re.compile(r"troupe (accept|discard|approve|reject) ([0-9a-f-]+)")


def settles_once(fix: str) -> None:
    """Every settle command a fix names is named once (#591; spec: performances, "An error
    names each settle command once, from the flow's decider")."""
    named = [found.group(1, 2) for found in SETTLES.finditer(fix)]
    assert len(named) == len(set(named)), fix


def command(line: Line, data: st.DataObject) -> None:
    """One command a person gives, as the handler decides it, naming the performance or a run."""
    state = line.fold()
    verb = data.draw(st.sampled_from(COMMANDS), label="command")
    target = data.draw(st.sampled_from(["performance", "latest", "any"]), label="naming")
    if target == "performance":
        ref = flow.Ref("performance", line.performance)
    else:
        view = (
            state.latest
            if target == "latest"
            else data.draw(st.sampled_from(state.runs), label="run")
        )
        ref = flow.Ref("run", line.performance, view.run_id)
    commands: dict[str, flow.Command] = {
        "approve": flow.Approve(ref),
        "reject": flow.Reject(ref),
        "accept": flow.Accept(ref),
        "discard": flow.Discard(ref),
        "diff": flow.Diff(ref),
    }
    decided = flow.decide(state, commands[verb])
    if not isinstance(decided, Allowed):
        settles_once(decided.fix)
    if state.multi and state.holder is not None:
        settles_once(flow_stopped.stopped_fix(state))
    if not isinstance(decided, Allowed) or not decided.emits:
        return
    if any(e.kind == "apply" for e in decided.effects) and data.draw(
        RARELY, label="applying fails"
    ):
        return  # the effect fails before the record: nothing is recorded
    record(line, decided.emits, {"apply": ["a.txt"]})
    one_line(line)
    if decided.then is not None and line.leases:
        # approve, in this clone, notes the approval by which it let the step's work go on.
        gone_on = line.fold().run(str(decided.then.arguments["run"]))
        assert gone_on.went_on_as is not None
        record_went_on(line.path, line.performance, gone_on.run_id, gone_on.went_on_as[1])
    if decided.then is not None:
        # approve recorded its approval; perform may die before the next step starts (#553
        # review r7, R7-2).
        if data.draw(line.stops, label="dies before carrying on"):
            return
        carried = state.run(str(decided.then.arguments["run"]))
        perform_from(line, data, flow.step_of(carried) + 1, carried.run_id)


MAP_ORDER = "the map's key order"
"""The draw of the order a performance's steps are keyed in, which a replay doesn't script."""


def begin(data: st.DataObject, path: Path, *, leases: bool = False) -> Line:
    """A performance started in ``path`` and performed from its first step, as ``data`` draws:
    how many steps, whether a role other than troupe is first at each, then how each goes."""
    steps = data.draw(st.integers(1, 3), label="steps")
    person = tuple(data.draw(st.booleans(), label=f"step {n} a role first") for n in range(steps))
    line = Line(path, str(uuid4()), steps, person, leases=leases)
    begun = recorded([{"actor": f"actor{n + 1}"} for n in range(steps)])
    # The map's key order is config's, not the path's: the path is walked from start.
    order = data.draw(st.permutations(list(begun["steps"])), label=MAP_ORDER) or begun["steps"]
    begun["steps"] = {sid: begun["steps"][sid] for sid in order}
    started = Performance(
        performance_id=line.performance,
        performed={"kind": "flow" if steps > 1 else "actor", "name": "f"},
        **begun,
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        inputs={},
    )
    line.store().command(via="cli", performance=line.performance).record(
        list(started.collect_events())
    )
    perform_from(line, data, 1, None)
    return line


@contextmanager
def theatre() -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix="one-line-"))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def merge(into: Path, other: Path) -> None:
    """git's merge of the two branches' event files: each store writes its own segments, so the
    merge is their union."""
    events = Path(".troupe") / "events"
    for segment in (other / events).glob("*.jsonl"):
        target = into / events / segment.name
        if not target.exists():
            shutil.copyfile(segment, target)


class Scripted:
    """Draws given in order, for replaying one history through the model."""

    def __init__(self, *values: object) -> None:
        self.values = list(values)

    def draw(self, strategy: object, label: object = None) -> Any:  # noqa: ANN401
        del strategy
        if label == MAP_ORDER:
            return None  # a replayed history keeps the map in path order
        return self.values.pop(0)


CAPTURE_KEYS = {"diff", "sofar", "error"}
"""What tells the projection a run's changes apart: the counts are always there with a diff."""


def capture_disagrees(recorded: list[dict[str, Any] | None], kinds: tuple[str, ...]) -> list[str]:
    """Where the model's capture (``captured``, then ``own`` for a middle step) and what real
    performs recorded (``recorded``: each step's changes, in step order) disagree on the keys
    that tell changes apart, for steps that changed ``kinds``. Empty when they agree."""
    wrong = []
    work = False
    for position, (real, kind) in enumerate(zip(recorded, kinds, strict=True)):
        built_on, last = position > 0, position == len(kinds) - 1
        model = captured(kind, built=built_on, work_before=work)
        assert model is not None
        if not last:
            model = own(model)
        if (real or {}).keys() & CAPTURE_KEYS != model.keys() & CAPTURE_KEYS:
            wrong.append(f"step {position + 1} ({kind}): {sorted((real or {}).keys())}")
        work = kind == "work" or (kind == "nothing" and work)
    return wrong
