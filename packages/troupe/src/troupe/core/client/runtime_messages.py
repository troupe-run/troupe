"""The client protocol's runtimes, as troupe resolves them, each value with where it came from
(runtimes design D8, D9): the part of a rehearsal that names a run's runtime. Split from
messages, which re-exports them, so the protocol's types stay importable from one place."""

import re
from dataclasses import dataclass
from typing import Literal

from troupe.core import env_names
from troupe.core.defaults import RUNNER_ENV_MAX_NAMES
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, fail, json_field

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


PassthroughSource = Literal["actor", "theatre", "env", "default"]


@dataclass(frozen=True)
class RehearsedPassthrough(Message):
    """The variables a run would pass through to its runner and tools, by name, and which aren't
    set here: never a value (env-passthrough design D4). It sits beside the runtime because it is
    the rest of what the runner's environment gets."""

    names: list[str] = json_field("names", unique=True)
    source: PassthroughSource = json_field("source")
    unset: list[str] = json_field("unset", unique=True)
    runner: list[str] = json_field("runner", unique=True)
    unmasked: list[str] = json_field("unmasked", unique=True)
    """Names listed with ``mask: false``: their values wouldn't be masked."""
    set_by: str | None = json_field("setBy", default=None, min_length=1)
    env: list[str] | None = json_field("env", default=None, unique=True)

    def _check(self, where: str) -> None:
        for key, names in (
            ("names", self.names),
            ("unset", self.unset),
            ("runner", self.runner),
            ("unmasked", self.unmasked),
            ("env", self.env or []),
        ):
            if len(names) > RUNNER_ENV_MAX_NAMES:
                raise fail(f"{where}.{key}", f"holds at most {RUNNER_ENV_MAX_NAMES} names")
            if not all(env_names.is_name(name) for name in names):
                raise fail(f"{where}.{key}", f"holds only variable names: {env_names.NAME_FORM}")
        if (self.set_by is None) != (self.source == "default"):
            raise fail(where, "has setBy exactly when its source isn't default")
