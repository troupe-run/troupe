"""Running a tool step: what a tool does when its step starts, and when its run carries on after a
pause (spec: tools, pauses; pause-and-resume design D7).

``start`` gives either the tool's output, when it's done at once, or the cue it pauses on;
``resume`` gives the output of a tool carried on from its pause. Each tool's own module does the
work; this module is the one place a step's tool is dispatched by name.
"""

import zoneinfo
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from troupe.core.tools import wait, wait_until
from troupe.core.tools.cues import Cue, Done, Output, Pause, Problem
from troupe_plugin_sdk import values

__all__ = [
    "Done",
    "Output",
    "Pause",
    "Problem",
    "output_data",
    "problems",
    "recording",
    "resume",
    "start",
]


def recording(
    name: str, given: Mapping[str, Any], now: datetime, machine: Callable[[], zoneinfo.ZoneInfo]
) -> values.Recording:
    """The clock and zone the step's inputs, as written, are read in (wait-until design D3, D8):
    the machine's zone, asked only of a tool that reads one, or a zone the tool's own inputs
    name. A tool that reads no zone gets UTC, which its inputs don't depend on."""
    if name == "wait-until":
        return wait_until.recording(given, now, machine)
    return values.Recording(now, zoneinfo.ZoneInfo("UTC"))


def problems(name: str, given: Mapping[str, Any]) -> list[Problem]:
    """The rules across the step's inputs, as written, that it breaks (wait-until design D3):
    checked once every input has been checked on its own."""
    if name == "wait-until":
        return wait_until.problems(given)
    return []


def start(name: str, inputs: Mapping[str, values.Value], now: datetime) -> Done | Pause:
    """What the tool ``name`` does as its step starts at ``now`` (aware)."""
    if name == "wait":
        return wait.start(inputs, now)
    if name == "wait-until":
        return wait_until.start(inputs, now)
    raise ValueError(f"the tool {name} can't be run by this troupe")


def resume(
    name: str, inputs: Mapping[str, values.Value], cue: Cue, now: datetime, *, early: bool
) -> Output:
    """The output of the tool ``name`` carried on at ``now`` from its pause on ``cue``."""
    if name == "wait":
        return wait.resume(inputs, cue, now, early=early)
    if name == "wait-until":
        return wait_until.resume(inputs, cue, now, early=early)
    raise ValueError(f"the tool {name} can't be run by this troupe")


def output_data(output: Output) -> dict[str, dict[str, object]]:
    """An output as recorded: each value's typed form."""
    return {name: value.to_data() for name, value in output.items()}
