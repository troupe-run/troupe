"""The flow decider with tool steps: a paused performance and its commands, and the landing at the
flow's end (spec: pauses, "Resume is decided by the flow's decider", "Discarding a paused
performance…"; flows, "Waiting at the landing"; pause-and-resume design D8, D13). decide is pure,
so these need no theatre and no git."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from troupe.core.events.decider import Allowed, Continue, Refusal
from troupe.core.runs import flow
from troupe.core.runs.flow import (
    Accept,
    Approve,
    Diff,
    Discard,
    FlowState,
    Local,
    Ref,
    Reject,
    Resume,
)
from troupe.core.runs.projections import RunView

PERF = "9f3c2a1e-0000-4000-8000-000000000000"
SHORT = PERF[:8]
AT = "2026-12-05T03:22:00.000Z"
DUE = datetime(2026, 12, 5, 3, 32, tzinfo=UTC)
UNTIL = "2026-12-05T14:32:00+11:00"
DURATION = {"type": "duration", "value": 600}


def actor_run(
    step: int, *, settled: str | None = None, at_end: bool = False, cue: str | None = None
) -> RunView:
    run_id = f"{step:08x}-1111-4111-8111-111111111111"
    workspace: dict[str, Any] = {
        "kind": "worktree",
        "path": f".troupe/local/worktrees/{run_id}",
        "base": "b" * 40,
        **({"builtOn": "earlier"} if step > 1 else {}),
    }
    captured: dict[str, Any] = {"added": 1, "modified": 0, "deleted": 0}
    captured["diff"] = f"sha256:{step:064x}"
    if step > 1:
        captured["sofar"] = f"sha256:{step + 100:064x}"
    return RunView(
        run_id,
        started={"step": step, "actor": f"actor{step}", "workspace": workspace},
        ended={"outcome": {"outcome": "succeeded"}, "changes": captured},
        settled=settled,
        settled_at=AT if settled else None,
        cue={"role": cue, "at": AT} if cue else None,
        at_end=at_end,
        performance=PERF,
    )


def wait_run(step: int, *, paused: bool = True, ended: str | None = None) -> RunView:
    run_id = f"{step:08x}-2222-4222-8222-222222222222"
    return RunView(
        run_id,
        started={"step": step, "tool": {"name": "wait", "inputs": {"for": DURATION}}},
        ended=None if ended is None else {"outcome": {"outcome": ended}},
        pause={"cue": {"kind": "time", "until": UNTIL}, "pausedAt": AT} if paused else None,
        performance=PERF,
    )


def state(
    runs: list[RunView], *, steps: int = 3, outcome: str | None = None, local: Local | None = None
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


def emitted(decision: Allowed) -> list[tuple[str, str, dict[str, Any]]]:
    return [(str(e.stream), e.method, dict(e.arguments)) for e in decision.emits]


def paused_flow() -> tuple[FlowState, RunView, RunView]:
    """writer let go on, then a wait paused, with reviewer to come."""
    writer = actor_run(1, settled="approved")
    wait = wait_run(2)
    return state([writer, wait]), writer, wait


# Folding


def test_a_paused_wait_folds_to_paused_holding_the_work_before_it() -> None:
    folded, writer, _ = paused_flow()
    assert folded.phase == "paused"
    assert folded.holder == writer
    assert folded.later == ()
    assert folded.kind == "work"


def test_a_flow_of_a_wait_alone_paused_has_no_holder() -> None:
    folded = state([wait_run(1)], steps=1)
    assert (folded.phase, folded.holder) == ("paused", None)


def test_an_ended_tool_step_is_walked_past_and_never_held() -> None:
    writer = actor_run(1, settled="approved")
    folded = state([writer, wait_run(2, ended="succeeded")])
    assert (folded.phase, folded.holder, folded.later) == ("gone-on", writer, ())


def test_the_landing_steps_cue_after_the_last_tool_folds_to_landing() -> None:
    writer = actor_run(1, at_end=True, cue="director")  # the cue reopens it
    folded = state([writer, wait_run(2, ended="succeeded")], steps=2)
    assert folded.phase == "landing"
    assert folded.holder == writer


def test_a_landing_never_recorded_folds_to_pending_last() -> None:
    writer = actor_run(1, settled="approved", at_end=True)
    folded = state([writer, wait_run(2, ended="succeeded")], steps=2)
    assert folded.phase == "pending-last"
    assert "approved to be kept at the flow's end" in flow.stopped_fix(folded)


# Resume (D8)


def test_resume_when_due_resumes_ends_the_wait_and_carries_on() -> None:
    folded, _, wait = paused_flow()
    decision = allowed(flow.decide(folded, Resume(perf(), DUE)))
    [(stream, method, kwargs), (_, ended, end)] = emitted(decision)
    assert (stream, method, kwargs) == (wait.run_id, "resume", {"early": False})
    assert ended == "end_tool"
    assert end["outcome"] == {"outcome": "succeeded"}
    assert end["output"]["early"] == {"type": "yes-no", "value": "no"}
    assert datetime.fromisoformat(end["output"]["due"]["value"]) == DUE
    assert datetime.fromisoformat(end["output"]["resumed"]["value"]) == DUE
    assert end["output"]["for"] == DURATION
    assert decision.then == Continue("carry-on", {"run": wait.run_id})


def test_resume_before_its_due_is_refused_naming_the_instant_and_now() -> None:
    folded, _, wait = paused_flow()
    refusal = refused(flow.decide(folded, Resume(perf(), DUE - timedelta(minutes=5))))
    assert refusal.code == "performance.not-due"
    assert UNTIL in refusal.problem
    assert f"troupe resume {SHORT} --now --reason" in refusal.fix
    assert refusal.details == {"performance": PERF, "run": wait.run_id, "until": UNTIL}


def test_resume_now_before_its_due_is_early() -> None:
    folded, _, _ = paused_flow()
    decision = allowed(flow.decide(folded, Resume(perf(), DUE - timedelta(minutes=5), now=True)))
    [(_, _, resumed), (_, _, end)] = emitted(decision)
    assert resumed == {"early": True}
    assert end["output"]["early"] == {"type": "yes-no", "value": "yes"}


def test_resume_now_when_already_due_isnt_early() -> None:
    folded, _, _ = paused_flow()
    decision = allowed(flow.decide(folded, Resume(perf(), DUE, now=True)))
    assert emitted(decision)[0][2] == {"early": False}


def test_resuming_a_last_wait_with_nothing_to_land_ends_the_performance() -> None:
    folded = state([wait_run(1)], steps=1)
    decision = allowed(flow.decide(folded, Resume(perf(), DUE)))
    assert [method for _, method, _ in emitted(decision)] == ["resume", "end_tool", "end"]
    assert emitted(decision)[-1] == (PERF, "end", {"outcome": "completed"})


def test_resuming_a_last_wait_with_a_landing_pending_leaves_the_end_to_the_landing() -> None:
    writer = actor_run(1, settled="approved", at_end=True)
    folded = state([writer, wait_run(2)], steps=2)
    decision = allowed(flow.decide(folded, Resume(perf(), DUE)))
    assert [method for _, method, _ in emitted(decision)] == ["resume", "end_tool"]
    assert decision.then == Continue("carry-on", {"run": folded.latest.run_id})


@pytest.mark.parametrize(
    ("runs", "outcome", "says"),
    [
        ([actor_run(1, cue="director")], None, f"troupe approve {SHORT}"),
        ([actor_run(1, settled="accepted")], "completed", "Nothing more"),
        ([actor_run(1, settled="approved")], None, f"troupe accept {SHORT}"),
    ],
    ids=["at a gate", "settled", "stopped"],
)
def test_resume_naming_a_performance_that_isnt_paused_is_refused_with_its_states_fix(
    runs: list[RunView], outcome: str | None, says: str
) -> None:
    refusal = refused(flow.decide(state(runs, outcome=outcome), Resume(perf(), DUE)))
    assert refusal.code == "performance.not-paused"
    assert says in refusal.fix


# The other commands while paused (D8)


@pytest.mark.parametrize("command", [Approve, Reject])
def test_approve_and_reject_while_paused_are_refused_naming_resume_and_discard(
    command: type[Approve] | type[Reject],
) -> None:
    folded, _, _ = paused_flow()
    refusal = refused(flow.decide(folded, command(perf())))
    assert refusal.code == "gate.no-cue"
    assert f"troupe resume {SHORT}" in refusal.fix
    assert f"troupe discard {SHORT}" in refusal.fix


def test_accept_while_paused_is_refused_waiting() -> None:
    folded, _, wait = paused_flow()
    refusal = refused(flow.decide(folded, Accept(perf())))
    assert refusal.code == "performance.waiting"
    assert refusal.details == {"performance": PERF, "run": wait.run_id, "until": UNTIL}
    assert f"troupe resume {SHORT}" in refusal.fix


def test_accept_naming_a_run_of_a_paused_flow_is_settled_whole() -> None:
    folded, writer, _ = paused_flow()
    refusal = refused(flow.decide(folded, Accept(named(writer))))
    assert refusal.code == "performance.settled-whole"
    assert f"troupe resume {SHORT}" in refusal.fix


def test_discard_while_paused_discards_the_work_cancels_the_wait_and_rejects() -> None:
    folded, writer, wait = paused_flow()
    decision = allowed(flow.decide(folded, Discard(perf())))
    assert emitted(decision) == [
        (writer.run_id, "discard_changes", {"whole": True, "unanswered": False}),
        (wait.run_id, "end_tool", {"outcome": {"outcome": "cancelled"}, "output": None}),
        (PERF, "end", {"outcome": "rejected"}),
    ]
    assert {effect.kind for effect in decision.effects} == {"remove", "sweep"}


def test_discarding_a_paused_wait_alone_cancels_it_and_rejects() -> None:
    wait = wait_run(1)
    decision = allowed(flow.decide(state([wait], steps=1), Discard(perf())))
    assert [(stream, method) for stream, method, _ in emitted(decision)] == [
        (wait.run_id, "end_tool"),
        (PERF, "end"),
    ]


def test_diff_while_paused_shows_the_work_so_far() -> None:
    folded, writer, _ = paused_flow()
    decision = allowed(flow.decide(folded, Diff(perf())))
    assert decision.result == {"run": writer.run_id, "diff": f"sha256:{1:064x}"}


def test_diff_naming_the_wait_says_a_tool_changes_no_files() -> None:
    folded, _, wait = paused_flow()
    refusal = refused(flow.decide(folded, Diff(named(wait))))
    assert refusal.code == "run.not-a-worktree"
    assert "step 2's tool, wait" in refusal.problem


# The landing (D13)


def landing_flow() -> tuple[FlowState, RunView, RunView]:
    writer = actor_run(1, at_end=True, cue="director")  # the cue reopens it
    wait = wait_run(2, ended="succeeded")
    return state([writer, wait], steps=2), writer, wait


def test_approve_at_the_landing_keeps_the_work_and_completes() -> None:
    folded, writer, _ = landing_flow()
    decision = allowed(flow.decide(folded, Approve(perf())))
    [(stream, method, kwargs), end] = emitted(decision)
    assert (stream, method) == (writer.run_id, "accept_changes")
    assert kwargs["approved_as"] == "director"
    assert kwargs["diff"] == f"sha256:{1:064x}"
    assert end == (PERF, "end", {"outcome": "completed"})


def test_reject_at_the_landing_rejects_and_ends_rejected() -> None:
    folded, writer, _ = landing_flow()
    decision = allowed(flow.decide(folded, Reject(perf())))
    assert emitted(decision) == [
        (writer.run_id, "reject_changes", {"role": "director"}),
        (PERF, "end", {"outcome": "rejected"}),
    ]


def test_approve_naming_the_tool_run_at_the_landing_points_at_the_gate() -> None:
    folded, _, wait = landing_flow()
    refusal = refused(flow.decide(folded, Approve(named(wait))))
    assert refusal.code == "gate.no-cue"
    assert f"troupe approve {SHORT}" in refusal.fix


@pytest.mark.parametrize("command", [Accept, Discard])
def test_accept_and_discard_at_the_landing_are_refused_waiting_at_its_gate(
    command: type[Accept] | type[Discard],
) -> None:
    folded, writer, _ = landing_flow()
    refusal = refused(flow.decide(folded, command(perf())))
    assert refusal.code == "run.waiting-at-gate"
    assert refusal.details["run"] == writer.run_id


def test_resume_at_the_landing_is_not_paused_naming_its_gate() -> None:
    folded, _, _ = landing_flow()
    refusal = refused(flow.decide(folded, Resume(perf(), DUE)))
    assert refusal.code == "performance.not-paused"
    assert f"troupe approve {SHORT}" in refusal.fix


def test_streams_are_uuids() -> None:
    folded, _, wait = paused_flow()
    decision = allowed(flow.decide(folded, Resume(perf(), DUE)))
    assert decision.emits[0].stream == UUID(wait.run_id)


# A flow that stopped with no run holding work (#676 review)


@pytest.mark.parametrize("outcome", ["cancelled", "completed"])
def test_a_flow_stopped_after_a_leading_wait_is_settled_with_nothing_to_settle(
    outcome: str,
) -> None:
    # A Ctrl-C between a leading wait and the actor after it, or a wait alone: only the wait ran.
    wait = wait_run(1, paused=False, ended="succeeded")
    stopped = state([wait], steps=2, outcome=outcome)
    assert (stopped.phase, stopped.holder) == ("settled", None)
    for command in (Accept(perf()), Discard(perf())):
        said = refused(flow.decide(stopped, command))
        assert said.code == "run.not-a-worktree"
        assert f"ended {outcome} with no work to settle" in said.problem
        assert "running" not in said.problem


def test_diff_of_a_flow_paused_before_any_work_says_there_is_none_so_far() -> None:
    # A leading wait, paused: nothing holds work, and a tool's run has no base to diff against.
    folded = state([wait_run(1)], steps=2)
    said = refused(flow.decide(folded, Diff(perf())))
    assert said.code == "run.not-a-worktree"
    assert "before any step changed files: there's no work so far to show" in said.problem


def test_approve_after_a_keep_at_the_end_approval_says_so_not_let_go_on() -> None:
    writer = actor_run(1, settled="approved", at_end=True)
    folded = state([writer, wait_run(2, ended="succeeded")], steps=2)
    said = refused(flow.decide(folded, Approve(named(writer))))
    assert "was approved to be kept at the flow's end" in said.problem
    assert "let go on" not in said.problem


def test_troupes_turn_keeping_at_the_end_twice_records_nothing() -> None:
    # Approved to be kept at the end already: a second keep-at-end turn mustn't land it before
    # the tool steps after it run (#676 review).
    from troupe.core.runs.flow_turns import decide_troupes_turn

    writer = actor_run(1, settled="approved", at_end=True)
    assert decide_troupes_turn(writer, performance_ended=False, keep_at_end=True) is None


def test_a_split_discard_ends_a_still_paused_wait_cancelled() -> None:
    # Branches each carried a paused flow on: discarding the split performance discards the
    # work left and ends the paused wait cancelled, so it doesn't read waiting for ever.
    writer = actor_run(1, settled="approved")
    wait = wait_run(2)
    line = state([writer, wait], steps=3)
    split = flow.fold(PERF, 3, None, [writer, wait], Local(), split=True, lines=(line,))
    decision = allowed(flow.decide(split, Discard(perf())))
    sent = emitted(decision)
    assert (wait.run_id, "end_tool", {"outcome": {"outcome": "cancelled"}, "output": None}) in sent
    assert (PERF, "end", {"outcome": "rejected"}) in sent
