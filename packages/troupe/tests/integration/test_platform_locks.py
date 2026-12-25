"""Tests for directory locks (spec: platform).

Its tests that stay in their own process are in unit/test_platform_locks_unit.py."""

import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

import pytest

from core_allowance import WITHIN
from platform_locks_shared import held_by_another_process
from troupe.core.errors import TroupeError
from troupe.core.files import directory_lock
from troupe.platform import locks, processes

STALL_ALLOWANCE = WITHIN
"""How far past its timeout a lock wait may end on a loaded machine before it counts as a bug:
the shared allowance (test-limits-allowance)."""

# Requirement: Lock waits are bounded and announced


def test_waiting_for_a_lock_held_by_another_process_is_announced_then_times_out(
    tmp_path: Path,
) -> None:
    waits: list[tuple[Path, float]] = []
    with held_by_another_process(tmp_path):
        started = time.monotonic()
        with (
            pytest.raises(TroupeError) as caught,
            directory_lock(
                tmp_path, timeout=0.8, announce_after=0.2, on_wait=lambda p, w: waits.append((p, w))
            ),
        ):
            pytest.fail("the lock was taken while another process held it")
        elapsed = time.monotonic() - started
    assert caught.value.code == "lock.timeout"
    assert caught.value.path == str(tmp_path / ".lock")
    # The mechanism, exactly: one announcement, not before announce_after, then the timeout,
    # not before its time. Only the upper bound is wall-clock, with one named allowance (#100: a
    # loaded Windows machine took 10.8 s here against the 5 s bound this replaced).
    [(path, waited)] = waits
    assert path == tmp_path / ".lock"
    assert 0.2 <= waited <= elapsed
    assert 0.8 <= elapsed < 0.8 + STALL_ALLOWANCE


def test_the_lock_can_be_taken_once_the_other_process_releases_it(tmp_path: Path) -> None:
    with held_by_another_process(tmp_path) as holder:
        assert holder.stdin is not None
        holder.stdin.close()
        with directory_lock(tmp_path, timeout=WITHIN, announce_after=WITHIN) as lock_path:
            assert lock_path == tmp_path / ".lock"


@pytest.mark.timing_sensitive
def test_a_lock_held_by_a_process_that_dies_is_released_by_the_os(tmp_path: Path) -> None:
    with held_by_another_process(tmp_path) as holder:
        holder.kill()
        holder.wait(timeout=WITHIN)
        with directory_lock(tmp_path, timeout=WITHIN, announce_after=WITHIN):
            pass


class _StallingClock:
    """time.monotonic on a machine that stalls for ``stall`` seconds after the first look."""

    def __init__(self, stall: float) -> None:
        self.now = 1000.0
        self.stall = stall
        self.looks = 0

    def __call__(self) -> float:
        self.looks += 1
        if self.looks == 2:
            self.now += self.stall
        return self.now


def test_a_stall_past_the_timeout_still_announces_the_wait_before_giving_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A loaded machine can stall a waiter past its timeout before its first announcement
    # (#100: a lock wait took 10.8 s against a 0.8 s timeout). It must still not end silently.
    from troupe.platform.errors import LockTimeoutError

    waits: list[tuple[Path, float]] = []
    with held_by_another_process(tmp_path):
        monkeypatch.setattr(time, "monotonic", _StallingClock(10.0))
        monkeypatch.setattr(time, "sleep", lambda seconds: None)
        with (
            pytest.raises(LockTimeoutError),
            locks.hold(
                tmp_path, timeout=0.8, announce_after=0.2, on_wait=lambda p, w: waits.append((p, w))
            ),
        ):
            pytest.fail("the lock was taken while another process held it")
    assert [(path, waited) for path, waited in waits] == [(tmp_path / ".lock", 10.0)]


# Requirement: a lock dies with its holder (owner decision 2026-11-29, "Stop riding; refuse
# clearly"): a claim on a lease relies on it


def test_a_locks_handle_is_never_inherited(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[int] = []
    real_open = os.open

    def recording_open(path: Any, flags: int, mode: int = 0o777) -> int:  # noqa: ANN401
        fd = real_open(path, flags, mode)
        opened.append(fd)
        return fd

    monkeypatch.setattr(os, "open", recording_open)
    with locks.hold(tmp_path, timeout=WITHIN, announce_after=WITHIN):
        monkeypatch.undo()
        [fd] = opened
        assert os.get_inheritable(fd) is False


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="a Windows child is in its parent's kill-on-close job, so it ends with it and this "
    "proves nothing there; test_a_locks_handle_is_never_inherited covers Windows",
)
def test_on_posix_a_child_started_while_a_lock_is_held_doesnt_keep_it(tmp_path: Path) -> None:
    # The holder starts a long-lived child through troupe's own spawning, then exits: the lock
    # is free at once, as the child holds no copy of its handle.
    holder = textwrap.dedent(
        f"""
        import asyncio, os, sys
        from troupe.platform import locks, processes

        async def main() -> None:
            with locks.hold(sys.argv[1], timeout={WITHIN!r}, announce_after={WITHIN!r}):
                child = await processes.start(
                    [sys.executable, "-c", "import time; time.sleep(30)"],
                    cwd=sys.argv[1], env={{}}, line_limit=1024,
                )
                print(child.pid, flush=True)
                # Exit at once, holding the lock, as a holder that dies does: no teardown (which
                # can end the child) and no release, so only the exit frees the lock.
                os._exit(0)

        asyncio.run(main())
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", holder, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=2 * WITHIN,
        check=True,
    )
    child = int(done.stdout.strip())
    try:
        assert processes.is_running(child)  # the child outlives its parent
        with directory_lock(tmp_path, timeout=WITHIN, announce_after=WITHIN):
            pass  # and the lock is free
    finally:
        if sys.platform != "win32" and processes.is_running(child):
            os.kill(child, signal.SIGKILL)
