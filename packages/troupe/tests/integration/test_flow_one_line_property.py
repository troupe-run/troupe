"""What one line is, checked by construction (#553 review r6): a model drives the real deciders
(a step's end, troupe's turn, the advance between steps, and a person's approve, reject, accept,
discard and diff), records each decision through ``handling.record`` into a real store, and reads
it back with ``read_runs`` and ``read_performance``, as status does.

- A single line, however it goes, never reads split, and never has more than one end.
- Two branches from one line, merged either way, read split, or read as one branch's own line,
  or leave nothing open.

So ``flow.ONE_LINE_OPEN`` and ``flow.split`` can't drift from the deciders by hand: dropping any
entry, or allowing one too many, fails here. What the model maps by hand is perform's capture of
a step's changes (``_captured``); ``test_the_models_capture_is_what_perform_records`` ties that to
the runs the flow matrix builds through real performs. Its limits: one clone, and two branches;
another clone's runs and three-way merges are the matrix's.
"""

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
from troupe.core.events.decider import Allowed, Emit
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
    stores: list[EventStore] = field(default_factory=list)

    def store(self) -> EventStore:
        if not self.stores:
            self.stores.append(files_service(self.path))
        return self.stores[0]

    def read(self, *, fresh: bool = False) -> tuple[str | None, list[Any]]:
        """The performance's outcome and its runs, read as status reads them; ``fresh``: by a
        new store, as another process would, after a merge."""
        store = files_service(self.path) if fresh else self.store()
        runs = queries.read_runs(store)
        view = queries.read_performance(store, self.performance)
        assert view is not None
        mine = [runs[run_id] for run_id in queries.performance_runs(self.performance, runs)]
        return view.outcome, mine

    def fold(self, *, fresh: bool = False) -> flow.FlowState:
        outcome, runs = self.read(fresh=fresh)
        assert runs, "a performance read with no run"
        # perform has stopped: a run with no end is interrupted, in its home (this theatre).
        local = flow.Local(run_states={v.run_id: "interrupted" for v in runs if v.ended is None})
        return flow.fold(self.performance, self.steps, outcome, runs, local)


def _record(line: Line, emits: tuple[Emit, ...], results: dict[str, Any] | None = None) -> None:
    store = line.store()
    command = store.command(via="cli").in_performance(line.performance)
    roles = {"command": command, "agent": command, "troupe": gate.troupe_command(store, command)}
    handling.record(store, emits, results or {}, roles)


def _one_line(line: Line) -> None:
    """The property: a single line reads one line, with at most one end."""
    state = line.fold()
    assert state.phase != "split", (state.outcome, [_said(v) for v in state.runs])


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
                cancelled=data.draw(RARELY, label="Ctrl-C between steps"),
                ended=state.outcome is not None,
            )
        )
        _record(line, advance.emits)
        _one_line(line)
        if (advance.result or {}).get("move") != "start":
            return None
        if data.draw(RARELY, label="perform dies between steps"):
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


def _projection(outcome: str | None, runs: list[Any]) -> tuple[Any, ...]:
    return (outcome, sorted((flow.step_of(v), _said(v)[1], v.ended is not None) for v in runs))


def _merge(into: Path, other: Path) -> None:
    """git's merge of the two branches' event files: each store writes its own segments, so the
    merge is their union."""
    events = Path(".troupe") / "events"
    for segment in (other / events).glob("*.jsonl"):
        target = into / events / segment.name
        if not target.exists():
            shutil.copyfile(segment, target)


@_settings(MERGED_EXAMPLES)
@given(st.data())
def test_two_branches_merged_read_split_or_as_one_branch_or_leave_nothing_open(
    data: st.DataObject,
) -> None:
    with _theatre() as root:
        line = _begin(data, root / "prefix")
        a, b = root / "a", root / "b"
        shutil.copytree(line.path, a)
        shutil.copytree(line.path, b)
        branches = []
        for path in (a, b):
            branch = Line(path, line.performance, line.steps, line.person, line.work)
            for _ in range(data.draw(st.integers(1, 3), label="branch commands")):
                _command(branch, data)
            branches.append(branch)
        lines = [_projection(*branch.read(fresh=True)) for branch in branches]
        for first, second in ((a, b), (b, a)):
            merged = root / f"merged-{first.name}"
            shutil.copytree(first, merged)
            _merge(merged, second)
            reader = Line(merged, line.performance, line.steps, line.person)
            outcome, runs = reader.read(fresh=True)
            state = reader.fold(fresh=True)
            nothing_open = not flow.open_runs(state.runs)
            assert state.phase == "split" or _projection(outcome, runs) in lines or nothing_open, (
                outcome,
                [_said(v) for v in runs],
                lines,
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
