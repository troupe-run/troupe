"""The sampling the watched-delivery tests share (listener-bound-on-windows design D1, D3): five
deliveries, then one at a time while none is under the bound (BOUND unless another is passed),
until the slow-stretch budget runs out. Driven by scripted delays and a clock that advances by each
one, so no machine is measured. And the timing of a delivery from the OS's own report of its
change (fix-queue-flakes D10), from a witness whose reports are scripted. And a real witness that
moves its watch toward a directory not made yet, as the store does (#803 review)."""

import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from storetesting import (
    BOUND,
    OS_REPORT_WITHIN,
    SETTLE,
    WITHIN,
    OsReports,
    from_report,
    os_reports,
    os_silent,
    wait_until,
    watched_delays,
    within_os_report,
)

FAST = BOUND / 2
SLOW = BOUND * 4


class Scripted:
    """A ``measure`` that returns the scripted delays in turn, and a clock that each measurement
    advances by the delay it returns."""

    def __init__(self, delays: Callable[[int], float]) -> None:
        self._delays = delays
        self.now = 0.0
        self.started: list[float] = []

    def clock(self) -> float:
        return self.now

    def measure(self) -> float:
        self.started.append(self.now)
        delay = self._delays(len(self.started) - 1)
        self.now += delay
        return delay


def test_a_fast_first_delivery_measures_exactly_five() -> None:
    script = Scripted(lambda index: FAST)
    assert watched_delays(script.measure, clock=script.clock, slow_stretch=60) == [FAST] * 5


def test_five_slow_then_a_fast_delivery_stops_at_the_fast_one() -> None:
    script = Scripted(lambda index: FAST if index == 5 else SLOW)
    delays = watched_delays(script.measure, clock=script.clock, slow_stretch=60)
    assert delays == [SLOW] * 5 + [FAST]


def test_always_slow_stops_once_the_budget_has_passed_returning_every_delay() -> None:
    script = Scripted(lambda index: SLOW)
    delays = watched_delays(script.measure, clock=script.clock, slow_stretch=10)
    # Each measurement takes 1 s, from 0 s: the one started at 9 s is the last inside the budget.
    assert delays == [SLOW] * 10, delays
    assert all(started < 10 for started in script.started), script.started
    assert script.now >= 10


def test_a_fast_delivery_within_the_first_five_still_measures_five() -> None:
    script = Scripted(lambda index: FAST if index == 2 else SLOW)
    delays = watched_delays(script.measure, clock=script.clock, slow_stretch=60)
    assert delays == [SLOW, SLOW, FAST, SLOW, SLOW]


def test_five_are_measured_even_when_they_outlast_the_budget() -> None:
    script = Scripted(lambda index: SLOW)
    assert watched_delays(script.measure, clock=script.clock, slow_stretch=2) == [SLOW] * 5


def test_a_bound_passed_in_decides_which_delivery_is_fast() -> None:
    # 0.5 s is slow against BOUND (0.25 s), but fast against a bound of 1 s.
    script = Scripted(lambda index: 0.5)
    delays = watched_delays(script.measure, clock=script.clock, slow_stretch=60, bound=1.0)
    assert delays == [0.5] * 5


def witness(*reported: float) -> OsReports:
    """An ``OsReports`` with no watch behind it, that holds ``reported`` as its reports."""
    reports = object.__new__(OsReports)
    reports.directory = Path("events")
    reports._times = list(reported)
    reports._changed = threading.Condition()
    return reports


def test_a_delivery_is_timed_from_the_first_report_of_its_change() -> None:
    since = time.time() - 10
    assert from_report(since + 3.5, witness(since - 1, since + 3.0, since + 3.2), since) == 0.5


def test_a_delivery_the_witness_recorded_later_than_troupe_counts_as_no_delay() -> None:
    since = time.time() - 10
    assert from_report(since + 3.0, witness(since + 3.1), since) == 0.0


def test_a_witness_silent_past_the_os_bound_skips_naming_the_os() -> None:
    since = time.time() - OS_REPORT_WITHIN - 1
    with pytest.raises(pytest.skip.Exception, match="fseventsd"):
        from_report(since + 3.0, witness(since - 1), since)


def test_a_report_that_comes_while_the_delay_waits_for_it_is_taken() -> None:
    since = time.time()
    reports = witness()

    def report() -> None:
        with reports._changed:
            reports._times.append(since + 0.25)
            reports._changed.notify_all()

    threading.Timer(0.1, report).start()
    # A wall-clock time near 1.8e9 rounds ``since + 0.3`` by up to about 1.2e-7, so the tolerance is
    # absolute: approx's default, relative to 0.05, is tighter than that rounding.
    assert from_report(since + 0.3, reports, since) == pytest.approx(0.05, abs=1e-3)


@pytest.mark.timing_sensitive
def test_a_witness_toward_a_directory_not_made_yet_hears_a_write_in_it_once_it_is_made(
    tmp_path: Path,
) -> None:
    # A watch sees only its own directory's entries on Linux and Windows, so a witness left on the
    # ancestor would never hear the write (#803 review). The witness moves as the store does, and a
    # second witness on the directory itself judges it, as the store's tests judge the store.
    events = tmp_path / "events"
    with os_reports(tmp_path, toward=events) as reports:
        events.mkdir()
        made = time.time()
        (tmp_path / "nudge").write_bytes(b"")  # a change the ancestor's watch reports, after mkdir
        # A report stamped once events/ existed is handled with it there, and the witness moves on
        # it in the same pass. None in the OS's bound is the OS's silence; one the witness didn't
        # move on is the witness's failure.
        while reports.directory != events:
            heard = reports.since(made)
            if heard:
                assert time.time() < heard[0] + WITHIN, (
                    f"the witness still watches {reports.directory}, {WITHIN} s after a report "
                    f"made once {events} existed"
                )
            elif time.time() >= made + OS_REPORT_WITHIN:
                pytest.skip(os_silent(tmp_path, "the witness"))
            time.sleep(0.01)
        # The move's own report came before the witness named events/. FSEvents may still report
        # events/ itself on the new watch, made just before it was watched, up to about half a
        # second on (SETTLE): let that pass, so only a report of the write can come after this.
        with os_reports(events) as judge:
            wait_until(
                lambda: time.time() - max(reports.since(0.0)) >= SETTLE,
                f"{SETTLE} s without a report from the witness",
            )
            since = time.time()
            (events / "segment.jsonl").write_bytes(b"recorded\n")
            within_os_report(
                lambda: reports.first(since, time.time() + 0.1) is not None,
                judge,
                since,
                who="the witness moved to events/",
            )
