"""A step's run limits as perform resolves them before anything is recorded (spec: run-limits,
including "Perform's timeout is a parameter of the command"; run-limits design D3, D4, D8).

perform's ``--timeout`` is parsed here, refused as ``performance.timeout-refused`` when it isn't a
duration; each actor step's limits resolve here, a malformed config value refused as
``run.limit-invalid``, so perform and its rehearsal refuse the same things.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from troupe.core.errors import TroupeError
from troupe.core.policy import read_run_ceilings
from troupe.core.runners import limit_settings
from troupe.core.runners.limit_layers import (
    FLAG,
    Flag,
    LayerMalformed,
    Layers,
    PolicyExceeded,
    ResolvedLimits,
    capped,
    resolve,
)
from troupe.core.runners.limit_settings import Value
from troupe.core.runners.limits import RunLimits
from troupe.core.settings import read_run_limits


def flag_of(timeout: str | None) -> Flag | None:
    """perform's ``--timeout``, parsed: None when it wasn't given."""
    if timeout is None:
        return None
    setting = limit_settings.TIMEOUT
    try:
        seconds = limit_settings.parse(setting, timeout)
    except limit_settings.Malformed as malformed:
        raise TroupeError(
            "performance.timeout-refused",
            problem=f"{FLAG} {malformed.problem}, so nothing was performed.",
            fix=f"Give {FLAG} {malformed.valid}, as in {FLAG} 3h.",
            details={"problem": malformed.problem, "valid": malformed.valid},
        ) from malformed
    return Flag(float(seconds))


@dataclass(frozen=True)
class FromEnv:
    """What the session's environment says about run limits: the values its settings set
    (design D5) and the ceilings its policy puts on them (design D7), by ``runs`` field."""

    limits: Mapping[str, Value] = field(default_factory=dict)
    ceilings: Mapping[str, Value] = field(default_factory=dict)


def read_env(env: Mapping[str, str]) -> FromEnv:
    """Both, read and checked: settings.invalid-value or policy.invalid-value for a malformed
    variable, whichever limit it's for."""
    return FromEnv(read_run_limits(env), read_run_ceilings(env))


def resolved_for(
    layers: Layers,
    env: FromEnv,
    flag: Flag | None,
    given: RunLimits | None = None,
) -> ResolvedLimits:
    """An actor step's limits through its layers (design D3). ``given`` is a Python caller's own
    limits (``Backends.limits``, which troupe's tests set): they stand in for the built-in
    defaults, recorded as the caller's where they differ, and every layer still resolves and
    refuses above them (design D8). A value set beyond policy's ceiling is refused as
    ``policy.limit-exceeded`` (design D7)."""
    try:
        return resolve(layers, env.limits, flag, given, env.ceilings)
    except PolicyExceeded as beyond:
        raise _exceeded(beyond, layers.actor or "the actor") from beyond
    except LayerMalformed as refused:
        malformed = refused.malformed
        actor = layers.actor or "the actor"
        raise TroupeError(
            "run.limit-invalid",
            problem=f"{refused.where} {malformed.problem}, so {actor} can't run.",
            fix=f"Set {refused.where} to {malformed.valid}, or unset it for the next layer's.",
            details={
                "actor": actor,
                "setting": refused.where,
                "problem": malformed.problem,
                "valid": malformed.valid,
            },
        ) from refused


def carried(recorded: ResolvedLimits, env: FromEnv) -> ResolvedLimits:
    """The limits a run carried on mid-step runs under: those its start ``recorded``, whatever
    config or the environment's settings say now, held to policy's ceilings as they are now
    (design D8). A recorded value a person set beyond one is refused as
    ``policy.limit-exceeded``, before anything is recorded; a default beyond one takes it."""
    try:
        return capped(recorded, env.ceilings)
    except PolicyExceeded as beyond:
        raise _exceeded(beyond, recorded.actor or "the actor", carried_on=True) from beyond


def _exceeded(beyond: PolicyExceeded, actor: str, *, carried_on: bool = False) -> TroupeError:
    """``policy.limit-exceeded``: what set the limit, its value, and the policy that caps it."""
    setting, variable = beyond.setting, beyond.setting.policy_variable
    value = limit_settings.shown(setting, beyond.value)
    if setting.form == "boolean":
        problem = f"{beyond.where} is {value}, but {variable} requires it, so {actor} can't run."
        fix = f"Unset {beyond.where}, or set it to true: policy decides this one."
        ceiling = "true"
    else:
        ceiling = limit_settings.shown(setting, beyond.ceiling)
        problem = (
            f"{beyond.where} is {value}, beyond the {ceiling} {variable} allows, so {actor} "
            "can't run."
        )
        fix = f"Set {beyond.where} to {ceiling} or less: only a change to {variable} raises it."
    if carried_on:
        # The run holds what its start recorded, so a config edit doesn't reach it.
        problem = problem.replace(" can't run.", " can't carry on: its start recorded it.")
        fix = (
            f"Set {variable} to allow {value} again to carry the run on, or discard the "
            "performance and perform it again."
        )
    return TroupeError(
        "policy.limit-exceeded",
        problem=problem,
        fix=fix,
        details={
            "actor": actor,
            "setting": beyond.where,
            "value": value,
            "ceiling": ceiling,
            "variable": variable,
        },
    )
