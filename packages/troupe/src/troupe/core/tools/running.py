"""Running a tool step: what a tool does when its step starts, and when its run carries on after a
pause (spec: tools, pauses; pause-and-resume design D7).

``start`` gives either the tool's output, when it's done at once, the cue it pauses on, or its
failure; ``resume`` gives the output of a tool carried on from its pause. Each tool's own module
does the work; this module is the one place a step's tool is dispatched by name.
"""

import zoneinfo
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

from troupe.core.tools import Recorded, Shaped, ask, wait, wait_for, wait_until
from troupe.core.tools.cues import Done, Failed, Output, Pause, Problem, TimeCue, ToolContext
from troupe_plugin_sdk import values

if TYPE_CHECKING:
    from troupe.core.sources.observe import Checked, Checker

__all__ = [
    "Done",
    "Failed",
    "Output",
    "Pause",
    "Problem",
    "ToolContext",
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
    name. An ask reads its recommendation's ``today`` bound in the machine's zone (questions
    design D5). A tool that reads no zone gets UTC, which its inputs don't depend on."""
    if name == "wait-until":
        return wait_until.recording(given, now, machine)
    if name == "ask":
        return values.Recording(now, machine())
    return values.Recording(now, zoneinfo.ZoneInfo("UTC"))


def problems(name: str, given: Mapping[str, Any]) -> list[Problem]:
    """The rules across the step's inputs, as written, that it breaks (wait-until design D3):
    checked once every input has been checked on its own."""
    if name == "wait-until":
        return wait_until.problems(given)
    if name == "wait-for":
        return wait_for.problems(given)
    return []


def observes(name: str) -> bool:
    """Whether the tool ``name`` asks a source before it starts, and on each resume (wait-for
    design D3)."""
    return name == "wait-for"


async def observe(
    inputs: Mapping[str, Recorded], checker: Checker, last: Mapping[str, Any] | None = None
) -> Checked:
    """Ask a wait-for's source, once, what its ``inputs`` ask, with the state ``last`` recorded
    if any (wait-for design D3)."""
    return await checker(wait_for.asked(inputs, last))


def start(name: str, inputs: Mapping[str, Recorded], context: ToolContext) -> Done | Pause | Failed:
    """What the tool ``name`` does as its step starts, given ``context``."""
    if name == "wait":
        return wait.start(_typed(inputs), context.now)
    if name == "wait-until":
        return wait_until.start(_typed(inputs), context.now)
    if name == "ask":
        return ask.start(inputs, context)
    if name == "wait-for":
        return wait_for.start(inputs, context)
    raise ValueError(f"the tool {name} can't be run by this troupe")


def resume(
    name: str, inputs: Mapping[str, Recorded], cue: TimeCue, now: datetime, *, early: bool
) -> Output:
    """The output of the tool ``name`` carried on at ``now`` from its pause on ``cue``. Only a
    time cue is resumed: a question is answered (questions design D6)."""
    if name == "wait":
        return wait.resume(_typed(inputs), cue, now, early=early)
    if name == "wait-until":
        return wait_until.resume(_typed(inputs), cue, now, early=early)
    raise ValueError(f"the tool {name} can't be run by this troupe")


def _typed(inputs: Mapping[str, Recorded]) -> dict[str, values.Value]:
    """Inputs a tool declares only typed fields for, as typed values: a shaped one is a fault."""
    typed: dict[str, values.Value] = {}
    for key, value in inputs.items():
        if isinstance(value, Shaped):
            raise TypeError(f"input {key} is typed")
        typed[key] = value
    return typed


def output_data(output: Output) -> dict[str, dict[str, Any]]:
    """An output as recorded: each value's typed or shaped form."""
    return {name: value.to_data() for name, value in output.items()}
