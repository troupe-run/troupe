"""The store across processes (spec: event-store, "Versions are unique within a stream" and
"Writers wait for each other, bounded and announced"; design D10).

Its tests that stay in their own process are in unit/test_processes_unit.py."""

import queue
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from eventsourcing.persistence import Notification

from gitrepo import make_repo
from processes_shared import (
    Heard,
    Manual,
    delivered,
    listened,
    outcome,
    store_for,
)
from protocol_schemas import check_notice
from storetesting import (
    BOUND,
    STALL_SECONDS,
    WATCH_ONLY_SECONDS,
    WITHIN,
    event,
    from_report,
    nearest_existing,
    os_reports,
    settle,
    unprompted,
    wait_until,
    watch_reports,
    watched_delays,
)
from troupe.core.files import directory_lock
from troupe.core.vcs import load_vcs
from troupe.platform import watching
from troupe.platform.errors import WatchUnavailableError
from troupe.platform.watching import DirectoryWatch
from troupe_store_text import TextApplicationRecorder, open_store
from troupe_store_text import store as store_module
from troupe_store_text.store import TextStore, shared_store
from troupe_vcs_git import GitAdapter

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

CHILD = """
import sys, time
from pathlib import Path
from uuid import UUID
sys.path.insert(0, {tests!r})
from eventsourcing.persistence import IntegrityError
from storetesting import event
from troupe.core.errors import TroupeError
from troupe.core.vcs import load_vcs
from troupe_store_text.store import TextStore

theatre = Path({theatre!r})
go = Path({go!r})
go.with_name(go.name + "-ready-" + {who!r}).touch()  # imported: from here it only waits for go
while not go.exists():
    time.sleep(0.005)
store = TextStore(
    theatre,
    load_vcs("files", theatre),
    lock_timeout={timeout},
    lock_announce_after=0.1,
    on_wait=lambda path, waited: print("waiting", path, flush=True),
)
try:
    store.insert([event(UUID({stream!r}), {version}, by={who!r})])
except IntegrityError:
    print("integrity-error", flush=True)
except TroupeError as error:
    print(error.code, flush=True)
else:
    print("recorded", flush=True)
"""

TESTS = str(TESTS_ROOT.parents[1] / "troupe" / "tests")


def child(
    theatre: Path,
    go: Path,
    stream: str,
    *,
    version: int = 1,
    timeout: float = WITHIN,
    who: str = "child",
) -> subprocess.Popen[str]:
    code = CHILD.format(
        tests=TESTS,
        theatre=str(theatre),
        go=str(go),
        stream=stream,
        version=version,
        timeout=timeout,
        who=who,
    )
    return subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )


def test_two_processes_racing_for_one_version_give_exactly_one_integrity_error(
    tmp_path: Path,
) -> None:
    stream = str(uuid4())
    go = tmp_path / "go"
    racers = [child(tmp_path, go, stream, who=f"racer-{i}") for i in range(2)]
    # Both are racing only once both wait for go: waited for, not slept for (#888 N20).
    wait_until(
        lambda: all((tmp_path / f"go-ready-racer-{i}").exists() for i in range(2)),
        "both racers waiting for go",
    )
    go.touch()
    outcomes = sorted(outcome(racer.communicate(timeout=2 * WITHIN)[0]) for racer in racers)
    assert outcomes == ["integrity-error", "recorded"]
    store = open_store(tmp_path, load_vcs("files", tmp_path))
    assert len(store.history(UUID(stream))) == 1


def test_a_writer_waiting_for_another_process_announces_it_and_times_out(
    tmp_path: Path,
) -> None:
    local = tmp_path / ".troupe" / "local"
    local.mkdir(parents=True)
    go = tmp_path / "go"
    go.touch()
    with directory_lock(local):
        waiting = child(tmp_path, go, str(uuid4()), timeout=1.0)
        out, err = waiting.communicate(timeout=2 * WITHIN)
    assert "waiting" in out, err
    assert out.strip().endswith("lock.timeout"), err


HEARD_WITHIN = WITHIN
"""How long a test that only the watch can satisfy waits for one delivery. FSEvents has gone more
than 10 s without reporting to a loaded process (#448, and three of these tests in one run on
load-flakes' branch), so this is the repository's wait for a condition, not a bound on delivery:
how fast the watch delivers is what BOUND checks (load-flakes design D5)."""


@pytest.mark.timing_sensitive
def test_another_processs_write_wakes_this_processs_subscription(
    tmp_path: Path, writer: Writer
) -> None:
    # The poll and the check are far longer than the test, so only a notification can wake it. The
    # delivery is held to the OS's own report of the write (fix-queue-flakes D5, D8), so an OS
    # silent under load fails as the OS's (#783). The writer is another process, and only its
    # append's own start begins the clock: its lock, dotfiles and events/ come before (#775). The
    # witness moves nearer events/ as the store does, or on Linux and Windows it would never hear
    # the append in it (#803 review).
    store = shared_store(
        tmp_path,
        lambda: load_vcs("files", tmp_path),
        poll_seconds=WATCH_ONLY_SECONDS,
        check_seconds=WATCH_ONLY_SECONDS,
    )
    recorder = TextApplicationRecorder(store)
    received: list[Notification] = []
    heard = Heard()
    with recorder.subscribe(gt=0) as subscription:

        def first() -> None:
            # A skip or failure stops the subscription before anything arrives: its iterator then
            # ends, and the reader ends with it rather than raising in its thread.
            for notification in subscription:
                received.append(notification)
                heard.set()
                return

        reader = threading.Thread(target=first, daemon=True)
        reader.start()
        with os_reports(nearest_existing(store.events_dir), toward=store.events_dir) as reports:
            writer.record()
            writer.appended_at()
            assert writer.began is not None
            delivered(heard, reports, writer.began)
        reader.join(timeout=HEARD_WITHIN)
        subscription.stop()
    assert [n.id for n in received] == [1]


def test_recording_in_a_git_theatre_leaves_no_lock_or_local_file_for_git_to_see(
    tmp_path: Path,
) -> None:
    repo = make_repo(tmp_path)
    store = open_store(repo.path, GitAdapter(repo.path, source=repo.env))
    store.insert([event(uuid4(), 1)])
    status = repo.git("status", "--porcelain", "--untracked-files=all", "--ignored=no")
    paths = {line[3:] for line in status.splitlines()}
    assert ".troupe/.gitignore" in paths
    assert any(p.startswith(".troupe/events/") and p.endswith(".jsonl") for p in paths)
    assert not any("local" in p or p.endswith(".lock") for p in paths)


# Subscriptions across processes (spec: event-store, "A subscription delivers other writers'
# events as they're recorded", "A subscription that can only poll says so", "A subscription that
# finds it missed an event says so"; watch-event-segments design D3 to D5, D7).

TIMED_WRITER = """
import sys, time
from pathlib import Path
from uuid import UUID, uuid4
sys.path.insert(0, {tests!r})
from storetesting import event
from troupe.core.vcs import load_vcs
import troupe_store_text.store as text_store

append = text_store.append_bytes

def timed(path, data, *args, **kwargs):
    print("APPENDING", repr(time.time()), flush=True)
    result = append(path, data, *args, **kwargs)
    print("APPENDED", repr(time.time()), flush=True)
    return result

text_store.append_bytes = timed
theatre = Path({theatre!r})
store = text_store.TextStore(theatre, load_vcs("files", theatre))
stream = uuid4()
for version, _ in enumerate(sys.stdin, start=1):
    time.sleep(0.1)
    store.insert([event(stream, version)])
    print("recorded", flush=True)
"""
"""Records one event per line read, in one session (so the first creates a segment and later ones
append to it), printing the wall-clock time each segment append began and returned (design D7).
A report from the append's start on is of the segment itself: the store's lock, its dotfiles and
``events/`` all come before it (fix-queue-flakes D10)."""


class Writer:
    def __init__(self, theatre: Path) -> None:
        code = TIMED_WRITER.format(tests=TESTS, theatre=str(theatre))
        self.process = subprocess.Popen(
            [sys.executable, "-c", code],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.began: float | None = None  # when the last recording's append began
        self._lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        """Each line the writer prints, onto ``_lines``, so a wait for one is bounded; then ""
        once its output ends."""
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._lines.put(line)
        self._lines.put("")

    def record(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write("record\n")
        self.process.stdin.flush()

    def appended_at(self, within: float = WITHIN) -> float:
        """When the last recording's append returned, once it has been recorded: the writer's
        own report, waited for up to ``within`` so a stalled writer fails as the writer (#806)."""
        deadline = time.monotonic() + within
        appended: float | None = None
        while (line := self._line(deadline)) != "recorded\n":
            if line.startswith("APPENDING "):
                self.began = float(line.split()[1])
                continue
            assert line.startswith("APPENDED "), (line, self.stderr())
            appended = float(line.split()[1])
        assert appended is not None
        return appended

    def _line(self, deadline: float) -> str:
        try:
            line = self._lines.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            raise AssertionError(
                "the writer process hadn't reported its append within its wait: the writer "
                "stalled, not the store"
            ) from None
        assert line, ("the writer's output ended before it reported its append", self.stderr())
        return line

    def stderr(self) -> str:
        return self.process.stderr.read() if self.process.stderr else ""

    def close(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()
        assert self.process.wait(timeout=WITHIN) == 0, self.stderr()


@pytest.fixture
def writer(tmp_path: Path) -> Iterator[Writer]:
    process = Writer(tmp_path)
    yield process
    process.close()


class Silent(watching._Backend):
    """A watch that is set up but never reports, as on a file system that doesn't deliver."""

    def __init__(self) -> None:
        self._stop = threading.Event()

    def wait(self, timeout: float | None) -> bool:
        self._stop.wait(timeout)
        return False

    def interrupt(self) -> None:
        self._stop.set()

    def release(self) -> None:
        pass


def silent(directory: Path) -> DirectoryWatch:
    return DirectoryWatch(directory, Silent())


def refusing(directory: Path) -> DirectoryWatch:
    raise WatchUnavailableError(directory, "the platform refused (a test)")


def delays(store: TextStore, heard: Heard, writer: Writer) -> list[float]:
    """How long each event the writer records takes to reach the listener, from the OS's own
    report of its append, on a watch of its own: five, then more while none is under BOUND
    (``watched_delays``). Each must arrive, and be the one event the store's order gained. Each
    delivery is waited for against that report (``delivered``, fix-queue-flakes D5): a store that
    misses it fails, and an OS that stays silent skips as the OS's (#775, D9). Timing from the
    report keeps fseventsd's lag out of the store's delay (D10, #801)."""

    def measure() -> float:
        before = store.max_notification_id() or 0
        heard.clear()
        with os_reports(store.events_dir) as reports:
            started = time.time()  # before the append, so a report before it returns counts
            writer.record()
            writer.appended_at()
            delay = from_report(delivered(heard, reports, started), reports, started)
        assert store.max_notification_id() == before + 1
        return delay

    return watched_delays(measure)


class Recording:
    """What a store's subscription did (design D2 of windows-slow-stretch): each wait it made
    between polled looks, as the number of looks before it and its timeout, and each look, as when
    it started (by ``time.time()``, the clock the writer prints) and whether it delivered."""

    def __init__(self) -> None:
        self.waits: list[tuple[int, float | None]] = []
        self.looks: list[tuple[float, bool]] = []
        self._changed = threading.Condition()

    def looked(self, started: float, delivered: bool) -> None:
        with self._changed:
            self.looks.append((started, delivered))
            self._changed.notify_all()

    def wait_for_looks(self, count: int, timeout: float) -> bool:
        with self._changed:
            return self._changed.wait_for(lambda: len(self.looks) >= count, timeout)

    def wait_for_deliveries(self, count: int, timeout: float) -> bool:
        with self._changed:
            return self._changed.wait_for(lambda: len(self.deliveries()) >= count, timeout)

    def deliveries(self) -> list[int]:
        """The indexes of the looks that delivered."""
        return [index for index, (_, delivered) in enumerate(self.looks) if delivered]

    def waits_before_each_polled_look(self) -> list[int]:
        """How many waits came just before each look from the first wait on: polling waits once
        before each look."""
        if not self.waits:
            return []
        marks = [looks_before for looks_before, _ in self.waits]
        return [marks.count(look) for look in range(marks[0], len(self.looks))]

    def first_look_after(self, moment: float) -> int:
        """The index of the first look that started after ``moment``, or past the last look."""
        return next(
            (index for index, (started, _) in enumerate(self.looks) if started > moment),
            len(self.looks),
        )


def recorded(store: TextStore, monkeypatch: pytest.MonkeyPatch) -> Recording:
    """Record ``store``'s subscription from its start: call before ``listen``."""
    recording = Recording()

    class Waits(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            recording.waits.append((len(recording.looks), timeout))
            return super().wait(timeout)

    class Subscription(store_module._Subscription):
        def __init__(self, store: TextStore) -> None:
            super().__init__(store)
            self._stopped = Waits()

    deliver = store._deliver

    def look() -> bool:
        started = time.time()
        delivered = deliver()
        recording.looked(started, delivered)
        return delivered

    monkeypatch.setattr(store_module, "_Subscription", Subscription)
    monkeypatch.setattr(store, "_deliver", look)
    return recording


@dataclass(frozen=True)
class Polled:
    appended: float
    """When the writer's append returned."""
    delay: float
    """From then until the listener woke."""
    look: int
    """The index of the recorded look that delivered it."""


def polled(
    store: TextStore, heard: Heard, writer: Writer, recording: Recording, count: int = 5
) -> list[Polled]:
    """Each of ``count`` events the writer records, as ``delays()`` measures them (each must arrive
    and be the one event the store's order gained), with the look that delivered it. The writer's
    own report of its append comes first, so a stalled writer fails as the writer; then the
    delivery, timed to when the store told the listener (``Heard.at``). Each is waited for up to
    WITHIN: the poll's timing is what the look index and the median check (#806)."""
    measured: list[Polled] = []
    for _ in range(count):
        before = store.max_notification_id() or 0
        delivered = len(recording.deliveries())
        heard.clear()
        writer.record()
        appended = writer.appended_at()
        assert heard.wait(WITHIN), f"the store delivered nothing within {WITHIN:g}s of the append"
        assert heard.at is not None
        # The listener is told inside the look, before the look is recorded as delivering.
        assert recording.wait_for_deliveries(delivered + 1, WITHIN), recording.looks
        measured.append(Polled(appended, heard.at - appended, recording.deliveries()[delivered]))
        assert store.max_notification_id() == before + 1
    return measured


@pytest.mark.timing_sensitive
def test_another_processs_events_each_reach_a_listener_the_fastest_under_the_bound(
    tmp_path: Path, writer: Writer
) -> None:
    writer.record()  # the segment and events/ exist before listening; later events append
    writer.appended_at()
    store = store_for(tmp_path, poll_seconds=WATCH_ONLY_SECONDS, check_seconds=WATCH_ONLY_SECONDS)
    with listened(store) as heard:
        woken = delays(store, heard, writer)
    # Poll and check come after the test (WATCH_ONLY_SECONDS), so every delivery was the watch's.
    # The fastest shows it delivers promptly, measured past a slow stretch (#159); the median of
    # the first five allows a loaded machine's slow stretch (#100, #89).
    assert min(woken) < BOUND, woken
    assert statistics.median(woken[:5]) < BOUND + STALL_SECONDS, woken


@pytest.mark.timing_sensitive
def test_the_first_event_reaches_a_listener_that_subscribed_before_events_existed(
    tmp_path: Path, writer: Writer
) -> None:
    store = store_for(tmp_path, poll_seconds=WATCH_ONLY_SECONDS, check_seconds=WATCH_ONLY_SECONDS)
    assert not store.events_dir.exists()
    # The store watches the nearest existing ancestor until events/ is made, then moves nearer, and
    # so does the OS's own report (fix-queue-flakes D5, D8): an OS silent under load fails as the
    # OS's (#783). A report from before the append began is of the writer's lock, dotfiles or
    # events/, which come first: only the append's own start begins the clock (#775). The witness
    # moves with the store, or on Linux and Windows it would never hear the append (#803 review).
    with (
        listened(store) as heard,
        os_reports(nearest_existing(store.events_dir), toward=store.events_dir) as reports,
    ):
        writer.record()
        writer.appended_at()
        assert writer.began is not None
        delivered(heard, reports, writer.began)
        assert store.max_notification_id() == 1


@pytest.mark.timing_sensitive
def test_a_listened_store_reads_a_segment_only_when_its_watch_reports_a_change(
    tmp_path: Path, writer: Writer, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A report may come late, well after the change it reports (#452): a read that follows one is
    # allowed, and a read with no report since the last read was made on a timer.
    writer.record()
    writer.appended_at()
    store = store_for(tmp_path, poll_seconds=60, check_seconds=60)
    reports = watch_reports(monkeypatch, tmp_path)
    looks: list[float] = []
    subscribed: list[float] = []  # the reads the subscription thread made
    sizes = store._sizes

    def counted() -> dict[str, int]:
        looks.append(time.monotonic())
        if threading.current_thread().name == "troupe-subscription":
            subscribed.append(looks[-1])
        return sizes()

    monkeypatch.setattr(store, "_sizes", counted)
    with listened(store):
        # Listening reads in listen() itself, then its thread reads once more when it starts, after
        # the stream's start, which can take seconds under load (#781). Wait for the thread's own
        # read, then for a fresh watch's spurious wakes to end.
        wait_until(lambda: bool(subscribed), "the subscription thread's first read")
        settle(looks)
        quiet = time.monotonic()
        time.sleep(2)
        assert unprompted(looks, reports, quiet) == [], (looks, reports)


@pytest.mark.timing_sensitive
def test_a_refused_watch_falls_back_to_an_announced_poll_at_its_interval_and_delivers_at_next_look(
    tmp_path: Path, writer: Writer, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = store_for(tmp_path, poll_seconds=0.2, check_seconds=60, watcher=refusing)
    recording = recorded(store, monkeypatch)
    with listened(store) as heard:
        [notice] = [n for n in store.notices() if n.code == "events.subscription-polling"]
        assert notice.details["reason"] == "watch-refused"
        assert "the platform refused (a test)" in notice.details["detail"]
        assert notice.path == str(store.events_dir.absolute())
        check_notice(notice.to_data())
        events = polled(store, heard, writer, recording)
        waits = recording.waits_before_each_polled_look()
        assert len(waits) >= 5, (recording.waits, recording.looks)
        assert set(waits) == {1}, (recording.waits, recording.looks)
        assert {timeout for _, timeout in recording.waits} == {0.2}, recording.waits
        for polled_event in events:
            assert polled_event.look <= recording.first_look_after(polled_event.appended), (
                polled_event,
                recording.looks,
            )
        assert statistics.median(e.delay for e in events) < 0.2 + STALL_SECONDS, events
        codes = [n.code for n in store.notices()]
        assert codes.count("events.subscription-polling") == 1  # it lasts as the polling does
    assert "events.subscription-polling" not in [n.code for n in store.notices()]


@pytest.mark.timing_sensitive
def test_a_watch_that_never_reports_is_caught_by_the_check_then_the_store_polls(
    tmp_path: Path, writer: Writer, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer.record()
    writer.appended_at()
    watch_waits: list[float | None] = []

    class Timed(Silent):
        """The silent watch, recording each wait's timeout: the check's interval is its bound."""

        def wait(self, timeout: float | None) -> bool:
            watch_waits.append(timeout)
            return super().wait(timeout)

    check_seconds = 1.0
    store = store_for(
        tmp_path,
        poll_seconds=0.2,
        check_seconds=check_seconds,
        watcher=lambda directory: DirectoryWatch(directory, Timed()),
    )
    recording = recorded(store, monkeypatch)
    with listened(store) as heard:
        assert "events.subscription-polling" not in [n.code for n in store.notices()]
        # The subscription delivers once as it starts, for writes made while its watch was set up.
        # Recording before that has run would let it deliver this event, and no check would miss it.
        assert recording.wait_for_looks(1, WITHIN), (
            "the subscription never made its start-up delivery"
        )
        delivered = len(recording.deliveries())
        writer.record()
        appended = writer.appended_at()
        assert heard.wait(WITHIN)
        # Only the check can deliver it (load-bound-flakes-sweep D8): the look that did was the
        # first after the append, made by the watch's loop before any poll, and the watch never
        # waited longer than the check's interval. Its looks show that, where a clock would also
        # count the time load took.
        assert recording.wait_for_deliveries(delivered + 1, WITHIN), recording.looks
        delivering = recording.deliveries()[delivered]
        assert delivering <= recording.first_look_after(appended), (appended, recording.looks)
        assert all(looks_before > delivering for looks_before, _ in recording.waits), (
            delivering,
            recording.waits,
        )
        assert watch_waits, "the watch never waited"
        assert all(t is not None and t <= check_seconds for t in watch_waits), watch_waits
        # The event is delivered at once; the store falls back once the watch has had a grace
        # period to report it late.
        deadline = time.monotonic() + WITHIN
        while not (
            polling := [n for n in store.notices() if n.code == "events.subscription-polling"]
        ):
            assert time.monotonic() < deadline, "the store never said it was polling"
            time.sleep(0.1)
        [notice] = polling
        assert notice.details["reason"] == "watch-missed-write"
        check_notice(notice.to_data())
        events = polled(store, heard, writer, recording)
        waits = recording.waits_before_each_polled_look()
        assert len(waits) >= 5, (recording.waits, recording.looks)
        assert set(waits) == {1}, (recording.waits, recording.looks)
        assert {timeout for _, timeout in recording.waits} == {0.2}, recording.waits
        for polled_event in events:
            assert polled_event.look <= recording.first_look_after(polled_event.appended), (
                polled_event,
                recording.looks,
            )
        assert statistics.median(e.delay for e in events) < 0.2 + STALL_SECONDS, events


def test_a_watch_that_reports_an_event_just_after_a_check_found_it_isnt_counted_as_missing(
    tmp_path: Path, writer: Writer, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer.record()
    writer.appended_at()
    manual = Manual()
    store = store_for(
        tmp_path,
        poll_seconds=60,
        check_seconds=0.5,
        watcher=lambda directory: DirectoryWatch(directory, manual),
    )
    recording = recorded(store, monkeypatch)
    # The grace is the product's to choose; the test gives the late report the allowance, so
    # it's the order (found by the check, then reported) that decides, not how soon this
    # thread runs again (load-bound-flakes-sweep R15).
    monkeypatch.setattr(store_module, "_REPORT_GRACE_SECONDS", WITHIN)
    grace_started = threading.Event()
    graced: queue.Queue[bool] = queue.Queue()
    reports_late = store_module._Subscription._reports_late

    def watched_for_a_late_report(
        self: store_module._Subscription, current: DirectoryWatch
    ) -> bool:
        grace_started.set()
        late = reports_late(self, current)
        graced.put(late)
        return late

    monkeypatch.setattr(store_module._Subscription, "_reports_late", watched_for_a_late_report)
    with listened(store) as heard:
        # The start-up delivery has the first event: what's heard next is the check's.
        assert recording.wait_for_looks(1, WITHIN), (
            "the subscription never made its start-up delivery"
        )
        heard.clear()
        writer.record()
        writer.appended_at()
        assert heard.wait(WITHIN)  # the check found it before the watch reported it
        assert grace_started.wait(WITHIN), "the check never waited for a late report"
        manual.reported.set()  # the notification arrives late, within the grace period
        assert graced.get(timeout=WITHIN), "the late report wasn't taken as the watch's"
        assert "events.subscription-polling" not in [n.code for n in store.notices()]
