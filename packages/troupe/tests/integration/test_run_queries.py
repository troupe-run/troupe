"""status and logs read runs back from projections (spec: runs; perform-status-logs design D11 to
D13)."""

import asyncio
import contextlib
import math
import os
import queue
import statistics
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from gitrepo import Repo, clone
from held_processes import ended_process
from platform_locks_shared import held_by_another_process
from recorded_limits import DEFAULT_LIMITS
from run_queries_shared import Child, started
from runtesting import (
    INIT,
    OK,
    PERFORMANCE,
    STAGE,
    Harness,
    ensure_performance,
    failing_at,
    request,
    script,
    theatre,
    turn,
)
from storetesting import (
    FOLLOW_BOUND,
    MEASURE_WITHIN,
    SLOW_STRETCH_SECONDS,
    STALL_SECONDS,
    WITHIN,
    OsReports,
    from_report,
    git_service,
    settle,
    unprompted,
    wait_until,
    watch_only_seconds,
    watch_reports,
    watched_delays,
    within_os_report,
)
from troupe.core import defaults
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.notices import Notice
from troupe.core.runs import queries
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir
from troupe.core.runs.projections import RunView
from troupe.platform.errors import WatchUnavailableError
from troupe.platform.processes import namespace_token
from troupe.platform.watching import DirectoryWatch

HANG = script(INIT, turn("one"), {"hang": True})


def events_of(result: m.LogsResult) -> list[m.LoggedEvent]:
    """The run events in a logs result's log, without its recorded notices."""
    return [entry for entry in result.log if isinstance(entry, m.LoggedEvent)]


def recorded_start(store: EventStore, run_id: str) -> None:
    """A run's start and first event, recorded as perform records them, with no end."""
    run = Run(
        run_id=run_id,
        actor="tester",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        workspace={"kind": "theatre"},
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step="tester",
        seq=1,
    )
    ensure_performance(store)
    store.command(via="cli", performance=PERFORMANCE).record(run.collect_events())
    run.report(0, {"runId": run_id, "seq": 0, "type": "log", "level": "info", "message": "m"})
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())


# 8.1: each derived state.


def test_a_run_whose_end_is_recorded_is_ended(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    run_id = harness.perform(request(script(INIT, OK))).run.run_id
    [run] = harness.status(run=run_id).runs
    assert (run.state, run.outcome) == ("ended", "succeeded")


@pytest.mark.timing_sensitive(issue=807)
def test_a_run_whose_perform_is_alive_in_another_process_is_running(tmp_path: Path) -> None:
    repo = theatre(tmp_path)
    child = Child(repo, HANG)
    try:
        result = Harness(repo).status(run=child.run_id)
        [run] = result.runs
        assert run.state == "running"
        assert run.outcome is None
        assert run.events >= 1
        assert result.notices == []
    finally:
        child.kill()


@pytest.mark.timing_sensitive
def test_a_run_whose_perform_was_killed_is_interrupted_and_nothing_is_recorded_for_it(
    tmp_path: Path,
) -> None:
    repo = theatre(tmp_path)
    child = Child(repo, HANG)
    child.kill()
    assert child.ended(), "kill() returned before perform's own process had ended"
    harness = Harness(repo)
    result = harness.status(run=child.run_id)
    [run] = result.runs
    assert run.state == "interrupted"
    assert run.ended_at is None
    assert [n.code for n in result.notices] == ["run.interrupted"]
    topics = [r.topic for r in harness.stores[0].history(UUID(child.run_id))]
    assert not any(t.endswith("Run.Ended") for t in topics)


def test_a_run_that_arrived_by_merge_from_another_clone_is_unfinished_elsewhere(
    tmp_path: Path,
) -> None:
    here = theatre(tmp_path)
    (here.path / ".troupe" / "keep").write_text("", encoding="utf-8")
    here.commit_all("theatre")
    there = clone(here, tmp_path, "there")
    run_id = "6f1d2c3b-0000-4000-8000-000000000001"
    recorded_start(git_service(there), run_id)
    there.commit_all("a run started there")
    here.git("pull", "-q", str(there.path), "main")
    result = Harness(here).status(run=run_id)
    [run] = result.runs
    assert run.state == "unfinished-elsewhere"
    assert [n.code for n in result.notices] == ["run.unfinished-elsewhere"]


def test_a_run_whose_end_could_not_be_recorded_shows_as_interrupted(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), store_wrapper=failing_at(1, end_too=True))
    with pytest.raises(TroupeError) as caught:
        harness.perform(request(script(INIT, turn("one"), {"hang": True})))
    run_id = caught.value.details["run"]
    [run] = Harness(harness.repo).status(run=run_id).runs
    assert run.state == "interrupted"


# 8.2: status.


def performed(harness: Harness, count: int) -> list[str]:
    return [harness.perform(request(script(INIT, OK))).run.run_id for _ in range(count)]


def test_status_lists_runs_newest_first(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    ids = performed(harness, 3)
    assert [r.run_id for r in harness.status().runs] == list(reversed(ids))


def test_status_lists_at_most_the_default_limit_or_the_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = Harness(theatre(tmp_path))
    ids = performed(harness, 3)
    monkeypatch.setattr(defaults, "STATUS_RUNS_LIMIT", 2)
    assert [r.run_id for r in harness.status().runs] == [ids[2], ids[1]]
    assert [r.run_id for r in harness.status(limit=1).runs] == [ids[2]]
    assert len(harness.status(limit=3).runs) == 3


def test_a_run_is_found_by_its_full_id_or_a_unique_prefix(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    [run_id] = performed(harness, 1)
    assert [r.run_id for r in harness.status(run=run_id).runs] == [run_id]
    assert [r.run_id for r in harness.status(run=run_id[:8]).runs] == [run_id]


def test_a_prefix_that_matches_no_run_is_refused(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    performed(harness, 1)
    with pytest.raises(TroupeError) as caught:
        harness.status(run="00000000")
    assert caught.value.code == "run.not-found"


def test_a_prefix_two_runs_share_is_refused_listing_both(tmp_path: Path) -> None:
    repo = theatre(tmp_path)
    store = git_service(repo)
    first = "1a2b3c4d-0000-4000-8000-000000000001"
    second = "1a2b3c4d-0000-4000-8000-000000000002"
    recorded_start(store, first)
    recorded_start(store, second)
    with pytest.raises(TroupeError) as caught:
        Harness(repo).status(run="1a2b3c4d")
    assert caught.value.code == "run.ambiguous-id"
    assert caught.value.details["matches"] == [first, second]


def test_the_stores_notices_come_back_with_the_result(tmp_path: Path) -> None:
    notice = Notice(
        "events.order-rebuilt", problem="Rebuilt.", fix="Nothing to do.", details={"gone": 2}
    )

    def with_notice(store: EventStore) -> EventStore:
        store.notices = lambda: [notice]  # type: ignore[method-assign]
        return store

    harness = Harness(theatre(tmp_path), store_wrapper=with_notice)
    assert [n.code for n in harness.status().notices] == ["events.order-rebuilt"]


def test_a_summary_says_who_started_the_run_and_on_what_stage(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    [run_id] = performed(harness, 1)
    [run] = harness.status(run=run_id).runs
    data = run.to_data()
    assert data["startedBy"] == {"kind": "human", "id": "ada@example.com", "source": "env"}
    assert data["stage"] == STAGE
    assert data["actor"] == "tester"
    assert data["runner"]["requested"] == "scripted"


# Reading back what perform records before the runner starts (account-for-every-worktree design D3,
# D4, D7).

WORKTREE = {
    "kind": "worktree",
    "path": ".troupe/local/worktrees/6f1d2c3b-0000-4000-8000-000000000002",
    "base": "c" * 40,
    "dirty": False,
}


def init(run: Run) -> dict[str, Any]:
    return {**INIT["event"], "effects": "checked", "runId": run.run_id, "seq": 0}


def test_a_runs_reported_runner_is_read_from_its_init_event(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    store = git_service(harness.repo)
    run = started(store, {"kind": "theatre"})
    run.report(0, init(run))
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    [summary] = harness.status(run=run.run_id).runs
    assert summary.to_data()["runner"] == {
        "requested": "scripted",
        "reported": {"name": "scripted", "version": "0.1.0"},
    }


def test_a_run_ended_before_its_runner_sent_init_has_no_reported_runner(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    store = git_service(harness.repo)
    run = started(store, {"kind": "theatre"})
    run.report(0, {"runId": run.run_id, "seq": 0, "type": "log", "level": "info", "message": "m"})
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    [summary] = harness.status(run=run.run_id).runs
    assert summary.to_data()["runner"] == {"requested": "scripted"}


def test_a_worktree_not_made_yet_has_no_clones_and_one_made_has_them(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    store = git_service(harness.repo)
    run = started(store, WORKTREE)
    [summary] = harness.status(run=run.run_id).runs
    assert summary.to_data()["workspace"] == WORKTREE
    run.made_worktree(["copy"])
    store.command(via="cli", performance=PERFORMANCE).record(run.collect_events())
    [summary] = harness.status(run=run.run_id).runs
    assert summary.to_data()["workspace"] == {**WORKTREE, "clones": ["copy"]}


# A summary carries its result's usage and cost (run-usage-display D1, D2).

USAGE = {
    "inputTokens": 1204,
    "outputTokens": 9817,
    "cacheReadTokens": 182330,
    "cacheWriteTokens": 14022,
}


def reported_result(harness: Harness, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    """The status summary of a run whose runner sent init and a result with ``fields``, recorded
    as perform records them, and no end yet."""
    store = git_service(harness.repo)
    run = started(store, {"kind": "theatre"})
    run.report(0, init(run))
    result = {"runId": run.run_id, "seq": 1, "type": "result", "status": "ok", "message": "m"}
    run.report(1, {**result, **fields})
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    [summary] = harness.status(run=run.run_id).runs
    return summary.to_data()


@pytest.mark.parametrize(
    ("fields", "usage", "cost"),
    [
        ({"usage": USAGE, "costUsd": 0.4213}, USAGE, {"usd": 0.4213, "kind": "reported"}),
        (
            {"usage": USAGE, "estimatedCostUsd": 0.0136},
            USAGE,
            {"usd": 0.0136, "kind": "estimated"},
        ),
        ({}, None, None),
        ({"usage": USAGE}, USAGE, None),
        (
            {"usage": {"inputTokens": 3, "outputTokens": 4}},
            {"inputTokens": 3, "outputTokens": 4},
            None,
        ),
        ({"costUsd": 0}, None, {"usd": 0, "kind": "reported"}),
    ],
    ids=["reported", "estimated", "neither", "tokens only", "two counters", "a zero cost"],
)
def test_a_summary_carries_its_results_usage_and_cost(
    tmp_path: Path,
    fields: dict[str, Any],
    usage: dict[str, int] | None,
    cost: dict[str, object] | None,
) -> None:
    data = reported_result(Harness(theatre(tmp_path)), **fields)
    assert data.get("usage") == usage
    assert data.get("cost") == cost


def test_a_run_with_no_result_yet_has_no_usage_or_cost(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    store = git_service(harness.repo)
    run = started(store, {"kind": "theatre"})
    run.report(0, init(run))
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    [summary] = harness.status(run=run.run_id).runs
    assert "usage" not in summary.to_data()
    assert "cost" not in summary.to_data()


# 8.3: logs.


def test_logs_return_a_runs_events_in_seq_order_with_their_recording_times(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    run_id = harness.perform(request(script(INIT, turn("a"), turn("b"), OK))).run.run_id
    result = harness.logs(run=run_id)
    assert [(e.seq, e.event.TYPE) for e in events_of(result)] == [
        (0, "init"),
        (1, "turn"),
        (2, "turn"),
        (3, "result"),
    ]
    recorded = harness.stores[-1].history(UUID(run_id))[1:5]
    assert [e.at for e in events_of(result)] == [(r.lineage or {}).get("at") for r in recorded]
    assert result.run.state == "ended"


@pytest.mark.timing_sensitive
def test_following_from_another_process_sees_each_event_and_stops_at_the_end(
    tmp_path: Path,
) -> None:
    repo = theatre(tmp_path)
    slow = script(INIT, {"wait": {"ms": 1500}}, turn("a"), {"wait": {"ms": 1500}}, turn("b"), OK)
    child = Child(repo, slow)
    harness = Harness(repo)
    started = time.monotonic()
    result = harness.logs(run=child.run_id, follow=True)
    assert "ENDED succeeded" in child.finish()
    followed = [(u["seq"], u["event"]["type"]) for u in harness.updates if u["kind"] == "event"]
    assert followed == [(0, "init"), (1, "turn"), (2, "turn"), (3, "result")]
    assert [e.seq for e in events_of(result)] == [0, 1, 2, 3]
    assert result.run.state == "ended"
    assert time.monotonic() - started >= 2.0  # it waited for events still to come


# A held lease whose holder has ended (run-test-timing design D4). Windows doesn't promise when a
# dead process's lock is released, so these hold the lease in a helper process while its
# perform.pid names whatever the case needs: the same state on every OS.


@contextlib.contextmanager
def held_lease(repo: Repo, pid_file: bytes | None) -> Iterator[str]:
    """A run with a start and no end, whose lease another process holds, and whose lease holds
    ``pid_file`` as perform.pid (none when None). Yields the run's id."""
    run_id = "5e1f0000-0000-4000-8000-000000000405"
    recorded_start(git_service(repo), run_id)
    lease = lease_dir(repo.path, run_id)
    lease.mkdir(parents=True)
    if pid_file is not None:
        (lease / PERFORM_PID_FILE).write_bytes(pid_file)
    with held_by_another_process(lease):
        yield run_id


def pid_file(pid: int, token: str | None) -> bytes:
    """perform.pid as perform writes it: the pid, then the namespace token, each on its line."""
    lines = [str(pid)] if token is None else [str(pid), token]
    return "".join(f"{line}\n" for line in lines).encode("utf-8")


def own_token() -> str:
    token = namespace_token()
    assert token is not None, "the OS couldn't say: every supported CI platform can"
    return token


def test_a_held_lease_whose_perform_has_ended_is_interrupted(tmp_path: Path) -> None:
    repo = theatre(tmp_path)
    with ended_process() as pid, held_lease(repo, pid_file(pid, own_token())) as run_id:
        harness = Harness(repo)
        result = harness.status(run=run_id)
        [run] = result.runs
        assert run.state == "interrupted"
        assert [n.code for n in result.notices] == ["run.interrupted"]
        assert harness.logs(run=run_id).run.state == "interrupted"


MALFORMED: dict[str, Callable[[int, str], bytes | None]] = {
    "no-file": lambda pid, token: None,
    "empty": lambda pid, token: b"",
    "words": lambda pid, token: f"a pid\n{token}\n".encode(),
    "two-numbers": lambda pid, token: f"{pid} {pid}\n{token}\n".encode(),
    "negative": lambda pid, token: f"-{pid}\n{token}\n".encode(),
    "zero": lambda pid, token: f"0\n{token}\n".encode(),
    "too-big": lambda pid, token: f"{pid}{'9' * 30}\n{token}\n".encode(),
    "pid-not-ascii": lambda pid, token: b"\xff\xfe\n" + f"{token}\n".encode(),
    "empty-token": lambda pid, token: f"{pid}\n\n".encode(),
    "unterminated": lambda pid, token: f"{pid}\n{token}".encode(),
    "a-third-line": lambda pid, token: f"{pid}\n{token}\nmore\n".encode(),
}
"""perform.pid files not in the shape perform writes, each made from an ended pid and the reader's
own token, so only the shape keeps the run running."""


@pytest.mark.parametrize("shape", sorted(MALFORMED))
def test_a_held_lease_whose_pid_file_isnt_as_perform_writes_it_stays_running(
    tmp_path: Path, shape: str
) -> None:
    repo = theatre(tmp_path)
    with ended_process() as pid, held_lease(repo, MALFORMED[shape](pid, own_token())) as run_id:
        [run] = Harness(repo).status(run=run_id).runs
        assert run.state == "running"


@pytest.mark.parametrize(
    "token", [None, "another namespace"], ids=["no-token", "another-namespace"]
)
def test_a_held_lease_whose_ended_pid_isnt_from_this_namespace_stays_running(
    tmp_path: Path, token: str | None
) -> None:
    """A theatre shared with a container: the lock holds across the mount, but the pid names a
    process in the writer's namespace, so its absence here says nothing (design D4, D5)."""
    repo = theatre(tmp_path)
    with ended_process() as pid, held_lease(repo, pid_file(pid, token)) as run_id:
        [run] = Harness(repo).status(run=run_id).runs
        assert run.state == "running"


def test_a_held_lease_whose_perform_is_alive_stays_running(tmp_path: Path) -> None:
    repo = theatre(tmp_path)
    with held_lease(repo, pid_file(os.getpid(), own_token())) as run_id:
        [run] = Harness(repo).status(run=run_id).runs
        assert run.state == "running"


def test_perform_writes_its_own_pid_into_its_lease(tmp_path: Path) -> None:
    repo = theatre(tmp_path)
    child = Child(repo, HANG)
    try:
        written = lease_dir(repo.path, child.run_id) / PERFORM_PID_FILE
        assert written.read_bytes() == pid_file(child.pid, own_token())
    finally:
        child.kill()


def test_following_an_interrupted_run_returns_at_once_saying_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # "At once" is that following never waits, on a wake or its lease interval, before it stops:
    # not a wall-clock bound, which starting the follower on a loaded machine can exceed (#808).
    repo = theatre(tmp_path)
    child = Child(repo, HANG)
    child.kill()
    waits: list[float] = []
    woken = queries._woken

    async def waited(wake: asyncio.Event, cancel: asyncio.Event, timeout: float) -> bool:
        waits.append(timeout)
        return await woken(wake, cancel, timeout)

    monkeypatch.setattr(queries, "_woken", waited)
    result = Harness(repo).logs(run=child.run_id, follow=True)
    assert waits == [], "following waited before it found the run interrupted"
    assert result.run.state == "interrupted"
    assert [n.code for n in result.notices] == ["run.interrupted"]


def test_following_stops_when_cancelled(tmp_path: Path) -> None:
    repo = theatre(tmp_path)
    child = Child(repo, HANG)
    try:
        harness = Harness(repo)
        threading.Timer(1.0, harness.cancel.request).start()
        result = harness.logs(run=child.run_id, follow=True)
        assert result.run.state == "running"
    finally:
        child.kill()


QUIET = {"poll_seconds": 60, "check_seconds": 60}
"""Store settings under which only a notification can wake a follower within a test's bounds."""

FOLLOWED_WITHIN = watch_only_seconds(MEASURE_WITHIN + WITHIN)
"""The store's poll and check while following is timed (930 s): each measurement is one delivery
held to the OS's own report (MEASURE_WITHIN), then the wait for the child's note of its append."""

WATCH_ONLY = {"poll_seconds": FOLLOWED_WITHIN, "check_seconds": FOLLOWED_WITHIN}
"""Store settings under which only a notification can wake a follower in a test that waits for the
OS's own report (fix-queue-flakes D8), which can take longer than QUIET's 60 s."""


def refusing(directory: Path) -> DirectoryWatch:
    raise WatchUnavailableError(directory, "the platform refused (a test)")


def follow_in_background(harness: Harness, run_id: str) -> tuple[threading.Thread, list[Any]]:
    result: list[Any] = []

    def following() -> None:
        result.append(harness.logs(run=run_id, follow=True))

    thread = threading.Thread(target=following, daemon=True)
    thread.start()
    return thread, result


@pytest.mark.timing_sensitive
def test_following_shows_another_processs_events_each_before_the_next_the_fastest_under_the_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child records each event only once following has shown the one before (windows-follow-
    flake design D1). With the store's poll and check past the test's length (FOLLOWED_WITHIN)
    and following's lease check at 60 s, which doesn't read, only the store's subscription can
    wake following inside the test (D4), and the next event isn't written yet: so each event shown
    was shown on its own write's wake, however loaded the machine. Each is waited for against the
    OS's own report of its write, so an OS silent under load skips as the OS's (fix-queue-flakes
    D8, D9, #798). Speed is sampled like the store's watched deliveries (D2): five, then more while
    none is under FOLLOW_BOUND, until a slow stretch's budget runs out, each timed from that report
    so the OS's own lag isn't counted as following's (D10)."""
    monkeypatch.setattr(defaults, "LOGS_LEASE_CHECK_SECONDS", 60)
    repo = theatre(tmp_path / "theatre")
    appends, shown = tmp_path / "appends.txt", tmp_path / "shown.txt"
    # Each measurement after the fifth took at least FOLLOW_BOUND, or sampling would have stopped.
    turns = 5 + math.ceil(SLOW_STRETCH_SECONDS / FOLLOW_BOUND) + 1
    steps = [INIT, *(turn(str(n)) for n in range(turns)), OK]
    child = Child(repo, script(*steps), appends=appends, shown=shown)
    arrivals: queue.Queue[tuple[int, float]] = queue.Queue()
    followed: list[int] = []

    class Timing(Harness):
        def send(self, update: Any) -> None:  # noqa: ANN401
            data = update.to_data()
            if data["kind"] == "event":
                followed.append(data["seq"])
                arrivals.put((data["seq"], time.time()))

    def show(line: str) -> None:
        with shown.open("a", encoding="utf-8") as out:
            out.write(f"{line}\n")

    received: dict[int, float] = {}
    told: dict[
        int, float
    ] = {}  # when the child was told each seq was shown: it then writes the next
    reports = OsReports(repo.path / ".troupe" / "events")  # seq 0 is recorded by STARTED
    # Where a change stopped on its way to following, for a failure's message: the store's own
    # watch reporting it, the store telling following, following reading the run (#775).
    store_reports: list[float] = []
    wakes: list[float] = []
    reads: list[float] = []
    wait, wake, log = DirectoryWatch.wait, queries._Wakeup.set, queries._log

    def reported(self: DirectoryWatch, timeout: float | None) -> bool:
        changed = wait(self, timeout)
        if changed and not reports.is_witness(self):
            store_reports.append(time.time())
        return changed

    def woke(self: queries._Wakeup) -> None:
        wakes.append(time.time())
        wake(self)

    def read(store: EventStore, run_id: str) -> RunView:
        reads.append(time.time())
        return log(store, run_id)

    monkeypatch.setattr(DirectoryWatch, "wait", reported)
    monkeypatch.setattr(queries._Wakeup, "set", woke)
    monkeypatch.setattr(queries, "_log", read)

    def after(seq: int) -> Callable[[], str]:
        def detail() -> str:
            since = told[seq - 1]

            def at(times: list[float]) -> str:
                return str([round(t - since, 3) for t in times if t >= since])

            noted = appends.read_text(encoding="utf-8") if appends.exists() else ""
            written = [
                round(float(line.split()[0]) - since, 3)
                for line in noted.splitlines()
                if str(seq) in line.split()[1:]
            ]
            return (
                f"from the child's being told seq {seq - 1} was shown: its append of seq {seq} "
                f"returned at {written}, the OS reported at {at(reports.since(since))}, the "
                f"store's watch at {at(store_reports)}, the store woke following at "
                f"{at(wakes)}, and following read the run at {at(reads)}"
            )

        return detail

    def receive(seq: int) -> None:
        """Wait for following to show ``seq``, the next event, and tell the child it has. Seq 0 was
        recorded before following began, so following reads it as it starts. Each later one is
        written only once the one before is shown, and only the store's watch can wake following
        for it, so it's held to the OS's own report of its write (``within_os_report``)."""
        arrived: list[tuple[int, float]] = []

        def take(timeout: float) -> bool:
            try:
                arrived.append(arrivals.get(timeout=timeout))
            except queue.Empty:
                return False
            return True

        if seq == 0:
            if not take(WITHIN):
                pytest.fail(f"following didn't show seq 0 within {WITHIN} s; shown: {followed}")
        else:
            within_os_report(
                lambda: take(0.05),
                reports,
                told[seq - 1],
                who=f"following (seq {seq})",
                detail=after(seq),
            )
        [(got, at)] = arrived
        assert got == seq, followed
        # Shown before the child was told the one before was: its handshake gave up (UNSHOWN), so
        # this event can't be timed from its own report (fix-queue-flakes D10).
        assert seq == 0 or at >= told[seq - 1], (
            f"following showed seq {seq} before the child was told seq {seq - 1} was shown"
        )
        received[seq] = at
        told[seq] = time.time()
        show(str(seq))

    def appended_at(seq: int) -> float:
        """When the child's append of ``seq`` returned. The child notes it just after the append,
        so following may have shown the event first."""
        noted: dict[int, float] = {}

        def find() -> bool:
            text = appends.read_text(encoding="utf-8") if appends.exists() else ""
            for line in text[: text.rfind("\n") + 1].splitlines():
                at, *seqs = line.split()
                noted.update((int(each), float(at)) for each in seqs)
            return seq in noted

        wait_until(find, f"the child noting when its append of seq {seq} returned")
        return noted[seq]

    appended: dict[int, float] = {}

    def measure() -> float:
        seq = len(received)
        receive(seq)
        appended[seq] = appended_at(seq)
        # Timed from the OS's report of the write, not the write: fseventsd's lag isn't troupe's
        # (fix-queue-flakes D10). The child writes seq once told seq - 1 was shown.
        return from_report(received[seq], reports, told[seq - 1])

    harness = Timing(repo, store_options=WATCH_ONLY)
    thread: threading.Thread | None = None
    try:
        thread, result = follow_in_background(harness, child.run_id)
        receive(0)  # recorded before following began; seq 1 is written only after it's shown
        delays = watched_delays(measure, bound=FOLLOW_BOUND)
    except BaseException:
        # Only while following still runs: a cancel after its loop has closed raises (#802).
        if thread is not None and thread.is_alive():
            harness.cancel.request()
        child.kill()
        raise
    finally:
        show("stop")
        reports.close()
    out = child.finish()
    thread.join(timeout=WITHIN)
    assert not thread.is_alive(), "following didn't stop once the run ended"
    assert "ENDED succeeded" in out, out
    assert "UNSHOWN" not in out, out
    assert followed == list(range(turns + 2)), followed
    assert result[0].run.state == "ended"
    # Each event reached following before the child recorded the next: the handshake's order.
    for seq in appended:
        assert received[seq - 1] < appended[seq], (seq, received, appended)
    assert min(delays) < FOLLOW_BOUND, delays
    assert statistics.median(delays[:5]) < FOLLOW_BOUND + STALL_SECONDS, delays


@pytest.mark.timing_sensitive
def test_following_a_quiet_run_reads_a_segment_only_when_the_watch_reports_a_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Following has no timer of its own for finding events, and the store reads only when its
    # watch reports. A report may come late, well after the change (#452), so a read that follows
    # one is allowed; a read with no report since the last read was made on a timer.
    repo = theatre(tmp_path)
    child = Child(repo, HANG)
    looks: list[float] = []
    subscribed: list[float] = []  # the reads the store's subscription thread made
    reports = watch_reports(monkeypatch, repo.path)

    def counting(store: EventStore) -> EventStore:
        sizes = store.recorder._sizes  # type: ignore[attr-defined]

        def counted() -> dict[str, int]:
            looks.append(time.monotonic())
            if threading.current_thread().name == "troupe-subscription":
                subscribed.append(looks[-1])
            return sizes()  # type: ignore[no-any-return]

        monkeypatch.setattr(store.recorder, "_sizes", counted)
        return store

    try:
        harness = Harness(repo, store_options=QUIET, store_wrapper=counting)
        thread, _ = follow_in_background(harness, child.run_id)
        # The child has recorded all it will (HANG's turn is seq 1), and following has read it.
        wait_until(
            lambda: any(u["kind"] == "event" and u["seq"] == 1 for u in harness.updates),
            "following sending the turn HANG records before it hangs (seq 1)",
        )
        # The subscription's thread reads once when it starts, after the stream's start, which
        # can take seconds under load: wait for that read, not only listen()'s own (#781).
        wait_until(lambda: bool(subscribed), "the store's subscription thread's first read")
        settle(looks)
        quiet = time.monotonic()
        time.sleep(2.0)
        assert unprompted(looks, reports, quiet) == [], (looks, reports)
        harness.cancel.request()
        thread.join(timeout=WITHIN)
    finally:
        child.kill()


def test_following_an_unwatchable_store_sends_its_polling_notice_first_and_still_delivers(
    tmp_path: Path,
) -> None:
    repo = theatre(tmp_path)
    child = Child(repo, script(INIT, {"wait": {"ms": 500}}, turn("a"), OK))
    harness = Harness(repo, store_options={"poll_seconds": 0.2, "watcher": refusing})
    result = harness.logs(run=child.run_id, follow=True)
    assert "ENDED succeeded" in child.finish()
    first = harness.updates[0]
    assert first["kind"] == "notice"
    assert first["notice"]["code"] == "events.subscription-polling"
    assert first["notice"]["details"]["reason"] == "watch-refused"
    followed = [u["seq"] for u in harness.updates if u["kind"] == "event"]
    assert followed == [0, 1, 2]
    assert [n.code for n in result.notices].count("events.subscription-polling") == 1
    assert result.run.state == "ended"


def test_killing_perform_while_its_run_is_followed_stops_following_within_the_lease_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The store can't wake following within the test (WATCH_ONLY), and the kill writes nothing, so
    # only following's own lease check can stop it. The first check that starts once perform has
    # ended must be the one that finds it gone: within LOGS_LEASE_CHECK_SECONDS without timing a
    # loaded machine (#805). Checks under way during the kill may still find it running.
    repo = theatre(tmp_path)
    child = Child(repo, HANG)
    checks: list[tuple[float, str]] = []
    checked_running = threading.Event()
    check = queries.run_state

    def checked(view: RunView, path: Path) -> m.State:
        started = time.monotonic()
        state = check(view, path)
        checks.append((started, state))
        if state == "running":
            checked_running.set()
        return state

    monkeypatch.setattr(queries, "run_state", checked)
    harness = Harness(repo, store_options=WATCH_ONLY)
    try:
        thread, result = follow_in_background(harness, child.run_id)
        assert checked_running.wait(WITHIN), f"following made no lease check in {WITHIN:g}s"
    finally:
        child.kill()
    ended = time.monotonic()
    thread.join(timeout=WITHIN)
    assert result, f"following hadn't stopped {WITHIN:g}s after perform was killed"
    after = [state for started, state in checks if started > ended]
    assert after, checks
    assert after[0] != "running", checks
    assert result[0].run.state == "interrupted"
    assert [n.code for n in result[0].notices] == ["run.interrupted"]
