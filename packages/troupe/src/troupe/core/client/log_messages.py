"""The client protocol's log entries: a recorded notice, and an actor's run's pause, resume, answer
or observation, in their places among its events, and logs' request, result and updates (spec:
client-protocol, logs). Split from ``messages``, which re-exports every name here, so a caller
still reads them as ``messages.X``; a module of its own only to keep each small enough to review in
one read."""

from dataclasses import dataclass
from typing import ClassVar, Literal

from troupe.core.client.messages import (
    ROLE,
    RUN_REF,
    TIME,
    ActorData,
    AnswerCueData,
    EventCueData,
    LoggedEvent,
    NoticeData,
    NoticeUpdate,
    PausedCall,
    RunSummary,
    Started,
    Tagged,
    TimeCueData,
    check_answer_holder,
)
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, fail, json_field


@dataclass(frozen=True)
class LoggedNotice(Tagged):
    """A notice troupe raised for a run and recorded in its history, in its place among the run's
    events, and when troupe recorded it. Its kind isn't ``notice``, which marks the notices a query
    sends itself, outside the run's history (run-notices-in-history design D8)."""

    TYPE: ClassVar[str | None] = "run-notice"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    at: str = json_field("at", pattern=TIME)
    notice: NoticeData = json_field("notice")


@dataclass(frozen=True)
class LoggedPause(Tagged):
    """An actor's run paused mid-step, in its place among the run's events: after the tool_call
    it names (runner-resume design D12)."""

    TYPE: ClassVar[str | None] = "run-paused"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    at: str = json_field("at", pattern=TIME)
    cue: TimeCueData | AnswerCueData | EventCueData = json_field("cue")
    call: PausedCall = json_field("call")


@dataclass(frozen=True, kw_only=True)
class LoggedResume(Tagged):
    """An actor's run paused mid-step carried on, in its place among the run's events: before
    the resumed part's (runner-resume design D12)."""

    TYPE: ClassVar[str | None] = "run-resumed"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    by: ActorData = json_field("by")
    at: str = json_field("at", pattern=TIME)
    early: bool = json_field("early")
    reason: str | None = json_field("reason", default=None, min_length=1)


@dataclass(frozen=True, kw_only=True)
class LoggedAnswer(Tagged):
    """The answer to an actor's run's question, in its place among the run's events: after its
    pause, before the next part's (mid-step-ask design D10)."""

    TYPE: ClassVar[str | None] = "run-answered"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    by: ActorData = json_field("by")
    at: str = json_field("at", pattern=TIME)
    role: str = json_field("role", pattern=ROLE)
    holder: bool | None = json_field("holder", default=None)
    answer: dict[str, object] = json_field("answer")
    reason: str = json_field("reason", min_length=1)
    recommended: bool = json_field("recommended")

    def _check(self, where: str) -> None:
        from troupe_plugin_sdk import values

        check_answer_holder(self.by, self.holder, where)
        try:
            # Only the refusal's problem is said, under this entry's own path, so the field named
            # here never reaches a message.
            values.read_value(self.answer, field="answer")  # pragma: no mutate
        except values.Refused as refused:
            raise fail(f"{where}.answer", refused.problem) from None


@dataclass(frozen=True, kw_only=True)
class LoggedObservation(Tagged):
    """What a source answered about the pull request an actor's run's wait-for call waits on, in
    its place among the run's events (wait-for design D10)."""

    TYPE: ClassVar[str | None] = "run-observed"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    by: str = json_field("by", min_length=1)
    at: str = json_field("at", pattern=TIME)
    source: str = json_field("source", min_length=1)
    subject: dict[str, object] = json_field("subject")
    transition: str = json_field("transition", min_length=1)
    outcome: Literal["reached", "not-yet"] = json_field("outcome")
    state: dict[str, object] = json_field("state")
    event: dict[str, object] | None = json_field("event", default=None)


LogEntry = (
    LoggedEvent | LoggedNotice | LoggedPause | LoggedResume | LoggedAnswer | LoggedObservation
)
"""One entry of a run's log: a run event, a recorded notice, or an actor's run's pause, resume,
answer or observation."""


LogsUpdate = (
    LoggedEvent
    | LoggedNotice
    | LoggedPause
    | LoggedResume
    | LoggedAnswer
    | LoggedObservation
    | NoticeUpdate
    | Started
)


@dataclass(frozen=True)
class LogsRequest(Message):
    run: str = json_field("run", pattern=RUN_REF)
    follow: bool | None = json_field("follow", default=None)


@dataclass(frozen=True)
class LogsResult(Message):
    run: RunSummary = json_field("run")
    log: list[LogEntry] = json_field("log")
    notices: list[NoticeData] = json_field("notices")
    steps: list[RunSummary] | None = json_field("steps", default=None, min_items=2)
    """Every step's run, in order, when a performance of more than one step was named: ``log``
    then holds every step's entries, and ``run`` is its last step's."""
