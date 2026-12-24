"""The client protocol's messages that settle a run: diff, accept, resume, answer, done and discard
(spec: worktree-stage, pauses; worktree-stage design D6). Split from ``messages``,
which re-exports every name here, so a caller still reads them as ``messages.X``; a module of its
own only to keep each small enough to review in one read."""

from dataclasses import dataclass
from typing import Literal

from troupe.core.client.messages import (
    ACTOR_NAME,
    COMMIT,
    RUN_REF,
    THEATRE_PATH,
    ChangesData,
    NoticeData,
    PerformResult,
    VisitStopData,
)
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, fail, json_field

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
class ResumeRequest(Message):
    """Carry on a performance paused on a tool's cue (spec: pauses)."""

    run: str = json_field("run", pattern=RUN_REF)
    now: bool | None = json_field("now", default=None)
    reason: str | None = json_field("reason", default=None, min_length=1)
    rehearse: bool | None = json_field("rehearse", default=None)

    def _check(self, where: str) -> None:
        if self.now and self.reason is None:
            raise fail(where, "now needs a reason")


@dataclass(frozen=True, kw_only=True)
class AnswerRequest(Message):
    """Answer the question a performance asks, and carry it on (spec: questions; questions design
    D10): exactly one of the value as typed, labels of a choice, free text instead of a choice's
    options, or the recorded recommendation, always with a reason."""

    run: str = json_field("run", pattern=RUN_REF)
    reason: str = json_field("reason", min_length=1)
    value: str | None = json_field("value", default=None)
    choices: list[str] | None = json_field("choices", default=None, min_items=1)
    other: str | None = json_field("other", default=None, min_length=1)
    recommended: bool | None = json_field("recommended", default=None)
    rehearse: bool | None = json_field("rehearse", default=None)
    override: bool | None = json_field("override", default=None)

    def _check(self, where: str) -> None:
        given = [self.value is not None, self.choices is not None, self.other is not None]
        if self.recommended is False:
            raise fail(where, "recommended is true when given")
        if sum(given) + bool(self.recommended) != 1:
            raise fail(where, "exactly one of value, choices, other and recommended is given")


@dataclass(frozen=True)
class AnswerResult(Message):
    """The question answered and the performance carried on: perform's result for its remaining
    steps, or their rehearsal (spec: questions)."""

    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    rehearsed: bool = json_field("rehearsed")
    carried_on: PerformResult = json_field("carriedOn")


@dataclass(frozen=True, kw_only=True)
class DoneRequest(Message):
    """Finish the person's step a performance waits at, and carry it on (spec: person-steps;
    person-steps design D3, D6, D16): the commit holding its work, or none when it changed
    nothing; the exit it takes, needed when it has several; and the person's message."""

    run: str = json_field("run", pattern=RUN_REF)
    message: str = json_field("message", min_length=1)
    commit: str | None = json_field("commit", default=None, min_length=1)
    exit: str | None = json_field("exit", default=None, pattern=ACTOR_NAME)
    override: bool | None = json_field("override", default=None)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True, kw_only=True)
class DoneRehearsal(Message):
    """What a rehearsed ``troupe done`` would record (person-steps design D6): the step, who it
    would be done by and as which role, whether they hold it, the step's changes from its
    branch's start to the commit named, and where the exit goes; for ``land``, whether the
    landing would apply cleanly to the theatre's files, and the files that wouldn't; with
    ``--override`` of a visit limit, the limit the exit chosen met, the step exiting ``failed``
    (person-steps design D19)."""

    step: str = json_field("step", min_length=1)
    role: str = json_field("role", min_length=1)
    by: str = json_field("by", min_length=1)
    holder: bool = json_field("holder")
    exit: str = json_field("exit", min_length=1)
    goes: str = json_field("goes", min_length=1)
    branch: str = json_field("branch", min_length=1)
    added: int = json_field("added", minimum=0)
    modified: int = json_field("modified", minimum=0)
    deleted: int = json_field("deleted", minimum=0)
    commit: str | None = json_field("commit", default=None, min_length=1)
    lands: bool | None = json_field("lands", default=None)
    conflicts: list[str] | None = json_field("conflicts", default=None, min_items=1)
    visit_limit: VisitStopData | None = json_field("visitLimit", default=None)


@dataclass(frozen=True)
class DoneResult(Message):
    """The person's step done and the performance carried on: perform's result for its remaining
    steps, or their rehearsal, with what the done itself would record (spec: person-steps)."""

    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    rehearsed: bool = json_field("rehearsed")
    carried_on: PerformResult = json_field("carriedOn")
    doing: DoneRehearsal | None = json_field("doing", default=None)


@dataclass(frozen=True)
class AcceptResult(Message):
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    files: list[str] = json_field("files", min_items=1)
    rehearsed: bool = json_field("rehearsed")
    notices: list[NoticeData] = json_field("notices")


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
class DiscardedBranch(Message):
    """A person's step's own branch, as discarding left it, or would: deleted, or kept, saying
    why (``reason``), with a step.branch-kept notice unless rehearsed (person-steps design D5)."""

    name: str = json_field("name", min_length=1)
    deleted: bool = json_field("deleted")
    reason: str | None = json_field("reason", default=None, min_length=1)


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
    branches: list[DiscardedBranch] | None = json_field("branches", default=None, min_items=1)
    """Every person's step's branch the discard deleted or kept, or, in a rehearsal, would; None
    when it met none (person-steps design D5)."""
