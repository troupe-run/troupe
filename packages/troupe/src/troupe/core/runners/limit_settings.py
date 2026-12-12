"""The run limits a person can set, and the forms each takes (spec: run-limits, "The settable run
limits and their forms"; run-limits design D1, D2, D6).

The one place a run limit's form is checked: config's checks, the environment's reader and
perform's ``--timeout`` all parse through ``parse``, so a form means the same everywhere. Each
field is named as config's ``runs`` group spells it, beside the ``RunLimits`` field it sets and the
environment variable that sets it.
"""

import re
from dataclasses import dataclass
from typing import Literal

from troupe.core import defaults
from troupe.core.questions import limits as question_limits

Form = Literal["duration", "size", "boolean"]

DURATION_FORM = question_limits.DURATION_FORM
SIZE_FORM = (
    "a size such as 512KiB, 64MiB or 2GiB: a whole number and B, KiB, MiB or GiB, larger than zero"
)
BOOLEAN_FORM = "true or false"

ENV_PREFIX = "TROUPE_SETTING_RUN_"

UNITS: dict[str, int] = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}
_SIZE = re.compile(r"\A([0-9]{1,15})(B|KiB|MiB|GiB)\Z")
_DECIMAL = re.compile(r"\A[0-9]{1,12}\s*([kKMGT]B)\Z")


@dataclass(frozen=True)
class Field:
    """One settable run limit: its name in a ``runs`` group, the ``RunLimits`` field it sets, its
    form, and the least value it takes, where that's more than any value longer than zero."""

    name: str
    limit: str
    form: Form
    floor: float | None = None

    @property
    def variable(self) -> str:
        """The environment variable that sets it: TROUPE_SETTING_RUN_ and the field's words in
        capitals, split by underscores."""
        return ENV_PREFIX + _words(self.name)

    @property
    def policy_variable(self) -> str:
        """The policy variable that caps it (run-limits design D7): TROUPE_POLICY_MAX_ and the
        limit's words, or for fail-fast TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY."""
        if self.form == "boolean":
            return "TROUPE_POLICY_REQUIRE_" + _words(self.name)
        words = "RUN_TIMEOUT" if self is TIMEOUT else _words(self.name.removesuffix("Max"))
        return "TROUPE_POLICY_MAX_" + words

    @property
    def valid(self) -> str:
        """What it takes, as a refusal names it."""
        if self.form == "size":
            return SIZE_FORM
        if self.form == "boolean":
            return BOOLEAN_FORM
        if self.floor is not None:
            return f"a duration such as 10s, 30s or 2m, at least {shown_seconds(self.floor)}"
        return DURATION_FORM


def _words(name: str) -> str:
    """A ``runs`` field's words in capitals, split by underscores: ``START_TIMEOUT``."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).upper()


FIELDS: tuple[Field, ...] = (
    Field("timeout", "run_timeout", "duration"),
    Field("startTimeout", "start_timeout", "duration"),
    Field("silenceAnnounce", "silence_announce", "duration"),
    Field("cancelGrace", "cancel_grace", "duration", defaults.RUNNER_CANCEL_GRACE_FLOOR_SECONDS),
    Field("transcriptMax", "transcript_max_bytes", "size"),
    Field("stderrMax", "stderr_max_bytes", "size"),
    Field("failFastOnAuthRetry", "fail_fast_on_auth_retry", "boolean"),
)
"""Every run limit a person can set (design D1). The maximum message and event sizes aren't here:
they bound the protocol, and stay built-in."""

BY_NAME: dict[str, Field] = {field.name: field for field in FIELDS}
BY_LIMIT: dict[str, Field] = {field.limit: field for field in FIELDS}
TIMEOUT = BY_NAME["timeout"]

Value = float | int | bool


class Malformed(ValueError):  # noqa: N818 - the spec's word: present but malformed
    """A run limit that isn't valid where it's set: what's wrong and what's valid. Neither repeats
    the value, since config's refusals never do."""

    def __init__(self, problem: str, valid: str) -> None:
        self.problem = problem
        self.valid = valid
        super().__init__(f"{problem}: valid is {valid}")


def parse(field: Field, given: object) -> Value:
    """``given`` as ``field``'s value: seconds for a duration, bytes for a size, or a boolean.
    Config gives a boolean as YAML's true or false; the environment and the flag give text, so a
    boolean's text is taken as exactly true or false. ``Malformed`` for anything else."""
    if field.form == "boolean":
        return _boolean(field, given)
    if not isinstance(given, str):
        raise Malformed(f"isn't {'a size' if field.form == 'size' else 'a duration'}", field.valid)
    if field.form == "size":
        return _size(field, given)
    return _duration(field, given)


def _boolean(field: Field, given: object) -> bool:
    if isinstance(given, bool):
        return given
    if given == "true":
        return True
    if given == "false":
        return False
    raise Malformed("isn't true or false", field.valid)


def _size(field: Field, given: str) -> int:
    found = _SIZE.match(given)
    if found is None:
        decimal = _DECIMAL.match(given)
        if decimal is not None:
            raise Malformed(
                f"uses the decimal unit {decimal.group(1)}, which run limits don't take: use the "
                f"binary unit {_binary(decimal.group(1))}",
                field.valid,
            )
        raise Malformed("isn't a size", field.valid)
    size = int(found.group(1)) * UNITS[found.group(2)]
    if size <= 0:
        raise Malformed("isn't larger than zero", field.valid)
    return size


def _binary(decimal: str) -> str:
    return {"kB": "KiB", "KB": "KiB", "MB": "MiB", "GB": "GiB", "TB": "GiB"}[decimal]


def _duration(field: Field, given: str) -> float:
    if given == question_limits.NEVER:
        raise Malformed("isn't a duration: a run always has a time limit", field.valid)
    try:
        # never is refused above, and only the inner valid differs, which is replaced by the
        # field's: never=True or None reads the same (#760).
        found = question_limits.seconds(given, never=False)  # pragma: no mutate
    except question_limits.Malformed as malformed:
        raise Malformed(malformed.problem, field.valid) from malformed
    if found is None:  # never is refused above
        # Unreachable, since seconds(never=False) never returns None: no test can see its text.
        raise TypeError("a duration resolved to no limit")  # pragma: no mutate
    if field.floor is not None and found < field.floor:
        raise Malformed(
            f"is below the floor of {shown_seconds(field.floor)}, which every runner's own stop "
            "of its engine assumes",
            field.valid,
        )
    return float(found)


def shown(field: Field, value: Value) -> str:
    """``value`` as ``field`` takes it, for a message: ``3h``, ``2GiB`` or ``true``."""
    if field.form == "boolean":
        return "true" if value else "false"
    if field.form == "size":
        return shown_bytes(int(value))
    return shown_seconds(float(value))


def shown_seconds(seconds: float) -> str:
    """Whole seconds in the duration form, largest units first (``1h30m``); a fraction, which only
    a caller's own limit can have, as seconds (``0.5s``)."""
    # <= 1 reads the same: 1 shows as 1s either way (#760). The rest of the line is pinned by
    # test_zero_or_a_fraction_of_a_second_shows_as_seconds.
    if seconds != int(seconds) or seconds <= 0:  # pragma: no mutate
        return f"{seconds:g}s"
    left = int(seconds)
    parts: list[str] = []
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        count, left = divmod(left, size)
        if count:
            parts.append(f"{count}{unit}")
    return "".join(parts)


def shown_bytes(size: int) -> str:
    """Bytes in the largest binary unit that divides them exactly: ``2GiB``, ``1536KiB``."""
    for unit in ("GiB", "MiB", "KiB"):
        # > 1 reads the same: 1 byte divides by no binary unit, so it's 1B either way (#760). The
        # rest of the line is pinned by test_zero_bytes_shows_as_bytes_not_a_larger_unit and
        # test_a_size_shows_in_its_largest_whole_binary_unit.
        if size > 0 and size % UNITS[unit] == 0:  # pragma: no mutate
            return f"{size // UNITS[unit]}{unit}"
    return f"{size}B"
