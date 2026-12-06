"""The ``wait`` tool: wait for a duration, then carry on (spec: tools, "wait waits for a
duration"; owner, #640 Q5).

Its run pauses until the instant it started plus ``for``, in the offset of the machine that ran
it, so the instant holds wherever it's resumed. A wait of ``0s`` is due at once and doesn't pause.
There's no upper limit: a wait whose due would pass the calendar's end is due at the last second
of 30 December 9999, a day short of it, so the instant still converts to every offset.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta

from troupe.core.tools import cues
from troupe_plugin_sdk import values


def _for(inputs: Mapping[str, values.Value]) -> values.DurationValue:
    found = inputs["for"]
    if not isinstance(found, values.DurationValue):
        raise TypeError("wait's for is a duration")
    return found


def _output(
    inputs: Mapping[str, values.Value], due: datetime, resumed: datetime, *, early: bool
) -> dict[str, values.Value]:
    return {
        "for": _for(inputs),
        "due": values.DateTimeValue(due),
        "resumed": values.DateTimeValue(resumed),
        "early": values.YesNoValue("yes" if early else "no"),
    }


def _due(local: datetime, seconds: int) -> datetime:
    """``local`` plus ``seconds``, or the latest due a wait has when that's later."""
    last = datetime(9999, 12, 30, 23, 59, 59, tzinfo=local.tzinfo)
    # Compared in seconds, since timedelta and datetime overflow before a 9-digit duration does.
    if seconds >= (last - local).total_seconds():
        return last
    return local + timedelta(seconds=seconds)


def start(inputs: Mapping[str, values.Value], now: datetime) -> cues.Done | cues.Pause:
    """Done at once for ``0s``, else a pause until ``now`` plus ``for``, to the second."""
    local = now.astimezone().replace(microsecond=0)
    due = _due(local, _for(inputs).seconds)
    if due <= local:
        return cues.Done(_output(inputs, due, local, early=False))
    return cues.Pause(cues.TimeCue(due))


def resume(
    inputs: Mapping[str, values.Value], cue: cues.TimeCue, now: datetime, *, early: bool
) -> dict[str, values.Value]:
    """The output once carried on at ``now``: early only when it wasn't due yet."""
    resumed = now.astimezone().replace(microsecond=0)
    return _output(inputs, cue.until, resumed, early=early and not cue.due(now))
