"""The client protocol's status query: its request, and the runs, cues, questions and
performances its result lists (spec: client-protocol). Split from ``messages``, which re-exports
every name here, so a caller still reads them as ``messages.X``; a module of its own only to keep
each small enough to review in one read."""

from dataclasses import dataclass
from typing import ClassVar, Literal

from troupe.core.client.messages import (
    ACTOR_NAME,
    INSTANT,
    ROLE,
    RUN_REF,
    STATUS_LIMIT_MAX,
    STEP_BRANCH,
    TIME,
    EndOutcome,
    LastCheckData,
    NoticeData,
    PerformanceOutcome,
    PerformanceState,
    Performed,
    RoleName,
    Route,
    RunSummary,
    Tagged,
    check_holders,
    check_names,
)
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, fail, json_field


@dataclass(frozen=True)
class StatusRequest(Message):
    run: str | None = json_field("run", default=None, pattern=RUN_REF)
    limit: int | None = json_field("limit", default=None, minimum=1)
    mine: bool | None = json_field("mine", default=None)
    """List only the open questions and cues for roles the reader holds, and no runs."""

    def _check(self, where: str) -> None:
        if self.run is not None and self.limit is not None:
            raise fail(where, "give a run or a limit, not both: a limit is for a list")
        if self.mine is not None and (self.run is not None or self.limit is not None):
            raise fail(where, "mine lists what waits for you, not runs: give it alone")
        if self.limit is not None and self.limit > STATUS_LIMIT_MAX:
            raise fail(f"{where}.limit", f"must be at most {STATUS_LIMIT_MAX}")


@dataclass(frozen=True, kw_only=True)
class OpenCue(Message):
    """A performance whose landing conflicts, as status lists it: the open cue (remove-gates
    design D3)."""

    performance: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    """The landing run, which holds the work."""
    performed: Performed = json_field("performed")
    role: RoleName = json_field("role", pattern=ROLE)
    files: list[str] = json_field("files", min_items=1)
    holders: list[str] = json_field("holders", unique=True)
    """The handles of the role's holders, in handle order (status-holders design D3)."""
    yours: bool = json_field("yours")
    """Whether whoever asked holds the role."""
    raised_at: str = json_field("raisedAt", pattern=TIME)

    def _check(self, where: str) -> None:
        check_holders(self.holders, f"{where}.holders")


@dataclass(frozen=True, kw_only=True)
class OpenQuestion(Message):
    """A performance waiting on a question's answer, as status lists it (questions design D13)."""

    performance: str = json_field("performance", pattern=p.RUN_ID_PATTERN)
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    performed: Performed = json_field("performed")
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    steps: int = json_field("steps", minimum=1)
    to: str = json_field("to", pattern=ROLE)
    holders: list[str] = json_field("holders", unique=True)
    """The handles of the role's holders, in handle order (status-holders design D3)."""
    yours: bool = json_field("yours")
    """Whether whoever asked holds the role."""
    headline: str = json_field("headline", min_length=1)
    asked_at: str = json_field("askedAt", pattern=TIME)
    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    """The actor whose agent asked it mid-step; None for a flow's ask step (mid-step-ask D10)."""
    until: str | None = json_field("until", default=None, pattern=INSTANT)
    """Its deadline, when it has a time limit (question-timeouts design D9)."""
    on_timeout: Literal["recommendation", "fail"] | None = json_field("onTimeout", default=None)
    """What resume does after an agent's question's deadline; None for an ask step's."""
    timeout_route: Route | None = json_field("timeoutRoute", default=None)
    """Where an ask step's timeout exit goes after its deadline (step-exits design D9)."""
    overdue: bool | None = json_field("overdue", default=None)
    """Whether the deadline had passed when status was asked."""

    def _check(self, where: str) -> None:
        check_holders(self.holders, f"{where}.holders")
        if (self.until is None) != (self.overdue is None):
            raise fail(where, "a question's until and overdue come together")
        if self.until is None and (self.on_timeout is not None or self.timeout_route is not None):
            raise fail(where, "a question's onTimeout and timeoutRoute come only with until")
        if self.until is not None and self.on_timeout is None and self.timeout_route is None:
            raise fail(where, "a question's until comes with its onTimeout or its timeoutRoute")
        if self.on_timeout is not None and self.timeout_route is not None:
            raise fail(where, "a question has onTimeout or timeoutRoute, never both")


@dataclass(frozen=True, kw_only=True)
class OpenStep(Message):
    """A performance waiting at a person's step, as status lists it: who does it, where they
    work, and how they finish it (person-steps design D7, D16)."""

    performance: str = json_field("performance", pattern=p.RUN_ID_PATTERN)
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    performed: Performed = json_field("performed")
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    steps: int = json_field("steps", minimum=1)
    role: str = json_field("role", pattern=ROLE)
    holders: list[str] = json_field("holders", unique=True)
    """The handles of the role's holders, in handle order (status-holders design D3)."""
    yours: bool = json_field("yours")
    """Whether whoever asked holds the role."""
    branch: str = json_field("branch", pattern=STEP_BRANCH)
    worktree: str = json_field("worktree", min_length=1)
    exits: list[str] = json_field("exits", min_items=1, unique=True)
    waiting_since: str = json_field("waitingSince", pattern=TIME)
    until: str | None = json_field("until", default=None, pattern=INSTANT)
    timeout_route: Route | None = json_field("timeoutRoute", default=None)
    overdue: bool | None = json_field("overdue", default=None)
    told: str | None = json_field("told", default=None, min_length=1)
    """For ``status <performance>``: what the step is told, as an agent's step would be: the
    flow's direction, the step's own, and the earlier steps' briefs (person-steps design D7)."""

    def _check(self, where: str) -> None:
        check_holders(self.holders, f"{where}.holders")
        check_names(self.exits, f"{where}.exits")
        if not ((self.until is None) == (self.overdue is None) == (self.timeout_route is None)):
            raise fail(where, "a person's step's until, timeoutRoute and overdue come together")


@dataclass(frozen=True)
class PerformanceEnd(Message):
    """One end of a performance ended differently on more than one branch (owner, 2026-11-30)."""

    outcome: EndOutcome = json_field("outcome")
    at: str = json_field("at", min_length=1)
    file: str = json_field("file", min_length=1)
    branch: str | None = json_field("branch", default=None, min_length=1)


@dataclass(frozen=True)
class OpenRun(Message):
    """A run a split performance's branches left open: its step, and its changes' state, or how
    this clone reads it when it has no end (owner, 2026-11-30; #553 review r5)."""

    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    state: Literal[
        "conflicted",
        "pending",
        "none",
        "uncaptured",
        "running",
        "interrupted",
        "unfinished-elsewhere",
    ] = json_field("state")


BranchPhase = Literal[
    "in-step",
    "waiting",
    "gone-on",
    "pending-last",
    "ended-unsettled",
    "nothing-kept",
    "settled",
    "paused",
    "asking",
]


@dataclass(frozen=True)
class PerformanceCue(Tagged):
    """What a performance paused on a tool's cue waits for: a time (pause-and-resume D10), with
    the actor that called the tool mid-step (runner-resume D12)."""

    TYPE: ClassVar[str | None] = "time"
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    tool: str = json_field("tool", pattern=ACTOR_NAME)
    until: str = json_field("until", pattern=INSTANT)
    actor: str | None = json_field("actor", pattern=ACTOR_NAME, default=None)


@dataclass(frozen=True)
class PerformanceQuestion(Tagged):
    """What a performance paused on a question waits for: an answer from its role (questions
    D13), with the actor whose agent asked it mid-step (mid-step-ask D10)."""

    TYPE: ClassVar[str | None] = "answer"
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    tool: str = json_field("tool", pattern=ACTOR_NAME)
    to: str = json_field("to", pattern=ROLE)
    headline: str = json_field("headline", min_length=1)
    actor: str | None = json_field("actor", pattern=ACTOR_NAME, default=None)


@dataclass(frozen=True)
class PerformanceEvent(Tagged):
    """What a performance paused on a wait-for waits for: a pull request's transition, as its
    source last saw it, with the actor that called it mid-step (wait-for design D10). It's read
    from the record: status never asks the source."""

    TYPE: ClassVar[str | None] = "event"
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    tool: str = json_field("tool", pattern=ACTOR_NAME)
    source: str = json_field("source", pattern=ACTOR_NAME)
    subject: dict[str, object] = json_field("subject")
    transition: str = json_field("transition", min_length=1)
    last: LastCheckData | None = json_field("last", default=None)
    limit: dict[str, object] | None = json_field("limit", default=None)
    actor: str | None = json_field("actor", pattern=ACTOR_NAME, default=None)


@dataclass(frozen=True)
class PerformanceLanding(Tagged):
    """What a performance whose landing conflicts waits for: troupe accept, once it applies, or
    troupe discard, by anyone (remove-gates design D3, D5)."""

    TYPE: ClassVar[str | None] = "landing"
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    role: str = json_field("role", pattern=ROLE)
    files: list[str] = json_field("files", min_items=1)


@dataclass(frozen=True)
class PerformanceStep(Tagged):
    """What a performance at a person's step waits for: a person who holds its role to do it on
    its branch and run troupe done, by its deadline when it has one (person-steps design D7)."""

    TYPE: ClassVar[str | None] = "step"
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    role: str = json_field("role", pattern=ROLE)
    branch: str = json_field("branch", pattern=STEP_BRANCH)
    worktree: str = json_field("worktree", min_length=1)
    exits: list[str] = json_field("exits", min_items=1, unique=True)
    until: str | None = json_field("until", default=None, pattern=INSTANT)

    def _check(self, where: str) -> None:
        check_names(self.exits, f"{where}.exits")


@dataclass(frozen=True)
class BranchLine(Message):
    """One branch of a split performance, as that branch alone reads it (#553 review r8)."""

    phase: BranchPhase = json_field("phase")
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    outcome: EndOutcome | None = json_field("outcome", default=None)


@dataclass(frozen=True)
class PerformanceSummary(Message):
    """A performance as status shows it: what it performed, its steps, where it is, and its runs
    (actor-sequences design D10)."""

    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    performed: Performed = json_field("performed")
    steps: int = json_field("steps", minimum=1)
    state: PerformanceState = json_field("state")
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    runs: list[str] = json_field("runs", min_items=1)
    outcome: PerformanceOutcome | None = json_field("outcome", default=None)
    """How it ended; None until it has."""
    settle: list[Literal["accept", "discard"]] | None = json_field("settle", default=None)
    """What settles its work so far, once only a person's accept or discard is left: both when
    it holds work, only discard when it holds nothing (#553 review r1, R1-7)."""
    ends: list[PerformanceEnd] | None = json_field("ends", default=None, min_items=2)
    """Every end of a performance ended differently on more than one branch; None unless its
    outcome is split."""
    open: list[OpenRun] | None = json_field("open", default=None)
    """The runs a split performance's branches left open; None unless its state is split."""
    lines: list[BranchLine] | None = json_field("lines", default=None)
    """Each branch of a split performance, as it alone reads; None unless its state is split."""
    cue: (
        PerformanceCue
        | PerformanceQuestion
        | PerformanceEvent
        | PerformanceLanding
        | PerformanceStep
        | None
    ) = json_field("cue", default=None)
    """What it waits for when paused on a tool's cue, or at its landing's conflict; None
    otherwise."""
    recorded_before: bool | None = json_field("recordedBefore", default=None)
    """An older troupe recorded it: history, which only discard settles while it's open
    (flow-steps-map design D8); None when this troupe did. Never false (the schema's const)."""

    def _check(self, where: str) -> None:
        if self.recorded_before is False:
            raise fail(f"{where}.recordedBefore", "is true when present")
        if self.cue is not None and self.state != "waiting":
            raise fail(where, "cue is present only when the performance is waiting")
        if self.state == "ended" and self.outcome is None:
            raise fail(where, "an ended performance has its outcome")
        if self.state not in ("ended", "split") and self.outcome is not None:
            raise fail(where, "outcome is present only when the performance ended or is split")
        if (self.outcome == "split") != (self.ends is not None):
            raise fail(where, "ends is present exactly when the outcome is split")
        if self.outcome == "split" and self.state != "split":
            raise fail(where, "a performance with more than one end is split")
        if (self.state == "split") != (self.open is not None):
            raise fail(where, "open is present exactly when the performance is split")


@dataclass(frozen=True)
class StatusResult(Message):
    runs: list[RunSummary] = json_field("runs")
    questions: list[OpenQuestion] = json_field("questions")
    cues: list[OpenCue] = json_field("cues")
    notices: list[NoticeData] = json_field("notices")
    performances: list[PerformanceSummary] = json_field("performances")
    """The performances the runs are steps of, newest first."""
    you: str | None = json_field("you", default=None, pattern=ACTOR_NAME)
    """The handle of the person whoever asked maps to; None when they map to none."""
    steps: list[OpenStep] | None = json_field("steps", default=None, min_items=1)
    """Every person's step waiting for someone who holds its role (person-steps design D16);
    None when none waits."""
