"""The machine's zone, as an IANA name (wait-until design D8).

A time of day in a flow (``wait-until`` ``until: "09:00"``) is read in the zone of the machine that
records the pause, unless the step names one (owner, #640 Q5 rule 2). That zone has to be an IANA
name, not today's offset: a time of day is recorded with its zone's name, and "tomorrow at 09:00"
follows the zone's clock changes.

- ``TZ``, when it's set, is the answer, and it must be an IANA name the zone database knows (a
  leading ``:`` is allowed, as POSIX allows it). A ``TZ`` that's set but isn't one, such as the
  POSIX form ``AEST-10AEDT``, is refused, never passed over for the OS's zone.
- Otherwise the OS is asked, through ``tzlocal`` (owner, 2026-12-06, #648 question C).
- When no IANA name can be found, ``ZoneUnknownError`` says why: troupe never guesses a zone.
"""

import zoneinfo
from collections.abc import Callable, Mapping
from functools import cache

from troupe.platform.errors import ZoneUnknownError

ZoneProvider = Callable[[Mapping[str, str]], zoneinfo.ZoneInfo]
"""What finds the machine's zone from an environment: ``machine_zone``, or a test's fixed zone."""


def machine_zone(env: Mapping[str, str]) -> zoneinfo.ZoneInfo:
    """The machine's zone: ``TZ`` from ``env`` when it's set, else the OS's. ``ZoneUnknownError``
    when neither names a zone the database knows."""
    if "TZ" in env:
        name = env["TZ"].removeprefix(":")
        if _known(name):
            return zoneinfo.ZoneInfo(name)
        raise ZoneUnknownError("tz-not-a-zone", tz=env["TZ"])
    found = _os_zone_name()
    if found is None or not _known(found):
        raise ZoneUnknownError("not-found")
    return zoneinfo.ZoneInfo(found)


@cache
def _zones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())


def _known(name: str) -> bool:
    return name in _zones()


def _os_zone_name() -> str | None:
    """The OS's zone, by its IANA name, as ``tzlocal`` reads it (/etc/localtime or systemd on
    Linux and macOS, the registry with CLDR's Windows-to-IANA table on Windows), or None when it
    can't say one. ``TZ`` is read before this, so tzlocal's own reading of it never decides."""
    import tzlocal

    try:
        return tzlocal.get_localzone_name()
    except LookupError, ValueError, OSError:
        return None
