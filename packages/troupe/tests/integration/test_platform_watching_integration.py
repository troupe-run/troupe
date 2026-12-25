"""Watching a directory (platform/watching.py; spec: platform; watch-event-segments design D2, D7).

Its tests that stay in their own process are in unit/test_platform_watching.py."""

import statistics
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from platform_watching_shared import drain, settled
from storetesting import (
    BOUND,
    OS_REPORT_WITHIN,
    SLOW_STRETCH_SECONDS,
    STALL_SECONDS,
    WITHIN,
    from_report,
    heard,
    os_reports,
    os_silent,
    watched_delays,
)

pytestmark = pytest.mark.timing_sensitive

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

CHILD = TESTS_ROOT / "watch_child.py"


class Changer:
    """watch_child.py, changing files on command."""

    def __init__(self) -> None:
        self.process = subprocess.Popen(
            [sys.executable, str(CHILD)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

    def send(self, command: str, path: Path) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(f"{command} {path}\n")
        self.process.stdin.flush()

    def done_at(self) -> float:
        assert self.process.stdout is not None
        line = self.process.stdout.readline()
        assert line.startswith("DONE "), line
        return float(line.split()[1])

    def close(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()
        assert self.process.wait(timeout=WITHIN) == 0


@pytest.fixture
def changer() -> Iterator[Changer]:
    child = Changer()
    yield child
    child.close()


def test_another_processs_appends_each_wake_a_wait_the_fastest_under_the_bound(
    tmp_path: Path, changer: Changer
) -> None:
    segment = tmp_path / "segment.jsonl"
    segment.write_bytes(b"")
    with os_reports(tmp_path) as witness, settled(tmp_path) as watched:

        def measure() -> float:
            since = time.time()
            changer.send("append", segment)
            heard(watched, witness, since)
            woke = time.time()
            changer.done_at()
            drain(watched)
            # Timed from the OS's report, not the change: fseventsd's lag isn't troupe's (D10).
            return from_report(woke, witness, since)

        delays = watched_delays(measure)
    assert min(delays) < BOUND, delays
    assert statistics.median(delays[:5]) < BOUND + STALL_SECONDS, delays


def test_another_processs_new_file_wakes_a_wait(tmp_path: Path, changer: Changer) -> None:
    with os_reports(tmp_path) as witness, settled(tmp_path) as watched:
        since = time.time()
        changer.send("create", tmp_path / "new.jsonl")
        heard(watched, witness, since)
        changer.done_at()


def test_another_processs_removing_a_file_wakes_a_wait(tmp_path: Path, changer: Changer) -> None:
    doomed = tmp_path / "doomed.jsonl"
    doomed.write_bytes(b"x\n")
    with os_reports(tmp_path) as witness, settled(tmp_path) as watched:
        since = time.time()
        changer.send("remove", doomed)
        heard(watched, witness, since)
        changer.done_at()


def test_a_change_made_while_nobody_waits_is_reported_by_the_next_wait_at_once(
    tmp_path: Path, changer: Changer
) -> None:
    # "At once" is checked with a zero timeout, not a clock, so a stalled thread can't fail it
    # (#446, load-flakes design D2). The quiet half second starts once the OS has reported the
    # change, on a second, independent watch (fix-queue-flakes D10): until then a zero-timeout wait
    # can't report it, and fseventsd can take far longer than half a second under load (#783). Load
    # can still make troupe's own watch hear it after the quiet half second; then a wait with a
    # timeout must still report it, and the next change is tried, until one is reported with no
    # waiting or the slow stretch's budget, counted from each report on, is spent. A wait that
    # blocks on a pending change, or that only notices changes while someone waits, fails every
    # try. A witness that hears nothing for OS_REPORT_WITHIN skips the test, naming the OS (D9).
    segment = tmp_path / "segment.jsonl"
    segment.write_bytes(b"")
    spent = 0.0
    with os_reports(tmp_path) as witness, settled(tmp_path) as watched:

        def reported_without_waiting() -> bool:
            nonlocal spent
            since = time.time()
            changer.send("append", segment)
            changer.done_at()
            if witness.first(since, since + OS_REPORT_WITHIN) is None:
                pytest.skip(os_silent(tmp_path, "troupe's watch"))
            reported = time.monotonic()
            time.sleep(0.5)  # the change is made, and reported, while nobody waits
            at_once = watched.wait(0)
            if not at_once:
                heard(watched, witness, since)
            drain(watched)
            spent += time.monotonic() - reported
            return at_once

        tries = [reported_without_waiting()]
        while not tries[-1] and spent < SLOW_STRETCH_SECONDS:
            tries.append(reported_without_waiting())
    assert tries[-1], f"no zero-timeout wait reported its change in {len(tries)} tries"


def test_a_directory_of_10000_files_is_watched_within_a_256_file_limit_and_wakes_on_one_growing(
    tmp_path: Path,
) -> None:
    for number in range(10_000):
        (tmp_path / f"{number:05}.jsonl").write_bytes(b"")
    # The child waits WITHIN past the OS's bound, so a report the witness gets within the bound
    # leaves the child's watch WITHIN to hear it too (fix-queue-flakes D9).
    seconds = OS_REPORT_WITHIN + 2 * WITHIN
    with os_reports(tmp_path) as witness:
        watcher = subprocess.Popen(
            [sys.executable, str(CHILD), "watch", str(tmp_path), "256", str(seconds)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert watcher.stdout is not None
        ready = watcher.stdout.readline()
        assert ready == "READY\n", (ready, watcher.stderr.read() if watcher.stderr else "")
        since = time.time()
        with (tmp_path / "04321.jsonl").open("ab") as segment:
            segment.write(b"grown\n")
        out, err = watcher.communicate(timeout=seconds + WITHIN)
        reported = [at for at in witness.since(since) if at < since + OS_REPORT_WITHIN]
    if out != "CHANGED\n" and not reported:
        pytest.skip(os_silent(tmp_path, "the child's watch"))
    # QUIET while the witness heard the change is a watch the file limit broke.
    assert out == "CHANGED\n", (
        f"the child's watch reported nothing, though a second watch of {tmp_path} heard the change "
        f"{reported[0] - since:.3f} s after it: the watch broke: {err}"
    )
