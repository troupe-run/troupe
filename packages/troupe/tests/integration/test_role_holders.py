"""Answering for a role, in process against a real git theatre: someone who doesn't hold a
question's or a cue's role answers only with --override, and the record says whether the actor held
it (spec: questions, "Answering for a role you don't hold needs --override", "An agent can't answer
a question", "Answering can be rehearsed", "The question and its answer are events with lineage",
"Logs show the question and its answer"; gates, "Answering a cue for a role you don't hold needs
--override", "An agent can't answer a cue", "An approval is recorded in the lineage of the event
that keeps the work", "Rejecting a cue removes the worktree", "A run's summary shows its gate";
role-holders design D2 to D6)."""

from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from flowtesting import actor, events, flow, run_flow, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.cli.render import render_run
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs import carry_on, gate
from troupe.core.runs.answer import answer
from troupe.core.runs.queries import status

ADA = {"TROUPE_ACTOR": "human:ada@example.com", **ALLOW}
SAM = {"TROUPE_ACTOR": "human:sam@example.com", **ALLOW}
BOB = {"TROUPE_ACTOR": "human:bob@example.com", **ALLOW}
AGENT = {"TROUPE_ACTOR": "agent:bot", **ALLOW}
QA = {"description": "Checks behaviour before release"}
PEOPLE = {
    "ada": {"emails": ["ada@example.com"], "roles": ["director"]},
    "sam": {"emails": ["sam@example.com"], "roles": ["qa"]},
}
SHIP = {
    "headline": "Ship the writer's change?",
    "synopsis": "writer changed the CLI's flags.",
    "answer": {"type": "yes-no"},
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _set(repo: Repo, *operations: tuple[list[str], object]) -> None:
    store = git_service(repo, env=ADA)
    record_change(store, list(operations))
    flush(repo.path, read_config(store).config, {})


def _people(repo: Repo, people: dict[str, Any] = PEOPLE) -> None:
    """qa declared, and ``people`` (by default ada holding director, and sam holding qa)."""
    _set(repo, (["roles", "qa"], QA), *((["people", handle], p) for handle, p in people.items()))


def _refused(made: Harness, handler: Any, request: Any) -> TroupeError:  # noqa: ANN401
    with pytest.raises(TroupeError) as caught:
        settle(made, handler, request)
    return caught.value


# Questions


def _asking(repo: Repo, to: str = "qa", *, people: bool = True) -> tuple[Harness, str, str]:
    """A flow of writer, then an ask for ``to``: the harness (ada's), the performance and the ask
    run."""
    made = Harness(repo, env=ADA)
    if people:
        _people(repo)
    else:
        _set(repo, (["roles", "qa"], QA))
    actor(made, "writer", INIT, OK)
    flow(made, "release", [{"actor": "writer"}, {"tool": "ask", "with": {**SHIP, "to": to}}])
    asked = run_flow(made, "release")
    return made, asked.performance_id, asked.run_id


def _answering(perf: str, **fields: Any) -> m.AnswerRequest:  # noqa: ANN401
    return m.AnswerRequest.from_data({"run": perf[:8], "value": "yes", "reason": "ok", **fields})


def _answered(made: Harness, run: str) -> dict[str, Any]:
    [answered] = [state for topic, state in events(made, run) if topic == "Run.Answered"]
    return answered


def _still_asking(made: Harness, run: str) -> None:
    assert "Run.Answered" not in [topic for topic, _ in events(made, run)]


def test_answering_a_question_for_a_role_you_dont_hold_is_refused_naming_its_holders(
    repo: Repo,
) -> None:
    made, perf, run = _asking(repo)
    error = _refused(made, answer, _answering(perf))
    assert error.code == "question.not-held"
    assert error.details == {"role": "qa", "holders": ["sam"]}
    assert error.problem == f"{perf[:8]} is for qa (held by sam); you don't hold qa."
    assert "--override" in error.fix
    _still_asking(made, run)


def test_answering_anyway_records_the_role_not_held_beside_the_person(repo: Repo) -> None:
    made, perf, run = _asking(repo)
    result = settle(made, answer, _answering(perf, override=True))
    assert result.carried_on.performance is not None
    answered = _answered(made, run)
    assert (answered["role"], answered["holder"]) == ("qa", False)
    assert answered["_lineage"]["actor"]["person"] == {"kind": "person", "handle": "ada"}
    shown = "\n".join(render_run(settle(made, status, m.StatusRequest(run=run)).runs[0].to_data()))
    assert "answered yes by ada@example.com (person ada), for qa, as an override, at " in shown


def test_a_holder_answers_without_override_and_is_recorded_as_one(repo: Repo) -> None:
    _, perf, run = _asking(repo)
    sam = Harness(repo, env=SAM)
    settle(sam, answer, _answering(perf))
    assert _answered(sam, run)["holder"] is True


def test_a_question_for_a_role_nobody_holds_is_refused_saying_so(repo: Repo) -> None:
    made, perf, run = _asking(repo, people=False)
    error = _refused(made, answer, _answering(perf))
    assert (error.code, error.details["holders"]) == ("question.not-held", [])
    assert "(nobody holds qa)" in error.problem
    _still_asking(made, run)


def test_with_no_people_a_question_for_director_is_answered_as_its_holder(repo: Repo) -> None:
    made, perf, run = _asking(repo, "director", people=False)
    settle(made, answer, _answering(perf))
    assert _answered(made, run)["holder"] is True


def test_an_identity_nobody_lists_is_refused_for_director_once_people_are_configured(
    repo: Repo,
) -> None:
    _, perf, run = _asking(repo, "director")
    bob = Harness(repo, env=BOB)
    error = _refused(bob, answer, _answering(perf))
    assert error.details == {"role": "director", "holders": ["ada"]}
    _still_asking(bob, run)


@pytest.mark.parametrize("override", [False, True])
def test_an_agent_is_refused_as_not_a_holder_with_or_without_override(
    repo: Repo, override: bool
) -> None:
    _, perf, run = _asking(repo)
    agent = Harness(repo, env=AGENT)
    error = _refused(agent, answer, _answering(perf, **({"override": True} if override else {})))
    assert error.code == "question.not-a-holder"
    _still_asking(agent, run)


def test_rehearsing_an_answer_for_a_role_you_dont_hold_is_refused(repo: Repo) -> None:
    made, perf, run = _asking(repo)
    error = _refused(made, answer, _answering(perf, rehearse=True))
    assert error.code == "question.not-held"
    _still_asking(made, run)


# Cues


def _waiting(repo: Repo, approvers: list[str], *, people: bool = True) -> tuple[Harness, str]:
    """A run of writer, waiting at its gate for ``approvers``' first: ada's harness and the run."""
    made = Harness(repo, env=ADA)
    if people:
        _people(repo)
    else:
        _set(repo, (["roles", "qa"], QA))
    actor(made, "writer", INIT, write("src/a.txt", "two\n"), OK, approvers=approvers)
    waiting = run_flow(made, "writer")
    assert waiting.changes is not None
    assert waiting.changes.state == "waiting"
    return made, waiting.run_id


def _last(made: Harness, run: str) -> tuple[str, dict[str, Any]]:
    *_, last = events(made, run)
    return last


@pytest.mark.parametrize(
    ("handler", "request_type", "verb", "rehearse"),
    [
        (gate.approve, m.ApproveRequest, "approve", False),
        (gate.reject, m.RejectRequest, "reject", False),
        (gate.approve, m.ApproveRequest, "approve", True),
        (gate.reject, m.RejectRequest, "reject", True),
    ],
)
def test_answering_a_cue_for_a_role_you_dont_hold_is_refused_naming_its_holders(
    repo: Repo,
    handler: Any,  # noqa: ANN401
    request_type: Any,  # noqa: ANN401
    verb: str,
    rehearse: bool,
) -> None:
    made, run = _waiting(repo, ["qa"])
    asked = {"run": run[:8], "reason": "fine", **({"rehearse": True} if rehearse else {})}
    error = _refused(made, handler, request_type.from_data(asked))
    assert error.code == "gate.not-held"
    assert error.details == {"role": "qa", "holders": ["sam"]}
    assert error.problem == f"Run {run[:8]} is for qa (held by sam); you don't hold qa."
    assert error.fix.startswith(f"Add --override to {verb} anyway")
    assert _last(made, run)[0] == "Run.CueRaised"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"


def test_approving_anyway_keeps_the_work_recording_the_approval_not_held(repo: Repo) -> None:
    made, run = _waiting(repo, ["qa"])
    request = m.ApproveRequest.from_data({"run": run[:8], "reason": "fine", "override": True})
    settle(made, gate.approve, request)
    topic, accepted = _last(made, run)
    assert topic == "Run.ChangesAccepted"
    [exited, approval] = accepted["_lineage"]["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert (approval["role"], approval["holder"]) == ("qa", False)
    assert approval["actor"]["person"] == {"kind": "person", "handle": "ada"}
    [summary] = settle(made, status, m.StatusRequest(run=run)).runs
    shown = "\n".join(render_run(summary.to_data()))
    assert "  gate: approved by ada@example.com (person ada) for qa, as an override at " in shown


def test_a_holder_approves_without_override_recorded_as_one(repo: Repo) -> None:
    _, run = _waiting(repo, ["qa"])
    sam = Harness(repo, env=SAM)
    settle(sam, gate.approve, m.ApproveRequest.from_data({"run": run[:8], "reason": "fine"}))
    [exited, approval] = _last(sam, run)[1]["_lineage"]["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert (approval["actor"]["id"], approval["role"], approval["holder"]) == (
        "sam@example.com",
        "qa",
        True,
    )


def test_rejecting_a_cue_for_a_role_nobody_holds_is_refused_saying_so(repo: Repo) -> None:
    made, run = _waiting(repo, ["qa"], people=False)
    error = _refused(made, gate.reject, m.RejectRequest.from_data({"run": run[:8]}))
    assert (error.code, error.details["holders"]) == ("gate.not-held", [])
    assert "(nobody holds qa)" in error.problem


def test_rejecting_anyway_records_the_role_not_held(repo: Repo) -> None:
    made, run = _waiting(repo, ["qa"])
    request = m.RejectRequest.from_data({"run": run[:8], "reason": "wrong", "override": True})
    settle(made, gate.reject, request)
    topic, rejected = _last(made, run)
    assert topic == "Run.ChangesRejected"
    assert (rejected["role"], rejected["holder"]) == ("qa", False)
    assert rejected["_lineage"]["actor"]["id"] == "ada@example.com"


def test_with_no_people_a_director_cue_is_approved_as_its_holder(repo: Repo) -> None:
    made, run = _waiting(repo, ["director"], people=False)
    settle(made, gate.approve, m.ApproveRequest.from_data({"run": run[:8], "reason": "fine"}))
    [exited, approval] = _last(made, run)[1]["_lineage"]["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert approval["holder"] is True


def test_an_agent_answering_a_cue_with_override_is_refused_as_not_a_holder(repo: Repo) -> None:
    _, run = _waiting(repo, ["qa"])
    agent = Harness(repo, env=AGENT)
    request = m.RejectRequest.from_data({"run": run[:8], "override": True})
    assert _refused(agent, gate.reject, request).code == "gate.not-a-holder"


def _waiting_at_the_first_of_two(repo: Repo) -> tuple[Harness, str]:
    """A flow of writer, waiting at its gate for qa, then reviewer."""
    made = Harness(repo, env=ADA)
    _people(repo)
    actor(made, "writer", INIT, write("src/a.txt", "two\n"), OK, approvers=["qa"])
    actor(made, "reviewer", INIT, write("src/b.txt", "two\n"), OK)
    flow(made, "review", [{"actor": "writer"}, {"actor": "reviewer"}])
    waiting = run_flow(made, "review")
    return made, waiting.run_id


def test_a_step_before_a_flows_last_isnt_let_go_on_by_someone_who_doesnt_hold_its_role(
    repo: Repo,
) -> None:
    made, run = _waiting_at_the_first_of_two(repo)
    error = _refused(made, carry_on.approve, m.ApproveRequest.from_data({"run": run[:8]}))
    assert error.code == "gate.not-held"
    assert _last(made, run)[0] == "Run.CueRaised"


def test_letting_a_step_go_on_anyway_records_the_approval_not_held(repo: Repo) -> None:
    made, run = _waiting_at_the_first_of_two(repo)
    request = m.ApproveRequest.from_data({"run": run[:8], "reason": "fine", "override": True})
    settle(made, carry_on.approve, request)
    approved = [state for topic, state in events(made, run) if topic == "Run.ChangesApproved"]
    [approval] = approved[0]["_lineage"]["approvals"]
    assert (approval["role"], approval["holder"]) == ("qa", False)
