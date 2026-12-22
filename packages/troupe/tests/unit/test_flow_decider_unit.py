"""The flow decider's table (spec: flows, commands; actor-sequences design D12): each folded
state and each command gives the events to record, or the refusal with a fix that names only a
command the same state allows. decide is pure, so these need no theatre and no git."""

from typing import Any
from uuid import UUID

import pytest

from troupe.core.events.decider import HOLDER, Allowed, EffectResult, Refusal
from troupe.core.runs import flow, flow_turns
from troupe.core.runs.flow import Accept, Diff, Discard, FlowState, Local, Ref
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
    went_on: bool = False,
    conflict: bool = False,
    error: bool = False,
    theatre: bool = False,
) -> RunView:
    """A step's run as its recorded events fold: ``outcome`` None for no end; ``sofar`` defaults
    to holding work when it's a built step with a diff. ``went_on``: a later step started on its
    work; ``conflict``: its landing conflicts in NOTES.md."""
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
        started={
            "step": f"actor{step}",
            "seq": step,
            "actor": f"actor{step}",
            "workspace": workspace,
        },
        ended=ended,
        settled=settled,
        settled_at=AT if settled else None,
        conflict={"files": ["NOTES.md"], "role": "director", "at": AT} if conflict else None,
        went_on_at=AT if went_on else None,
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


def test_a_landing_that_conflicts_folds_to_waiting() -> None:
    folded = state([run(1, went_on=True), run(2, went_on=True), run(3, conflict=True)])
    assert folded.phase == "waiting"
    assert folded.holder is not None
    assert folded.kind == "work"


def test_a_step_stopped_between_steps_folds_to_gone_on_holding_its_work_pending() -> None:
    # remove-gates design D7: no step waits between steps; one stopped there reads pending.
    first = run(1)
    folded = state([first])
    assert (folded.phase, folded.holder, folded.kind) == ("gone-on", first, "work")
    assert (first.changes() or {})["state"] == "pending"


def test_a_step_that_couldnt_start_is_walked_past_to_the_step_before() -> None:
    first = run(1, went_on=True)
    folded = state([first, run(2, outcome="could-not-start")], outcome="failed")
    assert folded.phase == "ended-unsettled"
    assert folded.holder == first
    assert len(folded.later) == 1


def test_an_undo_step_is_never_walked_past() -> None:
    undo = run(2, sofar=False, went_on=True)
    folded = state(
        [run(1, went_on=True), undo, run(3, outcome="could-not-start")], outcome="failed"
    )
    assert folded.holder == undo
    assert folded.kind == "nothing-undid"


def test_a_step_with_no_end_that_reads_interrupted_is_walked_past() -> None:
    first = run(1, went_on=True)
    second = run(2, outcome=None)
    folded = state([first, second], local=Local(run_states={second.run_id: "interrupted"}))
    assert folded.phase == "in-step"
    assert folded.holder == first


def test_a_step_still_running_has_no_holder() -> None:
    second = run(2, outcome=None)
    folded = state(
        [run(1, went_on=True), second], local=Local(run_states={second.run_id: "running"})
    )
    assert folded.holder is None


def test_the_last_step_pending_with_no_end_is_pending_after_the_last_step() -> None:
    folded = state([run(1, went_on=True), run(2, went_on=True), run(3)])
    assert folded.phase == "pending-last"


def test_a_flow_ended_completed_with_nothing_kept_holds_its_worktrees_for_discard() -> None:
    last = run(3, sofar=False)
    folded = state([run(1, went_on=True), run(2, went_on=True), last], outcome="completed")
    assert folded.phase == "nothing-kept"


def test_a_flow_ended_rejected_is_settled() -> None:
    # Only a discard, in its home, ends it rejected (owner, 2026-11-30, #124).
    folded = state([run(1, settled="discarded")], outcome="rejected")
    assert folded.phase == "settled"


def test_a_flow_whose_landing_kept_its_work_is_settled() -> None:
    folded = state(
        [run(1, went_on=True), run(2, went_on=True), run(3, settled="accepted")],
        outcome="completed",
    )
    assert folded.phase == "settled"


# Settling a landing conflict (spec: landing-check; remove-gates design D5, D6)


def _conflicted() -> tuple[FlowState, RunView]:
    last = run(3, conflict=True)
    return state([run(1, went_on=True), run(2, went_on=True), last]), last


def test_accepting_a_conflict_names_its_role_and_carries_troupes_conflict_entry() -> None:
    folded, last = _conflicted()
    decided = allowed(flow.decide(folded, Accept(perf())))
    accept, end = decided.emits
    assert (accept.stream, accept.method) == (UUID(last.run_id), "accept_changes")
    assert accept.arguments == {
        "diff": last.captured["sofar"],  # type: ignore[index]
        "files": EffectResult("apply"),
        "role": "director",
        "holder": HOLDER,
    }
    assert (accept.approved_as, accept.approval_landing) == (
        "troupe",
        {"outcome": "conflict", "files": ["NOTES.md"]},
    )
    assert (end.method, end.arguments) == ("end", {"outcome": "completed"})
    assert decided.effects[0].kind == "apply"


def test_discarding_a_conflict_names_its_role_and_ends_the_flow_rejected() -> None:
    folded, last = _conflicted()
    decided = allowed(flow.decide(folded, Discard(perf())))
    assert decided.emits[0].stream == UUID(last.run_id)
    assert decided.emits[0].arguments == {"role": "director", "holder": HOLDER}
    assert decided.emits[0].approved_as is None
    assert decided.emits[-1].arguments == {"outcome": "rejected"}


def test_a_one_step_conflict_is_settled_by_naming_its_run() -> None:
    only = run(1, conflict=True)
    folded = state([only], steps=1)
    assert folded.phase == "waiting"
    accepted = allowed(flow.decide(folded, Accept(named(only))))
    assert accepted.emits[0].arguments["role"] == "director"
    discarded = allowed(flow.decide(folded, Discard(named(only))))
    assert discarded.emits[-1].arguments == {"outcome": "rejected"}


def test_naming_a_conflicted_flows_run_is_refused_naming_the_performance() -> None:
    folded, last = _conflicted()
    decision = refused(flow.decide(folded, Accept(named(last))))
    assert decision.code == "performance.settled-whole"
    assert f"troupe accept {SHORT} once it applies, or troupe discard {SHORT}" in decision.fix


def test_settling_a_settled_flow_is_final() -> None:
    folded = state(
        [run(1, went_on=True), run(2, went_on=True), run(3, settled="accepted")],
        outcome="completed",
    )
    decision = refused(flow.decide(folded, Accept(perf())))
    assert decision.code == "run.changes-settled"
    assert "final" in decision.fix


def test_settling_a_stopped_flow_carries_no_approval() -> None:
    # remove-gates design D6: approvals come only from exits and the landing check.
    first = run(1, went_on=True)
    folded = state([first, run(2, outcome="could-not-start")], outcome="failed")
    for command in (Accept, Discard):
        decided = allowed(flow.decide(folded, command(perf())))
        assert all(e.approved_as is None for e in decided.emits)
        assert all("role" not in e.arguments for e in decided.emits)


# Accept and discard


def test_accepting_a_stopped_flow_keeps_its_holders_work_whole_and_discards_the_later_runs() -> (
    None
):
    first = run(1, went_on=True)
    second = run(2, outcome="could-not-start")
    decided = allowed(flow.decide(state([first, second], outcome="failed"), Accept(perf())))
    assert [(e.method, e.stream) for e in decided.emits] == [
        ("accept_changes", UUID(first.run_id)),
        ("discard_changes", UUID(second.run_id)),
    ]
    assert "whole" not in decided.emits[0].arguments


def test_accepting_an_open_stopped_flow_ends_it_completed_and_discarding_ends_it_rejected() -> None:
    first = run(1, went_on=True)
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
        run(2, sofar=False, went_on=True)
        if kind == "undid"
        else run(2, outcome="failed", error=True)
    )
    tail = [run(3, outcome="could-not-start")] if kind == "undid" else []
    folded = state([run(1, went_on=True), holder, *tail], outcome="failed")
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


def test_naming_one_of_a_flows_runs_to_settle_is_refused_naming_the_performance() -> None:
    first = run(1, went_on=True)
    folded = state([first, run(2, outcome="could-not-start")], outcome="failed")
    decision = refused(flow.decide(folded, Accept(named(first))))
    assert decision.code == "performance.settled-whole"
    assert f"troupe accept {SHORT}" in decision.fix


def test_a_flow_ended_completed_with_nothing_kept_can_be_discarded_not_accepted() -> None:
    last = run(3, sofar=False)
    folded = state([run(1, went_on=True), run(2, went_on=True), last], outcome="completed")
    assert refused(flow.decide(folded, Accept(perf()))).code == "run.no-changes"
    decided = allowed(flow.decide(folded, Discard(perf())))
    assert "end" not in [e.method for e in decided.emits]


# One step: today's behaviour, naming the run


def test_a_one_step_performances_pending_run_is_settled_by_naming_it() -> None:
    only = run(1, outcome="failed")
    folded = state([only], steps=1, outcome="failed")
    allowed(flow.decide(folded, Accept(named(only))))
    allowed(flow.decide(folded, Discard(named(only))))


def test_a_one_step_theatre_run_has_nothing_to_settle() -> None:
    only = run(1, theatre=True)
    folded = state([only], steps=1, outcome="completed")
    assert refused(flow.decide(folded, Accept(named(only)))).code == "run.not-a-worktree"


# Diff


def test_diff_of_a_flow_shows_its_work_so_far_from_its_holder() -> None:
    first = run(1, went_on=True)
    decided = allowed(flow.decide(state([first]), Diff(perf())))
    assert decided.result == {"run": first.run_id, "diff": first.captured["diff"]}  # type: ignore[index]


def test_diff_of_an_uncaptured_flow_names_discard_of_the_performance() -> None:
    folded = state([run(1, went_on=True), run(2, outcome="failed", error=True)], outcome="failed")
    decision = refused(flow.decide(folded, Diff(perf())))
    assert decision.code == "run.changes-uncaptured"
    assert f"troupe discard {SHORT}" in decision.fix


def test_diff_of_a_flows_interrupted_step_names_discard_of_the_performance() -> None:
    second = run(2, outcome=None)
    folded = state(
        [run(1, went_on=True), second], local=Local(run_states={second.run_id: "interrupted"})
    )
    decision = refused(flow.decide(folded, Diff(named(second))))
    assert decision.code == "run.not-ended"
    assert f"troupe discard {SHORT}" in decision.fix


# The engine's own moves (remove-gates design D2, D3, D7)


def ended(
    step: int,
    *,
    last: bool,
    outcome: str = "succeeded",
    diff: bool = True,
    ends_flow: bool | None = None,
) -> flow_turns.StepEnded:
    changes = (
        {"diff": "sha256:" + "d" * 64, "added": 1, "modified": 0, "deleted": 0}
        if diff
        else {"added": 0, "modified": 0, "deleted": 0}
    )
    return flow_turns.StepEnded(
        performance=PERF,
        run=f"{step:08x}-1111-4111-8111-111111111111",
        actor=f"actor{step}",
        outcome={"outcome": outcome},
        recording=None,
        changes=changes,
        first=step == 1,
        last=last,
        ends_flow=ends_flow,
    )


def test_a_middle_steps_end_records_its_end_alone_and_waits_for_nothing() -> None:
    decided = flow_turns.decide_step_end(ended(1, last=False))
    assert [(e.method, e.lineage, e.approved_as) for e in decided.emits] == [
        ("end", "agent", None),
    ]


def test_a_last_step_with_work_is_ended_alone_for_the_landing_check() -> None:
    decided = flow_turns.decide_step_end(ended(1, last=True))
    assert [e.method for e in decided.emits] == ["end"]


def test_a_landing_step_with_tool_steps_after_it_leaves_the_performance_open() -> None:
    for diff in (True, False):
        decided = flow_turns.decide_step_end(ended(1, last=True, ends_flow=False, diff=diff))
        assert [e.method for e in decided.emits] == ["end"]


def test_a_failed_step_ends_the_flow_failed_in_its_ends_batch() -> None:
    decided = flow_turns.decide_step_end(ended(2, last=False, outcome="failed"))
    assert [(e.method, e.arguments.get("outcome")) for e in decided.emits][-1] == ("end", "failed")


@pytest.mark.parametrize("last", [False, True], ids=["middle", "last"])
def test_a_step_that_changed_nothing_has_nothing_to_land(last: bool) -> None:
    # Its end, at the last step the performance's too (completed), and nothing else.
    decided = flow_turns.decide_step_end(ended(1, last=last, diff=False))
    assert [e.method for e in decided.emits] == (["end", "end"] if last else ["end"])
    if last:
        assert decided.emits[-1].arguments == {"outcome": "completed"}


def test_a_clean_landing_is_troupes_acceptance_with_its_clean_entry_and_ends_completed() -> None:
    last = run(3)
    decided = flow_turns.decide_landing(last, performance_ended=False)
    assert decided is not None
    accept, end = decided.emits
    assert (accept.stream, accept.method, accept.lineage) == (
        UUID(last.run_id),
        "accept_changes",
        "troupe",
    )
    assert accept.arguments == {
        "diff": last.captured["sofar"],  # type: ignore[index]
        "files": EffectResult("apply"),
    }
    assert (accept.approved_as, accept.approval_landing) == ("troupe", {"outcome": "clean"})
    assert (end.stream, end.arguments) == (UUID(PERF), {"outcome": "completed"})
    assert [(e.kind, e.phase) for e in decided.effects] == [
        ("apply", "before"),
        ("remove", "after"),
        ("sweep", "after"),
    ]


def test_a_landing_with_no_work_ends_completed_with_nothing_settled() -> None:
    decided = flow_turns.decide_landing(run(3, sofar=False), performance_ended=False)
    assert decided is not None
    [end] = decided.emits
    assert (end.method, end.arguments) == ("end", {"outcome": "completed"})
    assert decided.effects == ()


def test_a_conflicting_landing_records_the_conflict_for_director_and_changes_nothing() -> None:
    last = run(3)
    decided = flow_turns.decide_conflict(last, ["NOTES.md"])
    [conflict] = decided.emits
    assert (conflict.stream, conflict.method, conflict.lineage) == (
        UUID(last.run_id),
        "conflict_landing",
        "troupe",
    )
    assert conflict.arguments == {"files": ["NOTES.md"], "role": "director"}
    assert conflict.approved_as is None
    assert decided.effects == ()


def test_the_landing_check_skips_work_settled_or_conflicted_meanwhile_or_an_ended_flow() -> None:
    assert flow_turns.decide_landing(run(1), performance_ended=True) is None
    for settled in (run(1, settled="accepted"), run(1, settled="discarded")):
        assert flow_turns.decide_landing(settled, performance_ended=False) is None
    assert flow_turns.decide_landing(run(1, conflict=True), performance_ended=False) is None


@pytest.mark.parametrize(
    ("outcome", "state", "last", "cancelled", "move", "ends"),
    [
        ("succeeded", "pending", False, False, "start", False),
        ("succeeded", "none", False, False, "start", False),
        ("succeeded", "uncaptured", False, False, "stop", False),
        ("failed", "pending", False, False, "stop", False),
        ("succeeded", "pending", True, False, "stop", False),
        ("succeeded", "pending", False, True, "stop", True),
    ],
)
def test_the_flows_next_move(
    outcome: str, state: str, last: bool, cancelled: bool, move: str, ends: bool
) -> None:
    decided = flow_turns.decide_advance(
        flow_turns.Advance(PERF, outcome, state, last=last, cancelled=cancelled, ended=False)
    )
    assert decided.result == {"move": move}
    assert bool(decided.emits) is ends


def test_a_fault_whose_step_from_elsewhere_has_no_end_is_discarded_in_its_home() -> None:
    # #553 review r2, R2-5: discard takes the latest run, ending the performance rejected; diff,
    # which has nothing to show, isn't named.
    first = run(1, went_on=True)
    second = run(2, outcome=None)
    local = Local(fault=True, run_states={second.run_id: "unfinished-elsewhere"})
    folded = state([first, second], steps=3, local=local)
    decided = allowed(flow.decide(folded, Discard(perf())))
    assert decided.emits[0].stream == UUID(second.run_id)
    assert decided.emits[-1].arguments == {"outcome": "rejected"}
    named_run = refused(flow.decide(folded, Accept(named(first))))
    assert "troupe diff" not in named_run.fix


def test_the_landing_check_lands_nothing_when_the_performance_reads_split() -> None:
    # A merge landed while it was performed: landing this line's work would pick a winner
    # (#553 review r5).
    assert flow_turns.decide_landing(run(1), performance_ended=False, split=True) is None


def test_a_split_discard_refuses_a_run_whose_own_stream_forked_before_any_effect() -> None:
    # #553 review r9: neither side of the run's fork settled, so no record on it can go through;
    # refused with no effect, not discard named again. No history we know of
    # reaches it since R10-1 closed.
    pending = run(1, outcome="failed")
    line = state([pending], steps=1, outcome="failed")
    split = flow.fold(
        PERF,
        1,
        "failed",
        [pending],
        Local(),
        split=True,
        lines=(line,),
        forked=frozenset({pending.run_id}),
    )
    decision = refused(flow.decide(split, Discard(perf())))
    assert decision.code == "performance.split"
    assert "troupe records nothing on a run whose own history forked" in decision.fix
    assert "settling event" not in decision.fix
    assert "troupe discard" not in decision.fix
