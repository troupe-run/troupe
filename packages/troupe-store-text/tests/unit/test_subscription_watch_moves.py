"""A text store's subscription whose events directory is made while it arms a watch on an
ancestor: it looks again once the watch is armed and moves to the nearer directory, so a watch
that sees only its own directory's entries still hears the later appends (spec: event-store, "A
subscription delivers other writers' events as they're recorded"; subscription-watch-moves-again
design D1 and D3, #810).

The watcher is a stand-in for Linux's and Windows' (inotify, ReadDirectoryChangesW without its
subtree): it reports a change only to watches on the directory whose own entries changed, and only
when the test says a change happened, so the window is made on purpose and nothing waits on a
clock."""

import os
import threading
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from processes_shared import Heard, listened, store_for
from storetesting import WATCH_ONLY_SECONDS, WITHIN, event
from troupe.platform import watching
from troupe.platform.errors import WatchDirectoryMissingError
from troupe.platform.watching import DirectoryWatch
from troupe_store_text.store import TextStore

Entries = dict[Path, dict[str, tuple[int, int]]]


class _Backend(watching._Backend):
    def __init__(self, os_: OwnEntriesOs) -> None:
        self._os = os_
        self.reported = False
        self.waiting = False  # whether a thread is in wait now
        self._stopped = False

    def wait(self, timeout: float | None) -> bool:
        with self._os.changed:
            self.waiting = True
            self._os.changed.notify_all()
            try:
                self._os.changed.wait_for(lambda: self.reported or self._stopped, timeout)
                reported, self.reported = self.reported, False
                return reported and not self._stopped
            finally:
                self.waiting = False

    def interrupt(self) -> None:
        with self._os.changed:
            self._stopped = True
            self._os.changed.notify_all()

    def release(self) -> None:
        pass


class OwnEntriesOs:
    """Watches that each report only their own directory's entries, as on Linux and Windows.
    ``arming(directory)`` runs inside each arming, after the directory was found and before its
    watch exists: the window a writer can make a directory in."""

    def __init__(self, theatre: Path) -> None:
        self.theatre = theatre
        self.changed = threading.Condition()
        self.armed: list[tuple[DirectoryWatch, _Backend]] = []
        self.arming: Callable[[Path], None] = lambda directory: None

    def watch(self, directory: Path) -> DirectoryWatch:
        if not directory.is_dir():
            raise WatchDirectoryMissingError(directory)
        self.arming(directory)
        with self.changed:
            backend = _Backend(self)
            armed = DirectoryWatch(directory, backend)
            self.armed.append((armed, backend))
            return armed

    def entries(self) -> Entries:
        """Each directory in the theatre, with its own entries' sizes and modification times."""
        found: Entries = {}
        for directory, _, _ in os.walk(self.theatre):
            found[Path(directory)] = {
                entry.name: (entry.stat().st_size, entry.stat().st_mtime_ns)
                for entry in os.scandir(directory)
            }
        return found

    def report_changes_since(self, before: Entries) -> None:
        """Report to each watch whose directory's own entries changed since ``before``."""
        after = self.entries()
        with self.changed:
            for armed, backend in self.armed:
                if after.get(armed.directory) != before.get(armed.directory):
                    backend.reported = True
            self.changed.notify_all()

    def waited_on(self, since: int) -> DirectoryWatch:
        """The watch the subscription waits on once it waits on one armed at or after ``since``."""
        with self.changed:
            settled = self.changed.wait_for(
                lambda: [w for w, b in self.armed[since:] if b.waiting], WITHIN
            )
            assert settled, f"the subscription wasn't waiting on a watch within {WITHIN} s"
            (waited,) = settled
            return waited


def _made_while_armed(own: OwnEntriesOs, directory: Path) -> None:
    """Make ``directory`` while the watch on its parent is being armed."""

    def arming(parent: Path) -> None:
        if parent == directory.parent and not directory.exists():
            directory.mkdir()

    own.arming = arming


def _watching_events(store: TextStore, own: OwnEntriesOs, since: int) -> None:
    waited = own.waited_on(since)
    assert waited.directory == store.events_dir, (
        f"the subscription stayed on {waited.directory}, an ancestor of its events directory"
    )


def _store(tmp_path: Path, own: OwnEntriesOs) -> TextStore:
    # Neither the poll nor the check comes within the test, so only the watch can deliver.
    return store_for(
        tmp_path,
        poll_seconds=WATCH_ONLY_SECONDS,
        check_seconds=WATCH_ONLY_SECONDS,
        watcher=own.watch,
    )


def _append_and_hear(tmp_path: Path, own: OwnEntriesOs, store: TextStore, heard: Heard) -> None:
    before = own.entries()
    store_for(tmp_path).insert([event(uuid4(), 1)])  # another session, as another process would be
    own.report_changes_since(before)
    assert heard.wait(WITHIN), "the watch reported the append, and the store didn't deliver it"
    assert store.max_notification_id() == 1
    assert "events.subscription-polling" not in [n.code for n in store.notices()]


def test_events_dir_made_as_its_parent_is_first_watched_is_watched_and_delivers_without_polling(
    tmp_path: Path,
) -> None:
    (tmp_path / ".troupe").mkdir()
    own = OwnEntriesOs(tmp_path)
    _made_while_armed(own, tmp_path / ".troupe" / "events")
    store = _store(tmp_path, own)
    with listened(store) as heard:
        _watching_events(store, own, since=0)
        _append_and_hear(tmp_path, own, store, heard)


def test_events_dir_made_as_the_watch_moves_to_its_parent_is_watched_and_delivers_without_polling(
    tmp_path: Path,
) -> None:
    own = OwnEntriesOs(tmp_path)
    store = _store(tmp_path, own)
    with listened(store) as heard:
        assert own.waited_on(0).directory == tmp_path  # nothing of the store's exists yet
        moved_from = len(own.armed)
        _made_while_armed(own, tmp_path / ".troupe" / "events")
        before = own.entries()
        (tmp_path / ".troupe").mkdir()
        own.report_changes_since(before)  # the theatre's watch reports .troupe/: the store moves
        _watching_events(store, own, since=moved_from)
        _append_and_hear(tmp_path, own, store, heard)


def test_troupe_made_as_the_theatre_is_first_watched_is_watched_then_followed_to_events_dir(
    tmp_path: Path,
) -> None:
    own = OwnEntriesOs(tmp_path)
    _made_while_armed(own, tmp_path / ".troupe")
    store = _store(tmp_path, own)
    with listened(store) as heard:
        troupe = own.waited_on(0)
        assert troupe.directory == tmp_path / ".troupe", (
            f"the subscription stayed on {troupe.directory}, an ancestor of .troupe/"
        )
        moved_from = len(own.armed)
        before = own.entries()
        store.events_dir.mkdir()
        own.report_changes_since(before)  # .troupe/'s watch reports events/: the store moves
        _watching_events(store, own, since=moved_from)
        _append_and_hear(tmp_path, own, store, heard)
