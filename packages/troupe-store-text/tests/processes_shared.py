"""What test_processes.py and test_processes_unit.py share."""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from storetesting import WITHIN
from troupe.core.vcs import load_vcs
from troupe.platform import watching
from troupe.platform.errors import WatchDirectoryMissingError
from troupe_store_text.store import TextStore

OS_REPORT_WITHIN = 120.0
"""How long a test that holds the store to the OS's own report waits for that report (#775, owner
decision 2026-12-13; fix-queue-flakes design D5). The OS promises no bound: FSEvents has gone more
than 30 s without reporting to a loaded process. So this isn't a bound on the store, which gets
WITHIN from the report, but the point past which a silent OS fails the test, named as the OS's."""


def outcome(stdout: str) -> str:
    """A child's outcome: its last line. Every earlier line must be a lock-wait announcement,
    which the spec requires of a writer that waits ("Writers wait for each other, bounded and
    announced")."""
    *announcements, last = stdout.strip().splitlines()
    for line in announcements:
        assert line.startswith("waiting "), f"unexpected output before the outcome: {line!r}"
    return last


class Heard(threading.Event):
    """A listener that notes when the store first told it (``time.time()``, the clock the writer
    prints) since it was last cleared, so a delay is measured to the delivery, not to the look."""

    def __init__(self) -> None:
        super().__init__()
        self._stamping = threading.Lock()
        self.at: float | None = None

    def set(self) -> None:
        with self._stamping:
            if self.at is None:
                self.at = time.time()
        super().set()

    def clear(self) -> None:
        with self._stamping:
            self.at = None
        super().clear()


class OsReports:
    """The OS's own reports of changes in ``directory``, on a watch independent of the store's:
    each one's ``time.time()``. Close it to end the watch and its thread."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._watch = watching.watch(directory)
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
            with self._changed:
                self._times.append(time.time())
                self._changed.notify_all()

    def since(self, at: float) -> list[float]:
        """The reports made at or after ``at``."""
        with self._changed:
            return [t for t in self._times if t >= at]

    def close(self) -> None:
        self._watch.close()
        self._thread.join(WITHIN)


@contextmanager
def os_reports(directory: Path) -> Iterator[OsReports]:
    reports = OsReports(directory)
    try:
        yield reports
    finally:
        reports.close()


def delivered(heard: Heard, reports: OsReports, appended: float) -> float:
    """When the store told ``heard`` of a change whose write returned at ``appended``. The real
    condition is the OS's own report of the change (fix-queue-flakes D5): the store gets WITHIN
    from the first one made at or after ``appended``, and fails as the store's if it hasn't
    delivered by then. A report from before ``appended`` may be of an earlier change, so it
    doesn't start the store's clock. An OS that reports nothing for OS_REPORT_WITHIN fails as the
    OS's silence. Any report wakes the store's own watch too, and a read then finds the change."""
    os_deadline = appended + OS_REPORT_WITHIN
    while not heard.wait(0.05):
        now = time.time()
        reported = reports.since(appended)
        if reported:
            assert now < reported[0] + WITHIN, (
                f"the store delivered nothing within {WITHIN} s of the OS's own report of the "
                f"change on {reports.directory} ({reported[0] - appended:.3f} s after the write)"
            )
        else:
            assert now < os_deadline, (
                f"the OS reported nothing on its own watch of {reports.directory} within "
                f"{OS_REPORT_WITHIN} s of the write (FSEvents' fseventsd on macOS): the OS was "
                "silent, not the store (#775)"
            )
    assert heard.at is not None
    return heard.at


@contextmanager
def listened(store: TextStore) -> Iterator[Heard]:
    heard = Heard()
    store.listen(heard)
    try:
        yield heard
    finally:
        store.unlisten(heard)


def store_for(theatre: Path, **options: object) -> TextStore:
    return TextStore(theatre, load_vcs("files", theatre), **options)  # type: ignore[arg-type]


class Manual(watching._Backend):
    """A watch that reports a change only when the test says so."""

    def __init__(self) -> None:
        self.reported = threading.Event()
        self._stopped = False

    def wait(self, timeout: float | None) -> bool:
        changed = self.reported.wait(timeout)
        self.reported.clear()
        return changed and not self._stopped

    def interrupt(self) -> None:
        self._stopped = True
        self.reported.set()

    def release(self) -> None:
        pass
