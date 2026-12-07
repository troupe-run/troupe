"""The written forms of the value types: the patterns a value as given or recorded must match,
the words a refusal names as what's valid, and two small readers. Shared by ``values`` and
``value_lists`` only: a plugin reads and parses values through those."""

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

# Every pattern ends in \Z, never $: Python's $ also matches before a final newline, which
# JSON Schema's (ECMA) doesn't, so "12\n" would pass here and fail the schema.
_LINE = re.compile(r"^(?![\s\S]*[\x00-\x1f\x7f])\S(?:[\s\S]*\S)?\Z")
_NOT_BLANK = re.compile(r"\S")
_NUMBER = re.compile(r"^-?[0-9]+(?:\.[0-9]+)?\Z")
_DURATION = re.compile(
    r"^(?=[0-9])(?:([0-9]{1,9})d)?(?:([0-9]{1,9})h)?(?:([0-9]{1,9})m)?(?:([0-9]{1,9})s)?\Z"
)
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_TODAY = re.compile(r"^today(?:([+-])([0-9]{1,9})d)?\Z")
_TIME = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])(?::([0-5][0-9]))?\Z")
_RECORDED_TIME = re.compile(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]\Z")
_DATETIME = re.compile(
    r"^([0-9]{4}-[0-9]{2}-[0-9]{2})T([01][0-9]|2[0-3]):([0-5][0-9])(?::([0-5][0-9]))?"
    r"(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?\Z"
)
_RECORDED_DATETIME = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]\Z"
)
_ZONE = re.compile(r"^(?![\s\S]*\.\.)[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*\Z")
_ZONE_MAX = 255

_NUMBER_FORM = "a number such as 12, -3 or 12.5, with no unit, + sign, exponent or separator"
_EXACT_MAX = 2**53 - 1  # the largest whole number a JSON reader (a double) holds exactly
_EXACT_FORM = (
    f"a number a JSON number holds exactly: a whole number from -{_EXACT_MAX} to {_EXACT_MAX}, "
    "or a decimal of about 15 significant digits"
)
_DURATION_FORM = (
    "a duration such as 90s, 10m, 1h30m or 2d: whole numbers of up to 9 digits with d, h, m "
    "and s, each at most once and in that order"
)
_DATE_FORM = "a date in the form YYYY-MM-DD, such as 2026-12-24"
_TODAY_FORM = "today, today+Nd or today-Nd, with N up to 9 digits"
_TIME_FORM = "a time of day in the form HH:MM or HH:MM:SS, on a 24-hour clock"
_DATETIME_FORM = (
    "a datetime in the form YYYY-MM-DDTHH:MM, with optional :SS and an optional offset "
    "(Z or +HH:MM), such as 2026-12-24T09:00+11:00"
)
_OFFSET_FIX = "the same datetime with an offset, such as 2026-12-24T09:00+11:00"
_DATETIME_OFFSET_FORM = (
    "a datetime with an offset, in the form YYYY-MM-DDTHH:MM with optional :SS and then Z or "
    "+HH:MM, such as 2026-12-24T09:00+11:00"
)
_ZONE_FORM = "an IANA zone name, such as Europe/London or UTC"
_UNKNOWN_ZONE = "isn't a known zone (names are case-sensitive)"
"""One wording for an unknown zone, whether loading it fails or the database doesn't list it."""
_LINE_FORM = "one line, not empty, with no control character and no surrounding whitespace"


def _labels_text(labels: Sequence[str]) -> str:
    return ", ".join(labels)


def _json_number(value: object) -> Decimal | None:
    """A JSON number as a Decimal, through its shortest repr; None for anything else."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None
