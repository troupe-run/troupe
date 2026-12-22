"""What split is, checked by construction (#553 reviews r6 and r7; owner, 2026-11-30, "B: exact
chain"): a model drives the real deciders (a step's end, troupe's landing check, the advance
between steps, and a person's accept, discard and diff), records each decision through
``handling.record`` into a real store, and reads it back as status does.

- A single line, however it goes, never reads split, and has at most one end. It also always has
  the shape one line has (``_one_line_shape``): an assertion here only; production asks the store.
- Two branches from one line, merged either way, read split exactly when their chains diverge:
  when each recorded, for the performance, something the other didn't record identically.

The model is flowmodel.py's, shared with the flows tests at the store layer (#587's test layers).
What it maps by hand is perform's capture of a step's changes (``captured``);
test_flows_perform.py ties that to real performs (``flowmodel.capture_disagrees``, on four of
its performs). Its limits: one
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
from flowmodel import command as _command
from flowmodel import merge as _merge
from flowmodel import record as _record
from flowmodel import said as _said
from flowmodel import theatre as _theatre
from troupe.core.events.decider import Allowed, Refusal
from troupe.core.runs import flow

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
        reader = Line(merged, line.performance, line.steps)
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
        branch = Line(root / name, line.performance, line.steps, line.work)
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


def test_a_step_that_changed_nothing_below_a_discard_is_one_line() -> None:
    # Review r6, R6-1: the advance walks past a step that changed nothing, unsettled, so a
    # single line discarded later left it open, and split read it as split. Replayed, so it
    # doesn't depend on the search finding it.
    with _theatre() as path:
        # Two steps; step 1 changes nothing and goes on; step 2 works, and its landing
        # conflicts.
        data = _Scripted(2, "succeeded", "nothing", False, False)
        data.values += ["succeeded", "work", "conflict", False, "discard", "performance"]
        line = _begin(data, path)  # type: ignore[arg-type]
        _command(line, data)  # type: ignore[arg-type]
        state = line.fold()
        assert state.outcome == "rejected"
        assert [_said(view) for view in state.runs] == [(1, "none", True), (2, "discarded", True)]
        assert state.phase == "settled"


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


STOPPED_AT_TWO = [2, "succeeded", "work", False, False, "failed", "work", False]
"""Step 1 works and goes on; step 2 fails with its work: the work so far is held."""
CONFLICTED = [2, "succeeded", "work", False, False, "succeeded", "work", "conflict", False]
"""Step 2 works too, and the landing conflicts."""
DIED_BEFORE_LANDING = [2, "succeeded", "work", False, False, "succeeded", "work", "crash", False]
"""Step 2 works, and perform dies before troupe's landing check: the work is pending."""
CANCELLED_BETWEEN = [3, "succeeded", "work", True]
"""Step 1 works, and Ctrl-C comes before step 2 starts."""
ACCEPT = [1, "accept", "performance", False]
DISCARD = [1, "discard", "performance"]


@pytest.mark.parametrize(
    ("name", "prefix", "a", "b", "split"),
    [
        # A stopped flow accepted on one branch and discarded on the other: the holder's stream
        # forks (#572), and the chains diverge.
        ("stopped", STOPPED_AT_TWO, ACCEPT, DISCARD, True),
        # A conflicted landing, accepted once it applies on one, discarded on the other.
        ("conflicted", CONFLICTED, ACCEPT, DISCARD, True),
        # The landing never checked: accepted on one, discarded on the other.
        ("died before landing", DIED_BEFORE_LANDING, ACCEPT, DISCARD, True),
        # Ctrl-C between steps: the work so far, accepted on one and discarded on the other.
        ("Ctrl-C between steps", CANCELLED_BETWEEN, ACCEPT, DISCARD, True),
        # No over-flag: the same decision on both branches is one event, one line.
        ("identical", STOPPED_AT_TWO, DISCARD, DISCARD, False),
        # No over-flag: one branch added nothing, as a fast-forward or a cherry-pick carries.
        ("carried", CONFLICTED, ACCEPT, [0], False),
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
    "_accept": {"completed"},
    "_discard": {"rejected"},
    "_discard_split": {"rejected"},
    "decide_landing": {"completed"},
    # decide_step_end's: an exit routed to stop, or an unrouted failed or timeout (step-exits
    # design D7, D10). _ended emits only the step's run's end, never the performance's.
    "_unlanded": {"completed", "failed", "timed-out", "stopped", "cancelled"},
    "_ended": set(),
    "decide_advance": {"cancelled"},
    "ends_with": {"completed", "failed", "timed-out", "stopped"},
    "discard_paused": {"rejected"},
    "_fails": {"failed"},
    "_timed_out": {"failed"},  # a wait-for past its deadline (wait-for design D9)
    # A deadline at a performance an older troupe recorded, with no routes (step-exits D9).
    "deadline_route": {"failed"},
}
"""Each function in the flow decider (``flow``, ``flow_paused``, ``flow_asking`` and ``flow_turns``)
that emits a performance's ``end``, and the outcomes it can end it with; each is a row of
``ONE_LINE_OPEN``, the single-line shape this module asserts."""


def test_every_way_of_ending_a_performance_has_a_row_in_one_lines_shape() -> None:
    import ast
    import inspect

    from troupe.core.runs import flow_asking, flow_paused, flow_turns

    modules = (flow, flow_paused, flow_asking, flow_turns)
    source = "\n".join(inspect.getsource(module) for module in modules)
    tree = ast.parse(source)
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
