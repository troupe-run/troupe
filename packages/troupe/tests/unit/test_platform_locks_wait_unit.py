"""How a directory lock waits: its polls, its announcement and its timeout, with the lock attempt
and the clock stood in so each wait is exact; and a real second holder, inside this process
(spec: platform; design D6).

Locks held by another process are in integration/test_platform_locks.py."""

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from troupe.platform import locks
from troupe.platform.errors import LockAlreadyHeldError, LockTimeoutError

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="flock: POSIX's lock call")


class Clock:
    """``time`` as locks uses it: monotonic answers the times a test gives, in turn; sleep records
    each delay and advances nothing, so only the given times count."""

    def __init__(self, *times: float) -> None:
        self.times = list(times)
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.times.pop(0)

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)


class Attempts:
    """The lock attempt, refused ``refusals`` times and then taken; each fd recorded."""

    def __init__(self, refusals: int) -> None:
        self.refusals = refusals
        self.fds: list[int] = []

    def __call__(self, fd: int) -> bool:
        self.fds.append(fd)
        if self.refusals:
            self.refusals -= 1
            return False
        return True


Waits = list[tuple[Path, float]]


@pytest.fixture
def waits() -> Waits:
    return []


def _stand_in(monkeypatch: pytest.MonkeyPatch, refusals: int, *times: float) -> Clock:
    clock = Clock(*times)
    monkeypatch.setattr(locks, "time", clock)
    monkeypatch.setattr(locks, "_try_lock", Attempts(refusals))
    return clock


def _acquire(
    tmp_path: Path, waits: Waits, *, timeout: float, announce_after: float, announce: bool = True
) -> Path:
    lock_path = tmp_path / ".lock"
    locks._acquire(
        7,
        lock_path,
        timeout=timeout,
        announce_after=announce_after,
        on_wait=(lambda path, waited: waits.append((path, waited))) if announce else None,
    )
    return lock_path


# The poll


def test_a_free_lock_is_taken_at_once_without_waiting_or_announcing(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 0, 0.0)
    _acquire(tmp_path, waits, timeout=0.0, announce_after=0.0)
    assert clock.slept == []
    assert waits == []
    assert locks._try_lock.fds == [7]  # type: ignore[attr-defined]


def test_each_poll_waits_twice_as_long_as_the_last_up_to_a_quarter_second(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 7, 100.0, *(100.0 + n for n in range(1, 8)))
    _acquire(tmp_path, waits, timeout=60.0, announce_after=60.0)
    assert clock.slept == [0.02, 0.04, 0.08, 0.16, 0.25, 0.25, 0.25]
    assert waits == []
    assert clock.times == []


def test_a_poll_never_sleeps_past_the_timeout(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 2, 10.0, 11.0, 11.49)
    _acquire(tmp_path, waits, timeout=1.5, announce_after=60.0)
    assert clock.slept[0] == 0.02
    assert clock.slept[1] == pytest.approx(0.01)


# The announcement


def test_the_wait_is_announced_once_when_it_reaches_announce_after(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 4, 0.0, 1.0, 2.0, 3.0, 4.0)
    lock_path = _acquire(tmp_path, waits, timeout=10.0, announce_after=2.0)
    assert waits == [(lock_path, 2.0)]
    assert len(clock.slept) == 4


def test_a_wait_short_of_announce_after_is_not_announced(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand_in(monkeypatch, 2, 0.0, 1.0, 1.999)
    _acquire(tmp_path, waits, timeout=10.0, announce_after=2.0)
    assert waits == []


def test_a_wait_with_nobody_to_tell_still_waits(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 2, 0.0, 3.0, 4.0)
    _acquire(tmp_path, waits, timeout=10.0, announce_after=2.0, announce=False)
    assert clock.slept == [0.02, 0.04]


# The timeout


def test_the_wait_ends_at_the_timeout_announced_first(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 5, 0.0, 1.0, 3.0)
    with pytest.raises(LockTimeoutError) as caught:
        _acquire(tmp_path, waits, timeout=3.0, announce_after=60.0)
    lock_path = tmp_path / ".lock"
    assert caught.value.lock_path == lock_path
    assert caught.value.waited == 3.0
    assert str(caught.value) == f"timed out after 3.0s waiting for {lock_path}"
    assert waits == [(lock_path, 3.0)]
    assert clock.slept == [0.02]


def test_a_stall_past_both_limits_announces_once_then_times_out(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 5, 0.0, 9.0)
    with pytest.raises(LockTimeoutError) as caught:
        _acquire(tmp_path, waits, timeout=3.0, announce_after=2.0)
    assert waits == [(tmp_path / ".lock", 9.0)]
    assert caught.value.waited == 9.0
    assert clock.slept == []


def test_announced_before_the_timeout_is_not_announced_again_at_it(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand_in(monkeypatch, 5, 0.0, 2.0, 2.5, 3.0)
    with pytest.raises(LockTimeoutError):
        _acquire(tmp_path, waits, timeout=3.0, announce_after=2.0)
    assert waits == [(tmp_path / ".lock", 2.0)]


def test_just_short_of_the_timeout_polls_again(
    tmp_path: Path, waits: Waits, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _stand_in(monkeypatch, 1, 0.0, 2.999)
    _acquire(tmp_path, waits, timeout=3.0, announce_after=60.0)
    assert waits == []
    assert clock.slept == [pytest.approx(0.001)]


# hold: the lock file and what this process holds


def test_hold_yields_the_lock_file_in_the_directory_and_leaves_it_empty(tmp_path: Path) -> None:
    umask = os.umask(0)
    os.umask(umask)
    with locks.hold(tmp_path, timeout=1.0, announce_after=1.0) as lock_path:
        assert lock_path == tmp_path / locks.LOCK_FILE_NAME
        assert lock_path.name == ".lock"
    assert lock_path.read_bytes() == b""
    if sys.platform != "win32":
        assert lock_path.stat().st_mode & 0o777 == 0o644 & ~umask


def test_hold_takes_an_existing_lock_file_without_changing_it(tmp_path: Path) -> None:
    (tmp_path / ".lock").write_bytes(b"")
    with locks.hold(tmp_path, timeout=1.0, announce_after=1.0):
        pass
    assert [p.name for p in tmp_path.iterdir()] == [".lock"]


def test_holding_a_lock_again_is_refused_at_once_naming_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with locks.hold(tmp_path, timeout=1.0, announce_after=1.0) as lock_path:
        attempts = Attempts(0)
        monkeypatch.setattr(locks, "_try_lock", attempts)
        with (
            pytest.raises(LockAlreadyHeldError) as caught,
            locks.hold(tmp_path, timeout=1.0, announce_after=1.0),
        ):
            pytest.fail("held twice")
        assert attempts.fds == []
    assert caught.value.lock_path == lock_path
    assert str(caught.value) == f"this process already holds {lock_path}"


def test_a_lock_can_be_held_again_after_its_block_ends(tmp_path: Path) -> None:
    with locks.hold(tmp_path, timeout=1.0, announce_after=1.0):
        pass
    with locks.hold(tmp_path, timeout=1.0, announce_after=1.0):
        pass
    assert locks._held == set()


def test_a_lock_can_be_held_again_after_its_block_raises(tmp_path: Path) -> None:
    with pytest.raises(KeyError), locks.hold(tmp_path, timeout=1.0, announce_after=1.0):
        raise KeyError
    assert locks._held == set()
    with locks.hold(tmp_path, timeout=1.0, announce_after=1.0):
        pass


def test_a_timed_out_wait_holds_nothing_afterwards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand_in(monkeypatch, 5, 0.0, 5.0)
    with pytest.raises(LockTimeoutError), locks.hold(tmp_path, timeout=1.0, announce_after=1.0):
        pytest.fail("taken")
    assert locks._held == set()


def test_two_directories_are_held_at_once(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    with (
        locks.hold(tmp_path / "a", timeout=1.0, announce_after=1.0),
        locks.hold(tmp_path / "b", timeout=1.0, announce_after=1.0),
    ):
        assert len(locks._held) == 2


def test_hold_passes_its_limits_and_announcer_to_the_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[Path, float, float, object]] = []

    def acquire(
        fd: int, lock_path: Path, *, timeout: float, announce_after: float, on_wait: object
    ) -> None:
        assert fd >= 0
        seen.append((lock_path, timeout, announce_after, on_wait))

    def announcer(path: Path, waited: float) -> None:
        del path, waited

    monkeypatch.setattr(locks, "_acquire", acquire)
    monkeypatch.setattr(locks, "_unlock", lambda fd: None)
    with locks.hold(str(tmp_path), timeout=4.0, announce_after=3.0, on_wait=announcer):
        pass
    assert seen == [(tmp_path / ".lock", 4.0, 3.0, announcer)]


# A real second holder, in this process: another descriptor on the same lock file


@contextmanager
def _held_elsewhere(directory: Path) -> Iterator[int]:
    fd = os.open(directory / ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        assert locks._try_lock(fd) is True
        yield fd
    finally:
        os.close(fd)


@posix_only
def test_a_lock_held_on_another_descriptor_is_waited_for_then_times_out(
    tmp_path: Path, waits: Waits
) -> None:
    with (
        _held_elsewhere(tmp_path),
        pytest.raises(LockTimeoutError) as caught,
        locks.hold(
            tmp_path,
            timeout=0.1,
            announce_after=0.05,
            on_wait=lambda path, waited: waits.append((path, waited)),
        ),
    ):
        pytest.fail("taken while held")
    assert len(waits) == 1
    assert waits[0][0] == tmp_path / ".lock"
    # No upper bound: a stall on a loaded machine can carry the first look past both limits,
    # and the wait is then announced at the timeout (the stand-in clock's tests pin that).
    assert waits[0][1] >= 0.05
    assert caught.value.waited >= 0.1
    assert caught.value.waited >= waits[0][1]


@posix_only
def test_a_held_lock_refuses_another_descriptor_until_released(tmp_path: Path) -> None:
    with locks.hold(tmp_path, timeout=1.0, announce_after=1.0) as lock_path:
        other = os.open(lock_path, os.O_RDWR)
        try:
            assert locks._try_lock(other) is False
        finally:
            os.close(other)
    other = os.open(lock_path, os.O_RDWR)
    try:
        assert locks._try_lock(other) is True
        locks._unlock(other)
        assert locks._try_lock(other) is True
    finally:
        os.close(other)
