"""What a flow stopped part-way says settles it: perform's error, a refusal from elsewhere, and a
flow that kept nothing name accept or discard of the performance, which settle it whole (spec:
flows, "A stopped flow is settled whole"; #553 deep review pass 10, P10-2 and P10-3)."""

import importlib
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, flow, run_flow, settle
from gitrepo import Repo
from run_workspaces_shared import Recording, write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import changes, queries


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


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


def test_a_flow_holding_progress_from_elsewhere_still_shows_its_work(repo: Repo) -> None:
    # The fault's refusal says troupe diff shows the work so far: diff records nothing, so it's
    # let through (#553 review r1, R1-5).
    from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir

    made = Recording(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "reviewer"}])
    count = {"n": 0}

    def edit() -> None:
        count["n"] += 1
        if count["n"] == 2:  # while the reviewer runs: its landing conflicts, and waits
            (repo.path / "src" / "a.txt").write_bytes(b"mine\n")

    made.on_running = edit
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
