"""A flow that waits or stops, in process against a real git theatre: approve carries a waiting flow
on with config as at its start, reject ends it, and a stopped flow is settled whole through its
performance (spec: flows, performances; actor-sequences design D7, D8).

The refusals and reads around them, where git does nothing, are in unit/test_flows_settle_unit.py
at the store layer, and in unit/test_flow_decider_unit.py (#587's test layers). What stays here is
one test per command and each perform or approve failure that leaves work behind."""

import asyncio
import contextlib
import importlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from event_service_shared import recorded_lines
from flowtesting import (
    FAIL,
    actor,
    direction_of,
    events,
    flow,
    run_flow,
    runs_of,
    settle,
    three_steps,
)
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed, record_settling
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal
from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.core.runs import carry_on, changes, gate, queries
from troupe.core.workspaces import worktree_path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# Requirement: Approving a waiting flow carries it on


def _waiting_at_writer(made: Harness) -> m.RunSummary:
    three_steps(made)
    # A step's gate tries its actor's approvers (flow-steps-map: no step approvers).
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK, approvers=["director"])
    made.repo.commit_all("config")
    waiting = run_flow(made, "review", "Add the feature.")
    assert waiting.changes is not None
    assert waiting.changes.state == "waiting"
    return waiting


def approve_flow(made: Harness, run: str, **fields: Any) -> m.ApproveResult:  # noqa: ANN401
    request = m.ApproveRequest.from_data({"run": run, **fields})
    return asyncio.run(
        carry_on.approve(request, made.session(), made.send, backends=made.backends())
    )


def test_approving_a_waiting_step_carries_the_flow_on_as_configured_at_its_start_to_its_landing(
    repo: Repo,
) -> None:
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    # While it waits, the reviewer is changed to fail: the flow still runs it as it was.
    actor(made, "reviewer", INIT, FAIL)
    made.repo.commit_all("config")
    # Named by its performance, as `troupe approve <performance>` does: its waiting step.
    result = approve_flow(made, waiting.performance_id[:8], reason="looks right")
    assert result.files == ["src/a.txt"]
    assert result.carried_on is not None
    last = result.carried_on.run
    assert last is not None
    assert (last.step, last.seq) == ("tester", 3)
    assert last.changes is not None
    assert last.changes.state == "accepted"
    assert last.outcome == "succeeded"
    for name in ("a", "b", "c"):
        assert (repo.path / "src" / f"{name}.txt").exists()
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "from the reviewer\n"
    history = events(made, waiting.run_id)
    topic, approved = history[-1]
    assert topic == "Run.ChangesApproved"
    assert approved["role"] == "director"
    [approval] = approved["_lineage"]["approvals"]
    assert approval["actor"]["id"] == "ada@example.com"
    assert approved["_lineage"]["reason"] == "looks right"
    *_, (ended, end) = events(made, waiting.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "completed"
    # The steps it ran were told the flow's direction and what came before.
    _, second, _ = runs_of(made, waiting.performance_id)
    told = direction_of(made, second)
    assert told.startswith("Add the feature.\n\nReview what the writer changed.")
    assert "Step writer: succeeded." in told


def test_a_rehearsed_approve_checks_the_remaining_steps_and_changes_nothing(repo: Repo) -> None:
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    before = [line["topic"] for line in recorded_lines(repo.path)]
    result = approve_flow(made, waiting.run_id, rehearse=True)
    assert result.rehearsed
    assert result.carried_on is not None
    rehearsal = result.carried_on.rehearsal
    assert rehearsal is not None
    assert rehearsal.steps is not None
    assert [step.actor for step in rehearsal.steps] == ["reviewer", "tester"]
    assert [line["topic"] for line in recorded_lines(repo.path)] == before
    assert len(runs_of(made, waiting.performance_id)) == 1


def test_approving_the_last_step_keeps_the_work_as_it_always_has(repo: Repo) -> None:
    made = Harness(repo)
    three_steps(made)
    actor(
        made,
        "reviewer",
        INIT,
        write("src/b.txt", "from the reviewer\n"),
        OK,
        approvers=["director"],
    )
    flow(made, "review", [{"actor": "writer"}, {"actor": "reviewer"}])
    waiting = run_flow(made, "review")
    assert (waiting.step, waiting.seq) == ("reviewer", 2)
    result = approve_flow(made, waiting.run_id)
    assert result.carried_on is None
    assert sorted(result.files) == ["src/a.txt", "src/b.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"


# Requirement: Rejecting a waiting flow ends it


def test_rejecting_a_waiting_middle_step_removes_every_worktree_and_ends_it_rejected(
    repo: Repo,
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    three_steps(made)
    actor(
        made,
        "reviewer",
        INIT,
        write("src/b.txt", "from the reviewer\n"),
        OK,
        approvers=["director"],
    )
    flow(made, "review", [{"actor": "writer"}, {"actor": "reviewer"}, {"actor": "tester"}])
    waiting = run_flow(made, "review")
    assert (waiting.step, waiting.seq) == ("reviewer", 2)
    request = m.RejectRequest.from_data({"run": waiting.run_id, "reason": "wrong approach"})
    asyncio.run(gate.reject(request, made.session(), made.send, backends=made.backends()))
    runs = runs_of(made, waiting.performance_id)
    assert len(runs) == 2  # the third step never ran
    for run_id in runs:
        assert not worktree_path(repo.path, run_id).exists()
    assert (repo.path / "src" / "a.txt").read_bytes() == before
    assert not (repo.path / "src" / "c.txt").exists()
    *_, (ended, end) = events(made, waiting.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "rejected"


# Requirement: A stopped flow is settled whole


def _failed_at_step_two(made: Harness) -> m.RunSummary:
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, write("src/b.txt", "half done\n"), FAIL)
    actor(made, "tester", INIT, OK)
    flow(made, "broken", [{"actor": "writer"}, {"actor": "breaker"}, {"actor": "tester"}])
    stopped = run_flow(made, "broken")
    assert (stopped.step, stopped.seq) == ("breaker", 2)
    assert stopped.outcome == "failed"
    return stopped


_settle = settle


def test_accepting_a_stopped_flows_performance_keeps_its_work_so_far(repo: Repo) -> None:
    made = Harness(repo)
    stopped = _failed_at_step_two(made)
    request = m.AcceptRequest.from_data({"run": stopped.performance_id[:8]})
    result = _settle(made, changes.accept, request)
    assert result.run == stopped.run_id  # recorded on its last run
    assert sorted(result.files) == ["src/a.txt", "src/b.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "half done\n"
    assert not worktree_path(repo.path, stopped.run_id).exists()


def test_discarding_a_stopped_flows_performance_removes_its_worktree(repo: Repo) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    stopped = _failed_at_step_two(made)
    request = m.DiscardRequest.from_data({"run": stopped.performance_id})
    result = _settle(made, changes.discard, request)
    assert result.run == stopped.run_id
    assert not worktree_path(repo.path, stopped.run_id).exists()
    assert (repo.path / "src" / "a.txt").read_bytes() == before


class _CancelAtStep(Harness):
    """Asks to cancel when the run started ``at`` in order starts, as Ctrl-C would."""

    at = 2

    def send(self, update: Any) -> None:  # noqa: ANN401
        super().send(update)
        data = update.to_data()
        if data.get("kind") == "started" and data["seq"] == self.at:
            self.cancel.request()


def test_ctrl_c_mid_flow_cancels_the_step_and_ends_the_performance_cancelled(
    repo: Repo,
) -> None:
    made = _CancelAtStep(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "waiter", INIT, {"hang": True})
    actor(made, "tester", INIT, OK)
    flow(made, "slow", [{"actor": "writer"}, {"actor": "waiter"}, {"actor": "tester"}])
    stopped = run_flow(made, "slow")
    assert (stopped.step, stopped.seq) == ("waiter", 2)
    assert stopped.outcome == "cancelled"
    assert len(runs_of(made, stopped.performance_id)) == 2
    *_, (ended, end) = events(made, stopped.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "cancelled"
    # Its work so far waits, settled whole through the performance.
    request = m.AcceptRequest.from_data({"run": stopped.performance_id})
    result = _settle(made, changes.accept, request)
    assert result.files == ["src/a.txt"]


def test_a_flow_stopped_at_its_first_step_keeps_that_steps_work_through_its_performance(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "breaker", INIT, write("src/b.txt", "half done\n"), FAIL)
    actor(made, "tester", INIT, OK)
    flow(made, "early", [{"actor": "breaker"}, {"actor": "tester"}])
    stopped = run_flow(made, "early")
    assert (stopped.step, stopped.seq) == ("breaker", 1)
    # Naming its run is refused: unit/test_flows_settle_unit.py, at the store layer.
    request = m.AcceptRequest.from_data({"run": stopped.performance_id})
    result = _settle(made, changes.accept, request)
    assert result.files == ["src/b.txt"]


# Requirement: A stopped flow stops whole, when a step can't start


def _failing_vcs(name: str, after: int = 0) -> Any:  # noqa: ANN401
    """A store wrapper whose VCS fails ``name`` after ``after`` calls succeed."""

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs
        calls = {"n": 0}

        def failing(*args: Any) -> Any:  # noqa: ANN401
            calls["n"] += 1
            if calls["n"] > after:
                raise TroupeError(
                    "vcs.failed",
                    problem=f"git failed in {name}",
                    fix="f",
                    details={"command": f"git {name}", "exitStatus": 128},
                )
            return getattr(inner, name)(*args)

        class _Vcs:
            def __getattr__(self, attribute: str) -> Any:  # noqa: ANN401
                return failing if attribute == name else getattr(inner, attribute)

        store.vcs = _Vcs()
        return store

    return wrap


# Each failing method once and each command once: which run holds the work and what's discarded
# with it are the decider's (test_flow_decider_unit.py), the same whichever fails (#587).
@pytest.mark.parametrize(
    ("command", "failing"), [("accept", "add_worktree"), ("discard", "apply_in_worktree")]
)
def test_a_step_that_cant_be_built_leaves_the_work_so_far_to_settle_whole(
    repo: Repo, failing: str, command: str
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    # add_worktree: the first step's succeeds and the second's fails; apply_in_worktree is only
    # called for the second.
    made = Harness(
        repo, store_wrapper=_failing_vcs(failing, after=1 if failing == "add_worktree" else 0)
    )
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "stuck", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(TroupeError) as caught:
        run_flow(made, "stuck")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    # What settles it is named once, from the decider (#591).
    short = performance[:8]
    assert caught.value.fix.count(f"troupe accept {short}") == 1
    assert caught.value.fix.count(f"troupe discard {short}") == 1
    first, second = runs_of(made, performance)
    *_, (ended, end) = events(made, performance)
    assert (ended, end["outcome"]) == ("Performance.Ended", "failed")
    assert worktree_path(repo.path, first).exists()  # it holds the work so far
    good = Harness(repo)
    if command == "accept":
        result = _settle(good, changes.accept, m.AcceptRequest.from_data({"run": performance}))
        assert result.run == first
        assert result.files == ["src/a.txt"]
        assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    else:
        result = _settle(good, changes.discard, m.DiscardRequest.from_data({"run": performance}))
        assert result.run == first
        assert (repo.path / "src" / "a.txt").read_bytes() == before
    for run_id in (first, second):
        assert not worktree_path(repo.path, run_id).exists()
    settled = [t for t, _ in events(good, first)][-1]
    assert settled == ("Run.ChangesAccepted" if command == "accept" else "Run.ChangesDiscarded")
    assert [t for t, _ in events(good, second)][-1] == "Run.ChangesDiscarded"


# accept only: a discard of a flow gone on is the matrix's (its end-to-end "gone on" state), and
# the outcome each command ends it with is the decider's (#587).
def test_a_carried_on_flow_that_fails_before_its_next_step_starts_is_accepted_whole(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    perform_module = importlib.import_module("troupe.core.runs.perform")

    def broken(*args: Any) -> Any:  # noqa: ANN401
        raise TroupeError(
            "vcs.failed", problem="git failed", fix="f", details={"command": "git", "exitStatus": 1}
        )

    monkeypatch.setattr(perform_module, "plan_worktree", broken)
    with pytest.raises(TroupeError):
        approve_flow(made, waiting.run_id)
    monkeypatch.undo()
    assert [t for t, _ in events(made, waiting.run_id)][-1] == "Run.ChangesApproved"
    assert runs_of(made, waiting.performance_id) == [waiting.run_id]
    result = _settle(
        made, changes.accept, m.AcceptRequest.from_data({"run": waiting.performance_id})
    )
    assert result.files == ["src/a.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"
    assert not worktree_path(repo.path, waiting.run_id).exists()
    *_, (ended, end) = events(made, waiting.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_a_step_whose_snapshot_fails_after_the_earlier_worktree_is_gone_leaves_work_to_settle(
    repo: Repo, command: str
) -> None:
    # The writer's run reads the shared state before and after (calls 1 and 2); the tester's
    # snapshot, after its worktree was built on the writer's work and the writer's removed, is
    # call 3 (#553 deep review F4; push 9's review, snapshot failing at step 2).
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo, store_wrapper=_failing_vcs("shared_state", after=2))
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "stuck", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(TroupeError) as caught:
        run_flow(made, "stuck")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    # What settles it is named once, from the decider (#591).
    short = performance[:8]
    assert caught.value.fix.count(f"troupe accept {short}") == 1
    assert caught.value.fix.count(f"troupe discard {short}") == 1
    first, second = runs_of(made, performance)
    assert not worktree_path(repo.path, first).exists()  # removed once the tester's was built
    good = Harness(repo)
    if command == "accept":
        result = _settle(good, changes.accept, m.AcceptRequest.from_data({"run": performance}))
        assert result.run == first
        assert result.files == ["src/a.txt"]
        assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    else:
        result = _settle(good, changes.discard, m.DiscardRequest.from_data({"run": performance}))
        assert result.run == first
        assert (repo.path / "src" / "a.txt").read_bytes() == before
    for run_id in (first, second):
        assert not worktree_path(repo.path, run_id).exists()
    assert [t for t, _ in events(good, second)][-1] == "Run.ChangesDiscarded"


class _Killed(BaseException):
    """Stands in for perform dying: no end is recorded."""


def _killed_making_step_two(made_repo: Repo) -> tuple[Harness, str]:
    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs
        calls = {"n": 0}

        def add_worktree(*args: Any) -> Any:  # noqa: ANN401
            calls["n"] += 1
            if calls["n"] > 1:
                raise _Killed()
            return inner.add_worktree(*args)

        class _Vcs:
            def __getattr__(self, attribute: str) -> Any:  # noqa: ANN401
                return add_worktree if attribute == "add_worktree" else getattr(inner, attribute)

        store.vcs = _Vcs()
        return store

    made = Harness(made_repo, store_wrapper=wrap)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "stuck", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(_Killed):
        run_flow(made, "stuck")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    return made, performance


def test_a_flow_whose_perform_died_making_step_two_is_discarded_whole_in_one_batch(
    repo: Repo,
) -> None:
    # Discard only: accepting what step 1 holds is the can't-be-built test's, and walking past
    # an interrupted step is the decider's (#587).
    before = (repo.path / "src" / "a.txt").read_bytes()
    made, performance = _killed_making_step_two(repo)
    first, second = runs_of(made, performance)
    assert worktree_path(repo.path, first).exists()
    good = Harness(repo)
    _settle(good, changes.discard, m.DiscardRequest.from_data({"run": performance}))
    assert (repo.path / "src" / "a.txt").read_bytes() == before
    # Every worktree the flow made is gone, and every run is settled (#553 deep review F5).
    for run_id in (first, second):
        assert not worktree_path(repo.path, run_id).exists()
    assert [t for t, _ in events(good, second)][-1] == "Run.ChangesDiscarded"
    *_, (ended, end) = events(good, performance)
    assert (ended, end["outcome"]) == ("Performance.Ended", "rejected")
    # The later run's discard, step 1's settle and the end: one batch, one change (#553 deep
    # review, nit).
    lines = {line["id"]: line for line in recorded_lines(repo.path)}
    store = made.backends().event_store(made.session())

    def last_line(stream: str) -> dict[str, Any]:
        return lines[store.history(UUID(stream))[-1].id]

    settled, later, ended_line = last_line(first), last_line(second), last_line(performance)
    assert later["topic"].endswith("Run.ChangesDiscarded")
    assert ended_line["topic"].endswith("Performance.Ended")
    assert settled["batch"]["id"] == later["batch"]["id"] == ended_line["batch"]["id"]
    changes_of = [line["state"]["lineage"]["change"] for line in (settled, later, ended_line)]
    assert len(set(changes_of)) == 1


# Requirement: Ctrl-C during approve exits as perform does (#553 deep review pass 2, P2-2)


def test_ctrl_c_in_approve_after_the_approval_cancels_before_the_next_step(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    original = carry_on._steps_so_far

    def pressed(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        made.cancel.request()  # just after the approval is recorded
        return original(*args, **kwargs)

    monkeypatch.setattr(carry_on, "_steps_so_far", pressed)
    made.cancel = CancelSignal()  # the perform's is bound to its own loop, closed since
    result = approve_flow(made, waiting.run_id)
    assert result.carried_on is not None
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == waiting.run_id
    assert result.carried_on.performance is not None
    assert result.carried_on.performance.outcome == "cancelled"
    assert runs_of(made, waiting.performance_id) == [waiting.run_id]
    assert [t for t, _ in events(made, waiting.run_id)][-1] == "Run.ChangesApproved"


def test_ctrl_c_in_approve_before_the_approval_records_nothing(repo: Repo) -> None:
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    before = [t for t, _ in events(made, waiting.run_id)]
    made.cancel = CancelSignal()  # the perform's is bound to its own loop, closed since
    made.cancel.request()
    result = approve_flow(made, waiting.run_id)
    assert [t for t, _ in events(made, waiting.run_id)] == before
    assert result.carried_on is not None
    assert result.carried_on.run is not None
    assert result.carried_on.run.changes is not None
    assert result.carried_on.run.changes.state == "waiting"


# Requirement: A flow's last step that changed nothing itself still holds its work (#553 deep
# review pass 3, P3-1; GitHub's review of ff8babdc)


def _noop_last(made: Harness, approvers: list[str] | None) -> m.RunSummary:
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "checker", INIT, OK, **({} if approvers is None else {"approvers": approvers}))
    flow(made, "review", [{"actor": "writer"}, {"actor": "checker"}])
    return run_flow(made, "review")


def test_approving_a_flow_waiting_at_a_no_change_last_step_keeps_the_work_so_far(
    repo: Repo,
) -> None:
    # Accept and discard of it are refused, pointing to its gate: unit/test_flows_settle_unit.py.
    made = Harness(repo)
    waiting = _noop_last(made, ["director"])
    assert worktree_path(repo.path, waiting.run_id).exists()
    result = approve_flow(made, waiting.run_id)
    assert result.carried_on is None
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"


# Requirement: a flow that stopped in this clone is settled here, whatever failed when (#553
# deep review pass 6)


def test_a_flow_whose_middle_end_was_recorded_before_a_failure_is_settled_here(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A notice raised while step 1's changes are captured can't be recorded (a full disk): its
    # end and troupe's approval are recorded, then perform fails with run.recording-failed. The
    # flow stopped in this clone, so it reads as interrupted here and can be settled (P6-1).
    perform_module = importlib.import_module("troupe.core.runs.perform")
    recording = importlib.import_module("troupe.core.runs.recording")
    real_changes = perform_module._changes
    real_note = recording._Recorder._note
    calls = {"n": 0}

    def changes_with_notice(*args: Any) -> Any:  # noqa: ANN401
        calls["n"] += 1
        if calls["n"] == 1:
            args[-1](Notice("run.silent", problem="p", fix="f", details={"seconds": 1}))
        return real_changes(*args)

    def failing_note(self: Any, notice: dict[str, Any]) -> None:  # noqa: ANN401
        if calls["n"] == 1 and notice.get("problem") == "p":
            raise OSError(28, "No space left on device")
        real_note(self, notice)

    monkeypatch.setattr(perform_module, "_changes", changes_with_notice)
    monkeypatch.setattr(recording._Recorder, "_note", failing_note)
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(TroupeError):
        run_flow(made, "f")
    monkeypatch.undo()
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    [first] = runs_of(made, performance)
    assert [t for t, _ in events(made, first)][-1] == "Run.ChangesApproved"
    good = Harness(repo)
    store = good.backends().event_store(good.session())
    assert queries.summarise_performance(store, performance, repo.path).state == "interrupted"
    result = _settle(good, changes.accept, m.AcceptRequest.from_data({"run": performance}))
    assert result.files == ["src/a.txt"]


def test_an_approval_that_failed_to_record_then_one_pulled_from_elsewhere_reads_as_elsewhere(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # approve here failed to record its approval; another clone's approval of the same step
    # was pulled since. That clone is carrying the flow on (P6-1's carry-on rule).
    made = Harness(repo)
    waiting = _waiting_at_writer(made)

    def failing(*args: Any) -> None:  # noqa: ANN401
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(carry_on, "_let_go_on", failing)
    with pytest.raises(OSError, match="No space"):
        approve_flow(made, waiting.run_id)
    monkeypatch.undo()
    store = made.backends().event_store(made.session())
    record_settling(
        store,
        waiting.run_id,
        "from the other clone",
        lambda run: run.approve_changes("director"),
        performance=waiting.performance_id,
        approved_as="director",
    )
    summary = queries.summarise_performance(store, waiting.performance_id, repo.path)
    assert summary.state == "unfinished-elsewhere"


def test_a_late_second_approve_leaves_this_clones_go_on_intact(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A second approve read the step as waiting before the first recorded its approval, then
    # got the claim after the first stopped before step 2 started. It's refused as settled, and
    # must not have touched went-on: the flow stopped in this clone, so it stays settleable here
    # (#553 deep review pass 7, P7-1).
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    store = made.backends().event_store(made.session())
    stale = changes.view_of(store, waiting.run_id)
    perform_module = importlib.import_module("troupe.core.runs.perform")

    def broken(*args: Any) -> Any:  # noqa: ANN401
        raise TroupeError(
            "vcs.failed", problem="git failed", fix="f", details={"command": "git", "exitStatus": 1}
        )

    monkeypatch.setattr(perform_module, "plan_worktree", broken)
    with pytest.raises(TroupeError):
        approve_flow(made, waiting.run_id)
    monkeypatch.undo()
    assert queries.summarise_performance(store, waiting.performance_id, repo.path).state == (
        "interrupted"
    )
    real_view_of = changes.view_of  # what carry_on imports
    calls = {"n": 0}

    def view_of(store_: Any, ref: str) -> Any:  # noqa: ANN401
        calls["n"] += 1
        return stale if calls["n"] == 1 else real_view_of(store_, ref)

    monkeypatch.setattr(carry_on, "view_of", view_of)
    with pytest.raises(TroupeError) as second:
        approve_flow(made, waiting.run_id)
    monkeypatch.undo()
    assert second.value.code == "run.changes-settled"
    assert queries.summarise_performance(store, waiting.performance_id, repo.path).state == (
        "interrupted"
    )
    result = _settle(
        made, changes.accept, m.AcceptRequest.from_data({"run": waiting.performance_id})
    )
    assert result.files == ["src/a.txt"]


def test_an_approve_cancelled_after_a_reject_landed_during_its_claim_says_rejected(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # While approve waited for its claim, a reject (which takes only the settle lock) settled the
    # step, and Ctrl-C came too. approve is refused as for any settled step, not told the step
    # still waits (#553 deep review pass 8, N8-2).
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    real_claim = queries.claim_performance
    made.cancel = CancelSignal()

    @contextlib.contextmanager
    def claim_after_a_reject(theatre: Path, performance: str) -> Iterator[None]:
        request = m.RejectRequest.from_data({"run": waiting.run_id, "reason": "no"})
        gate._reject(request, made.session(), made.backends(), lambda _: None)
        made.cancel.request()
        with real_claim(theatre, performance):
            yield

    monkeypatch.setattr(carry_on, "claim_performance", claim_after_a_reject)
    with pytest.raises(TroupeError) as refused:
        approve_flow(made, waiting.run_id)
    assert refused.value.code == "run.changes-settled"
