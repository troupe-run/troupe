"""A run's limits through the layers, each with where it came from (spec: run-limits, "Each run
limit resolves through the layers on its own", "A run records every limit's value and source when
it starts"; run-limits design D3, D8).

Each settable limit takes the first layer that sets it: perform's ``--timeout`` (the run timeout
only), the flow step's ``runs``, the actor's, the theatre's, the environment, else troupe's
built-in default. Only an absent value falls through; a malformed one is refused, naming where it's
set (#752, owner 2026-12-10). The limits troupe doesn't let people set (the maximum message and
event sizes) are always their defaults.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, fields
from typing import Any, Literal

from troupe.core.config_paths import shown as shown_path
from troupe.core.layers import Layer, nearest
from troupe.core.runners import limit_settings
from troupe.core.runners.limit_settings import BY_LIMIT, FIELDS, Malformed, Value
from troupe.core.runners.limits import RunLimits

Source = Literal["flag", "step", "actor", "theatre", "env", "policy", "default", "caller"]
"""Where a limit came from. ``caller`` is a Python caller's own ``RunLimits`` (troupe's tests and
the conformance suite), which no command a person runs gives."""

ConfigSource = Literal["step", "actor", "theatre"]
SOURCES: tuple[Source, ...] = (
    "flag",
    "step",
    "actor",
    "theatre",
    "env",
    "policy",
    "default",
    "caller",
)
FLAG = "--timeout"


@dataclass(frozen=True)
class ResolvedLimit:
    """One limit as resolved: its value, where it came from, what set it (the config path, the
    variable or ``--timeout``; None for a default), and the environment's value when the
    environment set it and a nearer layer won."""

    value: Value
    source: Source
    set_by: str | None = None
    env: Value | None = None

    def to_data(self) -> dict[str, Any]:
        data: dict[str, Any] = {"value": self.value, "source": self.source}
        if self.set_by is not None:
            data["set_by"] = self.set_by
        if self.env is not None:
            data["env"] = self.env
        return data

    @staticmethod
    def read(data: Mapping[str, Any]) -> ResolvedLimit:
        """A recorded limit, which the run event's schema has checked."""
        return ResolvedLimit(data["value"], data["source"], data.get("set_by"), data.get("env"))


@dataclass(frozen=True)
class ResolvedLimits:
    """Every limit a run is held to, resolved, and the actor it's of (for saying how to change one),
    None when it's a Python caller's run of no actor."""

    by_limit: Mapping[str, ResolvedLimit]
    actor: str | None = None

    def __post_init__(self) -> None:
        names = {limit.name for limit in fields(RunLimits)}
        if set(self.by_limit) != names:
            raise ValueError(f"resolved limits must name exactly {sorted(names)}")

    @property
    def limits(self) -> RunLimits:
        """The limits the host runs under."""
        return RunLimits(**{name: limit.value for name, limit in self.by_limit.items()})  # type: ignore[arg-type]

    def __getitem__(self, limit: str) -> ResolvedLimit:
        return self.by_limit[limit]

    def to_data(self) -> dict[str, dict[str, Any]]:
        """Every limit, as a run's start and end record them."""
        return {limit.name: self.by_limit[limit.name].to_data() for limit in fields(RunLimits)}

    @staticmethod
    def read(data: Mapping[str, Mapping[str, Any]], actor: str | None) -> ResolvedLimits:
        """Limits a run's start recorded, which its later parts run under (design D8)."""
        return ResolvedLimits({name: ResolvedLimit.read(one) for name, one in data.items()}, actor)

    @staticmethod
    def given(limits: RunLimits, actor: str | None = None) -> ResolvedLimits:
        """A Python caller's own ``limits``: each that differs from troupe's default is the
        caller's, and the rest are the defaults."""
        default = RunLimits()
        return ResolvedLimits(
            {
                limit.name: ResolvedLimit(
                    getattr(limits, limit.name),
                    "default"
                    if getattr(limits, limit.name) == getattr(default, limit.name)
                    else "caller",
                )
                for limit in fields(RunLimits)
            },
            actor,
        )

    def with_value(self, limit: str, value: Value) -> ResolvedLimits:
        """These limits with ``limit``'s value replaced and its source kept: a later part's run
        timeout, less the time the parts before it ran (runner-resume design D9)."""
        found = self.by_limit[limit]
        changed = ResolvedLimit(value, found.source, found.set_by, found.env)
        return ResolvedLimits({**self.by_limit, limit: changed}, self.actor)


@dataclass(frozen=True)
class ConfigLayer:
    """One config layer's ``runs`` group: a flow step's, an actor's or the theatre's, and where it
    is, to name a field in a refusal or a fix."""

    source: ConfigSource
    runs: Mapping[str, object]
    path: tuple[str, ...]
    """The ``runs`` group's config path: ``actors.<name>.runs``, ``theatre.runs``, or a flow
    step's ``flows.<flow>.steps.<id>.runs``."""
    step: tuple[str, ...] | None = None
    """A step layer's step path, ``flows.<flow>.steps.<id>``: its run timeout is the step's
    ``timeout`` (flow-steps-map design D2)."""

    @staticmethod
    def of(source: ConfigSource, node: object, path: tuple[str, ...]) -> ConfigLayer:
        """The layer a config node holds: its ``runs`` group, empty when it has none."""
        runs = node.get("runs") if isinstance(node, Mapping) else None
        return ConfigLayer(source, runs if isinstance(runs, Mapping) else {}, path)

    @staticmethod
    def of_step(node: object, path: tuple[str, ...]) -> ConfigLayer:
        """A flow step's layer, ``path`` the step's: its ``runs`` group, and its ``timeout`` as
        the run timeout."""
        runs = node.get("runs") if isinstance(node, Mapping) else None
        held = dict(runs) if isinstance(runs, Mapping) else {}
        held.pop("timeout", None)
        if isinstance(node, Mapping) and "timeout" in node:
            held["timeout"] = node["timeout"]
        return ConfigLayer("step", held, (*path, "runs"), path)

    def where(self, name: str) -> str:
        """Where ``name`` is set in this layer, as people read and type it."""
        if self.step is not None and name == "timeout":
            return shown_path((*self.step, "timeout"))
        return shown_path((*self.path, name))


@dataclass(frozen=True)
class Layers:
    """A run's config layers, nearest first, as config was at its performance's start: the flow
    step's (when it's a flow's step), the actor's and the theatre's."""

    config: tuple[ConfigLayer, ...] = ()
    actor: str | None = None


class LayerMalformed(ValueError):  # noqa: N818 - the spec's word: present but malformed
    """A run limit that's malformed where it's set: the config path, the variable or the flag."""

    def __init__(self, where: str, malformed: Malformed, *, source: Source) -> None:
        self.where = where
        self.malformed = malformed
        self.source = source
        super().__init__(f"{where} {malformed.problem}: valid is {malformed.valid}")


class PolicyExceeded(ValueError):  # noqa: N818 - the spec's word
    """A run limit a person set beyond the ceiling policy puts on it (design D7): ``where`` set
    ``value``, and ``setting.policy_variable`` caps it at ``ceiling`` (for fail-fast, requires
    it)."""

    def __init__(
        self, where: str, setting: limit_settings.Field, value: Value, ceiling: Value
    ) -> None:
        self.where = where
        self.setting = setting
        self.value = value
        self.ceiling = ceiling
        super().__init__(f"{where} is beyond {setting.policy_variable}")


_SET: frozenset[Source] = frozenset({"flag", "step", "actor", "theatre", "env"})
"""The sources a person sets: beyond a ceiling, each is refused rather than clamped (design D7)."""


@dataclass(frozen=True)
class Flag:
    """perform's ``--timeout``, parsed: the seconds it gives every actor run's timeout."""

    seconds: float


def resolve(
    layers: Layers,
    env: Mapping[str, Value],
    flag: Flag | None = None,
    base: RunLimits | None = None,
    ceilings: Mapping[str, Value] | None = None,
) -> ResolvedLimits:
    """Every limit through the layers (design D3). ``env`` holds the environment's values by
    ``runs`` field, already read and checked through the settings seam. ``base`` is a Python
    caller's own limits (``Backends.limits``, which troupe's tests set), standing in for the
    built-in defaults below every layer (design D8). ``ceilings`` are policy's, by ``runs`` field
    (design D7): a value a person set beyond one is ``PolicyExceeded``, and a default (or the
    caller's) beyond one takes it, with source ``policy``. ``LayerMalformed`` for a config value
    that's present but malformed: a hand edit the sweep hasn't refused, or a merge."""
    bottom = ResolvedLimits.given(base or RunLimits())
    resolved: dict[str, ResolvedLimit] = {}
    for limit in fields(RunLimits):
        setting = BY_LIMIT.get(limit.name)
        if setting is None:
            resolved[limit.name] = bottom[limit.name]
            continue
        from_env = env.get(setting.name)
        picked = nearest(
            _nearer(setting, layers, flag),
            None if from_env is None else Layer[Value, Source](from_env, "env", setting.variable),
        )
        resolved[limit.name] = (
            bottom[limit.name]
            if picked is None
            else ResolvedLimit(picked.value, picked.source, picked.set_by, picked.env)
        )
        if setting is not None and ceilings and setting.name in ceilings:
            resolved[limit.name] = _capped(setting, resolved[limit.name], ceilings[setting.name])
    return ResolvedLimits(resolved, layers.actor)


def capped(limits: ResolvedLimits, ceilings: Mapping[str, Value]) -> ResolvedLimits:
    """``limits`` within policy's ``ceilings``, by ``runs`` field, as ``resolve`` holds a start's
    (design D7): what a run's start recorded, held to the ceilings when it's carried on, so a
    ceiling lowered while it waited applies (design D8). ``PolicyExceeded`` for a value a person
    set beyond one; a default, the caller's or an earlier ceiling beyond one takes it."""
    by_limit = dict(limits.by_limit)
    for name, resolved in limits.by_limit.items():
        setting = BY_LIMIT.get(name)
        if setting is not None and setting.name in ceilings:
            by_limit[name] = _capped(setting, resolved, ceilings[setting.name])
    return ResolvedLimits(by_limit, limits.actor)


def _capped(
    setting: limit_settings.Field, resolved: ResolvedLimit, ceiling: Value
) -> ResolvedLimit:
    """``resolved`` within policy's ``ceiling``: as it is, the ceiling for a default beyond it, or
    ``PolicyExceeded`` for a value a person set beyond it. For fail-fast the ceiling is True: it
    must be on."""
    beyond = (
        resolved.value is not True
        if setting.form == "boolean"
        else float(resolved.value) > float(ceiling)
    )
    if not beyond:
        return resolved
    if resolved.source in _SET:
        raise PolicyExceeded(resolved.set_by or setting.name, setting, resolved.value, ceiling)
    return ResolvedLimit(ceiling, "policy", setting.policy_variable)


def _nearer(
    setting: limit_settings.Field, layers: Layers, flag: Flag | None
) -> Iterator[Layer[Value, Source] | None]:
    """The layers above the environment, nearest first, each with its value of ``setting`` or None
    where it doesn't set one. A layer's value is parsed only when ``nearest`` reads that far."""
    if flag is not None and setting is limit_settings.TIMEOUT:
        yield Layer(flag.seconds, "flag", FLAG)
    for layer in layers.config:
        if setting.name not in layer.runs:
            yield None
            continue
        where = layer.where(setting.name)
        try:
            value = limit_settings.parse(setting, layer.runs[setting.name])
        except Malformed as malformed:
            raise LayerMalformed(where, malformed, source=layer.source) from malformed
        yield Layer(value, layer.source, where)


def known_fields() -> list[str]:
    """Every field a ``runs`` group takes, in the field table's order."""
    return [setting.name for setting in FIELDS]


def config_layers(
    *,
    actor: str,
    actor_node: object,
    theatre_node: object,
    step: tuple[str, str, object] | None = None,
) -> Layers:
    """A run's config layers: ``step`` is the flow's name, the step's id and the step itself
    when the run is a flow's step."""
    found: list[ConfigLayer] = []
    if step is not None:
        flow, sid, node = step
        found.append(ConfigLayer.of_step(node, ("flows", flow, "steps", sid)))
    found.append(ConfigLayer.of("actor", actor_node, ("actors", actor, "runs")))
    found.append(ConfigLayer.of("theatre", theatre_node, ("theatre", "runs")))
    return Layers(tuple(found), actor)


def as_resolved(limits: RunLimits | ResolvedLimits | None) -> ResolvedLimits:
    """What a run is held to: resolved limits as given, or a Python caller's own ``RunLimits``
    (None: the defaults), each that differs from troupe's default recorded as the caller's."""
    if isinstance(limits, ResolvedLimits):
        return limits
    return ResolvedLimits.given(limits or RunLimits())


def how_to_change(limits: ResolvedLimits, limit: str) -> str:
    """How a person changes ``limit``, from where it came from (run-limits design D9): the layer
    that set it, a nearer one, or for the run timeout ``--timeout``; never a Python constant."""
    resolved, setting = limits[limit], BY_LIMIT[limit]
    flag = f", or run it again with {FLAG} <longer>" if setting is limit_settings.TIMEOUT else ""
    actor_path = (
        shown_path(("actors", limits.actor, "runs", setting.name))
        if limits.actor is not None
        else None
    )
    theatre_path = shown_path(("theatre", "runs", setting.name))
    if resolved.source == "flag":
        return f"Run it again with a longer {FLAG}."
    if resolved.source == "policy":
        return f"Policy caps it ({resolved.set_by}): only a change to that policy raises it."
    if resolved.source == "theatre" and actor_path is not None:
        return f"Raise {resolved.set_by}, or set {actor_path} for this actor alone{flag}."
    if resolved.source in ("step", "actor", "theatre"):
        return f"Raise {resolved.set_by}{flag}."
    if resolved.source == "env":
        nearer = actor_path or theatre_path
        return f"Raise {setting.variable}, or set {nearer}, which wins over it{flag}."
    if actor_path is None:
        return f"Set {theatre_path}, or {setting.variable}{flag}."
    return f"Set {actor_path}, or {theatre_path} for every actor{flag}."


def source_details(limits: ResolvedLimits, limit: str) -> dict[str, str]:
    """Where ``limit`` came from, for an error's details: its source, and what set it."""
    resolved = limits[limit]
    details: dict[str, str] = {"source": resolved.source}
    if resolved.set_by is not None:
        details["setBy"] = resolved.set_by
    return details
