"""The flow decider's table (spec: flows, commands; actor-sequences design D12): each folded
state and each command gives the events to record, or the refusal with a fix that names only a
command the same state allows. decide is pure, so these need no theatre and no git."""

from typing import Any
from uuid import UUID

import pytest

from troupe.core.events.decider import Allowed, Continue, Refusal
from troupe.core.runs import flow
from troupe.core.runs.flow import Accept, Approve, Diff, Discard, FlowState, Local, Ref, Reject
from troupe.core.runs.projections import RunView

PERF = "9f3c2a1e-0000-4000-8000-000000000000"
SHORT = PERF[:8]
AT = "2026-11-29T10:00:00.000Z"


def run(
    step: int,
    *,
    outcome: str | None = "succeeded",
    diff: bool = True,
    sofar: bool | None = None,
    settled: str | None = None,
    cue: str | None = None,
    error: bool = False,
    theatre: bool = False,
) -> RunView:
    """A step's run as its recorded events fold: ``outcome`` None for no end; ``sofar`` defaults
    to holding work when it's a built step with a diff."""
    run_id = f"{step:08x}-1111-4111-8111-111111111111"
    workspace: dict[str, Any] = (
        {"kind": "theatre"}
        if theatre
        else {
            "kind": "worktree",
            "path": f".troupe/local/worktrees/{run_id}",
            "base": "b" * 40,
            **({"builtOn": "earlier"} if step > 1 else {}),
        }
    )
    captured: dict[str, Any] = {"added": 1, "modified": 0, "deleted": 0}
    if diff:
        captured["diff"] = f"sha256:{step:064x}"
    if (sofar if sofar is not None else (step > 1 and diff)) and step > 1:
        captured["sofar"] = f"sha256:{step + 100:064x}"
    if error:
        captured = {"error": {"code": "vcs.failed"}}
    ended = (
        None
        if outcome is None
        else {
            "outcome": {"outcome": outcome},
            **({} if outcome == "could-not-start" else {"changes": captured}),
        }
    )
    return RunView(
        run_id,
        started={"step": step, "actor": f"actor{step}", "workspace": workspace},
        ended=ended,
        settled=settled,
        settled_at=AT if settled else None,
        cue={"role": cue, "at": AT} if cue else None,
        performance=PERF,
    )


def state(
    runs: list[RunView],
    *,
    steps: int = 3,
    outcome: str | None = None,
    local: Local | None = None,
) -> FlowState:
    return flow.fold(PERF, steps, outcome, runs, local or Local())


def perf() -> Ref:
    return Ref("performance", PERF)


def named(view: RunView) -> Ref:
    return Ref("run", PERF, view.run_id)


def refused(decision: Allowed | Refusal) -> Refusal:
    assert isinstance(decision, Refusal), decision
    return decision


def allowed(decision: Allowed | Refusal) -> Allowed:
    assert isinstance(decision, Allowed), decision
    return decision


# Folding


def test_a_step_waiting_at_its_gate_folds_to_waiting() -> None:
    folded = state([run(1, cue="director")])
    assert folded.phase == "waiting"
    assert folded.holder is not None
    assert folded.kind == "work"


def test_a_step_let_go_on_with_no_next_folds_to_gone_on_holding_its_work() -> None:
    first = run(1, settled="approved")
    folded = state([first])
    assert (folded.phase, folded.holder, folded.kind) == ("gone-on", first, "work")


def test_a_step_that_couldnt_start_is_walked_past_to_the_step_before() -> None:
    first = run(1, settled="approved")
    folded = state([first, run(2, outcome="could-not-start")], outcome="failed")
    assert folded.phase == "ended-unsettled"
    assert folded.holder == first
    assert len(folded.later) == 1


def test_an_undo_step_is_never_walked_past() -> None:
    undo = run(2, sofar=False, settled="approved")
    folded = state(
        [run(1, settled="approved"), undo, run(3, outcome="could-not-start")], outcome="failed"
    )
    assert folded.holder == undo
    assert folded.kind == "nothing-undid"


def test_a_step_with_no_end_that_reads_interrupted_is_walked_past() -> None:
    first = run(1, settled="approved")
    second = run(2, outcome=None)
    folded = state([first, second], local=Local(run_states={second.run_id: "interrupted"}))
    assert folded.phase == "in-step"
    assert folded.holder == first


def test_a_step_still_running_has_no_holder() -> None:
    second = run(2, outcome=None)
    folded = state(
        [run(1, settled="approved"), second], local=Local(run_states={second.run_id: "running"})
    )
    assert folded.holder is None


def test_the_last_step_pending_with_no_end_is_pending_after_the_last_step() -> None:
    folded = state([run(1, settled="approved"), run(2, settled="approved"), run(3)])
    assert folded.phase == "pending-last"


def test_a_flow_ended_completed_with_nothing_kept_holds_its_worktrees_for_discard() -> None:
    last = run(3, sofar=False)
    folded = state(
        [run(1, settled="approved"), run(2, settled="approved"), last], outcome="completed"
    )
    assert folded.phase == "nothing-kept"


def test_a_flow_ended_rejected_is_settled() -> None:
    # Only a reject, or a discard, in its home ends it rejected (owner, 2026-11-30, #124).
    folded = state([run(1, settled="rejected")], outcome="rejected")
    assert folded.phase == "settled"


def test_a_flow_whose_last_gate_kept_its_work_is_settled() -> None:
    folded = state(
        [run(1, settled="approved"), run(2, settled="approved"), run(3, settled="accepted")],
        outcome="completed",
    )
    assert folded.phase == "settled"


# Approve and reject


def test_approving_a_waiting_middle_step_lets_its_work_go_on_and_carries_on() -> None:
    first = run(1, cue="director")
    decided = allowed(flow.decide(state([first]), Approve(perf())))
    [emit] = decided.emits
    assert (emit.stream, emit.method, emit.approved_as) == (
        UUID(first.run_id),
        "approve_changes",
        "director",
    )
    assert [e.kind for e in decided.effects] == ["went-on"]
    assert decided.then == Continue("carry-on", {"run": first.run_id})


def test_approving_the_last_step_keeps_the_flows_work_and_ends_it_completed() -> None:
    last = run(3, cue="director")
    decided = allowed(
        flow.decide(
            state([run(1, settled="approved"), run(2, settled="approved"), last]), Approve(perf())
        )
    )
    assert [(e.method, e.arguments.get("outcome")) for e in decided.emits] == [
        ("accept_changes", None),
        ("end", "completed"),
    ]
    assert decided.emits[0].arguments["diff"] == last.captured["sofar"]  # type: ignore[index]
    assert decided.then is None


def test_rejecting_a_waiting_step_ends_the_flow_rejected() -> None:
    decided = allowed(flow.decide(state([run(1, cue="director")]), Reject(perf())))
    assert [e.method for e in decided.emits] == ["reject_changes", "end"]
    assert [(e.kind, e.phase) for e in decided.effects] == [
        ("remove", "before"),
        ("sweep", "after"),
    ]


def test_answering_a_taken_on_step_points_to_the_waiting_gate() -> None:
    first = run(1, settled="approved")
    decision = refused(flow.decide(state([first, run(2, cue="director")]), Approve(named(first))))
    assert decision.code == "run.changes-settled"
    assert f"troupe approve {SHORT}" in decision.fix
    assert "final" not in decision.fix


@pytest.mark.parametrize("answer", [Approve, Reject])
def test_answering_a_stopped_flow_with_work_points_to_accept_or_discard(answer: type) -> None:
    first = run(1, settled="approved")
    folded = state([first, run(2, outcome="could-not-start")], outcome="failed")
    for ref in (perf(), named(first)):
        decision = refused(flow.decide(folded, answer(ref)))
        assert decision.code == "run.changes-settled"  # its holder's work was let go on
        assert f"troupe accept {SHORT}" in decision.fix
        assert f"troupe discard {SHORT}" in decision.fix


def test_answering_a_failed_step_holding_pending_work_names_the_performance_not_the_run() -> None:
    # W1: the holder is the failed step itself, pending: no-cue, naming the performance.
    failed = run(2, outcome="failed")
    decision = refused(
        flow.decide(state([run(1, settled="approved"), failed], outcome="failed"), Approve(perf()))
    )
    assert decision.code == "gate.no-cue"
    assert f"troupe accept {SHORT}" in decision.fix
    assert failed.run_id[:8] not in decision.fix


def test_answering_a_stopped_flow_whose_holder_undid_the_work_names_only_discard() -> None:
    # W2: b2 undid the work and was let through, so its code is changes-settled.
    undo = run(2, sofar=False, settled="approved")
    folded = state(
        [run(1, settled="approved"), undo, run(3, outcome="could-not-start")], outcome="failed"
    )
    decision = refused(flow.decide(folded, Approve(perf())))
    assert decision.code == "run.changes-settled"
    assert f"troupe discard {SHORT}" in decision.fix
    assert "troupe accept" not in decision.fix


def test_answering_the_last_step_pending_after_troupe_never_kept_it_names_the_performance() -> None:
    folded = state([run(1, settled="approved"), run(2, settled="approved"), run(3)])
    decision = refused(flow.decide(folded, Reject(perf())))
    assert decision.code == "gate.no-cue"
    assert f"troupe accept {SHORT}" in decision.fix


def test_answering_a_settled_flow_is_final() -> None:
    folded = state(
        [run(1, settled="approved"), run(2, settled="approved"), run(3, settled="accepted")],
        outcome="completed",
    )
    decision = refused(flow.decide(folded, Approve(perf())))
    assert decision.code == "run.changes-settled"
    assert "final" in decision.fix


# Accept and discard


def test_accepting_a_stopped_flow_keeps_its_holders_work_whole_and_discards_the_later_runs() -> (
    None
):
    first = run(1, settled="approved")
    second = run(2, outcome="could-not-start")
    decided = allowed(flow.decide(state([first, second], outcome="failed"), Accept(perf())))
    assert [(e.method, e.stream) for e in decided.emits] == [
        ("accept_changes", UUID(first.run_id)),
        ("discard_changes", UUID(second.run_id)),
    ]
    assert decided.emits[0].arguments["whole"] is True


def test_accepting_an_open_stopped_flow_ends_it_completed_and_discarding_ends_it_rejected() -> None:
    first = run(1, settled="approved")
    folded = state([first])
    accepted = allowed(flow.decide(folded, Accept(perf())))
    discarded = allowed(flow.decide(folded, Discard(perf())))
    assert accepted.emits[-1].arguments == {"outcome": "completed"}
    assert discarded.emits[-1].arguments == {"outcome": "rejected"}


@pytest.mark.parametrize(
    ("kind", "code"),
    [
        ("undid", "run.no-changes"),
        ("uncaptured", "run.changes-uncaptured"),
    ],
)
def test_accepting_a_flow_with_nothing_to_keep_names_only_discard(kind: str, code: str) -> None:
    holder = (
        run(2, sofar=False, settled="approved")
        if kind == "undid"
        else run(2, outcome="failed", error=True)
    )
    tail = [run(3, outcome="could-not-start")] if kind == "undid" else []
    folded = state([run(1, settled="approved"), holder, *tail], outcome="failed")
    decision = refused(flow.decide(folded, Accept(perf())))
    assert decision.code == code
    assert f"troupe discard {SHORT}" in decision.fix
    assert holder.run_id[:8] not in decision.fix
    allowed(flow.decide(folded, Discard(perf())))


def test_accepting_a_flow_stopped_in_its_first_step_names_discard_of_the_performance() -> None:
    # The first step has no end, and reads interrupted here.
    first = run(1, outcome=None)
    folded = state([first], local=Local(run_states={first.run_id: "interrupted"}))
    decision = refused(flow.decide(folded, Accept(perf())))
    assert decision.code == "run.not-ended"
    assert f"troupe discard {SHORT}" in decision.fix
    allowed(flow.decide(folded, Discard(perf())))


def test_settling_a_waiting_flow_points_to_answering_it() -> None:
    folded = state([run(1, cue="director")])
    for command in (Accept, Discard):
        decision = refused(flow.decide(folded, command(perf())))
        assert decision.code == "run.waiting-at-gate"
        assert f"troupe approve {SHORT}" in decision.fix


def test_naming_one_of_a_flows_runs_to_settle_is_refused_naming_the_performance() -> None:
    first = run(1, settled="approved")
    folded = state([first, run(2, outcome="could-not-start")], outcome="failed")
    decision = refused(flow.decide(folded, Accept(named(first))))
    assert decision.code == "performance.settled-whole"
    assert f"troupe accept {SHORT}" in decision.fix


def test_a_flow_ended_completed_with_nothing_kept_can_be_discarded_not_accepted() -> None:
    last = run(3, sofar=False)
    folded = state(
        [run(1, settled="approved"), run(2, settled="approved"), last], outcome="completed"
    )
    assert refused(flow.decide(folded, Accept(perf()))).code == "run.no-changes"
    decided = allowed(flow.decide(folded, Discard(perf())))
    assert "end" not in [e.method for e in decided.emits]


# One step: today's behaviour, naming the run


def test_a_one_step_performances_pending_run_is_settled_by_naming_it() -> None:
    only = run(1, outcome="failed")
    folded = state([only], steps=1, outcome="failed")
    allowed(flow.decide(folded, Accept(named(only))))
    decision = refused(flow.decide(folded, Approve(named(only))))
    assert decision.code == "gate.no-cue"
    assert f"troupe accept {only.run_id[:8]}" in decision.fix


def test_a_one_step_theatre_run_has_nothing_to_settle() -> None:
    only = run(1, theatre=True)
    folded = state([only], steps=1, outcome="completed")
    assert refused(flow.decide(folded, Accept(named(only)))).code == "run.not-a-worktree"


# Diff


def test_diff_of_a_flow_shows_its_work_so_far_from_its_holder() -> None:
    first = run(1, settled="approved")
    decided = allowed(flow.decide(state([first]), Diff(perf())))
    assert decided.result == {"run": first.run_id, "diff": first.captured["diff"]}  # type: ignore[index]


def test_diff_of_an_uncaptured_flow_names_discard_of_the_performance() -> None:
    folded = state(
        [run(1, settled="approved"), run(2, outcome="failed", error=True)], outcome="failed"
    )
    decision = refused(flow.decide(folded, Diff(perf())))
    assert decision.code == "run.changes-uncaptured"
    assert f"troupe discard {SHORT}" in decision.fix


def test_diff_of_a_flows_interrupted_step_names_discard_of_the_performance() -> None:
    second = run(2, outcome=None)
    folded = state(
        [run(1, settled="approved"), second], local=Local(run_states={second.run_id: "interrupted"})
    )
    decision = refused(flow.decide(folded, Diff(named(second))))
    assert decision.code == "run.not-ended"
    assert f"troupe discard {SHORT}" in decision.fix


# The engine's own moves


def ended(
    step: int,
    *,
    last: bool,
    approvers: tuple[str, ...] | None,
    outcome: str = "succeeded",
    diff: bool = True,
) -> flow.StepEnded:
    changes = (
        {"diff": "sha256:" + "d" * 64, "added": 1, "modified": 0, "deleted": 0}
        if diff
        else {"added": 0, "modified": 0, "deleted": 0}
    )
    return flow.StepEnded(
        performance=PERF,
        run=f"{step:08x}-1111-4111-8111-111111111111",
        actor=f"actor{step}",
        outcome={"outcome": outcome},
        recording=None,
        changes=changes,
        first=step == 1,
        last=last,
        approvers=approvers,
    )


def test_a_middle_step_troupe_passes_is_let_go_on_in_its_ends_batch() -> None:
    decided = flow.decide_step_end(ended(1, last=False, approvers=("troupe", "director")))
    assert [(e.method, e.lineage, e.approved_as) for e in decided.emits] == [
        ("end", "agent", None),
        ("approve_changes", "troupe", "troupe"),
    ]


def test_a_step_whose_approvers_put_a_person_first_raises_the_cue_with_its_end() -> None:
    decided = flow.decide_step_end(ended(1, last=False, approvers=("director",)))
    assert [(e.method, e.lineage) for e in decided.emits] == [
        ("end", "agent"),
        ("raise_cue", "troupe"),
    ]


def test_a_last_step_troupe_goes_first_at_is_ended_alone_for_troupes_turn() -> None:
    decided = flow.decide_step_end(ended(1, last=True, approvers=("troupe", "director")))
    assert [e.method for e in decided.emits] == ["end"]


def test_a_failed_step_ends_the_flow_failed_in_its_ends_batch() -> None:
    decided = flow.decide_step_end(ended(2, last=False, approvers=("troupe",), outcome="failed"))
    assert [(e.method, e.arguments.get("outcome")) for e in decided.emits][-1] == ("end", "failed")


def test_a_middle_step_that_changed_nothing_goes_on_with_no_gate() -> None:
    decided = flow.decide_step_end(ended(1, last=False, approvers=("troupe",), diff=False))
    assert [e.method for e in decided.emits] == ["end"]


def test_troupes_turn_keeps_pending_work_and_skips_work_settled_meanwhile() -> None:
    last = run(1)
    decided = flow.decide_troupes_turn(last, performance_ended=False)
    assert decided is not None
    assert [(e.method, e.approved_as) for e in decided.emits] == [
        ("accept_changes", "troupe"),
        ("end", None),
    ]
    assert flow.decide_troupes_turn(last, performance_ended=True) is None
    assert flow.decide_troupes_turn(run(1, settled="accepted"), performance_ended=False) is None


def test_troupes_pass_records_the_pass_and_the_cue() -> None:
    passed = flow.decide_troupes_pass(run(1), ["src/a.txt"], "director", None)
    assert [e.method for e in passed.emits] == ["pass_gate", "raise_cue"]


@pytest.mark.parametrize(
    ("outcome", "state", "last", "cancelled", "move", "ends"),
    [
        ("succeeded", "approved", False, False, "start", False),
        ("succeeded", "none", False, False, "start", False),
        ("succeeded", "waiting", False, False, "stop", False),
        ("failed", "pending", False, False, "stop", False),
        ("succeeded", "approved", True, False, "stop", False),
        ("succeeded", "approved", False, True, "stop", True),
    ],
)
def test_the_flows_next_move(
    outcome: str, state: str, last: bool, cancelled: bool, move: str, ends: bool
) -> None:
    decided = flow.decide_advance(
        flow.Advance(PERF, outcome, state, last=last, cancelled=cancelled, ended=False)
    )
    assert decided.result == {"move": move}
    assert bool(decided.emits) is ends


def test_a_fault_whose_step_from_elsewhere_has_no_end_is_discarded_in_its_home() -> None:
    # #553 review r2, R2-5: discard takes the latest run, ending the performance rejected; diff,
    # which has nothing to show, isn't named.
    first = run(1, settled="approved")
    second = run(2, outcome=None)
    local = Local(fault=True, run_states={second.run_id: "unfinished-elsewhere"})
    folded = state([first, second], steps=3, local=local)
    decided = allowed(flow.decide(folded, Discard(perf())))
    assert decided.emits[0].stream == UUID(second.run_id)
    assert decided.emits[-1].arguments == {"outcome": "rejected"}
    named_run = refused(flow.decide(folded, Accept(named(first))))
    assert "troupe diff" not in named_run.fix


def test_troupes_turn_keeps_nothing_when_the_performance_reads_split() -> None:
    # A merge landed while it was performed: keeping this line's work would pick a winner
    # (#553 review r5).
    assert flow.decide_troupes_turn(run(1), performance_ended=False, split=True) is None


# Where a performance ends, and what one line leaves open (#553 review r5)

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
end it with. A new one fails the test below until it's listed here, and its outcomes are rows of
flow.ONE_LINE_OPEN, so split's whitelist covers every way of ending."""


def test_every_way_of_ending_a_performance_has_a_row_in_what_one_line_leaves_open() -> None:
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
            # The method, as an argument or a keyword (#553 review r6, R6-4).
            method = call.args[1] if len(call.args) >= 2 else None
            method = next((k.value for k in call.keywords if k.arg == "method"), method)
            assert isinstance(method, ast.Constant), (
                f"{function.name} emits a method that isn't a literal, so whether it ends a "
                "performance can't be checked"
            )
            if method.value == "end":
                found.add(function.name)
    assert found == set(END_SITES)
    outcomes = set().union(*END_SITES.values())
    assert outcomes <= set(flow.ONE_LINE_OPEN)


OPEN: dict[str, dict[str, Any]] = {
    "pending": {},
    "none": {"diff": False},
    "uncaptured": {"error": True},
    "waiting": {"cue": "director"},
    "no end": {"outcome": None},
}


@pytest.mark.parametrize(
    ("outcome", "left", "split"),
    [
        ("rejected", "pending", True),
        ("completed", "pending", True),
        ("completed", "none", False),
        ("failed", "pending", False),
        ("failed", "none", False),
        ("failed", "waiting", True),
        ("cancelled", "uncaptured", False),
        ("failed", "no end", True),
        (None, "waiting", False),
        (None, "no end", False),
    ],
)
def test_one_line_is_what_its_outcome_can_leave_open_and_anything_else_is_split(
    outcome: str | None, left: str, split: bool
) -> None:
    runs = [run(1, settled="approved"), run(2, **OPEN[left])]
    assert flow.split(outcome, runs) is split


def test_steps_that_dont_run_one_to_k_are_split() -> None:
    assert flow.split(None, [run(2)])
    assert flow.split(None, [run(1, settled="approved"), run(3)])
