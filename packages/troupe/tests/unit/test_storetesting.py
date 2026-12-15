"""The sampling the watched-delivery tests share (listener-bound-on-windows design D1, D3): five
deliveries, then one at a time while none is under the bound (BOUND unless another is passed),
until the slow-stretch budget runs out. Driven by scripted delays and a clock that advances by each
one, so no machine is measured. And the timing of a delivery from the OS's own report of its
change (fix-queue-flakes D10), from a witness whose reports are scripted."""

import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from storetesting import BOUND, OS_REPORT_WITHIN, OsReports, from_report, watched_delays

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
