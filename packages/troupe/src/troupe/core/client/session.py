"""The session a surface calls the core in (spec: client-protocol; perform-status-logs design D2).

The session is never part of a message. It holds what the surface establishes for itself: the
theatre (the CLI finds it from the working directory; a run server addresses it by id), the
environment the identity chain and the policy seam read, the clock, what finds the machine's
zone, what checks a signal source, and a way to cancel a long-running call. So no request can
name a host path, claim an identity or loosen a policy.
"""

import asyncio
import os
import threading
import zoneinfo
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

Clock = Callable[[], datetime]

if TYPE_CHECKING:
    from troupe.core.sources.observe import Checker, Checkers
    from troupe.platform.zones import ZoneProvider


def _machine_zone(env: Mapping[str, str]) -> zoneinfo.ZoneInfo:
    from troupe.platform.zones import machine_zone

    return machine_zone(env)


def _source_checker(
    config: Mapping[str, Any], env: Mapping[str, str], remote_url: Callable[[str], str | None]
) -> Checker:
    from troupe.core.sources.observe import checker

    return checker(config, env, remote_url)


def utc_now() -> datetime:
    return datetime.now(tz=UTC)


class CancelSignal:
    """A request to cancel a long-running call, safe to make from any thread or a signal handler.

    The core binds it to its event loop while a call runs, so a request made from a Ctrl-C handler
    reaches the run host through the loop rather than touching it from outside.
    """

    def __init__(self) -> None:
        self._requested = threading.Event()
        self._lock = threading.Lock()
        self._bound: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

    def request(self) -> None:
        """Ask for the call to be cancelled. Repeating it changes nothing."""
        self._requested.set()
        with self._lock:
            bound = list(self._bound)
        for loop, event in bound:
            loop.call_soon_threadsafe(event.set)

    @property
    def requested(self) -> bool:
        return self._requested.is_set()

    def bind(self) -> asyncio.Event:
        """An asyncio event on the running loop, set when cancel is requested (at once if it
        already was)."""
        event = asyncio.Event()
        with self._lock:
            self._bound.append((asyncio.get_running_loop(), event))
        if self._requested.is_set():
            event.set()
        return event


@dataclass(frozen=True)
class Session:
    """What a surface establishes before calling the core."""

    theatre: Path
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    clock: Clock = utc_now
    cancel: CancelSignal = field(default_factory=CancelSignal)
    zone: ZoneProvider = field(default_factory=lambda: _machine_zone)
    """Finds the machine's zone from ``env``, for a time of day a step reads in it (wait-until
    design D8): the platform's ``machine_zone``, or a fixed zone a test pins."""
    sources: Checkers = field(default_factory=lambda: _source_checker)
    """Makes the checker a wait-for asks its source with, given the performance's config, the
    session's environment and the theatre's remotes (wait-for design D2): the real sources, or a
    fake one a test pins. Asked for only by a wait-for."""
