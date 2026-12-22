"""A question's time limit (spec: question-limits, "A question's time limit is set only in config",
"Each limit setting resolves through the layers on its own", "A question records its limit when
it's asked"; question-timeouts design D1, D2, D5).

The one place the layers are resolved: config's checks, the ask tool and status all call
``resolve``. Each setting resolves on its own, the step's before the theatre's before troupe's
built-in default (owner, #652, 2026-12-07): ``timeout`` defaults to no limit, a step's ``never``
is no limit whatever the theatre sets, and ``onTimeout`` defaults to ``fail``, so troupe never
takes an answer on anyone's behalf unless config says to.
"""

import zoneinfo
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from troupe_plugin_sdk import values

OnTimeout = Literal["recommendation", "fail"]
ON_TIMEOUT: tuple[OnTimeout, ...] = ("recommendation", "fail")
"""What resume does once a question's deadline has passed: the flow and theatre schemas' enum,
which a test checks."""

DEFAULT_ON_TIMEOUT: OnTimeout = "fail"
"""The built-in ``onTimeout`` (owner, #652, 2026-12-07)."""

NEVER = "never"
"""A step's or an actor's ``timeout`` that means no limit, whatever the theatre sets. At the
theatre, no limit is the setting unset (mid-step-ask design D6)."""

TimeoutSource = Literal["step", "actor", "theatre"]
Source = Literal["step", "actor", "theatre", "default"]

DURATION_FORM = "a duration such as 90s, 10m, 1h30m or 2d, longer than zero"
"""What a ``timeout`` takes, as a refusal names it."""

_DURATION = values.read_declaration({"type": "duration"}, field="timeout")
_ANYWHERE = values.Recording(datetime(2000, 1, 1, tzinfo=UTC), zoneinfo.ZoneInfo("UTC"))
"""A duration reads the same whatever the clock and zone: these are only the parse's arguments."""


class Malformed(ValueError):  # noqa: N818 - the spec's word: present but malformed
    """A ``timeout`` or ``onTimeout`` that isn't valid where it's set: what's wrong and what's
    valid. Neither repeats the value."""

    def __init__(self, problem: str, valid: str) -> None:
        self.problem = problem
        self.valid = valid
        super().__init__(f"{problem}: valid is {valid}")


def seconds(timeout: object, *, never: bool) -> int | None:
    """``timeout`` as whole seconds, or None for ``never`` where it's taken (a step's or an
    actor's).
    ``Malformed`` for anything else: not a duration, not longer than zero, or ``never`` at the
    theatre, where no limit is the setting unset."""
    valid = f"{DURATION_FORM}, or never for no limit" if never else DURATION_FORM
    if timeout == NEVER:
        if never:
            return None
        raise Malformed(
            "can't be never: only a step's or an actor's timeout is never, and the theatre's is "
            "unset for no limit",
            valid,
        )
    if not isinstance(timeout, str):
        raise Malformed("isn't a duration", valid)
    try:
        value = values.parse(_DURATION, timeout, field="timeout", recording=_ANYWHERE)
    except values.Refused as refused:
        raise Malformed(refused.problem, valid) from refused
    if not isinstance(value, values.DurationValue):  # the declaration's type says it is
        raise TypeError("a duration declaration parsed to another type")
    if value.seconds <= 0:
        raise Malformed("isn't longer than zero", valid)
    return value.seconds


def on_timeout(value: object) -> OnTimeout:
    """``value`` as an ``onTimeout``, or ``Malformed``."""
    for known in ON_TIMEOUT:
        if value == known:
            return known
    raise Malformed("isn't what a question can do after its deadline", " or ".join(ON_TIMEOUT))


@dataclass(frozen=True)
class Settings:
    """What the layers resolve a question's limit to: no clock yet."""

    timeout: int
    """Whole seconds, longer than zero."""
    timeout_source: TimeoutSource
    on_timeout: OnTimeout | None
    """What resume does after the deadline of an agent's mid-step question or wait; None for an
    ask or wait-for step's, whose deadline takes its step's ``timeout`` exit (step-exits D9)."""
    on_timeout_source: Source | None


@dataclass(frozen=True)
class Layer:
    """One layer's two settings as config holds them, each None when it doesn't set it. Config has
    checked them (``seconds``, ``ON_TIMEOUT``)."""

    timeout: str | None = None
    on_timeout: str | None = None

    @staticmethod
    def of(node: object) -> Layer:
        """The layer a step, or an actor's or the theatre's ``questions`` group, holds:
        ``timeout`` and ``onTimeout``, where they're strings."""
        if not isinstance(node, Mapping):
            return Layer()
        timeout, on_timeout = node.get("timeout"), node.get("onTimeout")
        return Layer(
            timeout if isinstance(timeout, str) else None,
            on_timeout if isinstance(on_timeout, str) else None,
        )


@dataclass(frozen=True)
class Layers:
    """A question's layers of limit settings: its step's (a flow's ask step) or its actor's (an
    agent's ask mid-step), and the theatre's, each from config as at the performance's start
    (design D4; mid-step-ask design D6). The ask tool resolves them when it starts."""

    step: Layer = field(default_factory=Layer)
    theatre: Layer = field(default_factory=Layer)
    actor: Layer = field(default_factory=Layer)
    exits: bool = False
    """A step's own limit, an ask's or a wait-for's: its deadline takes the step's ``timeout``
    exit, so no layer's ``onTimeout`` applies (step-exits design D9)."""

    def resolve(self) -> Settings | None:
        return resolve(self.step, self.theatre, actor=self.actor, exits=self.exits)


def resolve(
    step: Layer, theatre: Layer, *, actor: Layer | None = None, exits: bool = False
) -> Settings | None:
    """The question's limit through the layers, or None for no limit (design D2): each setting is
    the step's, else the actor's, else the theatre's, else the built-in default. A flow's ask step
    has no actor layer and an agent's question no step layer (mid-step-ask design D6). ``exits``:
    the step's deadline takes its ``timeout`` exit, so it resolves no ``onTimeout`` (step-exits
    design D9)."""
    actor = actor or Layer()
    timeout_source: TimeoutSource
    source: Source
    if step.timeout is not None or actor.timeout is not None:
        nearest: TimeoutSource = "step" if step.timeout is not None else "actor"
        found = seconds(step.timeout or actor.timeout, never=True)
        if found is None:
            return None
        timeout, timeout_source = found, nearest
    elif theatre.timeout is not None:
        found = seconds(theatre.timeout, never=False)
        if found is None:  # never isn't taken at the theatre
            raise TypeError("the theatre's timeout resolved to no limit")
        timeout, timeout_source = found, "theatre"
    else:
        return None
    if exits:
        return Settings(timeout, timeout_source, None, None)
    if step.on_timeout is not None:
        then, source = on_timeout(step.on_timeout), "step"
    elif actor.on_timeout is not None:
        then, source = on_timeout(actor.on_timeout), "actor"
    elif theatre.on_timeout is not None:
        then, source = on_timeout(theatre.on_timeout), "theatre"
    else:
        then, source = DEFAULT_ON_TIMEOUT, "default"
    return Settings(timeout, timeout_source, then, source)


@dataclass(frozen=True)
class Limit:
    """A question's limit as recorded when it's asked (design D5): its settings, and the deadline,
    an aware instant with the asking machine's offset."""

    settings: Settings
    until: datetime

    @staticmethod
    def starting(settings: Settings, asked: datetime) -> Limit:
        """The limit of a question asked at ``asked``, an aware instant in the asking machine's
        zone: exactly ``timeout`` seconds later, in that zone with the offset it has then. Added
        in UTC, since adding to a zone's time adds wall-clock time, an hour out across a change
        of offset."""
        if asked.tzinfo is None:
            raise ValueError("a question is asked at an aware instant")
        until = asked.astimezone(UTC) + timedelta(seconds=settings.timeout)
        return Limit(settings, until.astimezone(asked.tzinfo))

    def overdue(self, now: datetime) -> bool:
        """Whether its deadline has passed at ``now``: from the deadline itself on, as a wait is
        due. Compared in UTC: two times in the same zone compare by wall clock, wrong across a
        change of offset."""
        return now.astimezone(UTC) >= self.until.astimezone(UTC)

    def to_data(self) -> dict[str, Any]:
        settings = self.settings
        return {
            "timeout": settings.timeout,
            "timeoutSource": settings.timeout_source,
            "until": values.DateTimeValue(self.until).to_data()["value"],
            **(
                {"onTimeout": settings.on_timeout, "onTimeoutSource": settings.on_timeout_source}
                if settings.on_timeout is not None
                else {}
            ),
        }

    @staticmethod
    def read(data: Mapping[str, Any]) -> Limit:
        """A recorded limit, which the question schema has checked."""
        until = values.read_value({"type": "datetime", "value": data["until"]}, field="limit.until")
        if not isinstance(until, values.DateTimeValue):
            raise ValueError("a limit's until is a datetime")
        return Limit(
            Settings(
                int(data["timeout"]),
                data["timeoutSource"],
                data.get("onTimeout"),
                data.get("onTimeoutSource"),
            ),
            until.value,
        )
