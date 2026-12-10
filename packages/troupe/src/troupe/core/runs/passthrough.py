"""An actor run's pass-through list: the environment variables it passes, by name, from the
environment of the command that runs it to its runner, and so to the runner's tools (spec:
run-runtime; env-passthrough design D2-D9).

The list resolves by #752's layers, through ``troupe.core.layers`` as a run's limits do: the
actor's ``env``, then the theatre's, then the setting ``runner_env``, then the built-in empty list.
The nearest layer that sets one wins whole. Policy
bounds every layer's names, and some names are refused whatever policy says (design D6). Nothing
here records or shows a value: values only reach the runner's environment, and the masks that keep
them out of what troupe stores.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from troupe.core import defaults, env_names, interim
from troupe.core.config_paths import shown
from troupe.core.env_names import Listing
from troupe.core.errors import TroupeError
from troupe.core.layers import Layer, nearest
from troupe.core.policy import ALLOW_UNMASKED_RUNNER_ENV, RunnerEnvPolicy, read_runner_env
from troupe.core.policy import env_name as policy_variable
from troupe.core.runs.plan import _What
from troupe.core.runtimes import RunRuntime
from troupe.core.settings import RUNNER_ENV, SettingNames
from troupe.core.settings import env_name as setting_variable
from troupe.core.settings import read_runner_env as read_setting
from troupe.platform.processes import EnvironmentPolicy

Source = Literal["actor", "theatre", "env", "default"]


@dataclass(frozen=True)
class Passthrough:
    """A run's pass-through list as resolved, with the values it passes. ``passed`` holds values
    and is never written anywhere: only ``to_data`` is recorded."""

    names: tuple[str, ...]
    source: Source
    set_by: str | None
    """The config path or variable that set the list; None for the built-in default."""
    env: tuple[str, ...] | None = None
    """The environment's list, when it set one and a nearer layer won (#752)."""
    passed: Mapping[str, str] = field(default_factory=dict, repr=False)
    """The variables the run passes and masks, by the name its command's environment holds them
    under, with their values."""
    passed_names: tuple[str, ...] = ()
    """The listed names ``passed`` holds, as listed."""
    unset: tuple[str, ...] = ()
    runner: tuple[str, ...] = ()
    """Listed names the runner's own table already gives it: passed as always, never masked."""
    unmasked: tuple[str, ...] = ()
    """Listed names the list asks to pass with ``mask: false``: their values aren't masked."""
    hidden: tuple[str, ...] = field(default=(), repr=False)
    """The passed values troupe masks: every passed one but the unmasked names'."""

    def to_data(self) -> dict[str, Any]:
        """What the run's start records (run-started.schema.json#/properties/passthrough): names
        only, never a value."""
        data: dict[str, Any] = {"names": list(self.names), "source": self.source}
        if self.set_by is not None:
            data["set_by"] = self.set_by
        if self.env is not None:
            data["env"] = list(self.env)
        data["unset"] = list(self.unset)
        data["runner"] = list(self.runner)
        data["unmasked"] = list(self.unmasked)
        return data

    def masked(self) -> tuple[str, ...]:
        """The values troupe masks in everything it keeps from the run, as it masks the credential
        (design D8)."""
        return self.hidden


_SOURCES: dict[str, Source] = {
    "actor": "actor",
    "theatre": "theatre",
    "env": "env",
    "default": "default",
}
"""Each recorded source, as its type: the run-started schema allows only these."""

NONE = Passthrough((), "default", None)
"""No list: what a run gets when no layer sets one."""


@dataclass(frozen=True)
class Checks:
    """What a list is checked against before it runs: policy, the runner's own variables, and the
    run's runtime credential variable, if it has one."""

    policy: RunnerEnvPolicy
    runner_names: frozenset[str]
    credential: tuple[str, str] | None = None
    """The run's runtime and the variable its credential is read from; None without one."""


def checks_for(runner: str, runtime: RunRuntime | None, env: Mapping[str, str]) -> Checks:
    """What a run of ``runner`` on ``runtime`` is checked against, with policy read from ``env``
    (the session's environment)."""
    credential = runtime.resolved.credential if runtime is not None else None
    return Checks(
        read_runner_env(env),
        frozenset(interim.runner(runner).environment),
        (runtime.resolved.name, credential.value) if runtime and credential else None,
    )


def for_step(what: _What, runtime: RunRuntime | None, env: Mapping[str, str]) -> Passthrough:
    """The list an actor step's run passes, from its plan, its runtime and ``env`` (the session's
    environment): the setting and policy are read for every actor run, so a malformed one is never
    hidden behind a nearer layer (design D2)."""
    setting = read_setting(env)
    checks = checks_for(what.runner, runtime, env)
    return resolve(what.actor, what.env, what.theatre_env, setting, checks, env)


def for_carried(
    started: Mapping[str, Any], what: _What, runtime: RunRuntime | None, env: Mapping[str, str]
) -> Passthrough:
    """The list a run carried on mid-step passes: what its start recorded, checked again, with
    values from ``env`` (design D4). A run started before troupe recorded one passed none, and
    carries on passing none."""
    recorded = started.get("passthrough")
    read_setting(env)  # a malformed setting fails every command that starts an actor run (D2)
    if not isinstance(recorded, Mapping):
        return NONE
    return carried(recorded, checks_for(what.runner, runtime, env), env)


def resolve(
    actor: str,
    own: Listing | None,
    theatre: Listing | None,
    setting: SettingNames,
    checks: Checks,
    environ: Mapping[str, str],
) -> Passthrough:
    """The run's list from its layers: the actor's ``env`` (``own``), the theatre's, the setting,
    then none. Refused as design D6 and D7 say, before anything is recorded."""
    environment = setting.value
    picked = nearest(
        (
            None
            if own is None
            else Layer[Listing, Source](own, "actor", shown(("actors", actor, "env"))),
            None
            if theatre is None
            else Layer[Listing, Source](theatre, "theatre", shown(("theatre", "env"))),
        ),
        # The setting lists names only: every value it passes is masked (design D8).
        None
        if environment is None
        else Layer[Listing, Source](Listing(environment), "env", setting_variable(RUNNER_ENV)),
    )
    if picked is None:
        return NONE
    overridden = environment if picked.env is not None else None
    return _checked(picked.value, picked.source, picked.set_by, overridden, checks, environ)


def carried(recorded: Mapping[str, Any], checks: Checks, environ: Mapping[str, str]) -> Passthrough:
    """The list a run carried on by approve or resume passes: the names its start recorded, checked
    again against today's policy, with values from the carrying command's environment (design
    D4)."""
    env = recorded.get("env")
    source = _SOURCES[str(recorded["source"])]
    listing = Listing(
        tuple(str(name) for name in recorded["names"]),
        tuple(str(name) for name in recorded.get("unmasked", ())),
    )
    return _checked(
        listing,
        source,
        recorded.get("set_by"),
        tuple(str(name) for name in env) if env is not None else None,
        checks,
        environ,
    )


def _checked(
    listing: Listing,
    source: Source,
    set_by: str | None,
    overridden: tuple[str, ...] | None,
    checks: Checks,
    environ: Mapping[str, str],
) -> Passthrough:
    listed_by = set_by or "troupe's built-in list"
    names = listing.names
    twice = env_names.first_duplicate(names)
    if twice is not None:
        raise _duplicate(listed_by, twice)
    unmasked = {env_names.folded(name) for name in listing.unmasked}
    for name in names:
        _refuse_name(name, listed_by, checks)
        if env_names.folded(name) in unmasked and not checks.policy.unmasked.value:
            raise _unmasked_forbidden(listed_by, name)
    runner = EnvironmentPolicy(names=checks.runner_names)
    passed: dict[str, str] = {}
    passed_names: list[str] = []
    hidden: list[str] = []
    unset: list[str] = []
    given: list[str] = []
    for name in names:
        if runner.selects(name):
            given.append(name)
            continue
        found = _read(environ, name)
        if found is None:
            unset.append(name)
            continue
        key, value = found
        if env_names.folded(name) not in unmasked:
            if len(value.encode("utf-8")) < defaults.RUNNER_ENV_MIN_BYTES:
                raise _too_short(listed_by, name, len(value.encode("utf-8")))
            hidden.append(value)
        passed[key] = value
        passed_names.append(name)
    return Passthrough(
        names,
        source,
        set_by,
        overridden,
        passed,
        tuple(passed_names),
        tuple(unset),
        tuple(given),
        listing.unmasked,
        tuple(hidden),
    )


def _refuse_name(name: str, listed_by: str, checks: Checks) -> None:
    """Refuse ``name`` if troupe never passes it (design D6) or policy forbids it (D7)."""
    if env_names.is_reserved(name):
        raise TroupeError(
            "runner-env.reserved",
            problem=f"{listed_by} lists {name}, one of troupe's own variables "
            f"({env_names.RESERVED_PREFIX}*), which never pass to a runner.",
            fix=f"Remove {name} from {listed_by}.",
            details={"setBy": listed_by, "name": name},
        )
    if checks.credential is not None:
        runtime, variable = checks.credential
        if env_names.folded(name) == env_names.folded(variable):
            raise TroupeError(
                "runner-env.credential",
                problem=f"{listed_by} lists {name}, the variable the runtime {runtime}'s "
                "credential is read from. A runner gets its credential only as "
                "TROUPE_RUNTIME_CREDENTIAL, masked in everything troupe keeps.",
                fix=f"Remove {name} from {listed_by}: the run already has the credential.",
                details={"setBy": listed_by, "name": name, "runtime": runtime},
            )
    refused = checks.policy.refusal(name)
    if refused is not None:
        variable, pattern = refused
        rule = (
            f"{variable} forbids it ({pattern})"
            if pattern is not None
            else f"it isn't among the names {variable} allows"
        )
        raise TroupeError(
            "policy.runner-env-forbidden",
            problem=f"{listed_by} lists {name}, and policy refuses it: {rule}.",
            fix=f"Remove {name} from {listed_by}, or change {variable}.",
            details={"setBy": listed_by, "name": name, "variable": variable}
            | ({"pattern": pattern} if pattern is not None else {}),
        )


def _duplicate(listed_by: str, twice: tuple[str, str]) -> TroupeError:
    first, second = twice
    return TroupeError(
        "runner-env.duplicate",
        problem=f"{listed_by} lists {first} and {second}, which are the same variable on "
        "Windows, where names ignore case.",
        fix=f"Remove one of them from {listed_by}.",
        details={"setBy": listed_by, "names": [first, second]},
    )


def _too_short(listed_by: str, name: str, length: int) -> TroupeError:
    minimum = defaults.RUNNER_ENV_MIN_BYTES
    return TroupeError(
        "runner-env.too-short",
        problem=f"{name}, which {listed_by} lists, is set to a value of {length} bytes, shorter "
        f"than the {minimum} troupe needs to mask it in everything it keeps from the run.",
        fix=f"Remove {name} from {listed_by}, set it to a value of at least {minimum} bytes, or "
        f"list it with mask: false ({{name: {name}, mask: false}}) if its value isn't secret.",
        details={"setBy": listed_by, "name": name, "length": length, "minimum": minimum},
    )


def _unmasked_forbidden(listed_by: str, name: str) -> TroupeError:
    variable = policy_variable(ALLOW_UNMASKED_RUNNER_ENV)
    return TroupeError(
        "policy.runner-env-unmasked",
        problem=f"{listed_by} lists {name} with mask: false, and policy forbids passing a "
        f"variable unmasked: {variable} is false.",
        fix=f"List {name} in {listed_by} without mask: false, so troupe masks its value, or "
        f"change {variable}.",
        details={"setBy": listed_by, "name": name, "variable": variable},
    )


def _read(environ: Mapping[str, str], name: str) -> tuple[str, str] | None:
    """The variable ``name`` in ``environ``, matched as the platform matches names, as its key
    there and its value; None when it isn't set or is empty (design D5)."""
    match = EnvironmentPolicy(names=frozenset({name}))
    return next(
        ((key, value) for key, value in environ.items() if value and match.selects(key)), None
    )
