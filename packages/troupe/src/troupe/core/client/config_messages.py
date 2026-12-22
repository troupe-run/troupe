"""The client protocol's config and init messages: config set, get, drop and keep, sync, and
init (spec: config, config-files, init; config-model design D10; init-and-audition design D1,
D8). Split from ``messages``, which re-exports every name here, so a caller still reads them as
``messages.X``; a module of its own only to keep each small enough to review in one read."""

import re
from dataclasses import dataclass
from typing import ClassVar, Literal

from troupe.core.client.messages import (
    THEATRE_PATH,
    TIME,
    ActorData,
    NoticeData,
    NoticeUpdate,
    ResolvedRuntime,
    Tagged,
)
from troupe_plugin_sdk.messages import Message, fail, json_field

# Config (spec: config, config-files; config-model design D10).

ULID: re.Pattern[str] = re.compile(r"\A[0-9A-HJKMNP-TV-Z]{26}\Z")
HASH: re.Pattern[str] = re.compile(r"\Asha256:[0-9a-f]{64}\Z")


def _check_path(path: list[str], where: str) -> None:
    if not path:
        raise fail(where, "must name at least one key")
    for index, key in enumerate(path):
        if not key:
            raise fail(f"{where}[{index}]", "must not be empty")


@dataclass(frozen=True)
class ConfigOperation(Message):
    """Set the value or group at ``path``, unset it, or rename to it the actor, runtime, flow, role
    or person at ``renamedFrom``: exactly one of ``value``, ``unset`` and ``renamedFrom``."""

    path: list[str] = json_field("path", min_items=1)
    value: object | None = json_field("value", default=None)
    unset: bool | None = json_field("unset", default=None)
    renamed_from: list[str] | None = json_field("renamedFrom", default=None, min_items=1)

    def _check(self, where: str) -> None:
        _check_path(self.path, f"{where}.path")
        if self.renamed_from is not None:
            _check_path(self.renamed_from, f"{where}.renamedFrom")
        if self.unset is False:
            raise fail(f"{where}.unset", "must be true: to set a value, give value instead")
        given = [self.value is not None, self.unset is not None, self.renamed_from is not None]
        if sum(given) != 1:
            raise fail(where, "give exactly one of value, unset and renamedFrom")


@dataclass(frozen=True)
class ConfigSetRequest(Message):
    operations: list[ConfigOperation] = json_field("operations", min_items=1)
    reason: str | None = json_field("reason", default=None, min_length=1)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class FileAction(Message):
    path: str = json_field("path", pattern=THEATRE_PATH)
    action: Literal["write", "remove", "finish", "discard"] = json_field("action")
    reason: str = json_field("reason", min_length=1)
    kept: str | None = json_field("kept", default=None, pattern=HASH)
    resolve: bool | None = json_field("resolve", default=None)


@dataclass(frozen=True)
class ConfigSetResult(Message):
    entries: list[dict[str, object]] = json_field("entries")
    files: list[FileAction] = json_field("files")
    notices: list[NoticeData] = json_field("notices")
    change: str | None = json_field("change", default=None, pattern=ULID)


@dataclass(frozen=True)
class ConfigGetRequest(Message):
    path: list[str] | None = json_field("path", default=None, min_items=1)
    resolved: bool | None = json_field("resolved", default=None)

    def _check(self, where: str) -> None:
        if self.path is not None:
            _check_path(self.path, f"{where}.path")


@dataclass(frozen=True)
class ConflictingChange(Message):
    change: str = json_field("change", pattern=ULID)
    actor: ActorData = json_field("actor")
    at: str = json_field("at", pattern=TIME)
    entries: list[dict[str, object]] = json_field("entries")


@dataclass(frozen=True)
class ConflictData(Message):
    paths: list[list[str]] = json_field("paths", min_items=1)
    changes: list[ConflictingChange] = json_field("changes", min_items=2)
    rule: str | None = json_field("rule", default=None, min_length=1)


@dataclass(frozen=True)
class ConfigGetResult(Message):
    conflicts: list[ConflictData] = json_field("conflicts")
    heads: list[str] = json_field("heads")
    notices: list[NoticeData] = json_field("notices")
    value: object | None = json_field("value", default=None)
    runtimes: dict[str, ResolvedRuntime] | None = json_field("runtimes", default=None)


@dataclass(frozen=True)
class SyncRequest(Message):
    force: bool | None = json_field("force", default=None)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class HandEdit(Message):
    """One config file's hand edit the sweep recorded, or in a rehearsal would record."""

    path: str = json_field("path", pattern=THEATRE_PATH)
    entries: list[dict[str, object]] = json_field("entries", min_items=1)
    change: str | None = json_field("change", default=None, pattern=ULID)


@dataclass(frozen=True)
class SyncResult(Message):
    edits: list[HandEdit] = json_field("edits")
    files: list[FileAction] = json_field("files")
    notices: list[NoticeData] = json_field("notices")


# Abandoned edits: drop or keep (abandoned-edits design D6).


@dataclass(frozen=True)
class ConfigDropRequest(Message):
    change: str = json_field("change", pattern=ULID)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class ConfigDropResult(Message):
    change: str = json_field("change", pattern=ULID)
    changes: list[str] = json_field("changes", min_items=2)
    segments: list[str] = json_field("segments", min_items=1)
    rehearsed: bool = json_field("rehearsed")
    notices: list[NoticeData] = json_field("notices")


@dataclass(frozen=True)
class ConfigKeepRequest(Message):
    change: str = json_field("change", pattern=ULID)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class ConfigKeepResult(Message):
    change: str = json_field("change", pattern=ULID)
    rehearsed: bool = json_field("rehearsed")
    notices: list[NoticeData] = json_field("notices")


# Making a theatre: init (init-and-audition design D1, D8).

ACTOR_NAME: re.Pattern[str] = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")


@dataclass(frozen=True)
class InitAudition(Message):
    runner: str | None = json_field("runner", default=None, pattern=ACTOR_NAME)


@dataclass(frozen=True)
class InitRequest(Message):
    audition: InitAudition | None = json_field("audition", default=None)
    rehearse: bool | None = json_field("rehearse", default=None)


@dataclass(frozen=True)
class InitActor(Message):
    name: str = json_field("name", pattern=ACTOR_NAME)
    runner: str = json_field("runner", pattern=ACTOR_NAME)


@dataclass(frozen=True)
class InitFlowStep(Message):
    """One step of the example flow: its id, its performer or the tool it runs, and the exits its
    run can choose, each with where it goes: a step's id, or the end land, discard or stop
    (remove-gates design D8)."""

    step: str = json_field("step", pattern=ACTOR_NAME)
    exits: dict[str, str] = json_field("exits")
    performer: str | None = json_field("performer", default=None, pattern=ACTOR_NAME)
    tool: str | None = json_field("tool", default=None, min_length=1)


@dataclass(frozen=True)
class InitFlow(Message):
    """The example flow an audition defined: its name, its first step, and its steps in the order
    they run."""

    name: str = json_field("name", pattern=ACTOR_NAME)
    start: str = json_field("start", pattern=ACTOR_NAME)
    steps: list[InitFlowStep] = json_field("steps", min_items=1)


@dataclass(frozen=True)
class CommitStep(Tagged):
    """Commit these theatre-relative paths, since a run works from the latest commit."""

    TYPE: ClassVar[str | None] = "commit"
    paths: list[str] = json_field("paths", min_items=1)


@dataclass(frozen=True)
class AllowLocalStageStep(Tagged):
    """Set this policy variable to this value, so the local stage may run the actor."""

    TYPE: ClassVar[str | None] = "allow-local-stage"
    variable: str = json_field("variable", min_length=1)
    value: str = json_field("value", min_length=1)


@dataclass(frozen=True)
class PerformStep(Tagged):
    """Perform the example flow (or actor), by its name, with this direction."""

    TYPE: ClassVar[str | None] = "perform"
    name: str = json_field("name", pattern=ACTOR_NAME)
    runner: str = json_field("runner", pattern=ACTOR_NAME)
    direction: str = json_field("direction", min_length=1)
    extra: str | None = json_field("extra", min_length=1, default=None)
    """The troupe-run extra the runner comes with. None: it's in the base install."""


InitStep = CommitStep | AllowLocalStageStep | PerformStep


@dataclass(frozen=True)
class InitResult(Message):
    rehearsed: bool = json_field("rehearsed")
    files: list[FileAction] = json_field("files")
    entries: list[dict[str, object]] = json_field("entries")
    steps: list[InitStep] = json_field("steps")
    notices: list[NoticeData] = json_field("notices")
    actors: list[InitActor] | None = json_field("actors", default=None, min_items=1)
    """The actors an audition defined, in its flow's order; None without an audition."""
    flow: InitFlow | None = json_field("flow", default=None)
    change: str | None = json_field("change", default=None, pattern=ULID)


ConfigUpdate = NoticeUpdate
