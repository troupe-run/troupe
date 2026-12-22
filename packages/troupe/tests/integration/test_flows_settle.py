"""A flow stopped part-way, in process against a real git theatre: its work so far is settled whole
through its performance, by accept or discard, whether a step failed or Ctrl-C came in a step or
between two; and a flow that runs to its end has each step start on the work so far and lands it
whole (spec: flows, performances, landing-check; remove-gates design D2, D7).

The refusals and reads around them, where git does nothing, are in unit/test_flows_settle_unit.py
at the store layer, and in unit/test_flow_decider_unit.py (#587's test layers); settling a landing
that conflicts is integration/test_landing_check.py's. What stays here is one test per command and
each perform failure that leaves work behind."""

import importlib
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from event_service_shared import recorded_lines
from flowtesting import (
    FAIL,
    actor,
    events,
    flow,
    run_flow,
    runs_of,
    settle,
    three_steps,
)
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.core.runs import changes, queries
from troupe.core.workspaces import worktree_path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# Requirement: A flow's steps run one after another on the work so far, with no wait between


def test_each_step_starts_on_the_work_so_far_and_the_flow_lands_it_whole(repo: Repo) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review", "Add the feature.")
    first, second, third = runs_of(made, last.performance_id)
    assert third == last.run_id
    for name, text in (("a", "from the writer\n"), ("b", "from the reviewer\n")):
        assert (repo.path / "src" / f"{name}.txt").read_text(encoding="utf-8") == text
    assert (repo.path / "src" / "c.txt").read_text(encoding="utf-8") == "from the tester\n"
    for run_id in (first, second, third):
        assert not worktree_path(repo.path, run_id).exists()
    # Nothing between steps: each earlier run's work went on, and no event on it has approvals.
    for run_id in (first, second):
        recorded = events(made, run_id)
        assert "Run.ChangesAccepted" not in [topic for topic, _ in recorded]
        assert all(event["_lineage"]["approvals"] == [] for _, event in recorded)
        store = made.backends().event_store(made.session())
        assert (changes.view_of(store, run_id).changes() or {})["state"] == "went-on"
    [(_, started)] = [(t, e) for t, e in events(made, second) if t == "Run.Started"]
    assert started["came_from"]["run"] == first
    assert last.changes is not None
    assert last.changes.state == "accepted"
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")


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


# Requirement: Ctrl-C between two steps leaves the work so far to settle whole


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_ctrl_c_between_steps_ends_the_flow_cancelled_and_its_work_is_settled_whole(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    perform_module = importlib.import_module("troupe.core.runs.perform")
    real_earlier = perform_module._earlier

    def pressed(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        made.cancel.request()  # step 1 has ended, and step 2 hasn't started
        return real_earlier(*args, **kwargs)

    monkeypatch.setattr(perform_module, "_earlier", pressed)
    three_steps(made)
    stopped = run_flow(made, "review")
    monkeypatch.undo()
    [first] = runs_of(made, stopped.performance_id)
    assert stopped.run_id == first
    *_, (ended, end) = events(made, stopped.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "cancelled")
    store = made.backends().event_store(made.session())
    assert (changes.view_of(store, first).changes() or {})["state"] == "pending"
    if command == "accept":
        result = settle(made, changes.accept, m.AcceptRequest(run=stopped.performance_id))
        assert result.files == ["src/a.txt"]
        assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"
    else:
        settle(made, changes.discard, m.DiscardRequest(run=stopped.performance_id))
        assert (repo.path / "src" / "a.txt").read_bytes() == before
    assert not worktree_path(repo.path, first).exists()


# Requirement: A flow's last step that changed nothing itself still lands the work so far (#553
# deep review pass 3, P3-1; GitHub's review of ff8babdc)


def test_a_flow_whose_last_step_changed_nothing_lands_the_work_so_far(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "checker", INIT, OK)
    flow(made, "review", [{"actor": "writer"}, {"actor": "checker"}])
    last = run_flow(made, "review")
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"
    assert not worktree_path(repo.path, last.run_id).exists()
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")


# Requirement: a flow that stopped in this clone is settled here, whatever failed when (#553
# deep review pass 6)


def test_a_flow_whose_middle_end_was_recorded_before_a_failure_is_settled_here(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A notice raised while step 1's changes are captured can't be recorded (a full disk): its
    # end is recorded, then perform fails with run.recording-failed. The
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
    assert "Run.Ended" in [t for t, _ in events(made, first)]
    good = Harness(repo)
    store = good.backends().event_store(good.session())
    assert queries.summarise_performance(store, performance, repo.path).state == "interrupted"
    result = _settle(good, changes.accept, m.AcceptRequest.from_data({"run": performance}))
    assert result.files == ["src/a.txt"]
