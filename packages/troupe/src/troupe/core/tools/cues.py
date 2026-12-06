"""What a paused run waits for: its cue (spec: pauses; pause-and-resume design D6).

A cue is recorded with the run's pause, as data a reader on any machine can act on. The only kind
so far is a time, recorded as the absolute instant it's due with the offset of the machine that
recorded it. Later kinds (an answer, an outside event) add their own classes here.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from troupe_plugin_sdk import values


@dataclass(frozen=True)
class TimeCue:
    """Due at ``until``, an aware instant."""

    until: datetime

    def due(self, now: datetime) -> bool:
        return now >= self.until

    def to_data(self) -> dict[str, Any]:
        return {"kind": "time", "until": values.DateTimeValue(self.until).to_data()["value"]}


Cue = TimeCue


def read_cue(data: Mapping[str, Any]) -> Cue:
    """A recorded cue. ``ValueError`` for one this troupe can't read."""
    if data.get("kind") != "time":
        raise ValueError(f"a cue of kind {data.get('kind')!r} isn't one this troupe reads")
    until = values.read_value({"type": "datetime", "value": data["until"]}, field="cue.until")
    if not isinstance(until, values.DateTimeValue):
        raise ValueError("a time cue's until is a datetime")
    return TimeCue(until.value)


Output = dict[str, values.Value]
"""A tool's output: each declared output's typed value."""


@dataclass(frozen=True)
class Done:
    """A tool done, with its output."""

    output: Output


@dataclass(frozen=True)
class Pause:
    """A tool pausing its run until ``cue``."""

    cue: Cue


@dataclass(frozen=True)
class Problem:
    """A rule across a tool step's inputs broken: the input it names, what's wrong, and the fix,
    never repeating a value (spec: config-commands, "A refused config value is repeated
    nowhere")."""

    field: str
    problem: str
    fix: str
