"""What split is, checked by construction (#553 reviews r6 and r7; owner, 2026-11-30, "B: exact
chain"): a model drives the real deciders (a step's end, troupe's turn, the advance between steps,
and a person's approve, reject, accept, discard and diff), records each decision through
``handling.record`` into a real store, and reads it back as status does.

- A single line, however it goes, never reads split, and has at most one end. It also always has
  the shape one line has (``_one_line_shape``): an assertion here only; production asks the store.
- Two branches from one line, merged either way, read split exactly when their chains diverge:
  when each recorded, for the performance, something the other didn't record identically.

What the model maps by hand is perform's capture of a step's changes (``_captured``);
``test_the_models_capture_is_what_perform_records`` ties that to real performs. Its limits: one
clone, and two branches; another clone's runs and three-way merges are the matrix's.
"""

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from runtesting import STAGE
from runtesting import outcome as ran
from storetesting import files_service
from troupe.core.events import EventStore
from troupe.core.events.decider import Allowed, Emit, Refusal
from troupe.core.runs import flow, gate, handling, queries
from troupe.core.runs.aggregate import Run
from troupe.core.runs.performance import Performance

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
    """For each step, whether a person is its gate's first approver (else troupe)."""
    work: bool = False
    """Whether the work so far holds changes, for the next step's capture."""
    stops: Any = RARELY
    """How often something stops a flow (Ctrl-C, perform dying): rarely on one line, often on
    the merged test's branches, so they reach a flow stopped on one branch (#553 review r8)."""
    stores: list[EventStore] = field(default_factory=list)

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


def _record(line: Line, emits: tuple[Emit, ...], results: dict[str, Any] | None = None) -> None:
    store = line.store()
    command = store.command(via="cli").in_performance(line.performance)
    roles = {"command": command, "agent": command, "troupe": gate.troupe_command(store, command)}
    handling.record(store, emits, results or {}, roles)


ONE_LINE_OPEN: dict[str, frozenset[str]] = {
    "rejected": frozenset(),
    "completed": frozenset({"none"}),
    "failed": frozenset({"pending", "none", "uncaptured"}),
    "cancelled": frozenset({"pending", "none", "uncaptured"}),
}
"""For each outcome, the changes states its latest run, with an end, may be left open in on one
line. Production doesn't use it (the store's chain says what's split); it documents one line's
shape, and the single-line property asserts it (#553 reviews r5, r6)."""


def _one_line_shape(outcome: str | None, runs: Any) -> bool:  # noqa: ANN401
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


def _one_line(line: Line) -> None:
    """The property: a single line reads one line, with at most one end, in one line's shape."""
    state = line.fold()
    said = (state.outcome, [_said(v) for v in state.runs])
    assert state.phase != "split", said
    assert _one_line_shape(state.outcome, state.runs), said


def _said(view: Any) -> tuple[int, Any, bool]:  # noqa: ANN401
    return flow.step_of(view), (view.changes() or {}).get("state"), view.ended is not None


def _captured(kind: str, *, built: bool, work_before: bool) -> dict[str, Any] | None:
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


def _start(line: Line, step: int, built_on: str | None) -> str:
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
        step=step,
        approvers={"value": approvers, "source": "step"},
    )
    store = line.store()
    store.command(via="cli", performance=line.performance).record(list(run.collect_events()))
    return run_id


def _perform_from(line: Line, data: st.DataObject, step: int, built_on: str | None) -> None:
    """perform, or approve carrying on, from ``step``: each step ends, maybe meets troupe's turn,
    then the advance; a crash anywhere stops it, leaving what's recorded."""
    while True:
        run_id = _start(line, step, built_on)
        outcome = data.draw(st.sampled_from(OUTCOMES), label=f"step {step} ends")
        if outcome == "crash":
            return _one_line(line)
        last = step == line.steps
        kind = data.draw(st.sampled_from(KINDS), label=f"step {step} changes")
        if kind == "undo" and not (step > 1 and line.work):
            kind = "nothing"
        changes = (
            None
            if outcome == "could-not-start"
            else _captured(kind, built=step > 1, work_before=line.work)
        )
        if changes is not None and not last and outcome == "succeeded":
            changes = _own(changes)
        approvers = ("director", "troupe") if line.person[step - 1] else ("troupe", "director")
        ended = flow.decide_step_end(
            flow.StepEnded(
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
        _record(line, ended.emits)
        _one_line(line)
        if changes is not None and "error" not in changes:
            line.work = kind == "work" or (kind == "nothing" and line.work)
        if (
            last
            and not line.person[step - 1]
            and changes is not None
            and gate.reaches_gate(outcome, changes, last=True, built=step > 1)
        ):
            # troupe's turn follows only a last step that reached its gate (gate.troupes_step).
            _troupes_turn(line, data, run_id)
        state = line.fold()
        view = state.run(run_id)
        advance = flow.decide_advance(
            flow.Advance(
                performance=line.performance,
                outcome=outcome,
                state=(view.changes() or {}).get("state"),
                last=last,
                cancelled=data.draw(line.stops, label="Ctrl-C between steps"),
                ended=state.outcome is not None,
            )
        )
        _record(line, advance.emits)
        _one_line(line)
        if (advance.result or {}).get("move") != "start":
            return None
        if data.draw(line.stops, label="perform dies between steps"):
            return None
        step, built_on = step + 1, run_id


def _own(changes: dict[str, Any]) -> dict[str, Any]:
    """``recording._own``: a middle step that succeeded changing nothing records no work so far."""
    if "diff" in changes or "sofar" not in changes:
        return changes
    return {key: value for key, value in changes.items() if key != "sofar"}


def _troupes_turn(line: Line, data: st.DataObject, run_id: str) -> None:
    turn = data.draw(st.sampled_from(["keep", "conflict", "crash"]), label="troupe's turn")
    if turn == "crash":
        return
    state = line.fold()
    view = state.run(run_id)
    if turn == "keep":
        decided = flow.decide_troupes_turn(
            view, performance_ended=state.outcome is not None, split=state.phase == "split"
        )
        if decided is not None:
            _record(line, decided.emits, {"apply": ["a.txt"]})
    elif (view.changes() or {}).get("state") == "pending":
        passed = flow.decide_troupes_pass(view, ["a.txt"], "director", b"")
        _record(line, passed.emits)
    _one_line(line)


def _command(line: Line, data: st.DataObject) -> None:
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
    if not isinstance(decided, Allowed) or not decided.emits:
        return
    if any(e.kind == "apply" for e in decided.effects) and data.draw(
        RARELY, label="applying fails"
    ):
        return  # the effect fails before the record: nothing is recorded
    _record(line, decided.emits, {"apply": ["a.txt"]})
    _one_line(line)
    if decided.then is not None:
        # approve recorded its approval; perform may die before the next step starts (#553
        # review r7, R7-2).
        if data.draw(line.stops, label="dies before carrying on"):
            return
        carried = state.run(str(decided.then.arguments["run"]))
        _perform_from(line, data, flow.step_of(carried) + 1, carried.run_id)


def _begin(data: st.DataObject, path: Path) -> Line:
    steps = data.draw(st.integers(1, 3), label="steps")
    person = tuple(data.draw(st.booleans(), label=f"step {n} a person first") for n in range(steps))
    line = Line(path, str(uuid4()), steps, person)
    started = Performance(
        performance_id=line.performance,
        performed={"kind": "flow" if steps > 1 else "actor", "name": "f"},
        steps=[{"actor": f"actor{n + 1}"} for n in range(steps)],
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
    )
    line.store().command(via="cli", performance=line.performance).record(
        list(started.collect_events())
    )
    _perform_from(line, data, 1, None)
    return line


@contextmanager
def _theatre() -> Iterator[Path]:
    path = Path(tempfile.mkdtemp(prefix="one-line-"))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


EXAMPLES = int(__import__("os").environ.get("ONE_LINE_EXAMPLES", "300"))
MERGED_EXAMPLES = int(__import__("os").environ.get("ONE_LINE_MERGED_EXAMPLES", "120"))


def _settings(examples: int) -> settings:
    return settings(
        max_examples=examples,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
    )


@_settings(EXAMPLES)
@given(st.data())
def test_a_single_line_never_reads_split(data: st.DataObject) -> None:
    with _theatre() as path:
        line = _begin(data, path)
        for _ in range(data.draw(st.integers(0, 6), label="commands")):
            _command(line, data)


def _merge(into: Path, other: Path) -> None:
    """git's merge of the two branches' event files: each store writes its own segments, so the
    merge is their union."""
    events = Path(".troupe") / "events"
    for segment in (other / events).glob("*.jsonl"):
        target = into / events / segment.name
        if not target.exists():
            shutil.copyfile(segment, target)


def _chain(path: Path, performance: str) -> frozenset[str]:
    """Every event a branch recorded for ``performance``: the events its lineage names it in."""
    found: set[str] = set()
    for segment in (path / ".troupe" / "events").glob("*.jsonl"):
        for text in segment.read_text().splitlines():
            line = json.loads(text)
            lineage = (line.get("state") or {}).get("lineage") or {}
            if lineage.get("performance") == performance:
                found.add(str(line["id"]))
    return frozenset(found)


def _diverged(a: Path, b: Path, performance: str) -> bool:
    """Each branch recorded something for the performance the other didn't record identically."""
    first, second = _chain(a, performance), _chain(b, performance)
    return not (first <= second or second <= first)


def _signature(state: flow.FlowState) -> tuple[Any, ...]:
    holder = state.holder.run_id if state.holder is not None else None
    return state.phase, holder, state.outcome


def _expected(branches: list[flow.FlowState]) -> set[str]:
    """What a split's discard settles, from each branch alone, before the merge (#553 reviews
    r8, r9): what each left, and its open runs, but a run settled for good on any branch."""
    final = {
        view.run_id
        for branch in branches
        for view in branch.runs
        if (view.changes() or {}).get("state") in flow.FINAL
    }
    wanted = {view.run_id for branch in branches for view in flow.left(branch)}
    wanted |= {view.run_id for branch in branches for view in flow.open_runs(branch.runs)}
    return wanted - final


def _oracle(
    state: flow.FlowState, branches: list[flow.FlowState], merged: Line
) -> frozenset[str] | None:
    """A split merge read against each branch alone, folded in its own theatre before the merge
    (#553 reviews r8, r9): each chain line is its branch; discard settles exactly what the
    branches left, recorded for real, ends it rejected exactly when no branch ended it, and a
    second discard is refused; "nothing more" appears exactly when nothing is left. Returns what
    it settled, to compare the two merge orders."""
    said = (state.outcome, [_said(v) for v in state.runs])
    assert sorted(map(_signature, state.lines)) == sorted(map(_signature, branches)), said
    # No run it would settle has its own stream forked: within this model every fork of a run has
    # a side settled for good on some line (review r9's argument, tested here; R10-1, the one
    # other history known to reach it, is closed by the store's checks).
    assert not ({v.run_id for v in flow.split_left(state)} & state.forked), said
    expected = _expected(branches)
    perf = flow.Ref("performance", state.performance)
    decided = flow.decide(state, flow.Discard(perf))
    if not expected:
        assert isinstance(decided, Refusal), said
        assert "Nothing more can be done" in decided.fix, said
        return None
    assert isinstance(decided, Allowed), (said, decided)
    settled = frozenset(str(e.stream) for e in decided.emits if e.method == "discard_changes")
    assert settled == expected, said
    ended = any(e.method == "end" for e in decided.emits)
    assert ended is all(branch.outcome is None for branch in branches), said
    _record(merged, decided.emits)  # it records: no stream it names is forked
    again = flow.decide(merged.fold(fresh=True), flow.Discard(perf))
    assert isinstance(again, Refusal), said
    return settled


def _merged(root: Path, line: Line, branches: list[Line]) -> list[tuple[bool, flow.FlowState]]:
    """The two branches merged either way: whether they diverged, and the merge as read, its
    split checked against each branch alone (``_oracle``)."""
    a, b = (branch.path for branch in branches)
    diverged = _diverged(a, b, line.performance)
    alone = [branch.fold(fresh=True) for branch in branches]
    out = []
    settled = []
    for first, second in ((a, b), (b, a)):
        merged = root / f"merged-{first.name}"
        shutil.copytree(first, merged)
        _merge(merged, second)
        reader = Line(merged, line.performance, line.steps, line.person)
        state = reader.fold(fresh=True)
        if state.phase == "split":
            settled.append(_oracle(state, alone, reader))
        out.append((diverged, state))
    # Order-free: either merge order settles the same runs (#553 review r9, R9-1).
    assert len(set(settled)) <= 1, settled
    return out


def _branches(root: Path, line: Line) -> list[Line]:
    out = []
    for name in ("a", "b"):
        shutil.copytree(line.path, root / name)
        branch = Line(root / name, line.performance, line.steps, line.person, line.work)
        branch.stops = st.booleans()  # stop often, so a branch stops where another went on
        out.append(branch)
    return out


@_settings(MERGED_EXAMPLES)
@given(st.data())
def test_two_branches_merged_read_split_exactly_when_their_chains_diverge(
    data: st.DataObject,
) -> None:
    with _theatre() as root:
        line = _begin(data, root / "prefix")
        branches = _branches(root, line)
        for branch in branches:
            for _ in range(data.draw(st.integers(1, 3), label="branch commands")):
                _command(branch, data)
        for diverged, state in _merged(root, line, branches):
            assert (state.phase == "split") is diverged, (
                state.outcome,
                [_said(v) for v in state.runs],
            )


class _Scripted:
    """Draws given in order, for replaying one history through the model."""

    def __init__(self, *values: object) -> None:
        self.values = list(values)

    def draw(self, strategy: object, label: object = None) -> Any:  # noqa: ANN401
        del strategy, label
        return self.values.pop(0)


def test_a_step_that_changed_nothing_below_a_reject_is_one_line() -> None:
    # Review r6, R6-1: the advance walks past a step that changed nothing, unsettled, so a
    # single line rejected later left it open, and split read it as split. Replayed, so it
    # doesn't depend on the search finding it.
    with _theatre() as path:
        # Two steps, troupe then a person first; step 1 changes nothing and goes on; step 2
        # works and waits at its gate.
        data = _Scripted(2, False, True, "succeeded", "nothing", False, False)
        data.values += ["succeeded", "work", False, "reject", "performance"]
        line = _begin(data, path)  # type: ignore[arg-type]
        _command(line, data)  # type: ignore[arg-type]
        state = line.fold()
        assert state.outcome == "rejected"
        assert [_said(view) for view in state.runs] == [(1, "none", True), (2, "rejected", True)]
        assert state.phase == "settled"


CAPTURE_KEYS = {"diff", "sofar", "error"}
"""What tells the projection a run's changes apart: the counts are always there with a diff."""


@pytest.mark.parametrize(
    ("steps", "kinds"),
    [
        (("writer", "idle", "reviewer"), ("work", "nothing", "work")),
        (("writer", "undoer", "idle"), ("work", "undo", "nothing")),
        (("idle", "writer"), ("nothing", "work")),
    ],
)
def test_the_models_capture_is_what_perform_records(
    tmp_path: Path, steps: tuple[str, ...], kinds: tuple[str, ...]
) -> None:
    """The model's hand-made capture (``_captured``, then ``_own`` for a middle step) against what
    real performs record, step by step: the keys that tell changes apart agree."""
    from flowtesting import actor, flow, run_flow
    from run_workspaces_shared import write
    from runtesting import INIT, OK, Harness, committed

    made = Harness(committed(tmp_path))
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "undoer", INIT, write("src/a.txt", "one\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    actor(made, "idle", INIT, OK)
    flow(made, "f", [{"actor": name} for name in steps])
    performance = run_flow(made, "f").performance_id
    store = made.backends().event_store(made.session())
    runs = queries.read_runs(store)
    real = sorted(
        (runs[run_id] for run_id in queries.performance_runs(performance, runs)),
        key=_step_of,
    )
    work = False
    for position, (view, kind) in enumerate(zip(real, kinds, strict=True)):
        built, last = position > 0, position == len(kinds) - 1
        model = _captured(kind, built=built, work_before=work)
        assert model is not None
        if not last:
            model = _own(model)
        assert (view.captured or {}).keys() & CAPTURE_KEYS == model.keys() & CAPTURE_KEYS, (
            position + 1,
            kind,
        )
        work = kind == "work" or (kind == "nothing" and work)


def _step_of(view: Any) -> int:  # noqa: ANN401
    return flow.step_of(view)


def _replay(prefix: list[Any], a: list[Any], b: list[Any]) -> list[tuple[bool, flow.FlowState]]:
    """One history replayed: ``prefix`` performs, then each branch gives the commands its list
    draws (its first value, how many), and the two are merged either way."""
    with _theatre() as root:
        line = _begin(_Scripted(*prefix), root / "prefix")  # type: ignore[arg-type]
        branches = _branches(root, line)
        for branch, draws in zip(branches, (a, b), strict=True):
            data = _Scripted(*draws)
            for _ in range(data.draw(None)):
                _command(branch, data)  # type: ignore[arg-type]
            assert not data.values, f"draws left over: {data.values}"
        return _merged(root, line, branches)


THREE_STEPS_FIRST_WAITS = [3, True, False, False, "succeeded", "work", False]
TWO_STEPS_FIRST_WAITS = [2, True, False, "succeeded", "work", False]
APPROVE_TWICE_THEN_DIE = [2, "approve", "performance", False, "succeeded", "work", False]
APPROVE_TWICE_THEN_DIE += ["approve", "performance", True]
"""Step 1 approved, step 2 works and waits, approved, and perform dies before step 3."""


@pytest.mark.parametrize(
    ("name", "prefix", "a", "b", "split"),
    [
        # Review r7, R7-1: rejected on one; approved on the other, step 2 going on and perform
        # dying before step 3: no run is open, every run settled, and it isn't one line.
        (
            "R7-1",
            THREE_STEPS_FIRST_WAITS,
            [1, "reject", "performance"],
            [1, "approve", "performance", False, "succeeded", "work", False, True],
            True,
        ),
        # R7-4: both end it rejected (one approving, step 2 crashing, then discarding): the ends
        # are one event, but the chains still diverge.
        (
            "R7-4",
            TWO_STEPS_FIRST_WAITS,
            [2, "approve", "performance", False, "crash", "discard", "performance"],
            [1, "reject", "performance"],
            True,
        ),
        # S1: rejected on one; on the other, step 2 waits at its gate.
        (
            "S1",
            [3, True, True, False, "succeeded", "work", False],
            [1, "reject", "performance"],
            [1, "approve", "performance", False, "succeeded", "work", False],
            True,
        ),
        # S2/S5: both approve; each step 2 fails with its work pending.
        (
            "S2",
            TWO_STEPS_FIRST_WAITS,
            [1, "approve", "performance", False, "failed", "work", False],
            [1, "approve", "performance", False, "failed", "work", False],
            True,
        ),
        # S4: both approve; each has a step 2 waiting, and nothing ended it.
        (
            "S4",
            [3, True, True, False, "succeeded", "work", False],
            [1, "approve", "performance", False, "succeeded", "work", False],
            [1, "approve", "performance", False, "succeeded", "work", False],
            True,
        ),
        # Review r8, A: both approve twice, then die before step 3: each branch's step 2 was let
        # go on and never landed.
        (
            "R8-A",
            [3, True, True, False, "succeeded", "work", False],
            APPROVE_TWICE_THEN_DIE,
            APPROVE_TWICE_THEN_DIE,
            True,
        ),
        # R8, the Ctrl-C variant: rejected on one; on the other step 2 works and Ctrl-C ends it
        # cancelled, its work left.
        (
            "R8-Ctrl-C",
            THREE_STEPS_FIRST_WAITS,
            [1, "reject", "performance"],
            [1, "approve", "performance", False, "succeeded", "work", True],
            True,
        ),
        # R8, C: step 2 let go on and never landed on one; step 2 waiting on the other. The
        # sweep mustn't take the first's worktree with the second's discard.
        (
            "R8-C",
            [3, True, True, False, "succeeded", "work", False],
            APPROVE_TWICE_THEN_DIE,
            [1, "approve", "performance", False, "succeeded", "work", False],
            True,
        ),
        # R8, D: one approve; one branch goes on to step 2 and dies before step 3; the other dies
        # before carrying on, then discards.
        (
            "R8-D",
            THREE_STEPS_FIRST_WAITS,
            [1, "approve", "performance", False, "succeeded", "work", False, True],
            [2, "approve", "performance", True, "discard", "performance"],
            True,
        ),
        # Review r9, R9-1: step 1's run stream forks (approved on one, rejected on the other);
        # the merge reads it by merge order (#572), so discard either refused or failed to record.
        (
            "R9-gone-on",
            TWO_STEPS_FIRST_WAITS,
            [1, "approve", "performance", True],
            [1, "reject", "performance"],
            True,
        ),
        (
            "R9-interrupted",
            TWO_STEPS_FIRST_WAITS,
            [1, "approve", "performance", False, "crash"],
            [1, "reject", "performance"],
            True,
        ),
        (
            "R9-could-not-start",
            TWO_STEPS_FIRST_WAITS,
            [1, "approve", "performance", False, "could-not-start", "nothing", False],
            [1, "reject", "performance"],
            True,
        ),
        # No over-flag: the same decision on both branches is one event, one line.
        (
            "identical",
            TWO_STEPS_FIRST_WAITS,
            [1, "reject", "performance"],
            [1, "reject", "performance"],
            False,
        ),
        # No over-flag: one branch added nothing, as a fast-forward or a cherry-pick carries.
        (
            "carried",
            THREE_STEPS_FIRST_WAITS,
            [1, "approve", "performance", False, "succeeded", "work", False, True],
            [0],
            False,
        ),
    ],
)
def test_a_replayed_history_reads_split_exactly_when_its_branches_diverge(
    name: str, prefix: list[Any], a: list[Any], b: list[Any], split: bool
) -> None:
    for diverged, state in _replay(prefix, a, b):
        assert diverged is split, name
        assert (state.phase == "split") is split, (
            name,
            state.phase,
            [_said(v) for v in state.runs],
        )


END_SITES = {
    "_answered": {"rejected", "completed"},
    "_accept": {"completed"},
    "_discard": {"rejected"},
    "_discard_split": {"rejected"},
    "decide_troupes_turn": {"completed"},
    "decide_step_end": {"completed", "failed", "cancelled"},
    "decide_advance": {"cancelled"},
}
"""Each function in the flow decider that emits a performance's ``end``, and the outcomes it can
end it with; each is a row of ``ONE_LINE_OPEN``, the single-line shape this module asserts."""


def test_every_way_of_ending_a_performance_has_a_row_in_one_lines_shape() -> None:
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(flow))
    found: set[str] = set()
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for call in ast.walk(function):
            if not (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "Emit"
            ):
                continue
            method = call.args[1] if len(call.args) >= 2 else None
            method = next((k.value for k in call.keywords if k.arg == "method"), method)
            assert isinstance(method, ast.Constant), (
                f"{function.name} emits a method that isn't a literal"
            )
            if method.value == "end":
                found.add(function.name)
    assert found == set(END_SITES)
    assert set().union(*END_SITES.values()) <= set(ONE_LINE_OPEN)
