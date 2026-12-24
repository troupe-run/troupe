"""The client protocol's visit limits: a step's limit and what set it, and the stop a run's chosen
exit met (step-loops design D1, D2). Split from messages, which re-exports them, so the protocol's
types stay importable from one place."""

import re
from dataclasses import dataclass
from typing import Literal

from troupe_plugin_sdk.messages import Message, json_field

NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")


@dataclass(frozen=True)
class VisitLimitData(Message):
    """A step's visit limit, and what set it: its ``visits``, the setting from the environment,
    or troupe's default (step-loops design D1, D7)."""

    limit: int = json_field("limit", minimum=1)
    source: Literal["step", "env", "default"] = json_field("source")


@dataclass(frozen=True)
class VisitStopData(Message):
    """The visit limit a run's chosen exit met: the step past it, the visit that didn't run, the
    limit, and the exit chosen (step-loops design D2)."""

    step: str = json_field("step", pattern=NAME)
    visit: int = json_field("visit", minimum=2)
    limit: int = json_field("limit", minimum=1)
    chose: str = json_field("chose", pattern=NAME)
