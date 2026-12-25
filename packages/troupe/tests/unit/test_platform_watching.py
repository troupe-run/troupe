"""Watching a directory, with every change made in this process (platform/watching.py; spec:
platform; watch-event-segments design D2, D7). A wait with nothing changing returns after its
timeout, even when the platform gives up early, closing a watch wakes a wait in another thread at
once, and removing the watched directory wakes a wait and the next one names it missing. Watching
a missing directory, a file, or a directory the OS call refuses fails naming the directory and
the reason.

Its tests that start a process, open a socket or use a git theatre are in
integration/test_platform_watching_integration.py."""

import errno
import sys
import threading
import time
from pathlib import Path

import pytest

from platform_watching_shared import drain, settled
from storetesting import (
    BOUND,
    OS_REPORT_WITHIN,
    SLOW_STRETCH_SECONDS,
    WITHIN,
    os_reports,
    os_silent,
    watched_delays,
)
from troupe.platform import watching
from troupe.platform.errors import WatchDirectoryMissingError, WatchUnavailableError
from troupe.platform.watching import DirectoryWatch, watch


@pytest.mark.timing_sensitive
def test_a_wait_with_nothing_changing_returns_after_its_timeout_saying_nothing_changed(
    tmp_path: Path,
) -> None:
    # A watch may report a change that wasn't one, and FSEvents can report a fresh directory's
    # creation more than SETTLE late under load (#446's family, load-flakes design D7). So a
    # reported change is tried again, within the slow stretch's budget; the first wait that reports
    # nothing must have lasted its timeout. A watch that never goes quiet fails once it's spent.
    with settled(tmp_path) as watched:
        budget = time.monotonic() + SLOW_STRETCH_SECONDS
        while True:
            started = time.monotonic()
            if not watched.wait(0.5):
                break
            assert time.monotonic() < budget, "the watch never went quiet"
        assert time.monotonic() - started >= 0.5


class _Entered:
    """A watch's backend, telling when a wait has entered it, so a close comes only once the
    wait it should wake is under way."""

    def __init__(self, backend: object, entered: threading.Event) -> None:
        self._backend, self._entered = backend, entered

    def wait(self, timeout: float | None) -> bool:
        self._entered.set()
        return bool(self._backend.wait(timeout))  # type: ignore[attr-defined]

    def __getattr__(self, name: str) -> object:
        return getattr(self._backend, name)


@pytest.mark.timing_sensitive
def test_closing_a_watch_wakes_a_wait_in_another_thread_at_once(tmp_path: Path) -> None:
    """ "At once" is BOUND, the bound every watched wake is held to, met by the fastest of several
    closes (watched_delays), so one scheduling stall can't fail it. Each close comes once the wait
    is seen to have entered the platform's wait, rather than after a pause (#888 row 1)."""
    made = iter(range(1_000))

    def measure() -> float:
        directory = tmp_path / f"watched-{next(made)}"
        directory.mkdir()
        watched = settled(directory)  # its spurious first wakes would return the wait early
        entered = threading.Event()
        watched._backend = _Entered(watched._backend, entered)  # type: ignore[assignment]
        returned: list[float] = []

        def waiting() -> None:
            while watched.wait(None):
                pass  # a spurious change (allowed) isn't the close; wait again
            returned.append(time.monotonic())

        waiter = threading.Thread(target=waiting, daemon=True)
        waiter.start()
        assert entered.wait(WITHIN), "the wait never reached the platform's wait"
        closed = time.monotonic()
        closer = threading.Thread(target=watched.close, daemon=True)
        closer.start()
        closer.join(WITHIN)
        waiter.join(WITHIN)
        assert not closer.is_alive(), "the close never returned"
        assert len(returned) == 1, "the waiting thread never returned"
        assert not watched.wait(0)  # a closed watch reports nothing, and doesn't block
        assert returned[0] >= closed
        return returned[0] - closed

    delays = watched_delays(measure)
    assert min(delays) < BOUND, f"no close woke its wait within {BOUND} s: {delays}"


@pytest.mark.timing_sensitive(issue=799)
def test_removing_the_watched_directory_during_a_wait_wakes_it_and_the_next_wait_names_it(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "events"
    directory.mkdir()
    with os_reports(directory) as witness, settled(directory) as watched:
        waiting = getattr(watched, "_waiting")  # noqa: B009 (held while a wait is under way)

        def remove() -> None:
            # Only once the wait is under way: a wait that starts after the directory has gone
            # raises at once instead (the next scenario), which isn't this test's claim. The pause
            # covers the few steps from taking the lock to the platform's wait.
            while True:
                while not waiting.locked():
                    time.sleep(0.01)
                time.sleep(0.3)
                if waiting.locked():  # still under way, not ended by a spurious wake meanwhile
                    break
            removed.append(time.time())
            directory.rmdir()

        removed: list[float] = []
        threading.Thread(target=remove, daemon=True).start()
        # One wait spans the removal, as the scenario says. It is held to the OS's own report on
        # the witness afterwards (fix-queue-flakes D8, D9): polling short waits instead lets the
        # removal fall between two, and the next then rightly raises (#803's CI, macOS).
        woke = watched.wait(OS_REPORT_WITHIN + WITHIN)
        while woke and not removed:  # a spurious wake before the removal isn't its report
            woke = watched.wait(OS_REPORT_WITHIN + WITHIN)
        returned = time.time()
        [since] = removed
        reported = witness.since(since)
        if not woke and not reported:
            pytest.skip(os_silent(directory, f"troupe's watch of {directory}"))
        assert woke, f"the wait slept through the removal, which the witness heard: {reported}"
        assert not reported or returned < reported[0] + WITHIN, (returned, reported)
        with pytest.raises(WatchDirectoryMissingError) as raised:
            drain(watched)
    assert raised.value.directory == directory


@pytest.mark.skipif(sys.platform != "win32", reason="a deleted directory held open is Windows' own")
@pytest.mark.timing_sensitive
def test_on_windows_a_watched_directory_pending_deletion_is_named_missing_not_unwatchable(
    tmp_path: Path,
) -> None:
    # The watch's own handle keeps the removed directory, pending deletion, until it closes, so
    # its path can still look like a directory, and re-issuing the watch is refused
    # (ERROR_ACCESS_DENIED). The backend is asked directly, past DirectoryWatch's own is_dir()
    # check, which is what let this pass only some of the time (#100: 11 of 65 Windows rounds).
    directory = tmp_path / "events"
    directory.mkdir()
    with settled(directory) as watched:
        directory.rmdir()
        backend = watched._backend

        def wait_past_the_removal() -> None:
            for _ in range(3):  # the removal's own change, then the refused re-issue
                backend.wait(WITHIN)

        with pytest.raises(WatchDirectoryMissingError) as raised:
            wait_past_the_removal()
    assert raised.value.directory == directory


def test_watching_a_directory_that_doesnt_exist_fails_naming_it(tmp_path: Path) -> None:
    missing = tmp_path / "events"
    with pytest.raises(WatchDirectoryMissingError) as raised:
        watch(missing)
    assert raised.value.directory == missing
    assert str(missing) in str(raised.value)


def test_watching_a_file_fails_saying_it_isnt_a_directory(tmp_path: Path) -> None:
    file = tmp_path / "segment.jsonl"
    file.write_bytes(b"")
    with pytest.raises(WatchUnavailableError) as raised:
        watch(file)
    assert raised.value.directory == file
    assert raised.value.reason == "it isn't a directory"


@pytest.fixture
def refused(monkeypatch: pytest.MonkeyPatch) -> str:
    """Make this platform's OS call refuse the watch, and return what the reason must mention."""
    if sys.platform == "linux":

        def no_watches_left(fd: int, directory: Path) -> None:
            raise OSError(errno.ENOSPC, "inotify_add_watch: No space left on device")

        monkeypatch.setattr(watching, "_add_watch", no_watches_left)
        return "fs.inotify.max_user_watches"
    if sys.platform == "darwin":
        monkeypatch.setattr(watching, "_start", lambda stream: False)
        return "FSEventStreamStart failed"
    if sys.platform == "win32":

        def incorrect_function(handle: int, buffer: object, overlapped: object) -> None:
            raise OSError(errno.EINVAL, "Incorrect function", None, 1)  # ERROR_INVALID_FUNCTION

        monkeypatch.setattr(watching, "_read_directory_changes", incorrect_function)
        return "Incorrect function"
    raise AssertionError(f"no watching on {sys.platform}")


def test_a_refused_watch_simulated_at_the_os_call_fails_naming_the_directory_and_the_reason(
    tmp_path: Path, refused: str
) -> None:
    with pytest.raises(WatchUnavailableError) as raised:
        watch(tmp_path)
    assert raised.value.directory == tmp_path
    assert refused in raised.value.reason
    assert str(tmp_path) in str(raised.value)


class _Clock:
    """A clock for ``watching`` that moves only when the backend sleeps: the early returns take
    no time on it, however long load makes them take on the real clock (load-bound-flakes-sweep
    N12, design D9)."""

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now


class _EarlyBackend(watching._Backend):
    """A backend whose wait gives up early twice, as Windows' timer and Linux's empty poll can,
    then sleeps out what it was given on ``clock``."""

    def __init__(self, clock: _Clock) -> None:
        self.asked: list[float | None] = []
        self._clock = clock

    def wait(self, timeout: float | None) -> bool:
        self.asked.append(timeout)
        if len(self.asked) <= 2:
            return False  # "timed out", well before the timeout it was given
        if timeout is not None:
            self._clock.now += timeout
        return False

    def interrupt(self) -> None:
        pass

    def release(self) -> None:
        pass


def test_a_wait_returns_after_its_timeout_even_when_the_platform_gives_up_early(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Windows' WaitForMultipleObjects can time out a little before time.monotonic says the timeout
    # has passed (#100, CI run 38568514789), and Linux's poll can report ready with nothing to
    # read. "Returns after its timeout" is DirectoryWatch's promise, kept on every platform. On
    # the fake clock the early returns take no time, so the wait asks again for all of it each time.
    clock = _Clock()
    monkeypatch.setattr(watching, "time", clock)
    backend = _EarlyBackend(clock)
    watched = DirectoryWatch(tmp_path, backend)
    started = clock.monotonic()
    assert not watched.wait(0.3)
    assert clock.monotonic() - started >= 0.3
    assert backend.asked == [0.3, 0.3, 0.3]


@pytest.mark.skipif(sys.platform != "darwin", reason="the FSEvents stream is macOS's own")
def test_on_macos_the_watch_asks_fsevents_for_every_change_at_once_with_no_latency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The watched-delivery tests time troupe from a witness watch's report, which uses this same
    # code (fix-queue-flakes D10). So a slower stream setup would slow both alike and pass them:
    # this pins what makes the stream report at once. Latency 0 and NoDefer: FSEvents delivers
    # each change as it comes, not batched over an interval; FileEvents: per file, not per
    # directory; SinceNow: no history.
    calls: list[tuple[object, ...]] = []
    services = getattr(watching, "_cs")  # noqa: B009 (macOS only, so typed elsewhere as absent)

    class Recorded:
        def __getattr__(self, name: str) -> object:
            return getattr(services, name)

        def FSEventStreamCreate(self, *arguments: object) -> object:  # noqa: N802 (the OS's name)
            calls.append(arguments)
            return services.FSEventStreamCreate(*arguments)

    monkeypatch.setattr(watching, "_cs", Recorded())
    with watch(tmp_path):
        pass
    [(_, _, _, _, since_when, latency, flags)] = calls
    assert isinstance(flags, int)
    assert since_when == 0xFFFFFFFFFFFFFFFF  # kFSEventStreamEventIdSinceNow
    assert latency == 0.0
    assert flags & 0x02, "kFSEventStreamCreateFlagNoDefer"
    assert flags & 0x10, "kFSEventStreamCreateFlagFileEvents"
