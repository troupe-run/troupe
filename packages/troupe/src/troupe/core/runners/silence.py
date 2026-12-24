"""How long a runner has been silent: only the time troupe has spent waiting for it.

The run host announces a silence when no event has arrived for the threshold (spec:
actor-runners, "Silence and retries are announced"). Time troupe spends on its own work, setting
up the run or handling an event while the runner's next lines wait in the pipe, isn't the
runner's silence (silence-counts-only-the-runner design D1; troupe-run/troupe#914).
"""

import contextlib
import time
from collections.abc import Callable, Iterator


class SilenceClock:
    """Counts the time troupe waits for a runner's next line since the clock last heard it."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._waited = 0.0
        """Seconds waited in reads that have finished, since the clock last heard the runner."""
        self._since: float | None = None
        """When the read under way began, or None while troupe isn't waiting for the runner."""

    @contextlib.contextmanager
    def waiting(self) -> Iterator[None]:
        """Around one read from the runner: its time counts, however the read ends."""
        began = self._since = self._clock()
        try:
            yield
        finally:
            self._waited += self._clock() - began
            self._since = None

    def heard(self) -> None:
        """The runner sent an event, or the run has just started: its silence starts again."""
        self._waited = 0.0

    def seconds(self, now: float) -> float:
        """How long the runner has been silent at ``now``, a reading of the clock."""
        if self._since is None:
            return self._waited
        return self._waited + now - self._since
