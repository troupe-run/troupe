"""A flow that waits or stops, in process against a real git theatre: approve carries a waiting flow
on with config as at its start, reject ends it, and a stopped flow is settled whole through its
performance (spec: flows, performances; actor-sequences design D7, D8)."""

import asyncio
import contextlib
import importlib
import shutil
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
from run_workspaces_shared import Recording, write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal
from troupe.core.errors import TroupeError
from troupe.core.files import directory_lock
from troupe.core.notices import Notice
from troupe.core.runs import carry_on, changes, gate, queries
from troupe.core.runs import flow as flow_decider
from troupe.core.runs.backends import lease_dir, performance_lease_dir
from troupe.core.workspaces import worktree_path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# Requirement: Approving a waiting flow carries it on


def _waiting_at_writer(made: Harness) -> m.RunSummary:
    three_steps(made)
    flow(
        made,
        "review",
        [
            {"actor": "writer", "approvers": ["director"]},
            {"actor": "reviewer", "direction": "Review what the writer changed."},
            {"actor": "tester"},
        ],
    )
    waiting = run_flow(made, "review", "Add the feature.")
    assert waiting.changes is not None
    assert waiting.changes.state == "waiting"
    return waiting


def approve_flow(made: Harness, run: str, **fields: Any) -> m.ApproveResult:  # noqa: ANN401
    request = m.ApproveRequest.from_data({"run": run, **fields})
    return asyncio.run(
        carry_on.approve(request, made.session(), made.send, backends=made.backends())
    )


def test_approving_a_waiting_step_carries_the_flow_on_to_its_landing(repo: Repo) -> None:
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    result = approve_flow(made, waiting.run_id, reason="looks right")
    assert result.files == ["src/a.txt"]
    assert result.carried_on is not None
    last = result.carried_on.run
    assert last is not None
    assert last.step == 3
    assert last.changes is not None
    assert last.changes.state == "accepted"
    for name in ("a", "b", "c"):
        assert (repo.path / "src" / f"{name}.txt").exists()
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
    assert "Step 1, writer: succeeded." in told


def test_a_flow_carried_on_runs_with_config_as_at_its_start(repo: Repo) -> None:
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    # While it waits, the reviewer is changed to fail: the flow still runs it as it was.
    actor(made, "reviewer", INIT, FAIL)
    made.repo.commit_all("config")
    # Named by its performance, as `troupe approve <performance>` does: its waiting step.
    result = approve_flow(made, waiting.performance_id[:8])
    assert result.carried_on is not None
    last = result.carried_on.run
    assert last is not None
    assert last.step == 3
    assert last.outcome == "succeeded"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "from the reviewer\n"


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
    flow(made, "review", [{"actor": "writer"}, {"actor": "reviewer", "approvers": ["director"]}])
    waiting = run_flow(made, "review")
    assert waiting.step == 2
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
    flow(
        made,
        "review",
        [
            {"actor": "writer"},
            {"actor": "reviewer", "approvers": ["director"]},
            {"actor": "tester"},
        ],
    )
    waiting = run_flow(made, "review")
    assert waiting.step == 2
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
    assert stopped.step == 2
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


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_naming_a_run_of_a_stopped_flow_is_refused_naming_its_performance(
    repo: Repo, command: str
) -> None:
    made = Harness(repo)
    stopped = _failed_at_step_two(made)
    first, second = runs_of(made, stopped.performance_id)
    for run_id in (first, second):
        request: Any = (m.AcceptRequest if command == "accept" else m.DiscardRequest).from_data(
            {"run": run_id[:8]}
        )
        with pytest.raises(TroupeError) as refused:
            _settle(made, getattr(changes, command), request)
        assert refused.value.code == "performance.settled-whole"
        assert refused.value.details["performance"] == stopped.performance_id
        assert refused.value.details["runs"] == [first, second]
        assert f"troupe {command} {stopped.performance_id[:8]}" in refused.value.fix
    assert worktree_path(repo.path, second).exists()


class _CancelAtStep(Harness):
    """Asks to cancel when the given step's run starts, as Ctrl-C would."""

    at = 2

    def send(self, update: Any) -> None:  # noqa: ANN401
        super().send(update)
        data = update.to_data()
        if data.get("kind") == "started" and data["step"] == self.at:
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
    assert stopped.step == 2
    assert stopped.outcome == "cancelled"
    assert len(runs_of(made, stopped.performance_id)) == 2
    *_, (ended, end) = events(made, stopped.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "cancelled"
    # Its work so far waits, settled whole through the performance.
    request = m.AcceptRequest.from_data({"run": stopped.performance_id})
    result = _settle(made, changes.accept, request)
    assert result.files == ["src/a.txt"]


def test_a_flow_stopped_at_its_first_step_is_settled_through_its_performance(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "breaker", INIT, write("src/b.txt", "half done\n"), FAIL)
    actor(made, "tester", INIT, OK)
    flow(made, "early", [{"actor": "breaker"}, {"actor": "tester"}])
    stopped = run_flow(made, "early")
    assert stopped.step == 1
    with pytest.raises(TroupeError) as refused:
        _settle(made, changes.accept, m.AcceptRequest.from_data({"run": stopped.run_id}))
    assert refused.value.code == "performance.settled-whole"
    assert refused.value.details["runs"] == [stopped.run_id]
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


@pytest.mark.parametrize("failing", ["apply_in_worktree", "add_worktree"])
@pytest.mark.parametrize("command", ["accept", "discard"])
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
    with pytest.raises(TroupeError):
        run_flow(made, "stuck")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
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


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_a_carried_on_flow_that_fails_before_its_next_step_starts_is_settled_whole(
    repo: Repo, command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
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
    if command == "accept":
        result = _settle(
            made, changes.accept, m.AcceptRequest.from_data({"run": waiting.performance_id})
        )
        assert result.files == ["src/a.txt"]
        assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"
        outcome = "completed"
    else:
        _settle(made, changes.discard, m.DiscardRequest.from_data({"run": waiting.performance_id}))
        assert (repo.path / "src" / "a.txt").read_bytes() == before
        outcome = "rejected"
    assert not worktree_path(repo.path, waiting.run_id).exists()
    *_, (ended, end) = events(made, waiting.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", outcome)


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
    with pytest.raises(TroupeError):
        run_flow(made, "stuck")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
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


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_a_flow_whose_perform_died_making_step_two_is_settled_whole(
    repo: Repo, command: str
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made, performance = _killed_making_step_two(repo)
    first, second = runs_of(made, performance)
    assert worktree_path(repo.path, first).exists()
    good = Harness(repo)
    if command == "accept":
        result = _settle(good, changes.accept, m.AcceptRequest.from_data({"run": performance}))
        assert result.files == ["src/a.txt"]
        assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
        outcome = "completed"
    else:
        _settle(good, changes.discard, m.DiscardRequest.from_data({"run": performance}))
        assert (repo.path / "src" / "a.txt").read_bytes() == before
        outcome = "rejected"
    # Every worktree the flow made is gone, and every run is settled (#553 deep review F5).
    for run_id in (first, second):
        assert not worktree_path(repo.path, run_id).exists()
    assert [t for t, _ in events(good, second)][-1] == "Run.ChangesDiscarded"
    *_, (ended, end) = events(good, performance)
    assert (ended, end["outcome"]) == ("Performance.Ended", outcome)


def test_a_flow_whose_later_step_still_runs_is_refused_as_not_ended(repo: Repo) -> None:
    made, performance = _killed_making_step_two(repo)
    _, second = runs_of(made, performance)
    # Its run's lease held, as by a perform still going in another process.
    with directory_lock(lease_dir(repo.path, second)), pytest.raises(TroupeError) as refused:
        _settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": performance}))
    assert refused.value.code == "run.not-ended"


def test_the_later_run_is_discarded_in_the_batch_that_settles_the_flow(repo: Repo) -> None:
    made, performance = _killed_making_step_two(repo)
    first, second = runs_of(made, performance)
    _settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": performance}))
    lines = {line["id"]: line for line in recorded_lines(repo.path)}
    store = made.backends().event_store(made.session())

    def last_line(stream: str) -> dict[str, Any]:
        return lines[store.history(UUID(stream))[-1].id]

    settled, later, ended = last_line(first), last_line(second), last_line(performance)
    assert later["topic"].endswith("Run.ChangesDiscarded")
    assert ended["topic"].endswith("Performance.Ended")
    # One batch, one change: the flow settled whole (#553 deep review, nit).
    assert settled["batch"]["id"] == later["batch"]["id"] == ended["batch"]["id"]
    changes_of = [line["state"]["lineage"]["change"] for line in (settled, later, ended)]
    assert len(set(changes_of)) == 1


# Requirement: A stopped flow is settled from the run that holds its work, past steps that
# changed nothing (#553 deep review pass 2, P2-1)


def _three_with_noop(made_repo: Repo, middle: list[dict[str, Any]]) -> tuple[Harness, str]:
    """writer changes src/a.txt, the middle step runs ``middle``, and the third step's worktree
    can't be made (the first two add_worktree calls succeed)."""
    made = Harness(made_repo, store_wrapper=_failing_vcs("add_worktree", after=2))
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "middle", INIT, *middle, OK)
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "middle"}, {"actor": "tester"}])
    with pytest.raises(TroupeError):
        run_flow(made, "f")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    return made, performance


@pytest.mark.parametrize("command", ["accept", "discard", "diff"])
def test_a_no_change_middle_step_doesnt_hide_the_work_so_far(repo: Repo, command: str) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made, performance = _three_with_noop(repo, [])
    first, middle, third = runs_of(made, performance)
    good = Harness(repo)
    if command == "diff":
        shown = _settle(good, changes.diff, m.DiffRequest.from_data({"run": performance}))
        assert shown.run == first
        assert shown.patch is not None
        assert "+written" in shown.patch
        return
    if command == "accept":
        result = _settle(good, changes.accept, m.AcceptRequest.from_data({"run": performance}))
        assert result.run == first
        assert result.files == ["src/a.txt"]
        assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    else:
        result = _settle(good, changes.discard, m.DiscardRequest.from_data({"run": performance}))
        assert result.run == first
        assert (repo.path / "src" / "a.txt").read_bytes() == before
    # Every run walked past is discarded with it, and every worktree the flow made is gone.
    for run_id in (first, middle, third):
        assert not worktree_path(repo.path, run_id).exists()
    for run_id in (middle, third):
        assert [t for t, _ in events(good, run_id)][-1] == "Run.ChangesDiscarded"


def test_a_step_that_undid_the_work_isnt_walked_past(repo: Repo) -> None:
    # The middle step reverts the writer's change: the flow's work so far is nothing, so accept
    # has nothing to keep, and the writer's work isn't brought back.
    before = (repo.path / "src" / "a.txt").read_bytes()
    made, performance = _three_with_noop(repo, [write("src/a.txt", before.decode("utf-8"))])
    first, middle, third = runs_of(made, performance)
    good = Harness(repo)
    with pytest.raises(TroupeError) as refused:
        _settle(good, changes.accept, m.AcceptRequest.from_data({"run": performance}))
    assert refused.value.code == "run.no-changes"
    assert (repo.path / "src" / "a.txt").read_bytes() == before
    _settle(good, changes.discard, m.DiscardRequest.from_data({"run": performance}))
    for run_id in (first, middle, third):
        assert not worktree_path(repo.path, run_id).exists()
    assert [t for t, _ in events(good, middle)][-1] == "Run.ChangesDiscarded"
    assert [t for t, _ in events(good, third)][-1] == "Run.ChangesDiscarded"
    *_, (ended, _) = events(good, performance)
    assert ended == "Performance.Ended"
    assert (repo.path / "src" / "a.txt").read_bytes() == before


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
    actor(made, "checker", INIT, OK)
    checker: dict[str, Any] = {"actor": "checker"}
    if approvers is not None:
        checker["approvers"] = approvers
    flow(made, "review", [{"actor": "writer"}, checker])
    return run_flow(made, "review")


def test_settling_a_flow_waiting_at_a_no_change_last_step_changes_nothing(repo: Repo) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    waiting = _noop_last(made, ["director"])
    first, _ = runs_of(made, waiting.performance_id)
    for handler, request in (
        (changes.accept, m.AcceptRequest.from_data({"run": waiting.performance_id})),
        (changes.discard, m.DiscardRequest.from_data({"run": waiting.performance_id})),
    ):
        with pytest.raises(TroupeError) as refused:
            _settle(made, handler, request)
        assert refused.value.code == "run.waiting-at-gate"
        assert (repo.path / "src" / "a.txt").read_bytes() == before
        assert [t for t, _ in events(made, first)][-1] == "Run.ChangesApproved"
    assert worktree_path(repo.path, waiting.run_id).exists()
    # And the flow still passes its own gate.
    result = approve_flow(made, waiting.run_id)
    assert result.carried_on is None
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"


def test_accepting_a_rejected_flow_whose_last_step_changed_nothing_is_refused(repo: Repo) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    waiting = _noop_last(made, ["director"])
    request = m.RejectRequest.from_data({"run": waiting.performance_id, "reason": "no"})
    _settle(made, gate.reject, request)
    with pytest.raises(TroupeError) as refused:
        _settle(made, changes.accept, m.AcceptRequest.from_data({"run": waiting.performance_id}))
    assert refused.value.code == "run.changes-settled"
    assert (repo.path / "src" / "a.txt").read_bytes() == before


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_settling_a_landed_flow_again_is_refused_as_settled(repo: Repo, command: str) -> None:
    made = Harness(repo)
    done = _noop_last(made, None)
    assert done.changes is not None
    assert done.changes.state == "accepted"
    first, _ = runs_of(made, done.performance_id)
    handler, request = (
        (changes.accept, m.AcceptRequest.from_data({"run": done.performance_id}))
        if command == "accept"
        else (changes.discard, m.DiscardRequest.from_data({"run": done.performance_id}))
    )
    with pytest.raises(TroupeError) as refused:
        _settle(made, handler, request)
    assert refused.value.code == "run.changes-settled"
    assert [t for t, _ in events(made, first)][-1] == "Run.ChangesApproved"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_a_walk_over_a_settled_run_is_refused_before_anything_changes(
    repo: Repo, command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Force a wrong walk past a settled last run: the settle must refuse before it applies a
    # file or removes a worktree, not skip that run (#553 deep review pass 3, P3-1).
    made = Harness(repo)
    done = _noop_last(made, None)
    first, _ = runs_of(made, done.performance_id)
    after = (repo.path / "src" / "a.txt").read_bytes()
    monkeypatch.setattr(flow_decider, "_walked_past", lambda view, local: True)
    handler, request = (
        (changes.accept, m.AcceptRequest.from_data({"run": done.performance_id}))
        if command == "accept"
        else (changes.discard, m.DiscardRequest.from_data({"run": done.performance_id}))
    )
    with pytest.raises(TroupeError) as refused:
        _settle(made, handler, request)
    assert refused.value.code == "run.changes-settled"
    assert (repo.path / "src" / "a.txt").read_bytes() == after
    assert [t for t, _ in events(made, first)][-1] == "Run.ChangesApproved"


# Requirement: a flow pulled from another clone mid-flow (#553 deep review pass 4, P4-5)


class _Stopped(BaseException):
    """perform stopping between two steps, its performance lease gone with it."""


def _pulled_mid_flow(made_repo: Repo) -> tuple[Harness, str]:
    """A flow whose perform stopped between step 1's approval and step 2's start, read in a
    clone that never held its lease (the lease directory is local, never committed)."""
    state = {"running": 0}

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def differing() -> Any:  # noqa: ANN401
            if state["running"] >= 1:
                raise _Stopped()
            return inner.differing_from_head()

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return differing if name == "differing_from_head" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    made = Recording(made_repo, store_wrapper=wrap)
    made.on_running = lambda: state.__setitem__("running", state["running"] + 1)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(_Stopped):
        run_flow(made, "f")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    # Another clone has none of this one's local leases: the performance's, nor its runs'.
    shutil.rmtree(performance_lease_dir(made_repo.path, performance))
    for run_id in runs_of(made, performance):
        shutil.rmtree(lease_dir(made_repo.path, run_id), ignore_errors=True)
    return made, performance


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_a_flow_pulled_mid_flow_is_unfinished_elsewhere_and_cant_be_settled_here(
    repo: Repo, command: str
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made, performance = _pulled_mid_flow(repo)
    good = Harness(repo)
    store = good.backends().event_store(good.session())
    summary = queries.summarise_performance(store, performance, repo.path)
    assert summary.state == "unfinished-elsewhere"
    handler, request = (
        (changes.accept, m.AcceptRequest.from_data({"run": performance}))
        if command == "accept"
        else (changes.discard, m.DiscardRequest.from_data({"run": performance}))
    )
    # Read in a clone that never held its leases: not its home, so neither settles it there
    # (#553, owner decision 7, strict).
    [first] = runs_of(made, performance)
    with pytest.raises(TroupeError) as refused:
        _settle(good, handler, request)
    assert refused.value.code == "performance.elsewhere"
    assert "another clone" in refused.value.problem
    assert (repo.path / "src" / "a.txt").read_bytes() == before
    assert [t for t, _ in events(good, first)][-1] == "Run.ChangesApproved"


def test_an_approval_pulled_from_another_clone_reads_as_going_on_there(repo: Repo) -> None:
    # This clone performed step 1, which waits for director; another clone approved it and is
    # carrying the flow on there, and that approval was pulled here before step 2's start
    # (#553 deep review pass 5, P5-3).
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    store = made.backends().event_store(made.session())
    changes.record_settling(
        store,
        waiting.run_id,
        "looks right",
        lambda run: run.approve_changes("director"),
        performance=waiting.performance_id,
        approved_as="director",
    )
    summary = queries.summarise_performance(store, waiting.performance_id, repo.path)
    assert summary.state == "unfinished-elsewhere"
    with pytest.raises(TroupeError) as refused:
        _settle(made, changes.accept, m.AcceptRequest.from_data({"run": waiting.performance_id}))
    assert refused.value.code == "performance.elsewhere"
    assert (repo.path / "src" / "a.txt").read_bytes() == before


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
    changes.record_settling(
        store,
        waiting.run_id,
        "from the other clone",
        lambda run: run.approve_changes("director"),
        performance=waiting.performance_id,
        approved_as="director",
    )
    summary = queries.summarise_performance(store, waiting.performance_id, repo.path)
    assert summary.state == "unfinished-elsewhere"


def test_a_flow_found_going_on_elsewhere_once_the_claim_is_held_is_refused(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Checked before the claim, the flow stopped here; by the time the claim is held, it reads as
    # going on in another clone: the checks run again inside the claim (P6-2). The decider
    # refuses a flow waiting at its gate before any claim, so the flow here starts stopped.
    before = (repo.path / "src" / "a.txt").read_bytes()
    made, performance = _killed_making_step_two(repo)
    first = runs_of(made, performance)[0]
    real_claim = queries.claim_performance
    handling = importlib.import_module("troupe.core.runs.handling")

    @contextlib.contextmanager
    def claim_after_a_pull(theatre: Path, named: str) -> Iterator[None]:
        # This clone's lease for step 1 goes, as if another clone had performed it: it's no
        # longer this performance's home.
        shutil.rmtree(lease_dir(repo.path, first))
        with real_claim(theatre, named):
            yield

    monkeypatch.setattr(handling, "claim_performance", claim_after_a_pull)
    good = Harness(repo)
    with pytest.raises(TroupeError) as refused:
        _settle(good, changes.discard, m.DiscardRequest.from_data({"run": performance}))
    assert refused.value.code == "performance.elsewhere"
    assert worktree_path(repo.path, first).exists()
    assert (repo.path / "src" / "a.txt").read_bytes() == before


def test_a_corrupted_went_on_reads_as_absent_and_is_named_in_the_refusal(repo: Repo) -> None:
    # P6-3.
    made = Harness(repo)
    waiting = _waiting_at_writer(made)
    store = made.backends().event_store(made.session())
    changes.record_settling(
        store,
        waiting.run_id,
        "from the other clone",
        lambda run: run.approve_changes("director"),
        performance=waiting.performance_id,
        approved_as="director",
    )
    lease = performance_lease_dir(repo.path, waiting.performance_id)
    lease.mkdir(parents=True, exist_ok=True)
    (lease / "went-on").write_bytes(b"\xff\xfe not ascii")
    summary = queries.summarise_performance(store, waiting.performance_id, repo.path)
    assert summary.state == "unfinished-elsewhere"
    with pytest.raises(TroupeError) as refused:
        _settle(made, changes.accept, m.AcceptRequest.from_data({"run": waiting.performance_id}))
    assert "went-on" in refused.value.problem + refused.value.fix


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


# Requirement: approve or reject on a flow stopped between steps says how to settle it (#553
# deep review pass 9, N9-1)


@pytest.mark.parametrize("command", ["approve", "reject"])
def test_answering_a_flow_stopped_between_steps_points_to_accept_or_discard(
    repo: Repo, command: str, monkeypatch: pytest.MonkeyPatch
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

    def answer() -> None:
        if command == "approve":
            approve_flow(made, waiting.performance_id)
        else:
            request = m.RejectRequest.from_data({"run": waiting.performance_id})
            _settle(made, gate.reject, request)

    with pytest.raises(TroupeError) as refused:
        answer()
    assert refused.value.code == "run.changes-settled"
    assert "final" not in refused.value.fix
    assert f"troupe accept {waiting.performance_id[:8]}" in refused.value.fix
    assert f"troupe discard {waiting.performance_id[:8]}" in refused.value.fix
