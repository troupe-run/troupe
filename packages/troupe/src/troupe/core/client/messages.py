"""The client protocol's messages as Python types (spec: client-protocol; perform-status-logs
design D2).

The JSON Schemas in protocol/schemas/client/ are the source of truth (decision #7). These types
mirror them by hand, and the tests check every type against the schemas. ``from_data`` is strict:
anything a schema refuses raises ProtocolError, which the dispatcher reports as
client.invalid-request, naming where.
"""

import re
from dataclasses import dataclass
from typing import Any, ClassVar, Literal

from troupe.core.client.lineage_messages import SETTING as SETTING
from troupe.core.client.lineage_messages import STAGE_NAME as STAGE_NAME
from troupe.core.client.lineage_messages import ActorData as ActorData
from troupe.core.client.lineage_messages import AllowanceData as AllowanceData
from troupe.core.client.lineage_messages import PersonData as PersonData
from troupe.core.client.lineage_messages import StageData as StageData
from troupe.core.client.rehearsal_messages import CODE as CODE
from troupe.core.client.rehearsal_messages import COMMIT as COMMIT
from troupe.core.client.rehearsal_messages import NoticeData as NoticeData
from troupe.core.client.rehearsal_messages import RehearsedLimit as RehearsedLimit
from troupe.core.client.rehearsal_messages import RehearsedSource as RehearsedSource
from troupe.core.client.rehearsal_messages import RehearsedTo as RehearsedTo
from troupe.core.client.rehearsal_messages import RehearsedWorkspace as RehearsedWorkspace
from troupe.core.client.rehearsal_messages import TextSummary as TextSummary
from troupe.core.client.rehearsal_messages import check_tool_parts
from troupe.core.client.runtime_messages import RUNTIME_NAME as RUNTIME_NAME
from troupe.core.client.runtime_messages import CredentialName as CredentialName
from troupe.core.client.runtime_messages import PassthroughSource as PassthroughSource
from troupe.core.client.runtime_messages import RehearsedPassthrough as RehearsedPassthrough
from troupe.core.client.runtime_messages import ResolvedCredential as ResolvedCredential
from troupe.core.client.runtime_messages import ResolvedRuntime as ResolvedRuntime
from troupe.core.client.runtime_messages import RuntimeSource as RuntimeSource
from troupe.core.client.runtime_messages import SourcedEngine as SourcedEngine
from troupe.core.client.runtime_messages import SourcedPrice as SourcedPrice
from troupe.core.client.runtime_messages import SourcedValue as SourcedValue
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, decode, fail, json_field

ACTOR_NAME: re.Pattern[str] = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
RUNNER_NAME = ACTOR_NAME
RUN_REF: re.Pattern[str] = re.compile(r"\A[0-9a-f]{8}[0-9a-f-]{0,28}\Z")
THEATRE_PATH: re.Pattern[str] = re.compile(
    r"\A(?![/\\])(?![A-Za-z]:)(?!.*\\)(?!(.*/)?\.\.(/|\Z)).+\Z"
)
INSTANT: re.Pattern[str] = re.compile(
    r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}\Z"
)
"""An instant with seconds and its offset, as a typed datetime value records it."""
TIME: re.Pattern[str] = re.compile(
    r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z\Z"
)
STATUS_LIMIT_MAX = 10000
"""The schema's upper bound on status's limit."""

State = Literal["running", "waiting", "ended", "interrupted", "unfinished-elsewhere"]
PerformanceState = Literal[
    "running", "waiting", "ended", "interrupted", "unfinished-elsewhere", "split"
]
PerformanceOutcome = Literal[
    "completed", "failed", "timed-out", "stopped", "rejected", "cancelled", "split"
]
EndOutcome = Literal["completed", "failed", "timed-out", "stopped", "rejected", "cancelled"]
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
    flow (``actor``), the direction, a flow's inputs as given, a run timeout, and whether to
    rehearse (config-model design D14; step-references design D4; run-limits design D4)."""

    actor: str = json_field("actor", pattern=ACTOR_NAME)
    direction: str | None = json_field("direction", default=None)
    rehearse: bool | None = json_field("rehearse", default=None)
    inputs: dict[str, object] | None = json_field("inputs", default=None)
    """Each input by name, as given: text, or a non-empty list of texts for a choice of several.
    troupe parses them by the flow's declarations."""
    timeout: str | None = json_field("timeout", default=None)
    """The run timeout of every actor run the performance starts, as given to ``--timeout``: a
    parameter of this command, never a setting (run-limits design D4). troupe parses it."""

    def _check(self, where: str) -> None:
        for name, given in (self.inputs or {}).items():
            at = f"{where}.inputs"
            if not isinstance(name, str) or ACTOR_NAME.match(name) is None:
                raise fail(at, "an input's name is lowercase letters, digits and -")
            texts = given if isinstance(given, list) else [given]
            if not texts or not all(isinstance(text, str) for text in texts):
                raise fail(f"{at}.{name}", "an input is text, or a non-empty list of texts")


# A run as status and logs report it.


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
    "pending", "went-on", "conflicted", "accepted", "discarded", "none", "uncaptured"
]
"""A changes state one branch alone reads: every state but ``forked``."""
ChangesState = Literal[
    "pending",
    "went-on",
    "conflicted",
    "accepted",
    "discarded",
    "none",
    "uncaptured",
    "forked",
]
ROLE: re.Pattern[str] = ACTOR_NAME
"""A role's name, as a question's or a landing conflict's role is written: the entity-name rule
(question.schema.json#/$defs/role, client/run.schema.json#/$defs/role). Whether it's declared
is config's check."""
RoleName = str
"""A role a performance waits for, by its name: a declared role (``ROLE``)."""


@dataclass(frozen=True)
class LandingConflictData(Message):
    """The landing conflict a run's changes wait on, the open cue (remove-gates design D3)."""

    files: list[str] = json_field("files", min_items=1)
    role: RoleName = json_field("role", pattern=ROLE)
    at: str = json_field("at", pattern=TIME)


@dataclass(frozen=True, kw_only=True)
class LandingSettledData(Message):
    """How a person settled a landing conflict: who, how, in role director, whether they held it
    by config, and when (remove-gates design D5)."""

    by: Literal["accepted", "discarded"] = json_field("by")
    actor: ActorData = json_field("actor")
    role: RoleName = json_field("role", pattern=ROLE)
    holder: bool = json_field("holder")
    reason: str | None = json_field("reason", default=None, min_length=1)
    at: str = json_field("at", pattern=TIME)


@dataclass(frozen=True, kw_only=True)
class LandingData(Message):
    """What troupe's landing check did with a landing run's work (remove-gates design D2, D3)."""

    outcome: Literal["clean", "conflict"] = json_field("outcome")
    files: list[str] | None = json_field("files", default=None, min_items=1)
    at: str = json_field("at", pattern=TIME)
    settled: LandingSettledData | None = json_field("settled", default=None)

    def _check(self, where: str) -> None:
        conflict = self.outcome == "conflict"
        if conflict != (self.files is not None):
            raise fail(where, "files are present exactly when the landing conflicted")
        if self.settled is not None and not conflict:
            raise fail(where, "only a conflicted landing is settled by a person")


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
    conflict: LandingConflictData | None = json_field("conflict", default=None)
    """The landing conflict they wait on; None unless conflicted (remove-gates design D3)."""
    files: list[str] | None = json_field("files", default=None, min_items=1)
    """The files keeping them changed; None unless accepted."""
    ends: list[RunEnd] | None = json_field("ends", default=None, min_items=2)
    """Every end of a run whose own history forked; None unless forked (#572)."""

    def _check(self, where: str) -> None:
        if (self.state == "forked") != (self.ends is not None):
            raise fail(where, "ends are present exactly when the changes are forked")
        if self.state == "forked" and self.worktree is not None:
            raise fail(where, "forked changes have no worktree")
        if self.state in ("pending", "conflicted") and (
            (self.diff is None and self.sofar is None) or self.worktree is None
        ):
            raise fail(where, f"{self.state} changes have a diff or a diff so far, and a worktree")
        if (self.state == "conflicted") != (self.conflict is not None):
            raise fail(where, "conflict is present exactly when state is conflicted")
        if self.state in ("none", "uncaptured") and (
            self.diff is not None or self.sofar is not None or not self.worktree
        ):
            raise fail(where, f"{self.state} changes have a worktree and no diff or diff so far")
        if self.files is not None and self.state != "accepted":
            raise fail(where, "files are present only when the changes were accepted")
        settled = self.state in ("went-on", "accepted", "discarded")
        if settled != (self.settled_at is not None):
            raise fail(where, "settledAt is present exactly when the changes are settled")
        if settled and self.worktree is not None:
            raise fail(where, "settled changes have no worktree")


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


@dataclass(frozen=True)
class StepReferenceData(Message):
    """An input that names an earlier step's output: the step's id and the output's name
    (flow.schema.json's stepReference; step-references design D1)."""

    step: str = json_field("step", pattern=ACTOR_NAME)
    output: str = json_field("output", pattern=ACTOR_NAME)


def check_typed_values(given: dict[str, object], where: str) -> None:
    """Each of a tool's inputs or outputs: named as a field is, its value typed (value.schema.json)
    or shaped (tool/declaration.schema.json's shapedValue). A refused value is never repeated."""
    from troupe.core import tools
    from troupe_plugin_sdk import values

    for key, value in given.items():
        if not ACTOR_NAME.match(key):
            raise fail(
                where, "each name is lowercase letters, digits and -, starting with a letter"
            )
        try:
            tools.read_recorded(value, field=key)
        except values.ValueRefused:
            raise fail(f"{where}.{key}", "must be a typed or shaped value") from None


@dataclass(frozen=True)
class TimeCueData(Tagged):
    """A paused run's cue: due at an absolute instant, with its offset (pause-and-resume D6)."""

    TYPE: ClassVar[str | None] = "time"
    until: str = json_field("until", pattern=INSTANT)


@dataclass(frozen=True)
class AnswerCueData(Tagged):
    """A paused run's cue: waiting for its question's answer, the question recorded whole as it
    was asked (questions design D5)."""

    TYPE: ClassVar[str | None] = "answer"
    question: dict[str, object] = json_field("question")

    def _check(self, where: str) -> None:
        from troupe.core.questions import record

        try:
            record.read(self.question)
        except ValueError as error:
            raise fail(f"{where}.question", str(error)) from None


@dataclass(frozen=True)
class LastCheckData(Message):
    """A pull request as a wait-for's source last saw it, and when (wait-for design D10)."""

    status: Literal["draft", "open", "merged", "closed"] = json_field("status")
    observed_at: str = json_field("observedAt", min_length=1)

    @classmethod
    def of(cls, observed: Any) -> LastCheckData:  # noqa: ANN401 - a sources.observe.Observation
        """What an observation says the pull request was, and when."""
        return cls.from_data(
            {"status": observed.state["status"], "observedAt": observed.state["observedAt"]}
        )


@dataclass(frozen=True, kw_only=True)
class ObservationData(Message):
    """What a source answered about a wait-for's pull request, as Run.Observed records it, by
    the source's system actor and when troupe recorded it (wait-for design D5, D10)."""

    by: str = json_field("by", min_length=1)
    at: str = json_field("at", pattern=TIME)
    source: str = json_field("source", pattern=ACTOR_NAME)
    subject: dict[str, object] = json_field("subject")
    transition: str = json_field("transition", min_length=1)
    outcome: Literal["reached", "not-yet"] = json_field("outcome")
    state: dict[str, object] = json_field("state")
    event: dict[str, object] | None = json_field("event", default=None)


@dataclass(frozen=True)
class EventCueData(Tagged):
    """A paused run's cue: waiting for a pull request's transition, as a source sees it, with
    its time limit if it has one (wait-for design D4). Its shape is run-paused.schema.json's."""

    TYPE: ClassVar[str | None] = "event"
    source: str = json_field("source", pattern=ACTOR_NAME)
    subject: dict[str, object] = json_field("subject")
    transition: str = json_field("transition", min_length=1)
    limit: dict[str, object] | None = json_field("limit", default=None)

    def _check(self, where: str) -> None:
        from troupe.core.tools import cues

        try:
            cues.read_cue(self.to_data())
        except (ValueError, KeyError, TypeError) as error:
            raise fail(where, str(error)) from None


def pause_cue(data: dict[str, Any]) -> TimeCueData | AnswerCueData | EventCueData:
    """A recorded cue as its message. A field holding either spells out the union: the decoder
    reads a union, not a ``type`` alias of one."""
    if data.get("kind") == "answer":
        return AnswerCueData.from_data(data)
    if data.get("kind") == "event":
        return EventCueData.from_data(data)
    return TimeCueData.from_data(data)


@dataclass(frozen=True, kw_only=True)
class ResumedData(Message):
    """Who carried a paused run on, when, and whether early and why."""

    by: ActorData = json_field("by")
    at: str = json_field("at", pattern=TIME)
    early: bool = json_field("early")
    reason: str | None = json_field("reason", default=None, min_length=1)


def check_answer_holder(by: ActorData, holder: bool | None, where: str) -> None:
    """An answer says whether its actor held the role, except troupe's own, taken after the
    question's deadline, which says nothing about holding it (role-holders design D5)."""
    if (holder is None) != (by.kind == "system"):
        raise fail(f"{where}.holder", "is required on an answer, and absent on troupe's own")


@dataclass(frozen=True, kw_only=True)
class AnsweredData(Message):
    """Who answered a paused run's question, when, in which role and whether they held it, with
    what and why (questions design D13; role-holders design D6)."""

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
            values.read_value(self.answer, field="answer")
        except values.Refused as refused:
            raise fail(f"{where}.answer", refused.problem) from None


@dataclass(frozen=True)
class PausedCall(Message):
    """The pausing tool's call an actor's run paused on (runner-resume design D12)."""

    call_id: str = json_field("callId", min_length=1)
    tool: str = json_field("tool", pattern=ACTOR_NAME)


@dataclass(frozen=True, kw_only=True)
class PauseData(Message):
    """A run's pause, with its resume once carried on (pause-and-resume D10), or its answer once
    answered (questions D13): a resume only after a time or an event cue (wait-for design D4), an
    answer only after an answer cue.
    An actor's run's names the call it paused on (runner-resume design D12)."""

    cue: TimeCueData | AnswerCueData | EventCueData = json_field("cue")
    paused_at: str = json_field("pausedAt", pattern=TIME)
    resumed: ResumedData | None = json_field("resumed", default=None)
    answered: AnsweredData | None = json_field("answered", default=None)
    call: PausedCall | None = json_field("call", default=None)
    last: LastCheckData | None = json_field("last", default=None)
    """A wait-for's last check, from its own observations (wait-for design D10)."""

    def _check(self, where: str) -> None:
        if self.last is not None and not isinstance(self.cue, EventCueData):
            raise fail(where, "last comes only with an event cue")
        if self.resumed is not None and isinstance(self.cue, AnswerCueData):
            raise fail(where, "resumed comes only after a time or an event cue")
        if self.answered is not None and not isinstance(self.cue, AnswerCueData):
            raise fail(where, "answered comes only after an answer cue")


@dataclass(frozen=True)
class RunPart(Message):
    """One runner process of a run carried on after a pause: its transcript and standard error
    (runner-resume design D9)."""

    transcript: str = json_field("transcript", pattern=p.REF_PATTERN)
    transcript_format: Literal["native", "kinds"] = json_field("transcriptFormat")
    stderr: str = json_field("stderr", pattern=p.REF_PATTERN)


@dataclass(frozen=True)
class Route(Message):
    """Where an exit goes: on to a step, to the landing, to a built-in end, or to the
    performance's end with an outcome (flow-steps-map design D5; step-exits design D11). Exactly
    one is set."""

    step: str | None = json_field("step", default=None, pattern=ACTOR_NAME)
    lands: bool | None = json_field("lands", default=None)
    end: Literal["discard", "stop"] | None = json_field("end", default=None)
    ends: Literal["failed", "timed-out"] | None = json_field("ends", default=None)

    def _check(self, where: str) -> None:
        routes = (self.step, self.lands, self.end, self.ends)
        if sum(value is not None for value in routes) != 1:
            raise fail(where, "a route is a step, the landing or an end: exactly one")
        if self.lands is False:
            raise fail(f"{where}.lands", "is true when present")


Exits = dict[str, Route]
"""Each exit a step can take, by name, and where it goes (step-exits design D11)."""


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

    step: str = json_field("step", pattern=ACTOR_NAME)
    visit: int = json_field("visit", minimum=2)
    limit: int = json_field("limit", minimum=1)
    chose: str = json_field("chose", pattern=ACTOR_NAME)


@dataclass(frozen=True)
class ExitTaken(Message):
    """The exit a run's step took, and why (step-exits design D4)."""

    exit: str = json_field("exit", pattern=ACTOR_NAME)
    reason: str | None = json_field("reason", default=None, min_length=1)
    visit_limit: VisitStopData | None = json_field("visitLimit", default=None)
    """The visit limit its chosen exit met, so it exited failed instead (step-loops D2)."""
    route: Route | None = json_field("route", default=None)
    """Where it went, as the performance's start recorded its step's routes; None when status or
    logs couldn't read them, as for a run an older troupe recorded (spec: status-and-logs)."""
    by: str | None = json_field("by", default=None, pattern=ACTOR_NAME)
    """The agent that took it, when its step's performer was a role it held; None when troupe took
    it, or for an actor's or a tool's step (agent-roles design D5)."""
    role: str | None = json_field("role", default=None, pattern=ACTOR_NAME)
    """The role ``by`` took it as; present exactly when ``by`` is."""

    def _check(self, where: str) -> None:
        if (self.by is None) != (self.role is None):
            raise fail(where, "an exit taken names its agent and role together")


@dataclass(frozen=True, kw_only=True)
class RunSummary(Message):
    """A run as status, logs and perform report it. A field with nothing to say is left out; an
    ended run, and only an ended one, has an outcome and an end time, and what troupe takes from
    the run's end (error, audit, transcript, stderr, recording)."""

    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    """The performance the run is a step of (spec: performances)."""
    step: str = json_field("step", pattern=ACTOR_NAME)
    """The run's step: its id in its flow, or its actor's name when an actor is performed alone
    (flow-steps-map design D5, D6)."""
    seq: int = json_field("seq", minimum=1)
    """The run's place in the order its performance's runs started, counting from 1."""
    visit: int | None = json_field("visit", default=None, minimum=2)
    """Its visit of its step, from its second: a loop brought the work back to the step; None for
    its first (step-loops design D6)."""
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
    exit: ExitTaken | None = json_field("exit", default=None)
    """The exit its step took, as its Run.Exited recorded it; None before its end, or for a
    cancelled run (step-exits design D4)."""
    audit: AuditData | None = json_field("audit", default=None)
    events: int = json_field("events", minimum=0)
    started_at: str = json_field("startedAt", pattern=TIME)
    ended_at: str | None = json_field("endedAt", default=None, pattern=TIME)
    transcript: str | None = json_field("transcript", default=None, pattern=p.REF_PATTERN)
    transcript_format: Literal["native", "kinds"] | None = json_field(
        "transcriptFormat", default=None
    )
    stderr: str | None = json_field("stderr", default=None, pattern=p.REF_PATTERN)
    parts: list[RunPart] | None = json_field("parts", default=None, min_items=1)
    """An actor's run that paused mid-step: each runner process's transcript and stderr, in
    order (runner-resume design D9)."""
    recording: RecordingFailure | None = json_field("recording", default=None)
    notices: list[RunNotice] | None = json_field("notices", default=None, min_items=1)
    changes: ChangesData | None = json_field("changes", default=None)
    usage: p.Usage | None = json_field("usage", default=None)
    cost: CostData | None = json_field("cost", default=None)
    landing: LandingData | None = json_field("landing", default=None)
    """What troupe's landing check did, for its flow's landing run (remove-gates design D2)."""
    actor_now: str | None = json_field("actorNow", default=None, pattern=ACTOR_NAME)
    """The actor's name now, when it was renamed since the run (config-mv design D4)."""
    pause: PauseData | None = json_field("pause", default=None)
    observations: list[ObservationData] | None = json_field(
        "observations", default=None, min_items=1
    )
    """What a wait-for's source answered, in recorded order (wait-for design D10)."""
    output: dict[str, object] | None = json_field("output", default=None)

    @property
    def name(self) -> str:
        """The run's actor, or its tool's name."""
        return self.tool.name if self.tool is not None else str(self.actor)

    def _check_tool(self, where: str) -> None:
        """A tool's run has no runner, so nothing troupe takes from a runner (run.schema.json's
        "A tool's run"). Its error is its own: present exactly when it couldn't start, because
        a reference resolved to a value its tool input refuses (step-references D6)."""
        if (self.outcome == "could-not-start") != (self.error is not None):
            raise fail(where, "a tool's run has an error exactly when it couldn't start")
        from_a_runner = {
            "usage": self.usage,
            "cost": self.cost,
            "audit": self.audit,
            "transcript": self.transcript,
            "transcriptFormat": self.transcript_format,
            "stderr": self.stderr,
            "parts": self.parts,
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
            if self.output is not None:
                raise fail(where, "only a tool's run has an output")
        else:
            for name, value in {**actors, "actorNow": self.actor_now}.items():
                if value is not None:
                    raise fail(where, f"a tool's run has no {name}")
        if self.pause is not None and (self.pause.call is None) != (self.tool is not None):
            raise fail(where, "an actor's run's pause names its call, and a tool's run's none")
        if self.state == "waiting" and self.pause is None:
            raise fail(where, "only a paused run is waiting")
        if self.parts is not None and self.pause is None:
            raise fail(where, "only a run that paused has parts")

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
        if not worktree and self.landing is not None:
            raise fail(where, "a run in the theatre has no landing")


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
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    visit: int = json_field("visit", minimum=1)
    """The run's visit of its step, from 1 (step-loops design D6)."""
    steps: int = json_field("steps", minimum=1)
    """How many steps the performance's path has, so its last step is told from the others."""
    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    """The actor the step runs; None when it runs a tool."""
    worktree: str | None = json_field("worktree", default=None, pattern=THEATRE_PATH)
    tool: str | None = json_field("tool", default=None, pattern=ACTOR_NAME)
    """The tool the step runs; None when it runs an actor (pause-and-resume D10)."""
    role: str | None = json_field("role", default=None, pattern=ACTOR_NAME)
    """The role the step's performer names, held by ``actor``; None for an actor's or a tool's step
    (agent-roles design D5)."""

    @property
    def name(self) -> str:
        """The step's actor, or its tool."""
        return str(self.tool if self.tool is not None else self.actor)

    def _check(self, where: str) -> None:
        if (self.actor is None) == (self.tool is None):
            raise fail(where, "a step's start names exactly one of actor and tool")
        if self.tool is not None and (self.worktree is not None or self.role is not None):
            raise fail(where, "a tool's step has no worktree or role")


@dataclass(frozen=True)
class Paused(Tagged):
    """A run paused on its cue: perform stops here (pause-and-resume D10). ``actor`` names the
    actor whose agent called ``tool`` mid-step (runner-resume design D12)."""

    TYPE: ClassVar[str | None] = "paused"
    run_id: str = json_field("runId", pattern=p.RUN_ID_PATTERN)
    performance_id: str = json_field("performanceId", pattern=p.RUN_ID_PATTERN)
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    steps: int = json_field("steps", minimum=1)
    tool: str = json_field("tool", pattern=ACTOR_NAME)
    cue: TimeCueData | AnswerCueData | EventCueData = json_field("cue")
    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    last: LastCheckData | None = json_field("last", default=None)
    """For a wait-for, the pull request as its source saw it as the step started, and when
    (wait-for design D10); None for any other tool, or when the source didn't answer."""


@dataclass(frozen=True)
class NoticeUpdate(Tagged):
    TYPE: ClassVar[str | None] = "notice"
    notice: NoticeData = json_field("notice")


PerformUpdate = PerformanceStarted | Started | Paused | LoggedEvent | NoticeUpdate


# Results and the queries' requests.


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
    references: dict[str, StepReferenceData] | None = json_field("references", default=None)
    """A tool step's inputs that name an earlier step's output, resolved only when the step
    starts (step-references design D7); None when none does."""
    step_id: str | None = json_field("step", default=None, pattern=ACTOR_NAME)
    """The step's id in its flow; None when an actor would be performed alone."""
    role: str | None = json_field("role", default=None, pattern=ACTOR_NAME)
    """The role the step's performer names, which its ``actor`` holds; None for an actor's or a
    tool's step (agent-roles design D5)."""
    next: str | None = json_field("next", default=None, pattern=ACTOR_NAME)
    """The step its done exit goes on to; None for a flow's last step, or an actor's."""
    exits: Exits | None = json_field("exits", default=None)
    """Each exit the step can take and where it goes, as the performance's start would record
    them (flow-steps-map design D5); None when an actor would be performed alone."""
    visits: VisitLimitData | None = json_field("visits", default=None)
    """The step's visit limit and what set it, as the performance's start would record it
    (step-loops design D7); None when an actor would be performed alone."""
    to: RehearsedTo | None = json_field("to", default=None)
    timeout: RehearsedLimit | None = json_field("timeout", default=None)
    source: RehearsedSource | None = json_field("source", default=None)
    """What a tool step would resolve as it starts (rehearse-every-cue design D5)."""
    runtime: ResolvedRuntime | None = json_field("runtime", default=None)
    passthrough: RehearsedPassthrough | None = json_field("passthrough", default=None)
    """The variables an actor's run would pass through; None for a tool's step."""
    flow: str | None = json_field("flow", default=None, pattern=ACTOR_NAME)
    """The flow that would be performed; None for an actor."""
    start: str | None = json_field("start", default=None, pattern=ACTOR_NAME)
    """The flow's first step's id; None for an actor (flow-steps-map design D5)."""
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
        extra = (self.character, self.direction, self.runtime, self.role)
        if self.tool is not None and any(value is not None for value in (*actors, *extra)):
            raise fail(where, "a tool's rehearsal has only its tool")
        if self.role is not None and self.step_id is None:
            raise fail(where, "a role is a flow step's, so a rehearsal with a role names its step")
        if self.references is not None:
            if self.tool is None:
                raise fail(where, "only a tool's rehearsal has references")
            if not self.references:
                raise fail(f"{where}.references", "names at least one input")
            for key in self.references:
                if not ACTOR_NAME.match(key):
                    raise fail(
                        f"{where}.references",
                        "each name is lowercase letters, digits and -, starting with a letter",
                    )
        name = self.tool.name if self.tool is not None else None
        check_tool_parts(name, self.to, self.timeout, self.source, where)
        if (self.step_id is None) != (self.exits is None):
            raise fail(where, "a step's id and its exits are present together")
        if (self.step_id is None) != (self.visits is None):
            raise fail(where, "a step's id and its visit limit are present together")
        if not (self.flow is None) == (self.start is None) == (self.steps is None):
            raise fail(where, "flow, start and steps are present together")
        for step in self.steps or ():
            if step.flow is not None or step.start is not None or step.steps is not None:
                raise fail(where, "a step's rehearsal holds no flow or steps of its own")


def check_holders(holders: list[str], where: str) -> None:
    """Refuse a role's holders that aren't each a person's handle (status-result.schema.json's
    holders): the decoder checks a list's items only by their type."""
    for index, handle in enumerate(holders):
        if not ACTOR_NAME.match(handle):
            raise fail(f"{where}[{index}]", f"must be a person's handle, not {handle!r}")


@dataclass(frozen=True)
class Waits(Message):
    """The role a performance stopped for, at a question or at a landing conflict, with its
    holders and whether whoever asked holds it (status-holders design D3, D6)."""

    role: RoleName = json_field("role", pattern=ROLE)
    holders: list[str] = json_field("holders", unique=True)
    yours: bool = json_field("yours")

    def _check(self, where: str) -> None:
        check_holders(self.holders, f"{where}.holders")


@dataclass(frozen=True)
class PerformResult(Message):
    """The run as recorded, or, for a rehearsal, what would run: exactly one."""

    run: RunSummary | None = json_field("run", default=None)
    performance: PerformanceSummary | None = json_field("performance", default=None)
    """The run's performance, as status summarises it; None for a rehearsal."""
    landing: RunSummary | None = json_field("landing", default=None)
    """The flow's landing step's run, when a tool step ended the flow after it: landed now, or
    its landing conflicting (pause-and-resume D13); None otherwise."""
    rehearsal: Rehearsal | None = json_field("rehearsal", default=None)
    waits: Waits | None = json_field("waits", default=None)
    """The role it stopped for; None when it stopped for no role."""
    you: str | None = json_field("you", default=None, pattern=ACTOR_NAME)
    """The handle of the person whoever asked maps to; only with ``waits``."""

    def _check(self, where: str) -> None:
        if (self.run is None) == (self.rehearsal is None):
            raise fail(where, "has exactly one of run and rehearsal")
        if self.you is not None and self.waits is None:
            raise fail(where, "you comes only with waits")
        if self.landing is not None and self.run is None:
            raise fail(where, "landing comes only with run")


def parse_update(kind: object, data: object) -> Message:
    """An update for a method whose updates are ``kind`` (PerformUpdate or LogsUpdate)."""
    message = decode(kind, data, "update")
    if not isinstance(message, Message):
        raise TypeError(f"{kind!r} isn't a union of tagged messages")
    return message


# Config and init's messages, logs' entries, the words a split performance is said in, settling a
# run's changes, and status's messages, in modules of their own, read here as every other message
# is.
# PerformResult's annotation names PerformanceSummary, read when it's evaluated, after this.
from troupe.core.client.config_messages import *  # noqa: E402, F403
from troupe.core.client.log_messages import *  # noqa: E402, F403
from troupe.core.client.question_messages import *  # noqa: E402, F403
from troupe.core.client.settle_messages import *  # noqa: E402, F403
from troupe.core.client.split_words import *  # noqa: E402, F403
from troupe.core.client.status_messages import *  # noqa: E402, F403
from troupe.core.client.status_messages import PerformanceSummary  # noqa: E402
