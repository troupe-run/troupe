"""The client protocol's messages as Python types (spec: client-protocol; perform-status-logs
design D2).

The JSON Schemas in protocol/schemas/client/ are the source of truth (decision #7). These types
mirror them by hand, and the tests check every type against the schemas. ``from_data`` is strict:
anything a schema refuses raises ProtocolError, which the dispatcher reports as
client.invalid-request, naming where.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar, Literal

from troupe.core.notices import CODES as NOTICE_CODES
from troupe.core.notices import Notice
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, ProtocolError, decode, fail, json_field

ACTOR_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
RUNNER_NAME = ACTOR_NAME
RUN_REF = re.compile(r"\A[0-9a-f]{8}[0-9a-f-]{0,28}\Z")
THEATRE_PATH = re.compile(r"\A(?![/\\])(?![A-Za-z]:)(?!.*\\)(?!(.*/)?\.\.(/|\Z)).+\Z")
INSTANT = re.compile(
    r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}\Z"
)
"""An instant with seconds and its offset, as a typed datetime value records it."""
TIME = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z\Z")
SETTING = re.compile(r"\A[a-z][a-z0-9_]*\Z")
STAGE_NAME = re.compile(r"\A[a-z][a-z0-9-]*\Z")
CODE = re.compile(r"\A[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+\Z")
STATUS_LIMIT_MAX = 10000
"""The schema's upper bound on status's limit."""

State = Literal["running", "waiting", "ended", "interrupted", "unfinished-elsewhere"]
PerformanceState = Literal[
    "running", "waiting", "ended", "interrupted", "unfinished-elsewhere", "split"
]
PerformanceOutcome = Literal["completed", "failed", "rejected", "cancelled", "split"]
EndOutcome = Literal["completed", "failed", "rejected", "cancelled"]
OutcomeName = Literal["succeeded", "failed", "cancelled", "timed-out", "crashed", "could-not-start"]


class Tagged(Message):
    """A client message that is one of several kinds, told apart by ``kind``."""

    TYPE_FIELD: ClassVar[str] = "kind"


# What perform is asked to run.


@dataclass(frozen=True)
class NoEffectCheck(Tagged):
    TYPE: ClassVar[str | None] = "none"


@dataclass(frozen=True)
class FilesEffectCheck(Tagged):
    """Each file must exist after the run and differ from before it."""

    TYPE: ClassVar[str | None] = "files"
    paths: list[str] = json_field("paths", min_items=1, unique=True)

    def _check(self, where: str) -> None:
        for index, path in enumerate(self.paths):
            if not THEATRE_PATH.match(path):
                raise fail(
                    f"{where}.paths[{index}]",
                    f"{path!r} must be relative to the theatre, with / separators, and stay in it",
                )


EffectCheck = NoEffectCheck | FilesEffectCheck


@dataclass(frozen=True)
class PerformRequest(Message):
    """Perform an actor, or a flow, as config defines it: the request names only the actor or
    flow (``actor``), the direction and whether to rehearse (config-model design D14)."""

    actor: str = json_field("actor", pattern=ACTOR_NAME)
    direction: str | None = json_field("direction", default=None)
    rehearse: bool | None = json_field("rehearse", default=None)


# A run as status and logs report it.


@dataclass(frozen=True)
class ActorData(Message):
    """An actor, as lineage records it (lineage.schema.json#/$defs/actor)."""

    kind: Literal["human", "agent", "system", "unknown"] = json_field("kind")
    id: str | None = json_field("id", default=None, min_length=1)
    source: str | None = json_field("source", default=None, min_length=1)

    def _check(self, where: str) -> None:
        if self.kind == "unknown":
            if self.id is not None or self.source is not None:
                raise fail(where, "an unknown actor has only a kind")
        elif self.kind == "system":
            if self.id is None or self.source is not None:
                raise fail(where, "a system actor has an id and no source")
        elif self.id is None or self.source is None:
            raise fail(where, "a human or agent actor has an id and a source")


@dataclass(frozen=True)
class AllowanceData(Message):
    setting: str = json_field("setting", pattern=SETTING)
    source: str = json_field("source", min_length=1)


@dataclass(frozen=True)
class StageData(Message):
    """Where a run's actor ran, as lineage records it (lineage.schema.json#/$defs/stage)."""

    name: str = json_field("name", pattern=STAGE_NAME)
    effects: Literal["enforced", "unenforced"] = json_field("effects")
    allowed_by: AllowanceData | None = json_field("allowedBy", default=None)

    def _check(self, where: str) -> None:
        if (self.effects == "unenforced") != (self.allowed_by is not None):
            raise fail(where, "allowedBy names what allowed it exactly when effects are unenforced")


@dataclass(frozen=True)
class ReportedRunner(Message):
    name: str = json_field("name", min_length=1)
    version: str = json_field("version", min_length=1)


@dataclass(frozen=True)
class RunnerData(Message):
    requested: str = json_field("requested", pattern=RUNNER_NAME)
    reported: ReportedRunner | None = json_field("reported", default=None)


@dataclass(frozen=True)
class RecordingFailure(Message):
    """What wasn't recorded first, and why: the first run event, by its seq, or a notice troupe
    raised for the run, by its code; exactly one of them."""

    error: p.ErrorData = json_field("error")
    failed_at: int | None = json_field("failedAt", default=None, minimum=0)
    notice: str | None = json_field("notice", default=None, pattern=CODE)

    def _check(self, where: str) -> None:
        if (self.failed_at is None) == (self.notice is None):
            raise fail(where, "a recording failure names exactly one of failedAt and notice")


COMMIT = re.compile(r"\A[0-9a-f]{40}([0-9a-f]{24})?\Z")
PREFIX = re.compile(r"\A(?![/\\])(?!.*\\)(?!(.*/)?\.\.(/|\Z)).+/\Z")
CloneMechanism = Literal["clonefile", "ficlone", "copyfile2", "copy", "symlink"]


@dataclass(frozen=True)
class TheatreWorkspace(Tagged):
    """A run that worked in the theatre itself."""

    TYPE: ClassVar[str | None] = "theatre"


@dataclass(frozen=True)
class WorktreeWorkspace(Tagged):
    """A run that works in its own worktree (worktree-stage design D7). ``clones`` is None until
    the worktree is made (account-for-every-worktree design D4)."""

    TYPE: ClassVar[str | None] = "worktree"
    path: str = json_field("path", pattern=THEATRE_PATH)
    base: str = json_field("base", pattern=COMMIT)
    dirty: bool = json_field("dirty")
    prefix: str | None = json_field("prefix", default=None, pattern=PREFIX)
    built_on: str | None = json_field("builtOn", default=None, pattern=p.RUN_ID_PATTERN)
    """The run of the flow's step before, whose work so far the worktree was built on."""
    clones: list[CloneMechanism] | None = json_field("clones", default=None, unique=True)


Workspace = TheatreWorkspace | WorktreeWorkspace


@dataclass(frozen=True)
class SharedChangeData(Message):
    name: str = json_field("name", min_length=1)
    change: Literal["added", "changed", "removed"] = json_field("change")


@dataclass(frozen=True)
class SharedData(Message):
    """What changed during a run in the state the repository's worktrees share."""

    refs: list[SharedChangeData] | None = json_field("refs", default=None, min_items=1)
    config: list[SharedChangeData] | None = json_field("config", default=None, min_items=1)
    hooks: list[SharedChangeData] | None = json_field("hooks", default=None, min_items=1)

    def _check(self, where: str) -> None:
        if self.refs is None and self.config is None and self.hooks is None:
            raise fail(where, "names at least one of refs, config and hooks")


EndState = Literal[
    "waiting", "pending", "approved", "accepted", "discarded", "rejected", "none", "uncaptured"
]
"""A changes state one branch alone reads: every state but ``forked``."""
ChangesState = Literal[
    "waiting",
    "pending",
    "approved",
    "accepted",
    "discarded",
    "rejected",
    "none",
    "uncaptured",
    "forked",
]
GateRole = Literal["troupe", "director"]


@dataclass(frozen=True)
class CueData(Message):
    """The open cue a run's changes wait for (spec: gates, "Reaching director raises a cue")."""

    role: GateRole = json_field("role")
    raised_at: str = json_field("raisedAt", pattern=TIME)


class GateStep(Message):
    """One thing that happened at a run's gate, told apart by ``step``."""

    TYPE_FIELD: ClassVar[str] = "step"


@dataclass(frozen=True)
class PassedStep(GateStep):
    TYPE: ClassVar[str | None] = "passed"
    approver: GateRole = json_field("approver")
    to: GateRole = json_field("to")
    files: list[str] = json_field("files", min_items=1)
    at: str = json_field("at", pattern=TIME)


@dataclass(frozen=True)
class CueStep(GateStep):
    TYPE: ClassVar[str | None] = "cue"
    role: GateRole = json_field("role")
    at: str = json_field("at", pattern=TIME)


@dataclass(frozen=True, kw_only=True)
class ApprovedStep(GateStep):
    TYPE: ClassVar[str | None] = "approved"
    role: GateRole = json_field("role")
    actor: ActorData = json_field("actor")
    reason: str | None = json_field("reason", default=None, min_length=1)
    at: str = json_field("at", pattern=TIME)


@dataclass(frozen=True, kw_only=True)
class RejectedStep(GateStep):
    TYPE: ClassVar[str | None] = "rejected"
    role: GateRole = json_field("role")
    actor: ActorData = json_field("actor")
    reason: str | None = json_field("reason", default=None, min_length=1)
    at: str = json_field("at", pattern=TIME)


GateStepData = PassedStep | CueStep | ApprovedStep | RejectedStep


@dataclass(frozen=True)
class ApproversData(Message):
    """A worktree run's approvers, in order, and where they came from (spec: gates, "A worktree
    run's start records its approvers and where they came from")."""

    value: list[GateRole] = json_field("value", min_items=1)
    source: Literal["step", "actor", "default"] = json_field("source")


@dataclass(frozen=True)
class RunEnd(Message):
    """One end of a run whose own history forked across merged branches: its changes' state as
    that branch alone reads it, when that branch last recorded on the run, on which branch, and
    the event file holding it (#572, merge-fork-winner design D1)."""

    state: EndState = json_field("state")
    at: str = json_field("at", min_length=1)
    file: str = json_field("file", min_length=1)
    branch: str | None = json_field("branch", default=None, min_length=1)


@dataclass(frozen=True, kw_only=True)
class ChangesData(Message):
    """A worktree run's changes, and what has been done with them."""

    state: ChangesState = json_field("state")
    diff: str | None = json_field("diff", default=None, pattern=p.REF_PATTERN)
    sofar: str | None = json_field("sofar", default=None, pattern=p.REF_PATTERN)
    """The performance's diff so far, through this step (actor-sequences design D4)."""
    added: int | None = json_field("added", default=None, minimum=0)
    modified: int | None = json_field("modified", default=None, minimum=0)
    deleted: int | None = json_field("deleted", default=None, minimum=0)
    left_out: int | None = json_field("leftOut", default=None, minimum=0)
    shared: SharedData | None = json_field("shared", default=None)
    error: p.ErrorData | None = json_field("error", default=None)
    settled_at: str | None = json_field("settledAt", default=None, pattern=TIME)
    worktree: str | None = json_field("worktree", default=None, pattern=THEATRE_PATH)
    cue: CueData | None = json_field("cue", default=None)
    files: list[str] | None = json_field("files", default=None, min_items=1)
    """The files keeping them changed; None unless accepted."""
    at_end: bool | None = json_field("atEnd", default=None)
    """Approved to be kept when the flow ends (pause-and-resume D13); None otherwise."""
    ends: list[RunEnd] | None = json_field("ends", default=None, min_items=2)
    """Every end of a run whose own history forked; None unless forked (#572)."""

    def _check(self, where: str) -> None:
        if (self.state == "forked") != (self.ends is not None):
            raise fail(where, "ends are present exactly when the changes are forked")
        if self.state == "forked" and self.worktree is not None:
            raise fail(where, "forked changes have no worktree")
        if self.state in ("pending", "waiting") and (
            (self.diff is None and self.sofar is None) or self.worktree is None
        ):
            raise fail(where, f"{self.state} changes have a diff or a diff so far, and a worktree")
        if (self.state == "waiting") != (self.cue is not None):
            raise fail(where, "cue is present exactly when state is waiting")
        if self.state in ("none", "uncaptured") and (
            self.diff is not None or self.sofar is not None or not self.worktree
        ):
            raise fail(where, f"{self.state} changes have a worktree and no diff or diff so far")
        if self.files is not None and self.state != "accepted":
            raise fail(where, "files are present only when the changes were accepted")
        settled = self.state in ("approved", "accepted", "discarded", "rejected")
        if settled != (self.settled_at is not None):
            raise fail(where, "settledAt is present exactly when the changes are settled")
        if settled and self.worktree is not None:
            raise fail(where, "settled changes have no worktree")
        if self.at_end is not None and (self.at_end is not True or self.state != "approved"):
            raise fail(where, "atEnd is true, and only on approved changes")


@dataclass(frozen=True, kw_only=True)
class OutsideChangeData(Message):
    """One change outside a run's declared effects (effects.schema.json#/$defs/change)."""

    path: str = json_field("path", pattern=THEATRE_PATH)
    change: Literal["added", "modified", "removed", "moved"] = json_field("change")
    needs: Literal["write", "delete", "move"] = json_field("needs")
    to: str | None = json_field("to", default=None, pattern=THEATRE_PATH)

    def _check(self, where: str) -> None:
        if (self.change == "moved") != (self.to is not None):
            raise fail(where, "to is present exactly when the change is moved")


@dataclass(frozen=True, kw_only=True)
class AuditData(Message):
    """What the audit of a run's changes found: the changes outside its declaration (none when
    every change was declared), or the error that kept it from running."""

    outside: list[OutsideChangeData] | None = json_field("outside", default=None)
    error: p.ErrorData | None = json_field("error", default=None)

    def _check(self, where: str) -> None:
        if (self.outside is None) == (self.error is None):
            raise fail(where, "an audit holds either outside or error")


@dataclass(frozen=True)
class NoticeData(Message):
    """A notice (notice.schema.json)."""

    code: str = json_field("code", pattern=CODE)
    problem: str = json_field("problem", min_length=1)
    fix: str = json_field("fix", min_length=1)
    path: str | None = json_field("path", default=None, min_length=1)
    details: dict[str, object] | None = json_field("details", default=None)

    @classmethod
    def of(cls, notice: Notice) -> NoticeData:
        return cls.from_data(notice.to_data())

    def to_notice(self) -> Notice:
        if self.code not in NOTICE_CODES:
            raise ProtocolError(f"notice: {self.code!r} isn't a notice code troupe declares")
        return Notice(self.code, self.problem, self.fix, self.path, dict(self.details or {}))


@dataclass(frozen=True)
class RunNotice(Message):
    """A notice troupe raised for a run, as the run's history recorded it, and when."""

    at: str = json_field("at", pattern=TIME)
    notice: NoticeData = json_field("notice")


CostKind = Literal["reported", "estimated"]


@dataclass(frozen=True)
class CostData(Message):
    """What a run cost in US dollars, and whether its service reported it or troupe's price
    estimated it (run-usage-display D1)."""

    usd: float = json_field("usd", minimum=0)
    kind: CostKind = json_field("kind")


@dataclass(frozen=True)
class ToolData(Message):
    """A tool's run's tool and its inputs, each a typed value (pause-and-resume D4)."""

    name: str = json_field("name", pattern=ACTOR_NAME)
    inputs: dict[str, object] = json_field("inputs")

    def _check(self, where: str) -> None:
        check_typed_values(self.inputs, f"{where}.inputs")


def check_typed_values(given: dict[str, object], where: str) -> None:
    """Each of a tool's inputs or outputs: named as a field is, its value typed (value.schema.json;
    tool/declaration.schema.json's fieldName). A refused value is never repeated."""
    from troupe_plugin_sdk import values

    for key, value in given.items():
        if not ACTOR_NAME.match(key):
            raise fail(
                where, "each name is lowercase letters, digits and -, starting with a letter"
            )
        try:
            values.read_value(value, field=key)
        except values.ValueRefused:
            raise fail(f"{where}.{key}", "must be a typed value") from None


@dataclass(frozen=True)
class TimeCueData(Message):
    """A paused run's cue: due at an absolute instant, with its offset (pause-and-resume D6)."""

    kind: Literal["time"] = json_field("kind")
    until: str = json_field("until", pattern=INSTANT)


@dataclass(frozen=True, kw_only=True)
class ResumedData(Message):
    """Who carried a paused run on, when, and whether early and why."""

    by: ActorData = json_field("by")
    at: str = json_field("at", pattern=TIME)
    early: bool = json_field("early")
    reason: str | None = json_field("reason", default=None, min_length=1)


@dataclass(frozen=True, kw_only=True)
class PauseData(Message):
    """A tool's run's pause, with its resume once carried on (pause-and-resume D10)."""

    cue: TimeCueData = json_field("cue")
    paused_at: str = json_field("pausedAt", pattern=TIME)
    resumed: ResumedData | None = json_field("resumed", default=None)


@dataclass(frozen=True, kw_only=True)
class RunSummary(Message):
    """A run as status, logs and perform report it. A field with nothing to say is left out; an
    ended run, and only an ended one, has an outcome and an end time, and what troupe takes from
    the run's end (error, audit, transcript, stderr, recording)."""

    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    """The performance the run is a step of (spec: performances)."""
    step: int = json_field("step", minimum=1)
    """The run's step in its performance, counting from 1."""
    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    """The actor; None for a tool's run, which names its ``tool`` instead."""
    tool: ToolData | None = json_field("tool", default=None)
    started_by: ActorData = json_field("startedBy")
    runner: RunnerData | None = json_field("runner", default=None)
    stage: StageData | None = json_field("stage", default=None)
    effect_check: EffectCheck | None = json_field("effectCheck", default=None)
    workspace: Workspace | None = json_field("workspace", default=None)
    state: State = json_field("state")
    outcome: OutcomeName | None = json_field("outcome", default=None)
    error: p.ErrorData | None = json_field("error", default=None)
    audit: AuditData | None = json_field("audit", default=None)
    events: int = json_field("events", minimum=0)
    started_at: str = json_field("startedAt", pattern=TIME)
    ended_at: str | None = json_field("endedAt", default=None, pattern=TIME)
    transcript: str | None = json_field("transcript", default=None, pattern=p.REF_PATTERN)
    transcript_format: Literal["native", "kinds"] | None = json_field(
        "transcriptFormat", default=None
    )
    stderr: str | None = json_field("stderr", default=None, pattern=p.REF_PATTERN)
    recording: RecordingFailure | None = json_field("recording", default=None)
    notices: list[RunNotice] | None = json_field("notices", default=None, min_items=1)
    changes: ChangesData | None = json_field("changes", default=None)
    usage: p.Usage | None = json_field("usage", default=None)
    cost: CostData | None = json_field("cost", default=None)
    approvers: ApproversData | None = json_field("approvers", default=None)
    gate: list[GateStepData] | None = json_field("gate", default=None, min_items=1)
    actor_now: str | None = json_field("actorNow", default=None, pattern=ACTOR_NAME)
    """The actor's name now, when it was renamed since the run (config-mv design D4)."""
    pause: PauseData | None = json_field("pause", default=None)
    output: dict[str, object] | None = json_field("output", default=None)

    @property
    def name(self) -> str:
        """The run's actor, or its tool's name."""
        return self.tool.name if self.tool is not None else str(self.actor)

    def _check_tool(self, where: str) -> None:
        """A tool's run has no runner, so nothing troupe takes from a runner (run.schema.json's
        "A tool's run")."""
        from_a_runner = {
            "usage": self.usage,
            "cost": self.cost,
            "audit": self.audit,
            "error": self.error,
            "transcript": self.transcript,
            "transcriptFormat": self.transcript_format,
            "stderr": self.stderr,
            "recording": self.recording,
        }
        for name, value in from_a_runner.items():
            if value is not None:
                raise fail(where, f"a tool's run has no {name}")
        if self.output is not None:
            check_typed_values(self.output, f"{where}.output")

    def _check_form(self, where: str) -> None:
        actors = {
            "actor": self.actor,
            "runner": self.runner,
            "stage": self.stage,
            "effectCheck": self.effect_check,
            "workspace": self.workspace,
        }
        if self.tool is None:
            for name, value in actors.items():
                if value is None:
                    raise fail(where, f"an actor's run has {name}")
            if self.pause is not None or self.output is not None:
                raise fail(where, "only a tool's run has a pause or an output")
        else:
            for name, value in {**actors, "actorNow": self.actor_now}.items():
                if value is not None:
                    raise fail(where, f"a tool's run has no {name}")
        if self.state == "waiting" and (self.tool is None or self.pause is None):
            raise fail(where, "only a paused tool's run is waiting")

    def _check(self, where: str) -> None:
        self._check_form(where)
        if self.tool is not None:
            self._check_tool(where)
        ended = self.state == "ended"
        if ended != (self.outcome is not None) or ended != (self.ended_at is not None):
            raise fail(where, "outcome and endedAt are present exactly when state is ended")
        if not ended:
            # troupe takes each of these from the run's end (client-protocol, #313).
            from_the_end = {
                "audit": self.audit,
                "error": self.error,
                "transcript": self.transcript,
                "transcriptFormat": self.transcript_format,
                "stderr": self.stderr,
                "recording": self.recording,
            }
            for name, value in from_the_end.items():
                if value is not None:
                    raise fail(where, f"{name} is present only when state is ended")
        if (self.transcript is None) != (self.transcript_format is None):
            raise fail(where, "transcriptFormat is present exactly when transcript is")
        if ended and (self.audit is None) != (self.transcript is None):
            raise fail(
                where,
                "audit is present exactly when an ended run's runner started, that is when it "
                "has a transcript",
            )
        worktree = isinstance(self.workspace, WorktreeWorkspace)
        if worktree != (self.changes is not None):
            raise fail(where, "changes are present exactly when the workspace is a worktree")
        if worktree != (self.approvers is not None):
            raise fail(where, "approvers are present exactly when the workspace is a worktree")
        if not worktree and self.gate is not None:
            raise fail(where, "a run in the theatre has no gate")


HostEvent = (
    p.InitEvent
    | p.TurnEvent
    | p.ToolCallEvent
    | p.ToolResultEvent
    | p.RetryEvent
    | p.ContextEvent
    | p.LogEvent
    | p.ServedModelEvent
    | p.ResultEvent
    | p.OversizedEvent
)
"""A run event as troupe passes it on: the runner's, or the oversized stand-in for one."""


@dataclass(frozen=True)
class LoggedEvent(Tagged):
    """One run event as recorded, and when troupe recorded it."""

    TYPE: ClassVar[str | None] = "event"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    seq: int = json_field("seq", minimum=0)
    at: str = json_field("at", pattern=TIME)
    event: HostEvent = json_field("event")

    def _check(self, where: str) -> None:
        if self.event.run_id != self.run_id or self.event.seq != self.seq:
            raise fail(where, "the event's runId and seq must be the logged event's own")


# Updates.


@dataclass(frozen=True)
class Performed(Message):
    """What a performance performs: an actor, by its name then (spec: performances)."""

    kind: Literal["actor", "flow"] = json_field("kind")
    name: str = json_field("name", pattern=ACTOR_NAME)


@dataclass(frozen=True)
class PerformanceStarted(Tagged):
    """A performance's start is recorded: sent once, before its first run's ``started``
    (performances design D7)."""

    TYPE: ClassVar[str | None] = "performance-started"
    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    performed: Performed = json_field("performed")
    steps: int = json_field("steps", minimum=1)
    """How many steps the performance has: one for an actor, a flow's number of steps."""


@dataclass(frozen=True)
class Started(Tagged):
    TYPE: ClassVar[str | None] = "started"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    step: int = json_field("step", minimum=1)
    steps: int = json_field("steps", minimum=1)
    """How many steps the performance has, so each step is named k/n wherever it's followed."""
    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    """The actor the step runs; None when it runs a tool."""
    worktree: str | None = json_field("worktree", default=None, pattern=THEATRE_PATH)
    tool: str | None = json_field("tool", default=None, pattern=ACTOR_NAME)
    """The tool the step runs; None when it runs an actor (pause-and-resume D10)."""

    @property
    def name(self) -> str:
        """The step's actor, or its tool."""
        return str(self.tool if self.tool is not None else self.actor)

    def _check(self, where: str) -> None:
        if (self.actor is None) == (self.tool is None):
            raise fail(where, "a step's start names exactly one of actor and tool")
        if self.tool is not None and self.worktree is not None:
            raise fail(where, "a tool's step has no worktree")


@dataclass(frozen=True)
class Paused(Tagged):
    """A tool's run paused on its cue: perform stops here (pause-and-resume D10)."""

    TYPE: ClassVar[str | None] = "paused"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    step: int = json_field("step", minimum=1)
    steps: int = json_field("steps", minimum=1)
    tool: str = json_field("tool", pattern=ACTOR_NAME)
    cue: TimeCueData = json_field("cue")


@dataclass(frozen=True)
class LoggedNotice(Tagged):
    """A notice troupe raised for a run and recorded in its history, in its place among the run's
    events, and when troupe recorded it. Its kind isn't ``notice``, which marks the notices a query
    sends itself, outside the run's history (run-notices-in-history design D8)."""

    TYPE: ClassVar[str | None] = "run-notice"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    at: str = json_field("at", pattern=TIME)
    notice: NoticeData = json_field("notice")


LogEntry = LoggedEvent | LoggedNotice
"""One entry of a run's log: a run event or a recorded notice."""


@dataclass(frozen=True)
class NoticeUpdate(Tagged):
    TYPE: ClassVar[str | None] = "notice"
    notice: NoticeData = json_field("notice")


PerformUpdate = PerformanceStarted | Started | Paused | LoggedEvent | NoticeUpdate
LogsUpdate = LoggedEvent | LoggedNotice | NoticeUpdate | Started


# Results and the queries' requests.


@dataclass(frozen=True)
class TextSummary(Message):
    """Text a rehearsal names without showing: its hash and length."""

    hash: str = json_field("hash", pattern=p.REF_PATTERN)
    length: int = json_field("length", minimum=0)


@dataclass(frozen=True)
class RehearsedWorkspace(Message):
    """Where a rehearsed perform would work: its own worktree made at ``base``, or the theatre."""

    kind: Literal["worktree", "theatre"] = json_field("kind")
    base: str | None = json_field("base", default=None, pattern=COMMIT)

    def _check(self, where: str) -> None:
        if (self.kind == "worktree") != (self.base is not None):
            raise fail(where, "base is present exactly when kind is worktree")


# Runtimes, as troupe resolves them (runtimes design D8, D9).

RUNTIME_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
RuntimeSource = Literal["default", "theatre", "env", "actor"]


@dataclass(frozen=True)
class SourcedValue(Message):
    """A resolved value, and where it came from."""

    value: str = json_field("value", min_length=1)
    source: RuntimeSource = json_field("source")


@dataclass(frozen=True)
class CredentialName(Message):
    """Where a credential is read from: its variable's name (``value``) when config or a built-in
    named it, or the variable that named it (``named_by``) when the environment did, never that
    name (runtime-checks design D6). Exactly one is present; the schema says so."""

    source: RuntimeSource = json_field("source")
    value: str | None = json_field("value", default=None, min_length=1)
    named_by: str | None = json_field("namedBy", default=None, min_length=1)

    def _check(self, where: str) -> None:
        if (self.value is None) == (self.named_by is None):
            raise fail(where, "holds exactly one of value and namedBy")
        if self.named_by is not None and self.source != "env":
            raise fail(where, "namedBy comes from the environment: its source is env")


@dataclass(frozen=True)
class ResolvedCredential(Message):
    """A credential by where it's read from and whether that's set: never its value."""

    env: CredentialName = json_field("env")
    set: bool = json_field("set")


@dataclass(frozen=True)
class SourcedPrice(Message):
    """A model's price, and where it came from."""

    value: p.Price = json_field("value")
    source: RuntimeSource = json_field("source")


@dataclass(frozen=True)
class SourcedEngine(Message):
    """What serves a runtime's endpoint, and where that came from."""

    value: p.RuntimeEngine = json_field("value")
    source: RuntimeSource = json_field("source")


@dataclass(frozen=True)
class ResolvedRuntime(Message):
    """A runtime as troupe resolves it, each value with its source."""

    name: str = json_field("name", pattern=RUNTIME_NAME)
    endpoint: SourcedValue | None = json_field("endpoint", default=None)
    """None for an in-process runtime, which has no endpoint (in-process-runner design D5)."""
    model: SourcedValue | None = json_field("model", default=None)
    credential: ResolvedCredential | None = json_field("credential", default=None)
    engine: SourcedEngine | None = json_field("engine", default=None)
    """None when the runtime names no engine (local-engine-context design D1)."""
    price: SourcedPrice | None = json_field("price", default=None)


@dataclass(frozen=True, kw_only=True)
class Rehearsal(Message):
    """What a perform would run, after every check it makes before starting the runner."""

    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    """None for a tool's step, which names its ``tool`` instead."""
    runner: str | None = json_field("runner", default=None, pattern=RUNNER_NAME)
    stage: StageData | None = json_field("stage", default=None)
    effect_check: EffectCheck | None = json_field("effectCheck", default=None)
    effects: p.EffectsDeclaration | None = json_field("effects", default=None)
    config: list[str] | None = json_field("config", default=None, min_items=1)
    character: TextSummary | None = json_field("character", default=None)
    direction: TextSummary | None = json_field("direction", default=None)
    workspace: RehearsedWorkspace | None = json_field("workspace", default=None)
    tool: ToolData | None = json_field("tool", default=None)
    """A tool's step: its tool and inputs (pause-and-resume D10); None for an actor's."""
    runtime: ResolvedRuntime | None = json_field("runtime", default=None)
    approvers: ApproversData | None = json_field("approvers", default=None)
    """None for a run in the theatre, which has no gate."""
    flow: str | None = json_field("flow", default=None, pattern=ACTOR_NAME)
    """The flow that would be performed; None for an actor."""
    steps: list[Rehearsal] | None = json_field("steps", default=None, min_items=1)
    """Each of a flow's steps as its run would start (spec: flows, "Performing a flow runs its
    steps in order"); None for an actor. The fields above are the first step's."""

    def _check(self, where: str) -> None:
        actors = (
            self.actor,
            self.runner,
            self.stage,
            self.effect_check,
            self.effects,
            self.config,
            self.workspace,
        )
        if self.tool is None and any(value is None for value in actors):
            raise fail(
                where,
                "an actor's rehearsal has its actor, runner, stage, effects, "
                "effectCheck, config and workspace",
            )
        extra = (self.character, self.direction, self.runtime, self.approvers)
        if self.tool is not None and any(value is not None for value in (*actors, *extra)):
            raise fail(where, "a tool's rehearsal has only its tool")
        if (self.flow is None) != (self.steps is None):
            raise fail(where, "flow and steps are present together")
        for step in self.steps or ():
            if step.flow is not None or step.steps is not None:
                raise fail(where, "a step's rehearsal holds no flow or steps of its own")


@dataclass(frozen=True)
class PerformResult(Message):
    """The run as recorded, or, for a rehearsal, what would run: exactly one."""

    run: RunSummary | None = json_field("run", default=None)
    performance: PerformanceSummary | None = json_field("performance", default=None)
    """The run's performance, as status summarises it; None for a rehearsal."""
    landing: RunSummary | None = json_field("landing", default=None)
    """The flow's landing step's run, when a tool step ended the flow after it: kept now, or
    waiting at its gate (pause-and-resume D13); None otherwise."""
    rehearsal: Rehearsal | None = json_field("rehearsal", default=None)

    def _check(self, where: str) -> None:
        if (self.run is None) == (self.rehearsal is None):
            raise fail(where, "has exactly one of run and rehearsal")
        if self.landing is not None and self.run is None:
            raise fail(where, "landing comes only with run")


@dataclass(frozen=True)
class StatusRequest(Message):
    run: str | None = json_field("run", default=None, pattern=RUN_REF)
    limit: int | None = json_field("limit", default=None, minimum=1)

    def _check(self, where: str) -> None:
        if self.run is not None and self.limit is not None:
            raise fail(where, "give a run or a limit, not both: a limit is for a list")
        if self.limit is not None and self.limit > STATUS_LIMIT_MAX:
            raise fail(f"{where}.limit", f"must be at most {STATUS_LIMIT_MAX}")


@dataclass(frozen=True)
class OpenCue(Message):
    """A run whose changes wait at its gate, as status lists it."""

    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    actor: str = json_field("actor", pattern=ACTOR_NAME)
    role: GateRole = json_field("role")
    raised_at: str = json_field("raisedAt", pattern=TIME)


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
    step: int = json_field("step", minimum=1)
    state: Literal[
        "waiting",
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
    "landing",
]


@dataclass(frozen=True)
class PerformanceCue(Message):
    """What a performance paused on a tool's cue waits for (pause-and-resume D10)."""

    step: int = json_field("step", minimum=1)
    tool: str = json_field("tool", pattern=ACTOR_NAME)
    kind: Literal["time"] = json_field("kind")
    until: str = json_field("until", pattern=INSTANT)


@dataclass(frozen=True)
class BranchLine(Message):
    """One branch of a split performance, as that branch alone reads it (#553 review r8)."""

    phase: BranchPhase = json_field("phase")
    step: int = json_field("step", minimum=1)
    outcome: EndOutcome | None = json_field("outcome", default=None)


@dataclass(frozen=True)
class PerformanceSummary(Message):
    """A performance as status shows it: what it performed, its steps, where it is, and its runs
    (actor-sequences design D10)."""

    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    performed: Performed = json_field("performed")
    steps: int = json_field("steps", minimum=1)
    state: PerformanceState = json_field("state")
    step: int = json_field("step", minimum=1)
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
    cue: PerformanceCue | None = json_field("cue", default=None)
    """What it waits for when paused on a tool's cue; None otherwise."""

    def _check(self, where: str) -> None:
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
    cues: list[OpenCue] = json_field("cues")
    notices: list[NoticeData] = json_field("notices")
    performances: list[PerformanceSummary] = json_field("performances")
    """The performances the runs are steps of, newest first."""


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


def parse_update(kind: object, data: object) -> Message:
    """An update for a method whose updates are ``kind`` (PerformUpdate or LogsUpdate)."""
    message = decode(kind, data, "update")
    if not isinstance(message, Message):
        raise TypeError(f"{kind!r} isn't a union of tagged messages")
    return message


# A worktree run's changes: diff, accept and discard (worktree-stage design D6).


@dataclass(frozen=True)
class DiffRequest(Message):
    run: str = json_field("run", pattern=RUN_REF)


@dataclass(frozen=True, kw_only=True)
class DiffResult(Message):
    """A worktree run's captured diff, as the artifact store holds it."""

    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    base: str = json_field("base", pattern=COMMIT)
    changes: ChangesData = json_field("changes")
    patch: str | None = json_field("patch", default=None)
    encoding: Literal["utf-8", "base64"] | None = json_field("encoding", default=None)

    def _check(self, where: str) -> None:
        if (self.patch is None) != (self.encoding is None):
            raise fail(where, "encoding is present exactly when patch is")


@dataclass(frozen=True)
class AcceptRequest(Message):
    run: str = json_field("run", pattern=RUN_REF)
    reason: str | None = json_field("reason", default=None, min_length=1)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class ApproveRequest(Message):
    """Answer a run's open cue by keeping its changes (spec: gates)."""

    run: str = json_field("run", pattern=RUN_REF)
    reason: str | None = json_field("reason", default=None, min_length=1)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class ResumeRequest(Message):
    """Carry on a performance paused on a tool's cue (spec: pauses)."""

    run: str = json_field("run", pattern=RUN_REF)
    now: bool | None = json_field("now", default=None)
    reason: str | None = json_field("reason", default=None, min_length=1)
    rehearse: bool | None = json_field("rehearse", default=None)

    def _check(self, where: str) -> None:
        if self.now and self.reason is None:
            raise fail(where, "now needs a reason")


@dataclass(frozen=True)
class RejectRequest(Message):
    """Answer a run's open cue by removing its worktree (spec: gates)."""

    run: str = json_field("run", pattern=RUN_REF)
    reason: str | None = json_field("reason", default=None, min_length=1)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class AcceptResult(Message):
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    files: list[str] = json_field("files", min_items=1)
    rehearsed: bool = json_field("rehearsed")
    notices: list[NoticeData] = json_field("notices")


@dataclass(frozen=True)
class ApproveResult(AcceptResult):
    """What approving did: kept the work, or let a flow's step go on and carried the flow on
    (actor-sequences design D7)."""

    carried_on: PerformResult | None = json_field("carriedOn", default=None)
    """The rest of the flow, as perform returns it; None when approving kept the work."""


@dataclass(frozen=True)
class ResumeResult(Message):
    """The performance carried on: perform's result for its remaining steps (spec: pauses)."""

    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    rehearsed: bool = json_field("rehearsed")
    carried_on: PerformResult = json_field("carriedOn")


@dataclass(frozen=True)
class DiscardRequest(Message):
    run: str = json_field("run", pattern=RUN_REF)
    reason: str | None = json_field("reason", default=None, min_length=1)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class DiscardedRun(Message):
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    worktree: str | None = json_field("worktree", default=None, pattern=THEATRE_PATH)
    """The worktree removed with it (or that would be); None when none was left here."""


@dataclass(frozen=True)
class DiscardResult(Message):
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    rehearsed: bool = json_field("rehearsed")
    notices: list[NoticeData] = json_field("notices")
    worktree: str | None = json_field("worktree", default=None, pattern=THEATRE_PATH)
    """The worktree removed (or that would be); None when none was left (#553 review r5)."""
    discarded: list[DiscardedRun] | None = json_field("discarded", default=None, min_items=2)
    """Every run settled, when more than one was, each with its worktree (#553 review r6)."""


SPLIT = "split"
"""The outcome of a performance ended differently on more than one branch, all merged: it holds
every end, and none is picked (owner, 2026-11-30, "One idea: 'split'")."""


def _count(n: int) -> str:
    return {1: "one", 2: "two", 3: "three"}.get(n, str(n))


def split_said(
    outcome: str | None, ends: Sequence[str], open_parts: Sequence[tuple[int, str]]
) -> str:
    """What each branch left, as status and every split refusal say it: "rejected on one; step
    2 waiting on two" (owner, 2026-11-30). ``ends``: every end's outcome, when there's more than
    one; ``open_parts``: (step, changes state) of each run left open."""
    parts: list[str] = [f"{end} on one" for end in ends]
    if not ends and outcome is not None:
        parts.append(outcome)
    grouped: dict[tuple[int, str], int] = {}
    for part in open_parts:
        grouped[part] = grouped.get(part, 0) + 1
    for (step, state), n in sorted(grouped.items()):
        parts.append(f"step {step} {state} on {_count(n)}")
    return "; ".join(parts) if parts else "every branch settled"


def split_fix(short: str, running: bool, settle: Sequence[str], quote: str = "") -> str:
    """What settles a split performance, said alike by status's notice and the CLI's line
    (#553 review r15, N5): a step still running here is followed, then discarded; else discard,
    when it would go through; else nothing more. ``quote`` marks each command (the CLI's)."""
    if running:
        return (
            f"A step is still running here: follow it with {quote}troupe logs {short} --follow"
            f"{quote}, and {quote}troupe discard {short}{quote} once it stops."
        )
    if "discard" in settle:
        return f"{quote}troupe discard {short}{quote} discards the work every branch left."
    return "Nothing more can be done with it: your files hold whatever your merge kept."


def lines_said(lines: Sequence[tuple[str, int, str | None]]) -> str:
    """What each branch of a split performance left, from its own line: "rejected on one; step
    2's work went on and never landed on one" (#553 review r8). ``lines``: (phase, step,
    outcome) of each."""

    def one(phase: str, step: int, outcome: str | None) -> str:
        return {
            "in-step": f"step {step} stopped in its run",
            "waiting": f"step {step} waiting at its gate",
            "gone-on": f"step {step}'s work went on and never landed",
            "pending-last": f"step {step}'s work pending",
            "ended-unsettled": f"{outcome} at step {step}, its work left",
            "nothing-kept": "completed with nothing to keep",
            "paused": f"step {step} paused",
            "landing": f"its work waiting to land after step {step}",
        }.get(phase, outcome or "settled")

    counted: dict[str, int] = {}
    for phase, step, outcome in lines:
        said = one(phase, step, outcome)
        counted[said] = counted.get(said, 0) + 1
    return "; ".join(f"{said} on {_count(n)}" for said, n in counted.items())


# Config and init's messages, in a module of their own, read here as every other message is.
from troupe.core.client.config_messages import *  # noqa: E402, F403
