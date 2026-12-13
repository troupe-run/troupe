"""The client protocol's notices, and what a rehearsal shows beyond a run's start: text by hash
and length, the workspace, and what a tool step would resolve as it starts (rehearse-every-cue
design D5). Split from messages, which re-exports them, so the protocol's types stay importable
from one place."""

import re
from dataclasses import dataclass
from typing import Literal

from troupe.core.notices import CODES as NOTICE_CODES
from troupe.core.notices import Notice
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, ProtocolError, fail, json_field

CODE = re.compile(r"\A[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+\Z")
COMMIT: re.Pattern[str] = re.compile(r"\A[0-9a-f]{40}([0-9a-f]{24})?\Z")
NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
NAMED_BY = re.compile(r"\ATROUPE_SOURCE_[A-Z0-9_]+_CREDENTIAL_ENV\Z")

SourceOrigin = Literal["default", "theatre", "env"]
"""Where a source's resolved value came from (sources design D2)."""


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


@dataclass(frozen=True)
class RehearsedTo(Message):
    """The role an ask's question would go to, and where that came from (questions design D7)."""

    role: str = json_field("role", pattern=NAME)
    source: Literal["step", "theatre", "default"] = json_field("source")


@dataclass(frozen=True)
class RehearsedLimit(Message):
    """A step's time limit as it would resolve, with no deadline: the step hasn't started
    (question-timeouts design D4; wait-for design D9)."""

    timeout: int = json_field("timeout", minimum=1)
    timeout_source: Literal["step", "theatre"] = json_field("timeoutSource")
    on_timeout: Literal["recommendation", "fail"] = json_field("onTimeout")
    on_timeout_source: Literal["step", "theatre", "default"] = json_field("onTimeoutSource")


@dataclass(frozen=True)
class SourcedText(Message):
    """A source's resolved value, and where it came from."""

    value: str = json_field("value", min_length=1)
    source: SourceOrigin = json_field("source")


@dataclass(frozen=True)
class RehearsedRepository(Message):
    """The repository a wait-for would ask about: its step's ``repo``, or the origin remote."""

    value: str = json_field("value", min_length=1)
    source: Literal["step", "remote"] = json_field("source")


@dataclass(frozen=True)
class SourceVariable(Message):
    """The variable a source's credential is read from: its name, when config or the built-in named
    it, or the TROUPE_SOURCE_ variable that named it, never that name (as a runtime's is)."""

    source: SourceOrigin = json_field("source")
    value: str | None = json_field("value", default=None, min_length=1)
    named_by: str | None = json_field("namedBy", default=None, pattern=NAMED_BY)

    def _check(self, where: str) -> None:
        if (self.value is None) == (self.named_by is None):
            raise fail(where, "holds exactly one of value and namedBy")
        if (self.named_by is not None) != (self.source == "env"):
            raise fail(where, "holds namedBy exactly when its source is env")


@dataclass(frozen=True)
class RehearsedCredential(Message):
    """Where a source's credential would come from, never its value: the variable and whether it's
    set, and the login tool, which a rehearsal never runs (rehearse-every-cue design D3)."""

    env: SourceVariable | None = json_field("env", default=None)
    set: bool | None = json_field("set", default=None)
    login: SourcedText | None = json_field("login", default=None)

    def _check(self, where: str) -> None:
        if (self.env is None) != (self.set is None):
            raise fail(where, "holds set exactly when it holds env")
        if self.env is None and self.login is None:
            raise fail(where, "names a variable, a login or both")
        if self.login is not None and self.login.value != "gh":
            raise fail(f"{where}.login", "is gh")


@dataclass(frozen=True)
class WouldNotice(Message):
    """What a wait-for would do instead of waiting, and the notice it would carry (design D2)."""

    would: Literal["fail", "pause"] = json_field("would")
    notice: NoticeData = json_field("notice")


@dataclass(frozen=True)
class RehearsedSource(Message):
    """What a wait-for would ask, without asking it (rehearse-every-cue design D5)."""

    name: str | None = json_field("name", default=None, pattern=NAME)
    """None when an earlier step's output names it: then nothing else is shown."""
    endpoint: SourcedText | None = json_field("endpoint", default=None)
    repository: RehearsedRepository | None = json_field("repository", default=None)
    credential: RehearsedCredential | None = json_field("credential", default=None)
    notice: WouldNotice | None = json_field("notice", default=None)

    def _check(self, where: str) -> None:
        shown = (self.endpoint, self.repository, self.credential, self.notice)
        if self.name is None and any(value is not None for value in shown):
            raise fail(where, "names its source when it shows anything else")


def check_tool_parts(
    tool: str | None,
    step_id: str | None,
    to: RehearsedTo | None,
    timeout: RehearsedLimit | None,
    source: RehearsedSource | None,
    where: str,
) -> None:
    """A rehearsal's tool-only fields: none on an actor's step, ``to`` exactly on an ask's,
    ``source`` exactly on a wait-for's, and ``timeout`` only on one of the two (design D5)."""
    if tool is None:
        if any(value is not None for value in (step_id, to, timeout, source)):
            raise fail(where, "only a tool's rehearsal has id, to, timeout and source")
        return
    if (to is not None) != (tool == "ask"):
        raise fail(where, "has to exactly when its tool is ask")
    if (source is not None) != (tool == "wait-for"):
        raise fail(where, "has source exactly when its tool is wait-for")
    if timeout is not None and tool not in ("ask", "wait-for"):
        raise fail(where, "has timeout only when its tool is ask or wait-for")
