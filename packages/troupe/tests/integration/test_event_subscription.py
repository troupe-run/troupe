"""The event store port's subscription (spec: event-store, "A subscription delivers other writers'
events as they're recorded"; watch-event-segments design D0, D7).

The guarantee is the port's, so this test reaches the store only as troupe.core does: by name,
through the port, with its defaults. Only its witness knows where the installed store writes: a
second watch of the store's events directory, whose report of each write the delays are timed
from, so the OS's own lag isn't counted as the store's (fix-queue-flakes D10, #801). A store that
only polls, every SUBSCRIBE_POLL_SECONDS, can't pass: see ``Notified``.
"""

import math
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from storetesting import BOUND, STALL_SECONDS, OsReports, from_report, watched_delays
from troupe.core import defaults
from troupe.core.events import load_store
from troupe.core.vcs import load_vcs
from troupe_store_text.store import TextStore

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

WRITER = """
import sys, time
from pathlib import Path
from uuid import uuid4
sys.path.insert(0, {tests!r})
from storetesting import event
from troupe.core.events import load_store
from troupe.core.vcs import load_vcs

theatre = Path({theatre!r})
store = load_store("text", theatre, load_vcs("files", theatre))
stream = uuid4()
for version, _ in enumerate(sys.stdin, start=1):
    time.sleep(0.1)
    store.insert([event(stream, version)])
    print("RECORDED", repr(time.time()), flush=True)
"""
"""Records one event through the port per line read, printing when each call to record returned.
The record call returns after the write, so timing from it can only shorten the measured delay."""

HEARD_WITHIN = defaults.SUBSCRIBE_CHECK_SECONDS + STALL_SECONDS
"""How long one delivery may take before the store counts as not delivering. A report the OS drops
or holds back, as FSEvents can under load, is delivered by the store's check, every
SUBSCRIBE_CHECK_SECONDS (watch-event-segments D5), so through the port's defaults a delivery can
lawfully take that long (#448, load-flakes design D3). If the check finds the watch reported
nothing in its whole interval, the store falls back to polling for good and says so; the test then
subscribes afresh (D8), so a late delivery is one slow sample and the fastest must still be under
BOUND."""


@pytest.fixture
def writer(tmp_path: Path) -> Iterator[subprocess.Popen[str]]:
    code = WRITER.format(tests=str(TESTS_ROOT), theatre=str(tmp_path))
    process = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    yield process
    assert process.stdin is not None
    process.stdin.close()
    assert process.wait(timeout=30) == 0


def record(writer: subprocess.Popen[str]) -> float:
    assert writer.stdin is not None
    assert writer.stdout is not None
    writer.stdin.write("record\n")
    writer.stdin.flush()
    line = writer.stdout.readline()
    assert line.startswith("RECORDED "), (line, writer.stderr.read() if writer.stderr else "")
    return float(line.split()[1])


class Notified(threading.Event):
    """A listener that keeps the wall-clock time of each notification.

    A store that only polls notifies at most once per SUBSCRIBE_POLL_SECONDS: its next look starts
    a full interval after the look that last notified. So an event the OS reported ``lead``
    seconds after the last notification before the write reaches it no sooner than
    SUBSCRIBE_POLL_SECONDS - ``lead`` after that report. Only a delivery whose event the OS
    reported less than SUBSCRIBE_POLL_SECONDS - BOUND after that notification counts towards the
    bound, so a poller's delay from the report can never be under it, however the writer or the OS
    is scheduled (load-flakes design D4, fix-queue-flakes D10). Each write follows a notification
    by about 0.1 s, the writer's own pause, so on a working store a delivery counts unless the OS
    took more than about 0.65 s to report it."""

    def __init__(self) -> None:
        super().__init__()
        self.times: list[float] = []

    def set(self) -> None:
        self.times.append(time.time())
        super().set()

    def counts(self, reported: float, since: float) -> bool:
        """Whether a delivery of an event written from ``since`` on, which the OS reported at
        ``reported``, counts towards the bound. Only notifications before ``since`` count as the
        last one: a witness may record its report after the delivery's own notification."""
        before = [at for at in self.times if at < since]
        return bool(before) and reported - max(before) < defaults.SUBSCRIBE_POLL_SECONDS - BOUND


def test_another_writers_events_reach_a_port_subscriber_the_fastest_under_the_bound(
    tmp_path: Path, writer: subprocess.Popen[str]
) -> None:
    assert defaults.SUBSCRIBE_POLL_SECONDS - BOUND >= 0.5  # room for the writer's 0.1 s pause
    record(writer)  # the store exists before subscribing
    store = load_store("text", tmp_path, load_vcs("files", tmp_path))
    assert isinstance(store, TextStore), "the witness needs the installed store's events directory"
    heard = Notified()
    store.listen(heard)
    delays: list[float] = []
    reports = OsReports(store.events_dir)
    try:
        time.sleep(0.5)  # a fresh subscription may wake once on its own
        recorded_count = 1

        def measure() -> float:
            """The delay, for watched_delays to sample, or inf when it doesn't count."""
            nonlocal recorded_count
            heard.clear()
            since = time.time()  # before the write, so a report before the record returns counts
            assert writer.stdin is not None
            writer.stdin.write("record\n")
            writer.stdin.flush()
            assert heard.wait(HEARD_WITHIN), f"no delivery within {HEARD_WITHIN} s"
            woke = time.time()
            assert writer.stdout is not None
            writer.stdout.readline()  # RECORDED <when the call returned>
            recorded_count += 1
            assert store.max_notification_id() == recorded_count
            delays.append(from_report(woke, reports, since))
            counted = heard.counts(reports.since(since)[0], since)
            if any(n.code == "events.subscription-polling" for n in store.notices()):
                # The OS was silent for a whole check interval and the store now polls (D8).
                # Subscribe afresh. The restart counts as a notification, taken before the new
                # subscription starts, so a store that polls from then on still can't count.
                store.unlisten(heard)
                heard.times.append(time.time())
                store.listen(heard)
                time.sleep(0.5)  # a fresh subscription may wake once on its own
            return delays[-1] if counted else math.inf

        counted = watched_delays(measure)
    finally:
        store.unlisten(heard)
        reports.close()
    assert min(counted) < BOUND, (counted, delays)
    assert statistics.median(delays[:5]) < BOUND + STALL_SECONDS, delays
