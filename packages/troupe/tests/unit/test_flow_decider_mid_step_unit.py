"""The flow decider with an actor's run waiting mid-step: resume records only the resume and
re-enters the step with the tool's output, and discard ends the run cancelled as a runner's end
(spec: pauses, "Resume carries an agent's run on as the same run", "Discarding a run waiting
mid-step removes its work"; runner-resume design D10, D12). decide is pure, so these need no
theatre and no git."""

from datetime import datetime, timedelta
from typing import Any

from flow_decider_shared import (
    AT,
    DUE,
    PERF,
    SHORT,
    actor_run,
    allowed,
    emitted,
    named,
    perf,
    refused,
    state,
)
from troupe.core.events.decider import Continue
from troupe.core.runs import flow
from troupe.core.runs.flow import Diff, Discard, Resume
from troupe.core.runs.projections import RunView

UNTIL = "2026-12-05T14:32:00+11:00"  # DUE, in Sydney
DURATION = {"type": "duration", "value": 600}


def waiting_actor(step: int, *, resumed: bool = False) -> RunView:
    """An actor's worktree run whose agent called wait mid-step, with no end."""
    run_id = f"{step:08x}-3333-4333-8333-333333333333"
    call = {"callId": "c7", "tool": "wait", "input": {"for": DURATION}}
    pause: dict[str, Any] = {
        "cue": {"kind": "time", "until": UNTIL},
        "pausedAt": AT,
        "call": {"callId": "c7", "tool": "wait"},
    }
    if resumed:
        pause["resumed"] = {"at": AT, "early": False}
    return RunView(
        run_id,
        started={
            "step": f"tester{step}",
            "seq": step,
            "actor": "tester",
            "workspace": {
                "kind": "worktree",
                "path": f".troupe/local/worktrees/{run_id}",
                "base": "b" * 40,
                **({"builtOn": "earlier"} if step > 1 else {}),
            },
        },
        pauses=[pause],
        mid_step={
            "call": call,
            "conversation": "sha256:" + "c" * 64,
            "scratch": "/scratch/troupe-test",
        },
        performance=PERF,
    )


def test_an_actor_run_waiting_mid_step_folds_to_paused_holding_its_own_work() -> None:
    tester = waiting_actor(1)
    folded = state([tester], steps=1)
    assert (folded.phase, folded.holder) == ("paused", tester)


def test_a_resumed_actor_run_is_in_step_again() -> None:
    folded = state([waiting_actor(1, resumed=True)], steps=1)
    assert folded.phase == "in-step"


def test_resume_when_due_records_only_the_resume_and_re_enters_with_the_output() -> None:
    tester = waiting_actor(1)
    decision = allowed(flow.decide(state([tester], steps=1), Resume(perf(), DUE)))
    assert emitted(decision) == [(tester.run_id, "resume", {"early": False})]
    assert isinstance(decision.then, Continue)
    assert decision.then.kind == "re-enter"
    payload = decision.then.arguments
    assert payload["run"] == tester.run_id
    output = payload["output"]
    assert output["for"] == DURATION
    assert output["early"] == {"type": "yes-no", "value": "no"}
    assert datetime.fromisoformat(output["due"]["value"]) == DUE
    assert datetime.fromisoformat(output["resumed"]["value"]) == DUE
    assert decision.result == {"run": tester.run_id, "early": False}


def test_resume_never_ends_the_actor_run_or_the_performance() -> None:
    # The run ends when its next part does, as any step's run (D10).
    decision = allowed(flow.decide(state([waiting_actor(1)], steps=1), Resume(perf(), DUE)))
    assert [method for _, method, _ in emitted(decision)] == ["resume"]


def test_resume_before_its_due_is_refused_naming_the_instant_and_now() -> None:
    tester = waiting_actor(1)
    refusal = refused(
        flow.decide(state([tester], steps=1), Resume(perf(), DUE - timedelta(minutes=5)))
    )
    assert refusal.code == "performance.not-due"
    assert UNTIL in refusal.problem
    assert f"troupe resume {SHORT} --now --reason" in refusal.fix
    assert refusal.details == {"performance": PERF, "run": tester.run_id, "until": UNTIL}


def test_resume_now_before_its_due_is_early_and_says_so_in_the_output() -> None:
    tester = waiting_actor(1)
    early = DUE - timedelta(minutes=5)
    decision = allowed(flow.decide(state([tester], steps=1), Resume(perf(), early, now=True)))
    assert emitted(decision) == [(tester.run_id, "resume", {"early": True})]
    assert isinstance(decision.then, Continue)
    output = decision.then.arguments["output"]
    assert output["early"] == {"type": "yes-no", "value": "yes"}
    assert datetime.fromisoformat(output["resumed"]["value"]) == early


def test_discard_while_an_actor_run_waits_ends_it_cancelled_then_discards_its_work() -> None:
    tester = waiting_actor(1)
    decision = allowed(flow.decide(state([tester], steps=1), Discard(perf())))
    assert emitted(decision) == [
        (tester.run_id, "end", {"outcome": {"outcome": "cancelled"}, "recording": None}),
        (tester.run_id, "discard_changes", {"whole": False, "unanswered": False}),
        (PERF, "end", {"outcome": "rejected"}),
    ]
    assert {effect.kind for effect in decision.effects} == {"remove", "sweep", "remove-scratch"}
    assert decision.result == {"run": tester.run_id, "runs": (tester.run_id,)}


def test_discard_while_a_later_actor_step_waits_discards_it_and_not_the_one_before() -> None:
    # The writer's work was let go on: the waiting tester holds the work so far.
    writer = actor_run(1, settled="approved")
    tester = waiting_actor(2)
    folded = state([writer, tester], steps=2)
    assert folded.holder == tester
    decision = allowed(flow.decide(folded, Discard(perf())))
    assert [(stream, method) for stream, method, _ in emitted(decision)] == [
        (tester.run_id, "end"),
        (tester.run_id, "discard_changes"),
        (PERF, "end"),
    ]


def test_discard_while_an_actor_run_waits_removes_the_scratch_directory_it_kept() -> None:
    decision = allowed(flow.decide(state([waiting_actor(1)], steps=1), Discard(perf())))
    [removed] = [effect for effect in decision.effects if effect.kind == "remove-scratch"]
    assert removed.arguments == {"scratch": "/scratch/troupe-test"}
    assert removed.phase == "after"


def test_discarding_a_paused_tool_step_removes_no_scratch_directory() -> None:
    wait = RunView(
        "00000001-2222-4222-8222-222222222222",
        started={"step": "wait", "seq": 1, "tool": {"name": "wait", "inputs": {"for": DURATION}}},
        pauses=[{"cue": {"kind": "time", "until": UNTIL}, "pausedAt": AT}],
        performance=PERF,
    )
    decision = allowed(flow.decide(state([wait], steps=1), Discard(perf())))
    assert "remove-scratch" not in {effect.kind for effect in decision.effects}


def test_diff_while_an_actor_run_waits_mid_step_says_it_s_paused_not_interrupted() -> None:
    """Its run has no end, so its changes aren't captured yet: diff says the run is paused, with
    what a paused performance allows, for the performance or the run named, in a one-step flow
    or a longer one (review of 4d7cbb0d)."""
    writer = actor_run(1, settled="approved")
    for runs, steps in (([waiting_actor(1)], 1), ([writer, waiting_actor(2)], 2)):
        tester = runs[-1]
        folded = state(runs, steps=steps)
        for ref in (perf(), named(tester)):
            refusal = refused(flow.decide(folded, Diff(ref)))
            assert refusal.code == "run.not-ended"
            assert refusal.details == {"run": tester.run_id, "state": "paused"}
            assert "paused mid-step" in refusal.problem
            assert "interrupted" not in refusal.problem + refusal.fix
            assert f"troupe resume {SHORT}" in refusal.fix
