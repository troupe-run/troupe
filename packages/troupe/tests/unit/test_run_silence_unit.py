"""The silence clock counts only the time troupe waits for a runner (spec: actor-runners,
"Silence and retries are announced"; silence-counts-only-the-runner design D1)."""

import pytest

from troupe.core.runners.silence import SilenceClock


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_time_troupe_spends_outside_a_read_isnt_silence() -> None:
    clock = _Clock()
    silence = SilenceClock(clock)
    clock.now += 50
    assert silence.seconds(clock.now) == 0


def test_an_open_read_counts_from_when_it_began() -> None:
    clock = _Clock()
    silence = SilenceClock(clock)
    clock.now += 50
    with silence.waiting():
        clock.now += 3
        assert silence.seconds(clock.now) == 3


def test_finished_reads_since_the_runner_was_heard_add_up_and_troupes_time_between_doesnt() -> None:
    clock = _Clock()
    silence = SilenceClock(clock)
    for _ in range(3):
        with silence.waiting():
            clock.now += 2
        clock.now += 40
    assert silence.seconds(clock.now) == 6
    with silence.waiting():
        clock.now += 1
        assert silence.seconds(clock.now) == 7


def test_hearing_the_runner_starts_its_silence_again() -> None:
    clock = _Clock()
    silence = SilenceClock(clock)
    with silence.waiting():
        clock.now += 5
    silence.heard()
    assert silence.seconds(clock.now) == 0
    with silence.waiting():
        clock.now += 1
    assert silence.seconds(clock.now) == 1


def test_a_read_that_raises_still_counts_and_leaves_no_open_wait() -> None:
    clock = _Clock()
    silence = SilenceClock(clock)

    def read_too_long() -> None:
        with silence.waiting():
            clock.now += 4
            raise ValueError("too long")

    with pytest.raises(ValueError, match="too long"):
        read_too_long()
    clock.now += 30
    assert silence.seconds(clock.now) == 4
