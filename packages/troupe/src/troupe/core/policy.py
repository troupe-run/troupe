"""Policy: the one seam through which policy settings are read (spec: policy;
perform-status-logs design D6).

Nothing else in troupe reads a policy value (#8). Each setting has its default in
troupe.core.defaults, and each value read carries the source it came from, because lineage records
what allowed an unenforced run. Until config brings policy files and #8's combinators, the only
source above the default is the environment: ``TROUPE_POLICY_`` and the setting's name in capitals.
An unset or empty variable is absent and falls through to the default; anything else that isn't
an accepted value is an error, never a quiet default. Policy never comes from a request: it is read
from the session's environment.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from troupe.core import defaults, env_names
from troupe.core.errors import TroupeError
from troupe.core.runners import limit_settings

ENV_PREFIX = "TROUPE_POLICY_"
ALLOW_UNENFORCED_LOCAL_STAGE = "allow_unenforced_local_stage"
ALLOW_MARK_MERGES_RESOLVED = "allow_mark_merges_resolved"
COMPACTION = "compaction"
RUNNER_ENV_ALLOWED = "runner_env_allowed"
RUNNER_ENV_FORBIDDEN = "runner_env_forbidden"
ALLOW_UNMASKED_RUNNER_ENV = "allow_unmasked_runner_env"

_PATTERN = re.compile(r"\*|[A-Za-z_][A-Za-z0-9_]{0,127}\*?")
"""A pass-through policy pattern: a name, a prefix of one ending in ``*``, or ``*`` alone."""

PolicySource = Literal["default", "env"]
BOOLEANS = {"true": True, "false": False}

Compaction = Literal["actors", "all", "none"]
COMPACTION_VALUES: tuple[Compaction, ...] = ("actors", "all", "none")


@dataclass(frozen=True)
class PolicyFlag:
    """A boolean policy setting's value, and where it came from."""

    setting: str
    value: bool
    source: PolicySource


@dataclass(frozen=True)
class PolicyCompaction:
    """The compaction policy's value, and where it came from (compaction-opt-in design D2)."""

    setting: str
    value: Compaction
    source: PolicySource


@dataclass(frozen=True)
class PolicyNames:
    """A policy setting that lists variable names and ``*``-ended prefixes, with where it came from
    (env-passthrough design D7). ``patterns`` is None when no source sets it."""

    setting: str
    patterns: tuple[str, ...] | None
    source: PolicySource

    def matching(self, name: str) -> str | None:
        """The first of its patterns ``name`` matches, ignoring case; None when it matches none or
        the setting isn't set."""
        key = env_names.folded(name)
        for pattern in self.patterns or ():
            folded = env_names.folded(pattern)
            if key == folded or (folded.endswith("*") and key.startswith(folded[:-1])):
                return pattern
        return None


@dataclass(frozen=True)
class RunnerEnvPolicy:
    """Which variables a run's pass-through list may name (env-passthrough design D7)."""

    allowed: PolicyNames
    forbidden: PolicyNames
    unmasked: PolicyFlag = PolicyFlag(
        ALLOW_UNMASKED_RUNNER_ENV, defaults.ALLOW_UNMASKED_RUNNER_ENV, "default"
    )
    """Whether a name may be listed with ``mask: false``."""

    def refusal(self, name: str) -> tuple[str, str | None] | None:
        """Why policy refuses ``name``: the variable whose rule refuses it, and the forbidden
        pattern it matched (None when it's outside the allowed list); None when policy allows it."""
        pattern = self.forbidden.matching(name)
        if pattern is not None:
            return env_name(RUNNER_ENV_FORBIDDEN), pattern
        if self.allowed.patterns is not None and self.allowed.matching(name) is None:
            return env_name(RUNNER_ENV_ALLOWED), None
        return None


@dataclass(frozen=True)
class Policy:
    """Every policy setting troupe has, read once for a command."""

    allow_unenforced_local_stage: PolicyFlag
    allow_mark_merges_resolved: PolicyFlag
    compaction: PolicyCompaction


def env_name(setting: str) -> str:
    """The environment variable that sets ``setting``."""
    return ENV_PREFIX + setting.upper()


def read_policy(env: Mapping[str, str]) -> Policy:
    """The policy in effect for a command run with ``env``. Raises policy.invalid-value for a
    malformed value."""
    return Policy(
        allow_unenforced_local_stage=read_unenforced_local_stage(env),
        allow_mark_merges_resolved=read_mark_merges_resolved(env),
        compaction=_compaction(env),
    )


def read_unenforced_local_stage(env: Mapping[str, str]) -> PolicyFlag:
    """Only ``allow_unenforced_local_stage``: what init reads to say whether a perform needs it,
    so a malformed policy init doesn't need, such as compaction, never fails it."""
    return _flag(ALLOW_UNENFORCED_LOCAL_STAGE, defaults.ALLOW_UNENFORCED_LOCAL_STAGE, env)


def read_mark_merges_resolved(env: Mapping[str, str]) -> PolicyFlag:
    """Only ``allow_mark_merges_resolved``: what a config command reads when the setting
    ``mark_merges_resolved`` is on, so a malformed policy it doesn't need never fails it
    (mark-config-resolved design D2)."""
    return _flag(ALLOW_MARK_MERGES_RESOLVED, defaults.ALLOW_MARK_MERGES_RESOLVED, env)


def read_runner_env(env: Mapping[str, str]) -> RunnerEnvPolicy:
    """``runner_env_allowed``, ``runner_env_forbidden`` and ``allow_unmasked_runner_env``: read by
    the commands that start an actor run, so a malformed one never fails a command that doesn't need
    it. Unset or empty, the first allows every name, the second forbids none and the third allows
    ``mask: false``. Raises policy.invalid-value for a malformed item or flag."""
    return RunnerEnvPolicy(
        _names(RUNNER_ENV_ALLOWED, env),
        _names(RUNNER_ENV_FORBIDDEN, env),
        _flag(ALLOW_UNMASKED_RUNNER_ENV, defaults.ALLOW_UNMASKED_RUNNER_ENV, env),
    )


def _names(setting: str, env: Mapping[str, str]) -> PolicyNames:
    name = env_name(setting)
    raw = env.get(name, "")
    if raw == "":
        return PolicyNames(setting, None, "default")
    items = env_names.split(raw)
    shown = env_names.redacted(items, lambda item: _PATTERN.fullmatch(item) is not None)
    for place, item in enumerate(items, 1):
        if _PATTERN.fullmatch(item) is None:
            what = "an empty item" if item == "" else f"<item {place}>"
            accepted = (
                f"variable names, or prefixes ending in * (such as AWS_*), or * alone, separated "
                f"by commas: each {env_names.NAME_FORM}"
            )
            raise TroupeError(
                "policy.invalid-value",
                problem=f"The policy variable {name} is set to {shown!r}, which holds {what}: "
                "not a variable's name, a prefix ending in *, or * alone.",
                fix=f"Set {name} to {accepted}, or unset it to use the default.",
                details={"variable": name, "value": shown, "accepted": [accepted]},
            )
    return PolicyNames(setting, tuple(items), "env")


def _flag(setting: str, default: bool, env: Mapping[str, str]) -> PolicyFlag:
    name = env_name(setting)
    raw = env.get(name, "")
    if raw == "":
        return PolicyFlag(setting, default, "default")
    if raw not in BOOLEANS:
        raise TroupeError(
            "policy.invalid-value",
            problem=f"The policy variable {name} is set to {raw!r}, which isn't true or false.",
            fix=f"Set {name} to exactly true or false, or unset it to use the default "
            f"({str(default).lower()}).",
            details={"variable": name, "value": raw, "accepted": sorted(BOOLEANS)},
        )
    return PolicyFlag(setting, BOOLEANS[raw], "env")


def _compaction(env: Mapping[str, str]) -> PolicyCompaction:
    name = env_name(COMPACTION)
    raw = env.get(name, "")
    if raw == "":
        return PolicyCompaction(COMPACTION, defaults.COMPACTION, "default")
    for value in COMPACTION_VALUES:
        if raw == value:
            return PolicyCompaction(COMPACTION, value, "env")
    accepted = ", ".join(COMPACTION_VALUES)
    raise TroupeError(
        "policy.invalid-value",
        problem=f"The policy variable {name} is set to {raw!r}, which isn't one of {accepted}.",
        fix=f"Set {name} to exactly one of {accepted}, or unset it to use the default "
        f"({defaults.COMPACTION}).",
        details={"variable": name, "value": raw, "accepted": list(COMPACTION_VALUES)},
    )


def read_run_ceilings(env: Mapping[str, str]) -> dict[str, limit_settings.Value]:
    """The ceilings policy puts on run limits, by their ``runs`` field (spec: run-limits, "Policy
    caps every run limit"; run-limits design D7): each duration and size from
    ``TROUPE_POLICY_MAX_<LIMIT>``, in the form its ``runs`` field takes, and fail-fast as True when
    ``TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY`` is true. An unset or empty variable sets no
    ceiling; every one is read, so a malformed one fails the command even when no run would reach
    it. Raises policy.invalid-value naming the variable, its value and what's valid."""
    found: dict[str, limit_settings.Value] = {}
    for setting in limit_settings.FIELDS:
        name = setting.policy_variable
        raw = env.get(name, "")
        if raw == "":
            continue
        if setting.form == "boolean":
            if raw not in BOOLEANS:
                raise TroupeError(
                    "policy.invalid-value",
                    problem=f"The policy variable {name} is set to {raw!r}, which isn't true or "
                    "false.",
                    fix=f"Set {name} to exactly true or false, or unset it so no run is made to "
                    "fail fast.",
                    details={"variable": name, "value": raw, "accepted": sorted(BOOLEANS)},
                )
            if BOOLEANS[raw]:
                found[setting.name] = True
            # break reads the same while fail-fast is the last of FIELDS, both ending the loop
            # (#760); test_policy_names_its_ceilings_after_each_limit pins that order.
            continue  # pragma: no mutate
        try:
            found[setting.name] = limit_settings.parse(setting, raw)
        except limit_settings.Malformed as malformed:
            raise TroupeError(
                "policy.invalid-value",
                problem=f"The policy variable {name} is set to {raw!r}, which {malformed.problem}.",
                fix=f"Set {name} to {malformed.valid}, or unset it for no ceiling.",
                details={"variable": name, "value": raw, "accepted": [malformed.valid]},
            ) from malformed
    return found
