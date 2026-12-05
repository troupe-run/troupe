"""Running a tool step: what a tool does when its step starts, and when its run carries on after a
pause (spec: tools, pauses; pause-and-resume design D7).

``start`` gives either the tool's output, when it's done at once, or the cue it pauses on;
``resume`` gives the output of a tool carried on from its pause. Each tool's own module does the
work; this module is the one place a step's tool is dispatched by name.
"""

from collections.abc import Mapping
from datetime import datetime

from troupe.core.tools import wait
from troupe.core.tools.cues import Cue, Done, Output, Pause
from troupe_plugin_sdk import values

__all__ = ["Done", "Output", "Pause", "output_data", "resume", "start"]


def start(name: str, inputs: Mapping[str, values.Value], now: datetime) -> Done | Pause:
    """What the tool ``name`` does as its step starts at ``now`` (aware)."""
    if name == "wait":
        return wait.start(inputs, now)
    raise ValueError(f"the tool {name} can't be run by this troupe")


def resume(
    name: str, inputs: Mapping[str, values.Value], cue: Cue, now: datetime, *, early: bool
) -> Output:
    """The output of the tool ``name`` carried on at ``now`` from its pause on ``cue``."""
    if name == "wait":
        return wait.resume(inputs, cue, now, early=early)
    raise ValueError(f"the tool {name} can't be run by this troupe")


def output_data(output: Output) -> dict[str, dict[str, object]]:
    """An output as recorded: each value's typed form."""
    return {name: value.to_data() for name, value in output.items()}
