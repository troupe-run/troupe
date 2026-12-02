"""What split is, checked by construction (#553 reviews r6 and r7; owner, 2026-11-30, "B: exact
chain"): a model drives the real deciders (a step's end, troupe's turn, the advance between steps,
and a person's approve, reject, accept, discard and diff), records each decision through
``handling.record`` into a real store, and reads it back as status does.

- A single line, however it goes, never reads split, and has at most one end. It also always has
  the shape one line has (``_one_line_shape``): an assertion here only; production asks the store.
- Two branches from one line, merged either way, read split exactly when their chains diverge:
  when each recorded, for the performance, something the other didn't record identically.

The model is flowmodel.py's, shared with the flows tests at the store layer (#587's test layers).
What it maps by hand is perform's capture of a step's changes (``captured``);
``test_the_models_capture_is_what_perform_records`` ties that to real performs. Its limits: one
clone, and two branches; another clone's runs and three-way merges are the matrix's.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from flowmodel import ONE_LINE_OPEN, Line
from flowmodel import Scripted as _Scripted
from flowmodel import begin as _begin
from flowmodel import captured as _captured
from flowmodel import command as _command
from flowmodel import merge as _merge
from flowmodel import own as _own
from flowmodel import record as _record
from flowmodel import said as _said
from flowmodel import theatre as _theatre
from troupe.core.events.decider import Allowed, Refusal
from troupe.core.runs import flow, queries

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
