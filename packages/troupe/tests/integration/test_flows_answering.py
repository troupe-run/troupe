"""approve and reject on a flow stopped between steps: they point to accept or discard, which
settle it, whichever of its runs or the performance they name (spec: flows, "A stopped flow is
settled whole"; #553 deep review pass 10, P10-2 and P10-3)."""

import asyncio
import importlib
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed, record_settling
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Allowed
from troupe.core.runs import carry_on, changes, gate, handling, queries
from troupe.core.runs import flow as decider


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _second_cant_start(made_repo: Repo) -> tuple[Harness, str]:
    """A two-step flow whose second step couldn't start: step 1 still holds its work."""
    adds = {"n": 0}

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def add_worktree(*args: Any) -> Any:  # noqa: ANN401
            adds["n"] += 1
            if adds["n"] > 1:
                raise TroupeError(
                    "vcs.failed",
                    problem="git worktree add failed",
                    fix="f",
                    details={"command": "git worktree add", "exitStatus": 128},
                )
            return inner.add_worktree(*args)

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return add_worktree if name == "add_worktree" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    made = Harness(made_repo, store_wrapper=wrap)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(TroupeError):
        run_flow(made, "f")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    return made, performance


def _answer(made: Harness, command: str, ref: str) -> None:
    if command == "approve":
        request = m.ApproveRequest.from_data({"run": ref})
        asyncio.run(carry_on.approve(request, made.session(), made.send, backends=made.backends()))
    else:
        settle(made, gate.reject, m.RejectRequest.from_data({"run": ref, "reason": "no"}))


@pytest.mark.parametrize("command", ["approve", "reject"])
@pytest.mark.parametrize("which", ["first step", "performance"])
def test_answering_a_flow_whose_next_step_couldnt_start_points_to_accept_or_discard(
    repo: Repo, command: str, which: str
) -> None:
    made, performance = _second_cant_start(repo)
    first, _ = runs_of(made, performance)
    with pytest.raises(TroupeError) as refused:
        _answer(made, command, first if which == "first step" else performance)
    assert refused.value.code == "run.changes-settled"
    assert "final" not in refused.value.fix
    assert f"troupe accept {performance[:8]}" in refused.value.fix
    # And accept does settle it.
    result = settle(made, changes.accept, m.AcceptRequest.from_data({"run": performance}))
    assert result.files == ["src/a.txt"]


def test_an_approve_beaten_to_its_claim_says_the_flow_stopped_not_carrying_on(repo: Repo) -> None:
    # Inside its own claim, nothing else drives the flow: a step another approve let go on, its
    # flow since stopped, points to accept or discard.
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK, approvers=["director"])
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "tester"}])
    waiting = run_flow(made, "f")
    performance_id = waiting.performance_id
    [first] = runs_of(made, performance_id)
    session, backends = made.session(), made.backends()
    store = backends.event_store(session)
    ref = handling.resolve_command_ref(store, performance_id)
    stale, _ = handling.read_state(store, repo.path, performance_id)  # read before the approval
    decided = decider.decide(stale, decider.Approve(ref))
    assert isinstance(decided, Allowed)
    record_settling(
        store, first, None, lambda run: run.approve_changes("director"), performance=performance_id
    )
    request = m.ApproveRequest.from_data({"run": performance_id})
    with pytest.raises(TroupeError) as refused:
        asyncio.run(carry_on._carry_on(request, session, made.send, backends, ref, stale, decided))
    assert "carrying it on now" not in refused.value.fix
    assert f"troupe accept {performance_id[:8]}" in refused.value.fix


def test_perform_leaving_a_flow_with_an_error_says_what_settles_its_work_so_far(repo: Repo) -> None:
    # Step 2 couldn't start, so perform fails with the vcs error; step 1's work waits, and the
    # error's fix says accept or discard of the performance settles it (#553 decider, R5 [32]).
    adds = {"n": 0}

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def add_worktree(*args: Any) -> Any:  # noqa: ANN401
            adds["n"] += 1
            if adds["n"] > 1:
                raise TroupeError(
                    "vcs.failed",
                    problem="git worktree add failed",
                    fix="Check the disk.",
                    details={"command": "git worktree add", "exitStatus": 128},
                )
            return inner.add_worktree(*args)

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return add_worktree if name == "add_worktree" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    made = Harness(repo, store_wrapper=wrap)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(TroupeError) as failed:
        run_flow(made, "f")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    assert failed.value.code == "vcs.failed"
    assert failed.value.fix.startswith("Check the disk.")
    assert f"troupe accept {performance[:8]}" in failed.value.fix


@pytest.mark.parametrize("steps", [2, 3])
def test_a_second_approve_that_waited_for_the_claim_is_refused_for_the_step_it_meant(
    repo: Repo, steps: int
) -> None:
    # B decided to approve step 1, then waited for the claim while A approved it and the flow
    # carried on to wait at step 2. B is decided again for step 1, the run it meant, and refused:
    # it doesn't approve step 2 unseen, land its work, or start a second step 2 (#553 review r1,
    # R1-1).
    made = Harness(repo)
    # Each step's gate is its actor's, which asks director.
    director = {"approvers": ["director"]}
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK, **director)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK, **director)
    actor(made, "tester", INIT, OK, **director)
    names = ["writer", "reviewer", "tester"][:steps]
    flow(made, "f", [{"actor": name} for name in names])
    waiting = run_flow(made, "f")
    perf = waiting.performance_id
    b = Harness(repo)
    store = b.backends().event_store(b.session())
    ref = handling.resolve_command_ref(store, perf)
    state, _ = handling.read_state(store, repo.path, perf)
    decided = decider.decide(state, decider.Approve(ref))
    assert isinstance(decided, Allowed)
    settle(Harness(repo), carry_on.approve, m.ApproveRequest.from_data({"run": perf}))
    b_before = (repo.path / "src" / "b.txt").read_bytes()
    count = len([v for v in queries.read_runs(store).values() if v.performance == perf])
    request = m.ApproveRequest.from_data({"run": perf})
    with pytest.raises(TroupeError) as refused:
        asyncio.run(
            carry_on._carry_on(request, b.session(), b.send, b.backends(), ref, state, decided)
        )
    assert refused.value.code == "run.changes-settled"
    assert (repo.path / "src" / "b.txt").read_bytes() == b_before
    after = [v for v in queries.read_runs(store).values() if v.performance == perf]
    assert len(after) == count
    assert len({decider.step_of(v) for v in after}) == len(after)  # no step run twice


def test_a_flow_holding_progress_from_elsewhere_still_shows_its_work(repo: Repo) -> None:
    # The fault's refusal says troupe diff shows the work so far: diff records nothing, so it's
    # let through (#553 review r1, R1-5).
    from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir

    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK, approvers=["director"])
    flow(made, "f", [{"actor": "writer"}, {"actor": "reviewer"}])
    waiting = run_flow(made, "f")
    (lease_dir(repo.path, waiting.run_id) / PERFORM_PID_FILE).unlink()  # step 2 "started elsewhere"
    with pytest.raises(TroupeError) as refused:
        settle(
            Harness(repo),
            changes.accept,
            m.AcceptRequest.from_data({"run": waiting.performance_id}),
        )
    assert refused.value.code == "performance.elsewhere"
    assert f"troupe diff {waiting.performance_id[:8]}" in refused.value.fix
    shown = settle(
        Harness(repo), changes.diff, m.DiffRequest.from_data({"run": waiting.performance_id})
    )
    assert shown.patch


def test_a_flow_that_kept_nothing_is_settled_by_discard_alone(repo: Repo) -> None:
    # Its summary says only discard settles it, so perform's and status's lines name only that
    # (#553 review r1, R1-7).
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "undoer", INIT, write("src/a.txt", "one\n"), OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "undoer"}])
    done = run_flow(made, "f")
    store = made.backends().event_store(made.session())
    summary = queries.summarise_performance(store, done.performance_id, repo.path)
    assert summary.settle == ["discard"]


def test_a_flow_steps_unrecorded_could_not_start_names_the_performance_to_discard(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Step 2 couldn't start, and its end couldn't be recorded: the fix names discard of the
    # performance, as a flow is settled whole (#553 review r1, R1-9).
    recording = importlib.import_module("troupe.core.runs.recording")
    real_end = recording._Recorder.end
    adds = {"n": 0}

    async def end_fails(self: Any, outcome: dict[str, Any], changes: Any) -> None:  # noqa: ANN401
        if outcome.get("outcome") == "could-not-start":
            raise OSError(28, "No space left on device")
        await real_end(self, outcome, changes)

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def add_worktree(*args: Any) -> Any:  # noqa: ANN401
            adds["n"] += 1
            if adds["n"] > 1:
                raise TroupeError(
                    "vcs.failed",
                    problem="add failed",
                    fix="f.",
                    details={"command": "git", "exitStatus": 128},
                )
            return inner.add_worktree(*args)

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return add_worktree if name == "add_worktree" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    monkeypatch.setattr(recording._Recorder, "end", end_fails)
    made = Harness(repo, store_wrapper=wrap)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(TroupeError) as failed:
        run_flow(made, "f")
    perf = next(u["performanceId"] for u in made.updates if u.get("kind") == "performance-started")
    assert failed.value.code == "run.recording-failed"
    assert f"troupe discard {perf[:8]}" in failed.value.fix
