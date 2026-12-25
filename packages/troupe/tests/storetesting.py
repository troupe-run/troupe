"""Helpers for the text event store's tests: theatres, events and snapshots of their files."""

import hashlib
import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from eventsourcing.domain import Aggregate
from eventsourcing.domain import event as aggregate_event
from eventsourcing.persistence import StoredEvent

import core_allowance
from gitrepo import Repo
from troupe.core import strict_json
from troupe.core.events import EventStore
from troupe.core.vcs import Vcs, load_vcs
from troupe.platform import watching
from troupe.platform.errors import WatchDirectoryMissingError
from troupe.platform.watching import DirectoryWatch
from troupe_store_text.store import TextStore
from troupe_vcs_git import GitAdapter


def event(stream: UUID | str, version: int, **payload: object) -> StoredEvent:
    """A stored event whose state is canonical JSON, as troupe's own events are."""
    state = strict_json.dumps({"timestamp": "t", **payload}).encode("utf-8")
    return StoredEvent(
        originator_id=stream, originator_version=version, topic="tests:E", state=state
    )


def fresh_store(theatre: Path, vcs: Vcs | None = None, **options: float) -> TextStore:
    """A store that reads the theatre's files from scratch, as a new process would."""
    return TextStore(theatre, vcs or load_vcs("files", theatre), **options)  # type: ignore[arg-type]


def snapshot(directory: Path) -> dict[str, str]:
    """Every file under ``directory``, with a hash of its bytes."""
    if not directory.exists():
        return {}
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def segments(theatre: Path) -> list[Path]:
    return sorted((theatre / ".troupe" / "events").glob("*.jsonl"))


def new_stream() -> UUID:
    return uuid4()


class Counter(Aggregate):
    """A small aggregate for tests: a value that can be set."""

    @aggregate_event("Created")
    def __init__(self, value: int = 0) -> None:
        self.value = value

    @aggregate_event("Set")
    def set(self, value: int) -> None:
        self.value = value


ADA = {"TROUPE_ACTOR": "human:ada@example.com"}


def files_service(
    theatre: Path, env: dict[str, str] | None = None, **options: object
) -> EventStore:
    """The event-store service over a theatre with no version control, acting as Ada."""
    vcs = load_vcs("files", theatre)
    return EventStore(theatre, vcs=vcs, recorder=TextStore(theatre, vcs), env=env or ADA, **options)  # type: ignore[arg-type]


def git_service(repo: Repo, env: dict[str, str] | None = None, **store: Any) -> EventStore:  # noqa: ANN401
    """The event-store service over a git theatre, with git isolated from this machine. ``store``
    passes options to the text store (poll_seconds, check_seconds, watcher)."""
    vcs = GitAdapter(repo.path, source=repo.env)
    recorder = TextStore(repo.path, vcs, **store)
    return EventStore(repo.path, vcs=vcs, recorder=recorder, env=env or ADA)


SETTLE = 1.5
"""Seconds of quiet that end a new watch's spurious wakes. FSEvents reports a directory made just
before it is watched: measured locally in 26 of 30 fresh directories, up to 0.49 s after the watch
started, and CI runners are slower (a 0.3 s settle failed there once)."""


WITHIN = core_allowance.WITHIN
"""Seconds a test waits for a condition before failing: far past what a loaded machine takes, and
bounded, since nothing else stops a test that waits (quiet-run-under-load design D3). The shared
allowance, 30 unless TROUPE_TEST_ALLOWANCE says otherwise (load-bound-flakes-sweep design D1)."""

OS_REPORT_WITHIN = 4 * WITHIN
"""How long a test waits for the OS's own report of a change on a watch (#775, owner decision
2026-12-13; #783, coordinator decision 2026-12-14; fix-queue-flakes design D5, D8, D9). The OS
promises no bound: FSEvents has gone more than 120 s without reporting to a loaded process. So this
isn't a bound on troupe, which is held to WITHIN or BOUND from the report, but the point past which
a test whose independent witness watch heard nothing either skips, naming the OS (``os_silent``)."""


def os_silent(directory: Path, who: str) -> str:
    """Why a test skips when the OS reported nothing on ``directory`` for OS_REPORT_WITHIN after a
    change, on troupe's watch and on an independent second watch alike: the OS's silence, not a
    lost change, and not ``who`` (fix-queue-flakes D9, owner decision 2026-12-14)."""
    return (
        f"the OS reported nothing on {who} or on a second, independent watch of {directory} "
        f"within {OS_REPORT_WITHIN} s of the change (FSEvents' fseventsd on macOS): the OS was "
        "silent past what a loaded machine takes, so nothing about troupe was measured "
        "(#775, #783, #798)"
    )


BOUND = 0.25
"""Seconds within which a watched delivery must arrive: a quarter of the 1 s subscription poll the
watch replaces."""

FOLLOW_BOUND = 0.5
"""Seconds within which following a run's logs must show an event another process records: BOUND
for the store's delivery, plus following's own hops (waking its event loop, and re-reading the run
in a worker thread). 0.5 s is what the runs spec has promised since watch-event-segments. In a quiet
moment it holds on a loaded Windows runner: in two of #227's three failures the first event took
0.17 s and 0.18 s. Like BOUND, only the fastest delivery must meet it (watched_delays)."""

STALL_SECONDS = 5.0
"""How much a loaded machine may add to a timed delivery beyond its interval: to a delivery that
happens once, which a median can't cover, and to the median of polled or watched deliveries, where
a slow stretch can cover most of the samples (#91, #100). One scheduling stall has taken 1.06 s in
CI (#81) and 3.40 s locally; #91's slow stretch had a median of 0.52 s, and #100's Windows runs
gave watched medians of 0.40 s and 0.52 s. Well inside each test's wait for a delivery, which is
what fails a store that never delivers."""

SLOW_STRETCH_SECONDS = 2 * WITHIN
"""How long a slow stretch the watched-delivery tests ride out before the fastest delivery must be
under BOUND (listener-bound-on-windows design D1). A slow stretch can cover every one of five
deliveries: on Windows CI all five took 0.78 s to 2.17 s once, and 0.38 s to 0.82 s another time
(#159), about 7 s of deliveries at most, while another worker's 56 s test loaded the runner. A watch
that is slow by design is slow every time, so it still fails once this has passed."""


def watched_delays(
    measure: Callable[[], float],
    *,
    clock: Callable[[], float] = time.monotonic,
    slow_stretch: float = SLOW_STRETCH_SECONDS,
    bound: float = BOUND,
) -> list[float]:
    """Each delay ``measure`` returns: five, then one at a time while none is under ``bound``,
    until ``slow_stretch`` seconds have passed since the first started (listener-bound-on-windows
    design D1). A quiet machine measures five; a loaded one measures until its slow stretch
    passes."""
    started = clock()
    delays = [measure() for _ in range(5)]
    while min(delays) >= bound and clock() - started < slow_stretch:
        delays.append(measure())
    return delays


MEASURE_WITHIN = OS_REPORT_WITHIN + WITHIN
"""The longest one measured delivery can take: the OS's own report, then the delivery after it
(``within_os_report``, fix-queue-flakes D5)."""


def watch_only_seconds(measure_within: float) -> float:
    """A poll and check interval past anything a watched-delivery test can last, when one
    measurement takes at most ``measure_within``, so only the watch can deliver in it.
    ``watched_delays`` takes five measurements whatever the clock says, then starts more only
    within the slow stretch's budget: so the measuring ends within the longer of five measurements
    and the budget plus one. With WITHIN to spare, the first poll or check comes after the test. A
    passing test is as fast as before: the interval only has to be out of reach."""
    return max(5 * measure_within, SLOW_STRETCH_SECONDS + measure_within) + WITHIN


WATCH_ONLY_SECONDS = watch_only_seconds(MEASURE_WITHIN)
"""The interval for a test whose measurement is one delivery held to the OS's report (780 s)."""


class OsReports:
    """The OS's own reports of changes in ``directory``, on a watch independent of the store's:
    each one's ``time.time()``. Close it to end the watch and its thread.

    Given ``toward``, a directory under ``directory`` that doesn't exist yet, the witness moves its
    watch nearer ``toward`` as each report finds a nearer directory made, as the store moves its own
    (``TextStore._watch_nearest``, ``_rearm``). A watch sees only its directory's own entries on
    Linux (inotify) and Windows (``ReadDirectoryChangesW`` without its subtree), so a witness left
    on an ancestor never hears a write in ``toward`` there (#803 review). The move counts as a
    report: a change made in the new directory before its watch was armed is one the new watch
    can't report, and the store, moving on the same report, reads then and finds it."""

    def __init__(self, directory: Path, toward: Path | None = None) -> None:
        self.directory = directory
        self._toward = toward
        self._watch = watching.watch(directory)
        self._watches = [self._watch]
        self._closed = False
        self._lock = threading.Lock()
        self._times: list[float] = []
        self._changed = threading.Condition()
        self._thread = threading.Thread(target=self._run, daemon=True, name="os-reports")
        self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                changed = self._watch.wait(None)
            except WatchDirectoryMissingError:
                return
            if not changed:  # closed
                return
            self._report()
            # Look again after each move: a directory made before the new watch was armed is one
            # it can't report.
            while self._move_nearer():
                pass

    def _report(self) -> None:
        with self._changed:
            self._times.append(time.time())
            self._changed.notify_all()

    def _move_nearer(self) -> bool:
        """Watch the directory nearest ``toward`` that exists, if it's nearer than the one watched;
        whether the watch moved. The move's report is made before ``directory`` names the new one,
        so a time taken once it does comes after every move's report."""
        if self._toward is None:
            return False
        nearest = nearest_existing(self._toward)
        if nearest == self.directory:
            return False
        try:
            nearer = watching.watch(nearest)
        except WatchDirectoryMissingError:  # removed again; the next report looks again
            return False
        self._report()
        with self._lock:
            if self._closed:
                nearer.close()
                return False
            current, self._watch, self.directory = self._watch, nearer, nearest
            self._watches.append(nearer)
        current.close()
        return True

    def since(self, at: float) -> list[float]:
        """The reports made at or after ``at``."""
        with self._changed:
            return [t for t in self._times if t >= at]

    def first(self, since: float, until: float) -> float | None:
        """The first report made at or after ``since``, waiting for it until ``until`` (both by
        ``time.time()``); None if none has come by then."""
        with self._changed:
            while True:
                reported = [t for t in self._times if t >= since]
                if reported:
                    return reported[0]
                left = until - time.time()
                if left <= 0:
                    return None
                self._changed.wait(left)

    def is_witness(self, watch: DirectoryWatch) -> bool:
        """Whether ``watch`` is this witness's own, rather than one of troupe's."""
        return any(watch is own for own in self._watches)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            current = self._watch
        current.close()
        self._thread.join(WITHIN)


@contextmanager
def os_reports(directory: Path, toward: Path | None = None) -> Iterator[OsReports]:
    reports = OsReports(directory, toward)
    try:
        yield reports
    finally:
        reports.close()


def nearest_existing(directory: Path) -> Path:
    """``directory``, or while it doesn't exist yet, its nearest existing ancestor: where the store
    watches before its segments directory is made (``TextStore._watch_nearest``), and so where the
    OS's report of the first change in it comes."""
    while not directory.exists():
        directory = directory.parent
    return directory


def within_os_report(
    arrived: Callable[[], bool],
    reports: OsReports,
    since: float,
    *,
    who: str,
    detail: Callable[[], str] | None = None,
) -> None:
    """Return once ``arrived`` (which may block briefly) says the change made from ``since`` on
    has reached ``who``. The real condition is the OS's own report of the change on ``reports``, a
    witness watch independent of ``who``'s (fix-queue-flakes D5, D8, D9): ``who`` gets WITHIN from
    the witness's first report made at or after ``since``, and fails as its own if nothing has
    arrived by then. A report from before ``since`` may be of an earlier change, so it doesn't start
    the clock. If the witness hears nothing for OS_REPORT_WITHIN either, the OS was silent, and the
    test skips naming it (owner decision 2026-12-14): a change only ``who`` missed still fails.
    Any report wakes ``who``'s own watch too, and a read then finds the change. ``detail``, if
    given, adds what ``who`` did meanwhile to a failure, to tell where the change stopped."""
    os_deadline = since + OS_REPORT_WITHIN
    while not arrived():
        now = time.time()
        reported = reports.since(since)
        if reported:
            assert now < reported[0] + WITHIN, (
                f"{who} delivered nothing within {WITHIN} s of the OS's own report of the change "
                f"on {reports.directory} ({reported[0] - since:.3f} s after the write)"
                + (f"; {detail()}" if detail is not None else "")
            )
        elif now >= os_deadline:
            pytest.skip(os_silent(reports.directory, who))


def from_report(at: float, reports: OsReports, since: float) -> float:
    """How long after the OS reported the change made from ``since`` on ``at`` came: a delivery's
    delay without the OS's own lag, timed from the witness watch's first report of the change
    (fix-queue-flakes D10, owner decision 2026-12-15). Taking ``since`` before the change begins
    keeps a report that comes before the writer's call returns. The witness's own thread may record
    its report after troupe's delivery: troupe then added nothing measurable, so the delay is 0. If
    the witness reports nothing for OS_REPORT_WITHIN, the delivery can't be timed from the OS, and
    the test skips naming the OS's silence (D9)."""
    reported = reports.first(since, since + OS_REPORT_WITHIN)
    if reported is None:
        pytest.skip(
            f"the witness watch of {reports.directory} reported nothing within "
            f"{OS_REPORT_WITHIN} s of a change troupe delivered (FSEvents' fseventsd on macOS), "
            "so the delivery can't be timed from the OS's report: the OS was silent (#800, #801)"
        )
    return max(0.0, at - reported)


def heard(watched: DirectoryWatch, witness: OsReports, since: float) -> None:
    """Return once ``watched`` reports the change made from ``since`` on, held to ``witness``'s
    report of it (``within_os_report``): a raw-watch test's wait, with a second watch on the same
    directory as the witness that tells the OS's silence from a change troupe's watch missed."""
    within_os_report(
        lambda: watched.wait(0.05), witness, since, who=f"troupe's watch of {watched.directory}"
    )


def wait_until(condition: Callable[[], bool], what: str) -> None:
    """Return once ``condition`` holds; fail naming ``what`` if it doesn't within WITHIN seconds."""
    deadline = time.monotonic() + WITHIN
    while not condition():
        assert time.monotonic() < deadline, f"{what} didn't happen within {WITHIN} s"
        time.sleep(0.05)


def settle(looks: list[float]) -> None:
    """Return once nothing has been added to ``looks`` (each a ``time.monotonic()``) for SETTLE
    seconds, so a fresh watch's spurious wakes are over (quiet-run-under-load design D2). Fails if
    the store never goes that long without a look within WITHIN seconds."""
    started = time.monotonic()
    wait_until(
        lambda: time.monotonic() - max(looks, default=started) >= SETTLE,
        f"{SETTLE} s without the store reading a segment",
    )


def watch_reports(monkeypatch: pytest.MonkeyPatch, theatre: Path) -> list[float]:
    """Record the ``time.monotonic()`` of every wait on a watch of ``theatre`` or a directory in it
    that reports a change, from now until the test ends. Other watches in the process don't count,
    so they can't excuse a read in ``unprompted``."""
    reports: list[float] = []
    wait = DirectoryWatch.wait

    def recorded(self: DirectoryWatch, timeout: float | None) -> bool:
        changed = wait(self, timeout)
        if changed and self.directory.is_relative_to(theatre):
            reports.append(time.monotonic())
        return changed

    monkeypatch.setattr(DirectoryWatch, "wait", recorded)
    return reports


def unprompted(looks: list[float], reports: list[float], since: float) -> list[float]:
    """The looks from ``since`` on with no watch report after the look before them (load-flakes
    design D6). A store reads once on each report, which the OS may make well after the change
    it reports: FSEvents, under load, more than SETTLE seconds after (#452). So a look that
    follows a report says nothing about the store; one that doesn't was made on a timer."""
    found: list[float] = []
    previous = -math.inf
    for look in sorted(looks):
        if look >= since and not any(previous < report <= look for report in reports):
            found.append(look)
        previous = look
    return found
