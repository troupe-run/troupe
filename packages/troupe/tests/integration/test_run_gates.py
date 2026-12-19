"""A worktree run's gate, and approving or rejecting its cue, in process against a real git theatre
(spec: gates, runs, run-workspaces, lineage; manual-gates design D1 to D8)."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from gitrepo import Repo
from run_workspaces_shared import Recording, configured, write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from troupe.core import gates
from troupe.core.client import messages as m
from troupe.core.runs import gate
from troupe.core.runs.changes import accept
from troupe.core.runs.queries import status
from troupe.core.workspaces import worktree_path

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
CHILD = TESTS_ROOT / "settle_child.py"
EVERYWHERE = {"write": ["**"]}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def gated(
    made: Harness, *steps: dict[str, Any], approvers: list[str] | None = None
) -> m.RunSummary:
    """A worktree run that may write anything, with ``approvers`` (the default when None)."""
    fields: dict[str, Any] = {"effects": EVERYWHERE}
    if approvers is not None:
        fields["approvers"] = approvers
        if "qa" in approvers:
            fields["roles"] = QA
    asked = configured(made, INIT, *steps, **fields)
    return made.perform(asked).run


def changing(made: Harness, approvers: list[str] | None = None) -> m.RunSummary:
    return gated(made, write("src/a.txt", "two\n"), OK, approvers=approvers)


QA = {"qa": {"description": "Checks behaviour before release"}}


def history(made: Harness, run_id: str) -> list[tuple[str, dict[str, Any]]]:
    store = made.backends().event_store(made.session())
    return [
        (event.topic.split(":")[1], {**json.loads(event.state), "_lineage": event.lineage})
        for event in store.history(UUID(run_id))
    ]


def call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def approve(made: Harness, run: str, **fields: Any) -> m.AcceptResult:  # noqa: ANN401
    result = call(made, gate.approve, m.ApproveRequest.from_data({"run": run, **fields}))
    assert isinstance(result, m.AcceptResult)
    return result


def reject(made: Harness, run: str, **fields: Any) -> m.DiscardResult:  # noqa: ANN401
    result = call(made, gate.reject, m.RejectRequest.from_data({"run": run, **fields}))
    assert isinstance(result, m.DiscardResult)
    return result


def conflicting(repo: Repo, approvers: list[str] | None = None) -> tuple[Recording, m.RunSummary]:
    """A run that changes src/a.txt while the person edits it too, so its diff won't apply."""
    made = Recording(repo)
    made.on_running = lambda: (repo.path / "src" / "a.txt").write_bytes(b"mine\n")
    return made, changing(made, approvers)


def summary(made: Harness, run_id: str) -> m.RunSummary:
    result = call(made, status, m.StatusRequest(run=run_id))
    assert isinstance(result, m.StatusResult)
    [run] = result.runs
    return run


# Requirement: A worktree run's start records its approvers and where they came from
# Requirement: A worktree run that succeeds with changes passes a gate
# Requirement: troupe approves clean changes by itself
# Requirement: Status lists every open cue


def test_with_the_default_approvers_troupe_keeps_clean_changes_and_raises_no_cue(
    repo: Repo,
) -> None:
    made = Harness(repo)
    run = changing(made)
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    assert not worktree_path(repo.path, run.run_id).exists()
    assert run.changes is not None
    assert run.changes.state == "accepted"
    topics = [topic for topic, _ in history(made, run.run_id)]
    assert "Run.CueRaised" not in topics
    assert "Run.GatePassed" not in topics
    [(_, accepted)] = [(t, e) for t, e in history(made, run.run_id) if t == "Run.ChangesAccepted"]
    lineage = accepted["_lineage"]
    troupe = {"kind": "system", "id": gates.troupe_actor().id}
    assert lineage["actor"] == troupe
    assert lineage["via"] == "cli"
    assert "stage" not in lineage
    [approval] = lineage["approvals"]
    assert approval["actor"] == troupe
    assert approval["role"] == "troupe"
    [(_, started)] = [(t, e) for t, e in history(made, run.run_id) if t == "Run.Started"]
    assert lineage["change"] == started["_lineage"]["change"]
    # An actor that sets no approvers: troupe then director, recorded with where they came from.
    default = {"value": ["troupe", "director"], "source": "default"}
    assert started["approvers"] == default
    assert run.approvers is not None
    assert run.approvers.to_data() == default
    # The kept run's summary shows troupe's approval, and status lists no cue.
    assert run.gate is not None
    [step] = run.gate
    assert isinstance(step, m.ApprovedStep)
    assert step.role == "troupe"
    assert step.actor.kind == "system"
    assert call(made, status, m.StatusRequest()).cues == []


# Requirement: A pass is recorded with its reason
# Requirement: Reaching a role other than troupe raises a cue


def test_a_conflict_passes_to_director_and_raises_a_cue_changing_nothing(repo: Repo) -> None:
    made, run = conflicting(repo)
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "mine\n"
    assert worktree_path(repo.path, run.run_id).exists()
    recorded = history(made, run.run_id)
    [(_, passed)] = [(t, e) for t, e in recorded if t == "Run.GatePassed"]
    assert (passed["approver"], passed["to"], passed["reason"], passed["files"]) == (
        "troupe",
        "director",
        "conflict",
        ["src/a.txt"],
    )
    [(_, cue)] = [(t, e) for t, e in recorded if t == "Run.CueRaised"]
    assert cue["role"] == "director"
    assert run.changes is not None
    assert cue["brief"] == {
        "actor": "tester",
        "outcome": "succeeded",
        "diff": run.changes.diff,
        "added": 0,
        "modified": 1,
        "deleted": 0,
        "after": {"approver": "troupe", "reason": "conflict", "files": ["src/a.txt"]},
    }
    assert cue["_lineage"]["actor"]["kind"] == "system"
    assert run.changes.state == "waiting"
    assert run.changes.cue is not None
    assert run.changes.cue.role == "director"
    assert [step.TYPE for step in run.gate or []] == ["passed", "cue"]


def test_an_actors_person_first_gets_a_cue_recorded_in_one_batch_with_the_runs_end(
    repo: Repo,
) -> None:
    # Spec: gates, "A cue first in the list": recorded with the end, so a perform that stops after
    # the end can't leave the run unasked. One batch: the end and the cue reach the store together.
    batches: list[list[str]] = []
    made = Harness(repo)

    def wrap(store: Any) -> Any:  # noqa: ANN401
        original = store.record_with_lineages

        def record(events: Any, lineages: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            batches.append([type(e).__qualname__ for e in events])
            return original(events, lineages, **kwargs)

        store.record_with_lineages = record
        return store

    made.store_wrapper = wrap
    run = changing(made, approvers=["director"])
    assert ["Run.Ended", "Run.CueRaised"] in batches
    actor = {"value": ["director"], "source": "actor"}
    assert history(made, run.run_id)[0][1]["approvers"] == actor
    assert run.approvers is not None
    assert run.approvers.to_data() == actor
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    store = made.backends().event_store(made.session())
    events = store.history(UUID(run.run_id))
    topics = [e.topic.split(":")[1] for e in events]
    assert topics[-2:] == ["Run.Ended", "Run.CueRaised"]
    assert "Run.GatePassed" not in topics
    cue = json.loads(events[-1].state)
    assert "after" not in cue["brief"]
    assert run.changes is not None
    assert run.changes.state == "waiting"


# Requirement: Reaching a role other than troupe raises a cue (gates-to-roles design D4)


def test_a_conflict_passes_to_a_declared_role_and_raises_its_cue(repo: Repo) -> None:
    made, run = conflicting(repo, approvers=["troupe", "qa"])
    recorded = history(made, run.run_id)
    [(_, passed)] = [(t, e) for t, e in recorded if t == "Run.GatePassed"]
    assert (passed["approver"], passed["to"], passed["files"]) == ("troupe", "qa", ["src/a.txt"])
    [(_, cue)] = [(t, e) for t, e in recorded if t == "Run.CueRaised"]
    assert cue["role"] == "qa"
    assert cue["brief"]["after"]["approver"] == "troupe"
    assert run.changes is not None
    assert run.changes.state == "waiting"
    assert run.changes.cue is not None
    assert run.changes.cue.role == "qa"
    [listed] = call(made, status, m.StatusRequest()).cues
    assert (listed.run, listed.role) == (run.run_id, "qa")


def test_a_declared_role_first_gets_its_cue_with_the_runs_end_and_troupe_tries_nothing(
    repo: Repo,
) -> None:
    # Nobody holds qa: roles are advisory, so the cue is raised all the same.
    made = Harness(repo)
    run = changing(made, approvers=["qa"])
    topics = [topic for topic, _ in history(made, run.run_id)]
    assert topics[-2:] == ["Run.Ended", "Run.CueRaised"]
    assert "Run.GatePassed" not in topics
    assert history(made, run.run_id)[-1][1]["role"] == "qa"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"


def test_clean_work_with_a_declared_role_after_troupe_is_kept_by_troupe(repo: Repo) -> None:
    made = Harness(repo)
    run = changing(made, approvers=["troupe", "qa"])
    assert run.changes is not None
    assert run.changes.state == "accepted"
    assert "Run.CueRaised" not in [topic for topic, _ in history(made, run.run_id)]


def test_a_perform_that_stops_before_troupes_step_leaves_the_run_pending_for_accept(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Design D3's remaining window: only a list that starts with troupe has it.
    def stopped(*_: Any) -> None:  # noqa: ANN401
        raise KeyboardInterrupt

    monkeypatch.setattr(gate, "troupes_step", stopped)
    made = Harness(repo)
    with pytest.raises(KeyboardInterrupt):
        changing(made)
    [run_id] = [p.name for p in (repo.path / ".troupe" / "local" / "worktrees").iterdir()]
    assert summary(made, run_id).changes.state == "pending"  # type: ignore[union-attr]
    call(made, accept, m.AcceptRequest(run=run_id))
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"


# Requirement: Approving a cue keeps the work


def test_approving_after_fixing_a_conflict_keeps_the_work_with_the_persons_approval(
    repo: Repo,
) -> None:
    made, run = conflicting(repo)
    # Bytes, as committed: write_text writes CRLF on Windows, which wouldn't undo the conflict.
    (repo.path / "src" / "a.txt").write_bytes(b"one\n")
    result = approve(made, run.run_id[:8], reason="fine")
    assert result.files == ["src/a.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    assert not worktree_path(repo.path, run.run_id).exists()
    [*_, (topic, accepted)] = history(made, run.run_id)
    assert topic == "Run.ChangesAccepted"
    lineage = accepted["_lineage"]
    assert lineage["actor"] == {"kind": "human", "id": "ada@example.com", "source": "env"}
    assert lineage["reason"] == "fine"
    [approval] = lineage["approvals"]
    assert (approval["actor"], approval["role"]) == (lineage["actor"], "director")
    after = summary(made, run.run_id)
    assert after.changes is not None
    assert after.changes.state == "accepted"
    assert [step.TYPE for step in after.gate or []] == ["passed", "cue", "approved"]


# Requirement: For now, any person can answer for director


def test_a_person_config_doesnt_list_as_holding_director_may_still_approve(repo: Repo) -> None:
    # Spec: gates, "A person config doesn't list as holding director": roles are advisory, and
    # troupe doesn't yet check who answers, so ada approves though only sam holds director.
    made = Harness(repo)
    sam = {"emails": ["sam@example.com"], "roles": ["director"]}
    asked = configured(
        made,
        INIT,
        write("src/a.txt", "two\n"),
        OK,
        effects=EVERYWHERE,
        approvers=["director"],
        people={"sam": sam},
    )
    assert (repo.path / ".troupe" / "people" / "sam.yaml").is_file()
    run = made.perform(asked).run
    approve(made, run.run_id, reason="fine")
    [*_, (topic, accepted)] = history(made, run.run_id)
    assert topic == "Run.ChangesAccepted"
    [approval] = accepted["_lineage"]["approvals"]
    assert approval["actor"]["id"] == "ada@example.com"
    assert approval["role"] == "director"


# Requirement: Rejecting a cue removes the worktree


def test_rejecting_removes_the_worktree_and_records_who_why_and_the_role(repo: Repo) -> None:
    made = Harness(repo)
    run = changing(made, approvers=["director"])
    result = reject(made, run.run_id, reason="wrong file")
    assert result.worktree == f".troupe/local/worktrees/{run.run_id}"
    assert not worktree_path(repo.path, run.run_id).exists()
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    [*_, (topic, rejected)] = history(made, run.run_id)
    assert topic == "Run.ChangesRejected"
    assert rejected["role"] == "director"
    assert rejected["_lineage"]["actor"]["id"] == "ada@example.com"
    assert rejected["_lineage"]["reason"] == "wrong file"
    assert rejected["_lineage"]["approvals"] == []
    after = summary(made, run.run_id)
    assert after.changes is not None
    assert after.changes.state == "rejected"
    assert after.changes.worktree is None


# Requirement: A cue is answered once
# Requirement: A run settled at a gate can't be settled again


def test_two_approves_at_once_keep_the_work_once_and_refuse_the_other(repo: Repo) -> None:
    made = Harness(repo)
    run = changing(made, approvers=["director"])
    env = json.dumps({**repo.env, **ADA, **ALLOW})
    children = [
        subprocess.Popen(
            [sys.executable, str(CHILD), str(repo.path), env, "approve", run.run_id],
            stdout=subprocess.PIPE,
            env={**repo.env, **ADA, **ALLOW},
        )
        for _ in range(2)
    ]
    outputs = sorted(child.communicate(timeout=120)[0].decode().strip() for child in children)
    assert outputs == ["OK", "run.changes-settled"]
    topics = [topic for topic, _ in history(made, run.run_id)]
    assert topics.count("Run.ChangesAccepted") == 1
