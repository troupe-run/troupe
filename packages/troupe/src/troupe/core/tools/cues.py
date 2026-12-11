"""What a paused run waits for: its cue (spec: pauses; pause-and-resume design D6).

A cue is recorded with the run's pause, as data a reader on any machine can act on. A time is
recorded as the absolute instant it's due with the offset of the machine that recorded it. A
question is recorded whole, as it was asked, and only an answer ends it: it's never due (questions
design D5). An event is a pull request's transition a source is asked about, and only an
observation of it ends it: it's never due by time either (wait-for design D4).
"""

import zoneinfo
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from troupe.core.notices import Notice
from troupe.core.questions import record
from troupe.core.questions.limits import Layers, Limit
from troupe.core.tools import Recorded
from troupe_plugin_sdk import values

if TYPE_CHECKING:
    from troupe.core.sources.observe import Checked as Observed


@dataclass(frozen=True)
class TimeCue:
    """Due at ``until``, an aware instant."""

    until: datetime

    def due(self, now: datetime) -> bool:
        return now >= self.until

    def to_data(self) -> dict[str, Any]:
        return {"kind": "time", "until": values.DateTimeValue(self.until).to_data()["value"]}


@dataclass(frozen=True)
class AnswerCue:
    """Waiting for ``question``'s answer, from a person in the role it's for."""

    question: record.Question

    def to_data(self) -> dict[str, Any]:
        return {"kind": "answer", "question": self.question.to_data()}


@dataclass(frozen=True)
class EventCue:
    """Waiting for pull request ``number`` to reach ``transition``, as ``source`` sees it, in
    ``repo`` (None: the theatre's origin remote, as asked and not yet answered), until ``limit``'s
    deadline if it has one."""

    source: str
    number: int
    transition: str
    repo: str | None = None
    limit: Limit | None = None

    def to_data(self) -> dict[str, Any]:
        subject: dict[str, Any] = {"kind": "pull-request", "number": self.number}
        if self.repo is not None:
            subject["repo"] = self.repo
        data: dict[str, Any] = {
            "kind": "event",
            "source": self.source,
            "subject": subject,
            "transition": self.transition,
        }
        if self.limit is not None:
            data["limit"] = self.limit.to_data()
        return data


type Cue = TimeCue | AnswerCue | EventCue


def read_cue(data: Mapping[str, Any]) -> Cue:
    """A recorded cue. ``ValueError`` for one this troupe can't read."""
    kind = data.get("kind")
    if kind == "answer":
        question = data.get("question")
        if not isinstance(question, Mapping):
            raise ValueError("an answer cue holds its question")
        return AnswerCue(record.read(question))
    if kind == "event":
        return _event(data)
    if kind != "time":
        raise ValueError(f"a cue of kind {kind!r} isn't one this troupe reads")
    until = values.read_value({"type": "datetime", "value": data["until"]}, field="cue.until")
    if not isinstance(until, values.DateTimeValue):
        raise ValueError("a time cue's until is a datetime")
    return TimeCue(until.value)


def _event(data: Mapping[str, Any]) -> EventCue:
    subject = data.get("subject")
    if not isinstance(subject, Mapping):
        raise ValueError("an event cue holds its subject")
    repo = subject.get("repo")
    limit = data.get("limit")
    return EventCue(
        source=str(data["source"]),
        number=int(subject["number"]),
        transition=str(data["transition"]),
        repo=str(repo) if repo is not None else None,
        limit=Limit.read(limit) if isinstance(limit, Mapping) else None,
    )


type Output = Mapping[str, Recorded]
"""A tool's output: each declared output's typed or shaped value."""


@dataclass(frozen=True)
class Done:
    """A tool done, with its output."""

    output: Output


@dataclass(frozen=True)
class Pause:
    """A tool pausing its run until ``cue``, with ``notice`` recorded first when there's one (a
    wait-for whose source couldn't be asked: wait-for design D7)."""

    cue: Cue
    notice: Notice | None = None


@dataclass(frozen=True)
class Failed:
    """A tool that can't do what its step asks: its run ends ``failed``, with ``notice`` recorded
    first (questions design D5)."""

    notice: Notice


@dataclass(frozen=True)
class Problem:
    """A rule across a tool step's inputs broken: the input it names, what's wrong, and the fix,
    never repeating a value (spec: config-commands, "A refused config value is repeated
    nowhere")."""

    field: str
    problem: str
    fix: str


@dataclass(frozen=True)
class ToolContext:
    """What every tool's start is given (questions design D5): the clock, the machine's zone,
    asked only by a tool that reads one (wait-until design D8), the theatre's ``questions.to``
    from config as at the performance's start, and the performance the step is in."""

    now: datetime
    machine: Callable[[], zoneinfo.ZoneInfo]
    theatre_to: str | None
    performance: str
    limits: Layers = field(default_factory=Layers)
    """The step's (or the actor's) and the theatre's time-limit settings, which an ask resolves
    when it starts (question-timeouts design D4; mid-step-ask design D6)."""
    asker: record.Asker | None = None
    """For a tool an agent calls mid-step: its actor, and the actor's ``questions.to``. None for a
    flow's tool step (mid-step-ask design D5, D6)."""
    observed: Observed | None = None
    """For a wait-for: what its source answered when it was asked, just before the start
    (wait-for design D3). None for every other tool."""
    waiting: Layers = field(default_factory=Layers)
    """For a wait-for an agent calls mid-step: its actor's and the theatre's ``waitFor``
    settings, which become ``limits`` once it's called (wait-for design D9)."""

    @property
    def recording(self) -> values.Recording:
        """The clock and the machine's zone, as a value's ``today`` and offsetless forms read
        them. Asking for it asks for the zone."""
        return values.Recording(self.now, self.machine())
