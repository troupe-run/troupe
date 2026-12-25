"""The performance lease: each holder clears its pid before it lets go, a claim waits out a
reader's brief probe, and one that meets a live holder is refused (#553 deep review pass 3, P3-2;
run-test-timing design D4)."""

import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from held_processes import ended_process
from storetesting import WITHIN
from troupe.core.errors import TroupeError
from troupe.core.files import directory_lock
from troupe.core.runs import queries
from troupe.core.runs.backends import PERFORM_PID_FILE, performance_lease_dir, pid_file
from troupe.core.runs.queries import claim_performance, performance_driven
from troupe.platform import processes

PERFORMANCE = "0f8fad5b-d9cb-469f-a165-70867728950e"


@pytest.fixture
def theatre(tmp_path: Path) -> Path:
    (tmp_path / ".troupe" / "local").mkdir(parents=True)
    return tmp_path


def test_a_claim_leaves_no_pid_behind(theatre: Path) -> None:
    lease = performance_lease_dir(theatre, PERFORMANCE)
    with claim_performance(theatre, PERFORMANCE):
        assert (lease / PERFORM_PID_FILE).read_bytes() == pid_file()
    assert not (lease / PERFORM_PID_FILE).exists()


def test_a_claim_after_an_ended_claimer_meets_a_live_holder_and_is_refused(theatre: Path) -> None:
    if processes.namespace_token() is None:
        pytest.skip("no namespace token here, so no pid is trusted")
    lease = performance_lease_dir(theatre, PERFORMANCE)
    # An earlier claimer, in its own process, claimed and ended.
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from pathlib import Path; "
            "from troupe.core.runs.queries import claim_performance\n"
            "with claim_performance(Path(sys.argv[1]), sys.argv[2]): pass",
            str(theatre),
            PERFORMANCE,
        ],
        check=True,
    )
    # A live holder has just taken the lock, and hasn't written its pid yet.
    ready = threading.Event()
    release = threading.Event()

    def hold() -> None:
        with directory_lock(lease, timeout=WITHIN):
            ready.set()
            release.wait(WITHIN)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert ready.wait(WITHIN)
        with pytest.raises(TroupeError) as refused, claim_performance(theatre, PERFORMANCE):
            pass
        assert refused.value.code == "performance.running"
    finally:
        release.set()
        holder.join(WITHIN)


def test_a_claim_waits_out_a_readers_probe(theatre: Path) -> None:
    lease = performance_lease_dir(theatre, PERFORMANCE)
    lease.mkdir(parents=True)
    ready = threading.Event()

    def probe() -> None:
        with directory_lock(lease, timeout=WITHIN):
            ready.set()
            time.sleep(0.3)

    prober = threading.Thread(target=probe)
    prober.start()
    assert ready.wait(WITHIN)
    with claim_performance(theatre, PERFORMANCE):
        entered = True
    prober.join(WITHIN)
    assert entered


# Probing (#553 deep review pass 4, P4-3)


def test_a_probe_racing_another_probe_doesnt_read_a_stopped_flow_as_running(
    theatre: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other reader's probe lets go during the first reader's look again, on a clock that moves
    only when the reader sleeps, so the race plays the same way every time. Before, the prober had
    to be scheduled within PROBE_RETRY_SECONDS (0.25 s), which a stall could miss and read the flow
    as running (#888 row 4; load-bound-flakes-sweep design D9; the product's own bound under load
    is troupe#936)."""
    lease = performance_lease_dir(theatre, PERFORMANCE)
    lease.mkdir(parents=True)
    ready, release, released = threading.Event(), threading.Event(), threading.Event()
    now = [1000.0]
    looked: list[float] = []

    def probe() -> None:
        with directory_lock(lease, timeout=WITHIN):  # another reader's probe: no pid
            ready.set()
            release.wait(WITHIN)
        released.set()

    def look_again(seconds: float) -> None:
        looked.append(seconds)
        release.set()
        assert released.wait(WITHIN), "the other probe never let go"
        now[0] += seconds

    monkeypatch.setattr(
        queries, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=look_again)
    )
    prober = threading.Thread(target=probe)
    prober.start()
    assert ready.wait(WITHIN)
    try:
        assert not performance_driven(theatre, PERFORMANCE)
        assert looked, "the reader didn't look again at a lease held with no pid"
    finally:
        release.set()
        prober.join(WITHIN)


def test_performance_running_says_another_settle_may_hold_it(theatre: Path) -> None:
    # #553 deep review pass 4, P4-4.
    from troupe.core.runs.queries import performance_running

    error = performance_running(PERFORMANCE)
    assert "another accept or discard" in error.problem


# A lease still locked by a holder that has ended (owner decision 2026-11-29, "Stop riding;
# refuse clearly"; #553 deep review pass 5)


def test_a_claim_on_a_lease_locked_by_an_ended_holder_is_refused_naming_it(theatre: Path) -> None:
    token = processes.namespace_token()
    if token is None:
        pytest.skip("no namespace token here, so no pid is trusted")
    lease = performance_lease_dir(theatre, PERFORMANCE)
    lease.mkdir(parents=True)
    # Held, so the ended holder's id can't name another process before the claim reads it (#779).
    with ended_process() as dead, directory_lock(lease):  # still locked, its holder ended
        (lease / PERFORM_PID_FILE).write_bytes(f"{dead}\n{token}\n".encode())
        with pytest.raises(TroupeError) as refused, claim_performance(theatre, PERFORMANCE):
            pass
        # Reading it still says it stopped: run-test-timing D4 governs reads only.
        assert not performance_driven(theatre, PERFORMANCE)
    assert refused.value.code == "performance.lock-held"
    assert refused.value.details == {"performance": PERFORMANCE}
    assert f"(pid {dead})" in refused.value.problem
    assert ".lock" in refused.value.fix
