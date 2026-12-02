"""Settling a flow through its performance, the refusals and reads (spec: flows, commands; #553
deep reviews), at the store layer: each state is flowstates.py's, and each command runs through
its real handler, with git's work stood in for (settletesting.py's ``Git``), so a refusal shows it
changed nothing by what git was asked: nothing (#587's test layers).

What only a real repository shows (approve carrying a flow on and landing it, accept and discard
applying and removing worktrees, each perform failure that leaves work behind, Ctrl-C mid flow)
is in integration/test_flows_settle.py."""

import contextlib
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from flowmodel import Scripted, command
from flowstates import Built, F, S, T, built, judge
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Allowed, Refusal
from troupe.core.files import directory_lock
from troupe.core.runs import flow, handling, queries
from troupe.core.runs.backends import lease_dir, performance_lease_dir

FAILED_AT_TWO = (3, F, F, F, S, "work", F, F, "failed", "work", F)
"""writer, then breaker, which fails at step 2 holding work; tester never starts."""
NOOP_LAST_WAITING = (2, F, T, S, "work", F, F, S, "nothing", F)
"""writer, then a checker that changes nothing, a person first at its gate: waiting there."""
NOOP_LAST_LANDED = (2, F, F, S, "work", F, F, S, "nothing", "keep", F)
"""The same, troupe first: troupe keeps the flow's work at the last step."""
GONE_ON_THEN_STEP_TWO_INTERRUPTED = (2, F, F, S, "work", F, F, "crash")
"""writer's work let go on, then step 2 started and perform died in it."""


def topics(state: Built, stream: str) -> list[str]:
    return [e.topic.split(":")[1] for e in state.store().history(UUID(stream))]


def refused(state: Built, verb: str, ref: str) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        state.run(verb, ref, rehearse=False)
    return caught.value


def changed_nothing(state: Built) -> None:
    """git was asked for nothing: no file applied, no worktree removed."""
    assert state.git is not None
    assert [call for call, _ in state.git.calls if call != "check_apply"] == []


# Requirement: A flow that stops is settled whole, through its performance


@pytest.mark.parametrize("verb", ["accept", "discard"])
def test_naming_a_run_of_a_stopped_flow_is_refused_naming_its_performance(
    tmp_path: Path, verb: str
) -> None:
    state = built(tmp_path, "ended-unsettled", *FAILED_AT_TWO)
    first, second = state.runs()
    for run_id in (first, second):
        error = refused(state, verb, run_id[:8])
        assert error.code == "performance.settled-whole"
        assert error.details["performance"] == state.performance
        assert error.details["runs"] == [first, second]
        assert f"troupe {verb} {state.performance[:8]}" in error.fix
    changed_nothing(state)


def test_a_flow_stopped_at_its_first_step_is_refused_naming_its_run(tmp_path: Path) -> None:
    state = built(tmp_path, "ended-unsettled", 2, F, F, "failed", "work", F)
    [only] = state.runs()
    error = refused(state, "accept", only)
    assert error.code == "performance.settled-whole"
    assert error.details["runs"] == [only]
    changed_nothing(state)


def test_a_flow_whose_later_step_still_runs_is_refused_as_not_ended(tmp_path: Path) -> None:
    state = built(tmp_path, None, *GONE_ON_THEN_STEP_TWO_INTERRUPTED)
    _, second = state.runs()
    # Its run's lease held, as by a perform still going in another process.
    with directory_lock(lease_dir(tmp_path, second)):
        error = refused(state, "discard", state.performance)
    assert error.code == "run.not-ended"
    changed_nothing(state)


# Requirement: A stopped flow is settled from the run that holds its work, past steps that
# changed nothing (#553 deep review pass 2, P2-1)


@pytest.mark.parametrize("verb", ["accept", "discard", "diff"])
def test_a_no_change_middle_step_doesnt_hide_the_work_so_far(tmp_path: Path, verb: str) -> None:
    # writer works, the middle step changes nothing, the third couldn't start: every command
    # names the writer's run, and accept and discard settle the two after it with it.
    state = built(
        tmp_path,
        "ended-unsettled",
        *(3, F, F, F, S, "work", F, F, S, "nothing", F, F, "could-not-start", "nothing", F),
    )
    first, middle, third = state.runs()
    decided = judge(state, verb, state.performance)
    assert isinstance(decided, Allowed), decided
    if verb == "diff":
        assert decided.result is not None
        assert decided.result["run"] == first
        return
    method = "accept_changes" if verb == "accept" else "discard_changes"
    settled = {(e.method, str(e.stream)) for e in decided.emits if e.method.endswith("_changes")}
    assert settled == {(method, first), ("discard_changes", middle), ("discard_changes", third)}


# Requirement: A flow's last step that changed nothing itself still holds its work (#553 deep
# review pass 3, P3-1; GitHub's review of ff8babdc)


@pytest.mark.parametrize("verb", ["accept", "discard"])
def test_settling_a_flow_waiting_at_a_no_change_last_step_points_to_its_gate(
    tmp_path: Path, verb: str
) -> None:
    state = built(tmp_path, "waiting", *NOOP_LAST_WAITING)
    first, _ = state.runs()
    assert refused(state, verb, state.performance).code == "run.waiting-at-gate"
    assert topics(state, first)[-1] == "Run.ChangesApproved"
    changed_nothing(state)


def test_accepting_a_rejected_flow_whose_last_step_changed_nothing_is_refused(
    tmp_path: Path,
) -> None:
    state = built(tmp_path, "settled", *NOOP_LAST_WAITING, commands=(("reject", "performance"),))
    assert refused(state, "accept", state.performance).code == "run.changes-settled"
    changed_nothing(state)


@pytest.mark.parametrize("verb", ["accept", "discard"])
def test_settling_a_landed_flow_again_is_refused_as_settled(tmp_path: Path, verb: str) -> None:
    state = built(tmp_path, "settled", *NOOP_LAST_LANDED)
    first, _ = state.runs()
    assert refused(state, verb, state.performance).code == "run.changes-settled"
    assert topics(state, first)[-1] == "Run.ChangesApproved"
    changed_nothing(state)


@pytest.mark.parametrize("verb", ["accept", "discard"])
def test_a_walk_over_a_settled_run_is_refused_before_anything_changes(
    tmp_path: Path, verb: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Force a wrong walk past a settled last run: the settle must refuse before it applies a file
    # or removes a worktree, not skip that run (#553 deep review pass 3, P3-1).
    state = built(tmp_path, "settled", *NOOP_LAST_LANDED)
    first, _ = state.runs()
    monkeypatch.setattr(flow, "_walked_past", lambda view, local: True)
    assert refused(state, verb, state.performance).code == "run.changes-settled"
    assert topics(state, first)[-1] == "Run.ChangesApproved"
    changed_nothing(state)


def test_the_settled_whole_check_fails_when_the_decider_settles_a_run_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A planted wrong decision (#587 design D1): a run of a stopped flow refused for another
    # reason than being settled through its performance.
    def wrong(state: Any, view: Any, command: str) -> Refusal:  # noqa: ANN401
        return Refusal("run.not-ended", "planted", "Wait.")

    monkeypatch.setattr(flow, "settled_whole_refusal", wrong)
    with pytest.raises(AssertionError):
        test_naming_a_run_of_a_stopped_flow_is_refused_naming_its_performance(tmp_path, "accept")


# Requirement: a flow pulled from another clone mid-flow (#553 deep review pass 4, P4-5)


def _pulled_mid_flow(path: Path) -> Built:
    """A flow whose perform stopped between step 1's approval and step 2's start, read in a clone
    that never held its leases (they're local, never committed)."""
    state = built(path, "gone-on", 2, F, F, S, "work", F, T)
    shutil.rmtree(path / ".troupe" / "local" / "runs")
    shutil.rmtree(performance_lease_dir(path, state.performance), ignore_errors=True)
    return state


@pytest.mark.parametrize("verb", ["accept", "discard"])
def test_a_flow_pulled_mid_flow_is_unfinished_elsewhere_and_cant_be_settled_here(
    tmp_path: Path, verb: str
) -> None:
    state = _pulled_mid_flow(tmp_path)
    assert state.summary().state == "unfinished-elsewhere"
    [first] = state.runs()
    # Not its home, so neither settles it here (#553, owner decision 7, strict).
    error = refused(state, verb, state.performance)
    assert error.code == "performance.elsewhere"
    assert "another clone" in error.problem
    assert topics(state, first)[-1] == "Run.ChangesApproved"
    changed_nothing(state)


def _approved_elsewhere(path: Path) -> Built:
    """This clone performed step 1, which waits for director; another clone approved it, and that
    approval was pulled here before step 2's start: no went-on here names it."""
    state = built(path, "waiting", 2, T, F, S, "work", F)
    [line] = state.lines
    line.leases = False  # the approval isn't this clone's: it writes nothing here
    data = Scripted("approve", "performance", T)
    command(line, data)  # type: ignore[arg-type]
    return state


def test_an_approval_pulled_from_another_clone_reads_as_going_on_there(tmp_path: Path) -> None:
    # #553 deep review pass 5, P5-3.
    state = _approved_elsewhere(tmp_path)
    assert state.summary().state == "unfinished-elsewhere"
    assert refused(state, "accept", state.performance).code == "performance.elsewhere"
    changed_nothing(state)


def test_a_corrupted_went_on_reads_as_absent_and_is_named_in_the_refusal(tmp_path: Path) -> None:
    # P6-3.
    state = _approved_elsewhere(tmp_path)
    lease = performance_lease_dir(tmp_path, state.performance)
    lease.mkdir(parents=True, exist_ok=True)
    (lease / "went-on").write_bytes(b"\xff\xfe not ascii")
    assert state.summary().state == "unfinished-elsewhere"
    error = refused(state, "accept", state.performance)
    assert "went-on" in error.problem + error.fix
    changed_nothing(state)


def test_a_flow_found_going_on_elsewhere_once_the_claim_is_held_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Checked before the claim, the flow stopped here; by the time the claim is held, it reads as
    # going on in another clone: the checks run again inside the claim (P6-2).
    state = built(tmp_path, None, *GONE_ON_THEN_STEP_TWO_INTERRUPTED)
    first = state.runs()[0]
    real_claim = queries.claim_performance

    @contextlib.contextmanager
    def claim_after_a_pull(theatre: Path, named: str) -> Iterator[None]:
        # This clone's lease for step 1 goes, as if another clone had performed it.
        shutil.rmtree(lease_dir(tmp_path, first))
        with real_claim(theatre, named):
            yield

    monkeypatch.setattr(handling, "claim_performance", claim_after_a_pull)
    assert refused(state, "discard", state.performance).code == "performance.elsewhere"
    changed_nothing(state)


def test_the_elsewhere_checks_fail_when_a_pulled_approval_is_taken_as_this_clones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A planted wrong decision (#587 design D1): every approval read as let go on here.
    monkeypatch.setattr(queries, "_went_on_here", lambda *_: True)
    monkeypatch.setattr(handling, "_went_on_here", lambda *_: True)
    with pytest.raises(AssertionError):
        test_an_approval_pulled_from_another_clone_reads_as_going_on_there(tmp_path)
