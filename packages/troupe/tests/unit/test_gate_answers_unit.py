"""Answering a worktree run's cue (approve and reject), and the refusals around a gate, in this
process: runs recorded in a theatre with no version control and a stand-in for the git work, as
test_run_settling_unit.py settles them (spec: gates, run-workspaces; manual-gates design D1 to D8;
#587's test layers).

What only a real repository shows is in integration/test_run_gates.py: troupe keeping clean
changes, a real conflict passed to director, a role-first cue recorded with the run's end,
approve and reject applying and removing for real, and two approves racing."""

import json
from pathlib import Path
from uuid import UUID

import pytest

from configrecording import record_change
from settletesting import BRIEF, Theatre, ref, refusal, worktree
from troupe.core.client import messages as m
from troupe.core.events.decider import Emit
from troupe.core.runs import changes, gate, handling
from troupe.core.runs.aggregate import Run
from troupe.core.runs.queries import status
from troupe.core.workspaces import worktree_path

BOB = {"TROUPE_ACTOR": "human:bob@example.com"}
AGENT = {"TROUPE_ACTOR": "agent:bot"}


@pytest.fixture
def theatre(tmp_path: Path) -> Theatre:
    return Theatre(tmp_path)


def _waiting(theatre: Theatre, role: str = "director") -> Run:
    """A run whose approvers put ``role`` first: its cue is recorded with its end."""
    run = theatre.run()
    run.raise_cue(role, BRIEF)
    theatre.record(run)
    return run


def _state(theatre: Theatre, run: Run) -> str | None:
    result = theatre.call(status, m.StatusRequest(run=run.run_id))
    [summary] = result.runs
    return None if summary.changes is None else summary.changes.state


def _kept_by_troupe(theatre: Theatre, run: Run) -> None:
    """troupe's own keep, recorded as troupe's step records it: troupe's command, its approval."""
    person = theatre.store.command(via="cli").in_performance(theatre.performances[run.run_id])
    emit = Emit(
        UUID(run.run_id),
        "accept_changes",
        {"diff": BRIEF["diff"], "files": ["a.txt"], "approved_as": "troupe", "whole": False},
        approved_as="troupe",
        approval_holder=True,
    )
    handling.record(theatre.store, [emit], {}, gate.troupe_command(theatre.store, person))


# Requirement: Approving a cue keeps the work


def test_approving_while_it_still_conflicts_is_refused_and_the_cue_stays_open(
    theatre: Theatre,
) -> None:
    run = _waiting(theatre)
    theatre.git.failing = ("a.txt",)
    error = refusal(theatre, gate.approve, m.ApproveRequest(ref(run)))
    assert error.code == "run.changes-conflict"
    assert error.details["files"] == ["a.txt"]
    assert "apply" not in [call for call, _ in theatre.git.calls]
    assert _state(theatre, run) == "waiting"


def test_a_rehearsed_approve_names_the_files_and_changes_nothing(theatre: Theatre) -> None:
    run = _waiting(theatre)
    before = theatre.topics(run)
    result = theatre.call(gate.approve, m.ApproveRequest(ref(run), rehearse=True))
    assert (result.files, result.rehearsed) == (["a.txt", "b.txt"], True)
    assert [call for call, _ in theatre.git.calls] == ["check_apply"]
    assert theatre.topics(run) == before


# Requirement: Rejecting a cue removes the worktree


def test_a_rehearsed_reject_names_the_worktree_and_changes_nothing(theatre: Theatre) -> None:
    run = _waiting(theatre)
    before = theatre.topics(run)
    result = theatre.call(gate.reject, m.RejectRequest(ref(run), rehearse=True))
    assert result.rehearsed
    assert result.worktree == worktree(run)
    assert theatre.git.calls == []
    assert worktree_path(theatre.path, run.run_id).is_dir()
    assert theatre.topics(run) == before


# Requirement: A cue is answered once
# Requirement: A run settled at a gate can't be settled again


def test_approving_a_run_that_never_reached_a_gate_names_accept_and_discard(
    theatre: Theatre,
) -> None:
    run = theatre.run()
    error = refusal(theatre, gate.approve, m.ApproveRequest(ref(run)))
    assert error.code == "gate.no-cue"
    assert error.details["state"] == "pending"
    assert f"troupe accept {ref(run)}" in error.fix
    assert f"troupe discard {ref(run)}" in error.fix
    assert theatre.git.calls == []


def test_approving_a_run_troupe_kept_is_refused_as_settled(theatre: Theatre) -> None:
    run = theatre.run()
    _kept_by_troupe(theatre, run)
    error = refusal(theatre, gate.approve, m.ApproveRequest(ref(run)))
    assert error.code == "run.changes-settled"
    assert error.details["settled"] == "accepted"


def test_accepting_a_rejected_run_is_refused_naming_the_rejection(theatre: Theatre) -> None:
    run = _waiting(theatre)
    theatre.call(gate.reject, m.RejectRequest(ref(run)))
    theatre.git.calls.clear()
    error = refusal(theatre, changes.accept, m.AcceptRequest(ref(run)))
    assert error.code == "run.changes-settled"
    assert error.details["settled"] == "rejected"
    assert theatre.git.calls == []


# Requirement: Answering a cue for a role you don't hold needs --override. With no people
# configured, every person holds director, so another person on the clone may approve.


def test_another_person_on_the_same_clone_may_approve(theatre: Theatre) -> None:
    run = _waiting(theatre)
    theatre.call(gate.approve, m.ApproveRequest(ref(run)), BOB)
    accepted = theatre.last(run)
    assert accepted.topic.endswith("Run.ChangesAccepted")
    [exited, approval] = accepted.lineage["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert approval["actor"]["id"] == "bob@example.com"
    assert approval["role"] == "director"


def _agent_refused(theatre: Theatre, role: str = "director") -> None:
    run = _waiting(theatre, role)
    approve = m.ApproveRequest(ref(run))
    reject = m.RejectRequest(ref(run))
    for answer, request in ((gate.approve, approve), (gate.reject, reject)):
        error = refusal(theatre, answer, request, AGENT)
        assert error.code == "gate.not-a-holder"
        assert error.details == {"role": role, "kind": "agent"}
        assert (
            error.problem
            == f"An agent can't answer for {role}: for now, only a person can answer for a role."
        )
    assert theatre.git.calls == []
    assert _state(theatre, run) == "waiting"


def test_an_agent_identity_is_refused_as_not_a_holder_and_the_cue_stays_open(
    theatre: Theatre,
) -> None:
    _agent_refused(theatre)


def test_the_agent_check_fails_when_the_holder_check_lets_an_agent_answer(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A planted wrong decision (#587 design D1): whoever answers is taken as the holder.
    monkeypatch.setattr(gate, "answerer", lambda store, *_, **__: (store.identify(), True))
    with pytest.raises(pytest.fail.Exception):
        _agent_refused(theatre)


def test_a_person_approves_a_declared_roles_cue_in_that_role(theatre: Theatre) -> None:
    # Roles are advisory: anyone answers a cue for any role with --override, recorded in the
    # cue's role, as someone who doesn't hold it (nobody does: no people are configured).
    run = _waiting(theatre, "qa")
    request = m.ApproveRequest(ref(run), reason="fine", override=True)
    theatre.call(gate.approve, request, BOB)
    accepted = theatre.last(run)
    assert accepted.topic.endswith("Run.ChangesAccepted")
    [exited, approval] = accepted.lineage["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert (approval["actor"]["id"], approval["role"]) == ("bob@example.com", "qa")
    assert approval["holder"] is False
    [summary] = theatre.call(status, m.StatusRequest(run=run.run_id)).runs
    *_, step = summary.gate or []
    assert isinstance(step, m.ApprovedStep)
    assert (step.role, step.actor.id, step.holder) == ("qa", "bob@example.com", False)


def test_a_person_rejects_a_declared_roles_cue_recording_that_role(theatre: Theatre) -> None:
    run = _waiting(theatre, "qa")
    request = m.RejectRequest(ref(run), reason="wrong file", override=True)
    theatre.call(gate.reject, request, BOB)
    rejected = theatre.last(run)
    assert rejected.topic.endswith("Run.ChangesRejected")
    assert json.loads(rejected.state)["role"] == "qa"
    assert json.loads(rejected.state)["holder"] is False
    assert rejected.lineage["actor"]["id"] == "bob@example.com"


# Requirement: Answering a cue for a role you don't hold needs --override (role-holders D3, D4)

SAM = {"TROUPE_ACTOR": "human:sam@example.com"}


def _sam_holds_qa(theatre: Theatre) -> None:
    record_change(
        theatre.store,
        [
            (["roles", "qa"], {"description": "Checks behaviour before release"}),
            (["people", "sam"], {"emails": ["sam@example.com"], "roles": ["qa"]}),
            (["people", "ada"], {"emails": ["ada@example.com"], "roles": ["director"]}),
        ],
    )


def test_approving_or_rejecting_for_a_role_you_dont_hold_is_refused_naming_its_holders(
    theatre: Theatre,
) -> None:
    _sam_holds_qa(theatre)
    run = _waiting(theatre, "qa")
    for answer, request, verb in (
        (gate.approve, m.ApproveRequest(ref(run), reason="fine"), "approve"),
        (gate.reject, m.RejectRequest(ref(run), reason="wrong"), "reject"),
        (gate.approve, m.ApproveRequest(ref(run), rehearse=True), "approve"),
        (gate.reject, m.RejectRequest(ref(run), rehearse=True), "reject"),
    ):
        error = refusal(theatre, answer, request)
        assert error.code == "gate.not-held"
        assert error.details == {"role": "qa", "holders": ["sam"]}
        assert error.problem == f"Run {ref(run)} is for qa (held by sam); you don't hold qa."
        assert error.fix == (
            f"Add --override to {verb} anyway: roles say whom to ask, and anyone may answer in "
            "their place, recorded as an override."
        )
    assert theatre.git.calls == []
    assert _state(theatre, run) == "waiting"


def test_a_role_nobody_holds_is_refused_saying_so(theatre: Theatre) -> None:
    run = _waiting(theatre, "qa")
    error = refusal(theatre, gate.reject, m.RejectRequest(ref(run), reason="wrong"))
    assert error.details == {"role": "qa", "holders": []}
    assert "(nobody holds qa)" in error.problem


def test_approving_anyway_records_an_approval_by_someone_who_doesnt_hold_the_role(
    theatre: Theatre,
) -> None:
    _sam_holds_qa(theatre)
    run = _waiting(theatre, "qa")
    theatre.call(gate.approve, m.ApproveRequest(ref(run), reason="fine", override=True))
    [exited, approval] = theatre.last(run).lineage["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert (approval["role"], approval["holder"]) == ("qa", False)
    assert approval["actor"]["person"] == {"kind": "person", "handle": "ada"}


@pytest.mark.parametrize("override", [False, True])
def test_a_holder_approves_as_one_with_or_without_override(
    theatre: Theatre, override: bool
) -> None:
    _sam_holds_qa(theatre)
    run = _waiting(theatre, "qa")
    request = m.ApproveRequest(ref(run), reason="fine", override=override or None)
    theatre.call(gate.approve, request, SAM)
    [exited, approval] = theatre.last(run).lineage["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert (approval["actor"]["id"], approval["holder"]) == ("sam@example.com", True)


def test_with_no_people_a_director_cue_is_answered_as_a_holder(theatre: Theatre) -> None:
    run = _waiting(theatre)
    theatre.call(gate.reject, m.RejectRequest(ref(run), reason="wrong"), BOB)
    assert json.loads(theatre.last(run).state)["holder"] is True


def test_an_agent_is_refused_even_with_override(theatre: Theatre) -> None:
    run = _waiting(theatre, "qa")
    request = m.RejectRequest(ref(run), override=True)
    assert refusal(theatre, gate.reject, request, AGENT).code == "gate.not-a-holder"


def test_an_agent_answering_a_declared_roles_cue_is_refused_naming_that_role(
    theatre: Theatre,
) -> None:
    _agent_refused(theatre, "qa")


# Requirement: Status lists every open cue


def test_status_lists_every_open_cue_whatever_the_limit(theatre: Theatre) -> None:
    waiting = _waiting(theatre)
    later = theatre.run()
    result = theatre.call(status, m.StatusRequest(limit=1))
    assert [run.run_id for run in result.runs] == [later.run_id]
    [cue] = result.cues
    assert (cue.run, cue.actor, cue.role) == (waiting.run_id, "tester", "director")


def test_status_lists_a_declared_roles_open_cue_with_that_role(theatre: Theatre) -> None:
    waiting = _waiting(theatre, "qa")
    [cue] = theatre.call(status, m.StatusRequest()).cues
    assert (cue.run, cue.role) == (waiting.run_id, "qa")
    [summary] = theatre.call(status, m.StatusRequest(run=waiting.run_id)).runs
    assert summary.changes is not None
    assert summary.changes.state == "waiting"
    assert summary.changes.cue is not None
    assert summary.changes.cue.role == "qa"
