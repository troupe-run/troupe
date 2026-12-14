"""What test_processes.py and test_processes_unit.py share."""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from storetesting import OsReports, within_os_report
from troupe.core.vcs import load_vcs
from troupe.platform import watching
from troupe_store_text.store import TextStore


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


def delivered(heard: Heard, reports: OsReports, appended: float) -> float:
    """When the store told ``heard`` of a change whose write began or returned at ``appended``,
    held to the OS's own report of it (``within_os_report``, fix-queue-flakes D5)."""
    within_os_report(lambda: heard.wait(0.05), reports, appended, who="the store")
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
