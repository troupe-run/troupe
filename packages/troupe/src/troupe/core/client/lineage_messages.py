"""The client protocol's lineage parts: an actor, with the person a human mapped to, and the stage
a run ran on, as lineage.schema.json defines them (spec: client-protocol, lineage; lineage-person
design D1). Split from messages, which re-exports them, so the protocol's types stay importable
from one place."""

import re
from dataclasses import dataclass
from typing import Literal

from troupe_plugin_sdk.messages import Message, fail, json_field

SETTING = re.compile(r"\A[a-z][a-z0-9_]*\Z")
STAGE_NAME = re.compile(r"\A[a-z][a-z0-9-]*\Z")
HANDLE = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""A person's handle: the rule for every entity's name (spec: people)."""


@dataclass(frozen=True)
class PersonData(Message):
    """The person a human identity mapped to when recorded (lineage.schema.json#/$defs/person):
    a person's handle, or none when people were configured and nobody listed the identity."""

    kind: Literal["person", "none"] = json_field("kind")
    handle: str | None = json_field("handle", default=None, pattern=HANDLE)

    def _check(self, where: str) -> None:
        if (self.kind == "person") != (self.handle is not None):
            raise fail(where, "a person has a handle, and none has none")


@dataclass(frozen=True)
class ActorData(Message):
    """An actor, as lineage records it (lineage.schema.json#/$defs/actor)."""

    kind: Literal["human", "agent", "system", "unknown"] = json_field("kind")
    id: str | None = json_field("id", default=None, min_length=1)
    source: str | None = json_field("source", default=None, min_length=1)
    person: PersonData | None = json_field("person", default=None)
    """A human's person when it was recorded; None when no people were configured."""

    def _check(self, where: str) -> None:
        if self.kind == "unknown":
            if self.id is not None or self.source is not None:
                raise fail(where, "an unknown actor has only a kind")
        elif self.kind == "system":
            if self.id is None or self.source is not None:
                raise fail(where, "a system actor has an id and no source")
        elif self.id is None or self.source is None:
            raise fail(where, "a human or agent actor has an id and a source")
        if self.kind != "human" and self.person is not None:
            raise fail(where, "only a human actor names a person")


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
