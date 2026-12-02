"""A flow between its steps: perform holds the performance for the whole drive, so nothing settles
it, reads it as interrupted, or stops following it while the next step is being made (spec: flows,
"A stopped flow stops whole"; actor-sequences design D2, D8, D10; #553 deep review F2, F6).

The tests that need a live perform or approve holding the lease, or a follower in another process,
run end to end; the refusals given a held lease run at the store layer, at the end of this file,
with git's work stood in for (#587's test layers)."""

import asyncio
import contextlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE
from flowstates import Built, F, S, T, built
from flowtesting import actor, events, flow, run_flow, runs_of
from gitrepo import Repo
from run_workspaces_shared import Recording, write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.files import directory_lock
from troupe.core.runs import carry_on, changes, handling, queries
from troupe.core.runs.backends import PERFORM_PID_FILE, performance_lease_dir
from troupe.core.runs.queries import claim_performance
from troupe.platform.processes import namespace_token


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _performance(made: Harness) -> str:
    return str(
        next(u["performanceId"] for u in made.updates if u.get("kind") == "performance-started")
    )


def _between_steps(made: Recording, action: Any) -> None:  # noqa: ANN401
    """Run ``action`` once, while perform plans the second step's worktree: after the first
    step's end and approval are recorded, before the second step's start is."""
    state = {"running": 0, "done": False}
    made.on_running = lambda: state.__setitem__("running", state["running"] + 1)

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                if name != "differing_from_head":
                    return getattr(inner, name)

                def differing() -> Any:  # noqa: ANN401
                    if state["running"] == 1 and not state["done"]:
                        state["done"] = True
                        action()
                    return inner.differing_from_head()

                return differing

        store.vcs = _Vcs()
        return store

    made.store_wrapper = wrap


def _two_steps(made: Harness) -> None:
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(made, "review", [{"actor": "writer"}, {"actor": "tester"}])


# accept only: what discard does under a held lease is the matrix's "driven here" state, at the
# store layer (#587's test layers). The claim's wait is shortened: its length isn't the claim.
@pytest.mark.parametrize("command", ["accept"])
def test_between_steps_the_flow_reads_as_running_and_cant_be_settled(
    repo: Repo, command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(queries, "CLAIM_WAIT_SECONDS", 0.2)
    made = Recording(repo)
    _two_steps(made)
    seen: dict[str, Any] = {}

    def settle() -> None:
        performance = _performance(made)
        other = Harness(repo)
        store = other.backends().event_store(other.session())
        seen["state"] = queries.summarise_performance(store, performance, repo.path).state
        try:
            if command == "accept":
                changes._accept(
                    m.AcceptRequest.from_data({"run": performance}),
                    other.session(),
                    other.backends(),
                    lambda _: None,
                )
            else:
                changes._discard(
                    m.DiscardRequest.from_data({"run": performance}),
                    other.session(),
                    other.backends(),
                    lambda _: None,
                )
        except TroupeError as error:
            seen["refused"] = error.code

    _between_steps(made, settle)
    last = run_flow(made, "review")
    assert seen["state"] == "running"
    assert seen["refused"] == "performance.running"
    # perform went on undisturbed, and its last gate landed the whole flow, recorded.
    assert last.step == 2
    assert last.changes is not None
    assert last.changes.state == "accepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "from the writer\n"
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")
    # A finished perform leaves no pid in its performance's lease.
    lease = performance_lease_dir(repo.path, last.performance_id)
    assert not (lease / PERFORM_PID_FILE).exists()


def test_a_carried_on_flow_cant_be_settled_while_approve_drives_it(repo: Repo) -> None:
    made = Recording(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(made, "review", [{"actor": "writer", "approvers": ["director"]}, {"actor": "tester"}])
    waiting = run_flow(made, "review")
    seen: dict[str, Any] = {}

    def settle() -> None:
        other = Harness(repo)
        try:
            changes._discard(
                m.DiscardRequest.from_data({"run": waiting.performance_id}),
                other.session(),
                other.backends(),
                lambda _: None,
            )
        except TroupeError as error:
            seen["refused"] = error.code

    # The writer's run already ran: the next differing_from_head is the tester's planning.
    state = {"done": False}

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                if name != "differing_from_head":
                    return getattr(inner, name)

                def differing() -> Any:  # noqa: ANN401
                    if not state["done"]:
                        state["done"] = True
                        settle()
                    return inner.differing_from_head()

                return differing

        store.vcs = _Vcs()
        return store

    made.store_wrapper = wrap
    request = m.ApproveRequest.from_data({"run": waiting.run_id})
    result = asyncio.run(
        carry_on.approve(request, made.session(), made.send, backends=made.backends())
    )
    assert seen["refused"] == "performance.running"
    assert result.carried_on is not None
    assert result.carried_on.run is not None
    assert result.carried_on.run.changes is not None
    assert result.carried_on.run.changes.state == "accepted"


def test_logs_follow_a_flow_through_a_slow_gap_between_steps(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The follower is its own process, as a person's second terminal is; perform runs here, with
    # a gap between its steps longer than the follower's lease check.
    for name, value in {**ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    made = Recording(repo)
    _two_steps(made)
    _between_steps(made, lambda: time.sleep(2.5))
    errors: list[BaseException] = []

    def perform_it() -> None:
        try:
            run_flow(made, "review")
        except BaseException as error:
            errors.append(error)

    worker = threading.Thread(target=perform_it)
    worker.start()
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not any(u.get("kind") == "started" for u in made.updates):
        time.sleep(0.05)
    performance = _performance(made)
    follow = subprocess.run(
        [*TROUPE, "logs", performance[:8], "--follow"],
        cwd=repo.path,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    worker.join(timeout=60)
    assert not errors
    assert follow.returncode == 0, follow.stderr
    starts = [line.split(":")[0] for line in follow.stdout.splitlines() if line.startswith("step ")]
    assert starts == ["step 1 writer", "step 2 tester"]
    assert len(runs_of(made, performance)) == 2


def test_ctrl_c_between_steps_starts_no_next_step_and_leaves_the_work_to_settle(
    repo: Repo,
) -> None:
    made = Recording(repo)
    _two_steps(made)
    _between_steps(made, made.cancel.request)
    last = run_flow(made, "review")
    performance = last.performance_id
    assert len(runs_of(made, performance)) == 1  # the tester never started
    assert last.step == 1
    *_, (ended, end) = events(made, performance)
    assert (ended, end["outcome"]) == ("Performance.Ended", "cancelled")
    good = Harness(repo)
    result = changes._accept(
        m.AcceptRequest.from_data({"run": performance}),
        good.session(),
        good.backends(),
        lambda _: None,
    )
    assert result.files == ["src/a.txt"]


# accept and discard hold the performance while they settle it (#553 deep review pass 2, P2-3)


# A second approve doesn't wait on the first (#553 deep review pass 2, P2-4)


def test_a_second_approve_while_the_flow_is_driven_is_refused_after_the_short_claim_wait(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "review", [{"actor": "writer", "approvers": ["director"]}, {"actor": "tester"}])
    waiting = run_flow(made, "review")
    lease = performance_lease_dir(repo.path, waiting.performance_id)
    lease.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with directory_lock(lease):
        (lease / PERFORM_PID_FILE).write_bytes(_live_pid_file())
        with pytest.raises(TroupeError) as refused:
            asyncio.run(
                carry_on.approve(
                    m.ApproveRequest.from_data({"run": waiting.run_id}),
                    made.session(),
                    made.send,
                    backends=made.backends(),
                )
            )
    assert refused.value.code == "performance.running"
    assert time.monotonic() - started < 10
    assert [t for t, _ in events(made, waiting.run_id)][-1] == "Run.CueRaised"


def _live_pid_file() -> bytes:
    token = namespace_token()
    return f"{os.getpid()}\n{token}\n".encode() if token else f"{os.getpid()}\n".encode()


def test_approving_a_flow_while_it_is_driven_says_it_is_carrying_on(repo: Repo) -> None:
    # #553 deep review pass 9, N9-1: between two steps, the step let go on is settled, and the
    # flow is still going.
    made = Recording(repo)
    _two_steps(made)
    seen: dict[str, Any] = {}

    def answer() -> None:
        performance = _performance(made)
        other = Harness(repo)
        try:
            asyncio.run(
                carry_on.approve(
                    m.ApproveRequest.from_data({"run": performance}),
                    other.session(),
                    other.send,
                    backends=other.backends(),
                )
            )
        except TroupeError as error:
            seen["refused"] = error

    def in_a_thread() -> None:
        worker = threading.Thread(target=answer)
        worker.start()
        worker.join(60)

    _between_steps(made, in_a_thread)
    run_flow(made, "review")
    refused = seen["refused"]
    assert refused.code in ("run.changes-settled", "performance.running")
    assert "final" not in refused.fix
    assert "--follow" in refused.fix


# At the store layer (#587's test layers): a lease held, with no git. Each state is flowstates.py's;
# the commands run through their real handlers, with git's work stood in for. The claim's wait is
# shortened, as its length isn't what these check (owner, 2026-12-02: tests may inject it).

FAILED_AT_TWO: list[object] = [2, F, F, S, "work", F, F, "failed", "work", F]
"""writer, then breaker, which fails holding work: an ended performance."""
FIRST_WAITS: list[object] = [2, T, F, S, "work", F]


@pytest.fixture
def short_claim(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(queries, "CLAIM_WAIT_SECONDS", 0.2)


def _refused(state: Built, verb: str) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        state.run(verb, state.performance, rehearse=False)
    return caught.value


@pytest.mark.usefixtures("short_claim")
def test_a_performance_whose_lease_is_held_is_refused_whatever_its_runs_say(
    tmp_path: Path,
) -> None:
    state = built(tmp_path, "ended-unsettled", *FAILED_AT_TWO)
    lease = performance_lease_dir(tmp_path, state.performance)
    lease.mkdir(parents=True, exist_ok=True)
    with directory_lock(lease):
        assert _refused(state, "accept").code == "performance.running"
        # An ended performance reads as ended, held or not.
        assert state.summary().state == "ended"
    assert state.git is not None
    assert [call for call, _ in state.git.calls if call != "check_apply"] == []


@pytest.mark.usefixtures("short_claim")
@pytest.mark.parametrize("command", ["accept", "discard"])
def test_a_settle_that_raced_approves_start_is_refused_under_the_lease(
    tmp_path: Path, command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The settle's own check ran before approve took the lease (forced by reading "not driven"),
    # so only holding the lease can refuse it. That approve holds it at that moment is
    # test_a_carried_on_flow_cant_be_settled_while_approve_drives_it's, end to end.
    # Step 1 approved here, the flow let go on, step 2 not yet started: as approve leaves it.
    state = built(tmp_path, "gone-on", *FIRST_WAITS, commands=(("approve", "performance", T),))
    monkeypatch.setattr(handling, "performance_driven", lambda *_: False)
    with claim_performance(tmp_path, state.performance):
        assert _refused(state, command).code == "performance.running"


def test_a_lease_still_locked_by_an_ended_holder_refuses_a_settle_until_released(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(queries, "CLAIM_WAIT_SECONDS", 0.2)
    state = built(tmp_path, "ended-unsettled", *FAILED_AT_TWO)
    lease = performance_lease_dir(tmp_path, state.performance)
    lease.mkdir(parents=True, exist_ok=True)
    ended = subprocess.run(
        [sys.executable, "-c", "import os; print(os.getpid())"],
        capture_output=True,
        text=True,
        check=True,
    )
    token = namespace_token()
    if token is None:
        pytest.skip("no namespace token here, so no pid is trusted")
    with directory_lock(lease):
        # Still locked, but its perform.pid names a process that has ended: the OS hasn't let go
        # yet. The settle is refused, saying so, and goes through once it has (owner decision
        # 2026-11-29, "Stop riding; refuse clearly").
        (lease / PERFORM_PID_FILE).write_bytes(f"{ended.stdout.strip()}\n{token}\n".encode())
        assert _refused(state, "accept").code == "performance.lock-held"
        assert state.git is not None
        assert "apply" not in [call for call, _ in state.git.calls]
    result = state.run("accept", state.performance, rehearse=False)
    assert result.files == ["a.txt"]
    assert "apply" in [call for call, _ in state.git.calls]


def test_the_lease_checks_fail_when_a_settle_ignores_the_lease(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A planted wrong decision (#587 design D1): a claim that never waits for the lease.
    monkeypatch.setattr(handling, "claim_performance", lambda *_: contextlib.nullcontext())
    with pytest.raises((AssertionError, pytest.fail.Exception)):
        test_a_settle_that_raced_approves_start_is_refused_under_the_lease(
            tmp_path, "accept", monkeypatch
        )
