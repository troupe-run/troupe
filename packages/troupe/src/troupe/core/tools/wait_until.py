"""The ``wait-until`` tool: wait until a time of day or a timestamp, then carry on (spec: tools,
"wait-until waits until a time of day or a timestamp"; wait-until design D4; owner, #640 Q5).

``until`` arrives typed. A time of day carries the zone it's read in: the step's ``zone``, or the
zone of the machine that recorded the step. A datetime is already an instant: it either had an
offset, or it was placed in that zone when it was parsed. So the instant is worked out here from
the inputs and the clock alone, and the pause records it, so it holds wherever it's resumed.

- A time of day means its next occurrence in its zone: today's when it's still to come, else
  tomorrow's. At exactly the time, it's due, and the step doesn't pause.
- A day whose clock change skips the time is due after the gap, and a day that repeats it is due
  at the first occurrence, as RFC 5545 does (``values.place``).
- A datetime at or before the start is due at once, and the step doesn't pause.
"""

import zoneinfo
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from troupe.core.tools import cues
from troupe_plugin_sdk import values


def recording(
    given: Mapping[str, Any], now: datetime, machine: Callable[[], zoneinfo.ZoneInfo]
) -> values.Recording:
    """The clock and zone a step's inputs are read in: the step's ``zone`` when it gives one,
    else the machine's, asked only when ``until`` needs a zone. An ``until`` with an offset is
    already an instant, so it's read in UTC and the machine is never asked. An unknown ``zone``
    is read as UTC here, and refused by its own field's check."""
    zone = given.get("zone")
    if zone is None:
        until = given.get("until")
        if isinstance(until, str) and values.has_offset(until):
            return _utc_at(now)
        return values.Recording(now, machine())
    try:
        found = values.parse(values.Zone(), zone, field="with.zone", recording=_utc_at(now))
    except values.Refused:
        return _utc_at(now)
    if not isinstance(found, values.ZoneValue):
        raise TypeError("a zone parses as a zone")
    return values.Recording(now, zoneinfo.ZoneInfo(found.value))


def _utc_at(now: datetime) -> values.Recording:
    return values.Recording(now, zoneinfo.ZoneInfo("UTC"))


def problems(given: Mapping[str, Any]) -> list[cues.Problem]:
    """The rules across wait-until's inputs: ``zone`` beside an ``until`` that gives its own offset
    is ambiguous, so it's refused (spec: tools, "A zone beside an offset is refused")."""
    until = given.get("until")
    if "zone" in given and isinstance(until, str) and values.has_offset(until):
        return [
            cues.Problem(
                field="zone",
                problem="can't be given with an until that has an offset: the offset already "
                "fixes the instant",
                fix="Take with.zone off, or give with.until without its offset.",
            )
        ]
    return []


def _until(inputs: Mapping[str, values.Value]) -> values.TimeValue | values.DateTimeValue:
    found = inputs["until"]
    if not isinstance(found, values.TimeValue | values.DateTimeValue):
        raise TypeError("wait-until's until is a time or a datetime")
    return found


def _output(
    inputs: Mapping[str, values.Value], due: datetime, resumed: datetime, *, early: bool
) -> dict[str, values.Value]:
    return {
        "until": _until(inputs),
        "due": values.DateTimeValue(due),
        "resumed": values.DateTimeValue(resumed),
        "early": values.YesNoValue("yes" if early else "no"),
    }


def due(until: values.TimeValue | values.DateTimeValue, now: datetime) -> datetime:
    """The instant ``until`` names, seen from ``now`` (aware, to the second): a datetime as it
    is, or a time of day's next occurrence in its zone, at the offset it has there then."""
    if isinstance(until, values.DateTimeValue):
        return until.value
    zone = zoneinfo.ZoneInfo(until.zone)
    today = now.astimezone(zone).date()
    for day in (today, today + timedelta(days=1)):
        candidate = values.place(datetime.combine(day, until.value), zone)
        if candidate >= now:
            return candidate
    # A clock change can't put tomorrow's time before now: tomorrow starts after now.
    raise AssertionError("tomorrow's time is before now")


def start(inputs: Mapping[str, values.Value], now: datetime) -> cues.Done | cues.Pause:
    """Done at once when ``until`` is now or past, else a pause until it."""
    local = now.astimezone().replace(microsecond=0)
    when = due(_until(inputs), local)
    if when <= local:
        return cues.Done(_output(inputs, when, local, early=False))
    return cues.Pause(cues.TimeCue(when))


def resume(
    inputs: Mapping[str, values.Value], cue: cues.TimeCue, now: datetime, *, early: bool
) -> dict[str, values.Value]:
    """The output once carried on at ``now``: early only when it wasn't due yet."""
    resumed = now.astimezone().replace(microsecond=0)
    return _output(inputs, cue.until, resumed, early=early and not cue.due(now))
