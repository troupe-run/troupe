"""Settings: the one seam through which every setting that isn't policy is read (spec: settings;
mark-config-resolved design D1).

A setting is a person's preference, which policy bounds; policy is authoritative and only tightens
(troupe.core.policy). Each setting has its default in troupe.core.defaults, and each value read
carries the source it came from. Until policy files and house config bring levels (#71, #2), the
only source above the default is the environment: ``TROUPE_SETTING_`` and the setting's name in
capitals. An unset or empty variable is absent and falls through to the default; anything else that
isn't an accepted value is an error, never a quiet default. Settings never come from a request:
they are read from the session's environment.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from troupe.core import defaults, env_names
from troupe.core.errors import TroupeError
from troupe.core.policy import read_mark_merges_resolved
from troupe.core.runners import limit_settings

ENV_PREFIX = "TROUPE_SETTING_"
MARK_MERGES_RESOLVED = "mark_merges_resolved"
RUNNER_ENV = "runner_env"
STEP_VISITS = "step_visits"

SettingSource = Literal["default", "env"]
BOOLEANS = {"true": True, "false": False}


@dataclass(frozen=True)
class SettingFlag:
    """A boolean setting's value, and where it came from."""

    setting: str
    value: bool
    source: SettingSource


@dataclass(frozen=True)
class Settings:
    """Every setting troupe has, read once for a command."""

    mark_merges_resolved: SettingFlag


@dataclass(frozen=True)
class SettingNames:
    """A setting that lists environment variable names: its names, None when no source sets it, and
    where it came from (env-passthrough design D2)."""

    setting: str
    value: tuple[str, ...] | None
    source: SettingSource


def env_name(setting: str) -> str:
    """The environment variable that sets ``setting``."""
    return ENV_PREFIX + setting.upper()


def read_settings(env: Mapping[str, str]) -> Settings:
    """The settings in effect for a command run with ``env``. Raises settings.invalid-value for a
    malformed value."""
    return Settings(
        mark_merges_resolved=_flag(MARK_MERGES_RESOLVED, defaults.MARK_MERGES_RESOLVED, env)
    )


def read_runner_env(env: Mapping[str, str]) -> SettingNames:
    """``runner_env``: the variables an actor's runs pass through when neither the actor nor the
    theatre lists any (env-passthrough design D2). Read only by the commands that start an actor
    run, not with every setting, so a malformed one never fails a command that doesn't use it.
    Raises settings.invalid-value for an empty item, a malformed name or a name given twice."""
    name = env_name(RUNNER_ENV)
    raw = env.get(name, "")
    if raw == "":
        return SettingNames(RUNNER_ENV, None, "default")
    items = env_names.split(raw)
    shown = env_names.redacted(items, env_names.is_name)
    if len(items) > defaults.RUNNER_ENV_MAX_NAMES:
        raise _names_invalid(name, shown, f"names more than {defaults.RUNNER_ENV_MAX_NAMES}")
    for place, item in enumerate(items, 1):
        if not env_names.is_name(item):
            what = "is empty" if item == "" else "isn't a variable's name"
            raise _names_invalid(name, shown, f"has an item that {what} (<item {place}>)")
    twice = env_names.first_duplicate(items)
    if twice is not None:
        first, second = twice
        same = "twice" if first == second else f"twice, as {first} and {second}"
        raise _names_invalid(name, shown, f"names {first} {same}")
    return SettingNames(RUNNER_ENV, tuple(items), "env")


@dataclass(frozen=True)
class SettingCount:
    """A setting that's a whole number from 1: its value, and where it came from."""

    setting: str
    value: int
    source: SettingSource


COUNT_FORM = "a whole number from 1, in decimal digits"


def read_step_visits(env: Mapping[str, str]) -> SettingCount:
    """``step_visits``: every flow step's visit limit, which a step's ``visits`` may lower (spec:
    settings, "The setting step_visits sets every step's visit limit"; step-loops design D1). Read
    by every command that plans a flow, so a malformed one fails even when every step sets a lower
    ``visits``. Raises settings.invalid-value for anything but a whole number from 1."""
    name = env_name(STEP_VISITS)
    raw = env.get(name, "")
    if raw == "":
        return SettingCount(STEP_VISITS, defaults.STEP_VISITS, "default")
    try:
        value = int(raw) if raw.isascii() and raw.isdigit() else 0
    except ValueError:  # more digits than int() reads (sys.get_int_max_str_digits)
        value = 0
    if value < 1:
        raise TroupeError(
            "settings.invalid-value",
            problem=f"The setting variable {name} is set to {raw!r}, which isn't {COUNT_FORM}.",
            fix=f"Set {name} to {COUNT_FORM} (for example 5), or unset it to use the default "
            f"({defaults.STEP_VISITS}).",
            details={"variable": name, "value": raw, "accepted": [COUNT_FORM]},
        )
    return SettingCount(STEP_VISITS, value, "env")


def _names_invalid(name: str, shown: str, why: str) -> TroupeError:
    """settings.invalid-value for a list of names, showing it as ``shown``: never a malformed
    item's text."""
    accepted = (
        f"at most {defaults.RUNNER_ENV_MAX_NAMES} variable names separated by commas: each "
        f"{env_names.NAME_FORM}, none twice"
    )
    return TroupeError(
        "settings.invalid-value",
        problem=f"The setting variable {name} is set to {shown!r}, which {why}.",
        fix=f"Set {name} to {accepted} (for example VIRTUAL_ENV,GITHUB_TOKEN), or unset it so "
        "no list comes from the environment.",
        details={"variable": name, "value": shown, "accepted": [accepted]},
    )


def _flag(setting: str, default: bool, env: Mapping[str, str]) -> SettingFlag:
    name = env_name(setting)
    raw = env.get(name, "")
    if raw == "":
        return SettingFlag(setting, default, "default")
    if raw not in BOOLEANS:
        raise TroupeError(
            "settings.invalid-value",
            problem=f"The setting variable {name} is set to {raw!r}, which isn't true or false.",
            fix=f"Set {name} to exactly true or false, or unset it to use the default "
            f"({str(default).lower()}).",
            details={"variable": name, "value": raw, "accepted": sorted(BOOLEANS)},
        )
    return SettingFlag(setting, BOOLEANS[raw], "env")


def read_run_limits(env: Mapping[str, str]) -> dict[str, limit_settings.Value]:
    """The run limits the environment sets, by their ``runs`` field (spec: settings, "The
    environment sets run limits"; run-limits design D5): each from TROUPE_SETTING_RUN_ and the
    field's words in capitals. An unset or empty variable is absent. Every one is read, so a
    malformed variable fails the command even when a nearer layer sets its limit: a typo never
    hides. Raises settings.invalid-value naming the variable, its value and what's valid."""
    found: dict[str, limit_settings.Value] = {}
    for setting in limit_settings.FIELDS:
        raw = env.get(setting.variable, "")
        if raw == "":
            continue
        try:
            found[setting.name] = limit_settings.parse(setting, raw)
        except limit_settings.Malformed as malformed:
            raise TroupeError(
                "settings.invalid-value",
                problem=f"The setting variable {setting.variable} is set to {raw!r}, which "
                f"{malformed.problem}.",
                fix=f"Set {setting.variable} to {malformed.valid}, or unset it to use the next "
                "layer's value.",
                details={"variable": setting.variable, "value": raw, "accepted": [malformed.valid]},
            ) from malformed
    return found


@dataclass(frozen=True)
class Marking:
    """Whether a command marks the config files it rewrote from a conflicted merge resolved in
    git's index, and if not, why not (design D2)."""

    on: bool
    off_because: Literal["setting", "policy"] | None = None


OFF = Marking(False, "setting")
"""Marking as the setting's default leaves it."""


def marking(env: Mapping[str, str]) -> Marking:
    """The marking in effect for a command run with ``env``. The setting is always read, so a
    malformed one fails any command that uses config (design D7); policy is read only when the
    setting is on, since nothing else needs it."""
    if not read_settings(env).mark_merges_resolved.value:
        return Marking(False, "setting")
    if not read_mark_merges_resolved(env).value:
        return Marking(False, "policy")
    return Marking(True)
