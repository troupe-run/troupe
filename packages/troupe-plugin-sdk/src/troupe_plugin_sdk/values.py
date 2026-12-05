"""Typed values: the eight types flow inputs, tools' inputs and outputs, agents' outputs and
questions' answers take (spec: value-types; value-types design).

``protocol/schemas/value.schema.json`` is the source of truth, and this module is the one
implementation that core and plugins share:

- ``read_declaration`` reads a type declaration, refusing a malformed one whole (design D3);
- ``parse`` turns a value as given (``1h30m``, an option's label) into a typed value, checked;
- ``check`` checks a typed value already held (a recommendation, a recorded output);
- ``read_value`` and each value's ``to_data`` read and write the recorded form (design D2).

The clock and zone come in as ``Recording`` (design D4). A refusal is a ``DeclarationRefused`` or
a ``ValueRefused`` naming the field, the value, the problem and what's valid (design D5).
"""

import math
import re
import zoneinfo
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import cache
from typing import Any, ClassVar, Literal

TYPES = ("text", "number", "duration", "date", "time", "datetime", "yes-no", "choice")
"""Every type a declaration may name, in the schema's order."""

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
_ZONE_FORM = "an IANA zone name, such as Europe/London or UTC"
_UNKNOWN_ZONE = "isn't a known zone (names are case-sensitive)"
"""One wording for an unknown zone, whether loading it fails or the database doesn't list it."""
_LINE_FORM = "one line, not empty, with no control character and no surrounding whitespace"


class _Missing:
    def __repr__(self) -> str:
        return "<missing>"


MISSING = _Missing()
"""A refusal's value when the field wasn't there at all."""


class Refused(ValueError):  # noqa: N818 - a refusal, not a fault: the spec's word
    """A declaration or value refused: the field (with the part inside it), the value as given
    (``MISSING`` when absent), the problem and what's valid."""

    def __init__(self, field: str, value: object, problem: str, valid: str) -> None:
        self.field = field
        self.value = value
        self.problem = problem
        self.valid = valid
        shown = "" if value is MISSING else f" {value!r}"
        super().__init__(f"{field}:{shown} {problem}; valid: {valid}")


class DeclarationRefused(Refused):
    """A malformed type declaration: never ignored in part, never replaced by a default."""


class ValueRefused(Refused):
    """A value that isn't one its declaration accepts."""


@dataclass(frozen=True)
class Recording:
    """The recording machine's clock and zone: what ``today``, a datetime without an offset and a
    time without a declared zone mean (design D4)."""

    now: datetime
    zone: zoneinfo.ZoneInfo

    def __post_init__(self) -> None:
        if self.now.utcoffset() is None:
            raise ValueError("Recording.now must be an aware datetime")
        if self.zone.key is None:
            raise ValueError("Recording.zone must be a zone loaded by its IANA name")

    @property
    def today(self) -> date:
        return self.now.astimezone(self.zone).date()

    @property
    def zone_name(self) -> str:
        return str(self.zone.key)


@dataclass(frozen=True)
class Other:
    """Free text given instead of a choice's options, which needs ``other: allowed``."""

    text: str


# Declarations


@dataclass(frozen=True)
class Text:
    TYPE: ClassVar[Literal["text"]] = "text"

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE}


@dataclass(frozen=True)
class Number:
    TYPE: ClassVar[Literal["number"]] = "number"
    precision: int | None = None
    min: Decimal | None = None
    max: Decimal | None = None
    unit: str | None = None

    def to_data(self) -> dict[str, object]:
        data: dict[str, object] = {"type": self.TYPE}
        if self.precision is not None:
            data["precision"] = self.precision
        if self.min is not None:
            data["min"] = _number_data(self.min)
        if self.max is not None:
            data["max"] = _number_data(self.max)
        if self.unit is not None:
            data["unit"] = self.unit
        return data


@dataclass(frozen=True)
class Duration:
    """Bounds are kept as written (``1m``), as their author wrote them."""

    TYPE: ClassVar[Literal["duration"]] = "duration"
    min: str | None = None
    max: str | None = None

    def to_data(self) -> dict[str, object]:
        return _bounded(self.TYPE, self.min, self.max)


@dataclass(frozen=True)
class Date:
    """Bounds are a date or today-relative, as written."""

    TYPE: ClassVar[Literal["date"]] = "date"
    min: str | None = None
    max: str | None = None

    def to_data(self) -> dict[str, object]:
        return _bounded(self.TYPE, self.min, self.max)


@dataclass(frozen=True)
class Time:
    TYPE: ClassVar[Literal["time"]] = "time"
    zone: str | None = None
    min: str | None = None
    max: str | None = None

    def to_data(self) -> dict[str, object]:
        data = _bounded(self.TYPE, self.min, self.max)
        if self.zone is not None:
            data["zone"] = self.zone
        return data


@dataclass(frozen=True)
class DateTime:
    """Bounds are a datetime (with or without an offset) or today-relative, as written."""

    TYPE: ClassVar[Literal["datetime"]] = "datetime"
    min: str | None = None
    max: str | None = None

    def to_data(self) -> dict[str, object]:
        return _bounded(self.TYPE, self.min, self.max)


@dataclass(frozen=True)
class YesNo:
    TYPE: ClassVar[Literal["yes-no"]] = "yes-no"
    yes: str | None = None
    no: str | None = None

    def to_data(self) -> dict[str, object]:
        data: dict[str, object] = {"type": self.TYPE}
        consequences = {
            side: text for side, text in (("yes", self.yes), ("no", self.no)) if text is not None
        }
        if consequences:
            data["consequences"] = consequences
        return data


@dataclass(frozen=True)
class Option:
    label: str
    consequence: str | None = None

    def to_data(self) -> dict[str, object]:
        data: dict[str, object] = {"label": self.label}
        if self.consequence is not None:
            data["consequence"] = self.consequence
        return data


@dataclass(frozen=True)
class Choice:
    TYPE: ClassVar[Literal["choice"]] = "choice"
    options: tuple[Option, ...]
    several: bool | None = None
    other: Literal["allowed"] | None = None

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(option.label for option in self.options)

    def to_data(self) -> dict[str, object]:
        data: dict[str, object] = {
            "type": self.TYPE,
            "options": [option.to_data() for option in self.options],
        }
        if self.several is not None:
            data["several"] = self.several
        if self.other is not None:
            data["other"] = self.other
        return data


type Declaration = Text | Number | Duration | Date | Time | DateTime | YesNo | Choice


# Values


@dataclass(frozen=True)
class TextValue:
    TYPE: ClassVar[Literal["text"]] = "text"
    value: str

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE, "value": self.value}


@dataclass(frozen=True)
class NumberValue:
    TYPE: ClassVar[Literal["number"]] = "number"
    value: Decimal

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE, "value": _number_data(self.value)}


@dataclass(frozen=True)
class DurationValue:
    """A length in whole seconds, so ``90m`` and ``1h30m`` are equal."""

    TYPE: ClassVar[Literal["duration"]] = "duration"
    seconds: int

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE, "value": self.seconds}


@dataclass(frozen=True)
class DateValue:
    TYPE: ClassVar[Literal["date"]] = "date"
    value: date

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE, "value": self.value.isoformat()}


@dataclass(frozen=True)
class TimeValue:
    """A local time of day and the IANA zone it's in."""

    TYPE: ClassVar[Literal["time"]] = "time"
    value: time
    zone: str

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE, "value": self.value.strftime("%H:%M:%S"), "zone": self.zone}


@dataclass(frozen=True)
class DateTimeValue:
    """An instant with the fixed offset it was recorded with. Equal instants are equal values,
    whatever their offsets."""

    TYPE: ClassVar[Literal["datetime"]] = "datetime"
    value: datetime

    def __post_init__(self) -> None:
        if self.value.utcoffset() is None:
            raise ValueError("DateTimeValue.value must be an aware datetime")

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE, "value": _datetime_text(self.value)}


@dataclass(frozen=True)
class YesNoValue:
    TYPE: ClassVar[Literal["yes-no"]] = "yes-no"
    value: Literal["yes", "no"]

    def to_data(self) -> dict[str, object]:
        return {"type": self.TYPE, "value": self.value}


@dataclass(frozen=True)
class ChoiceValue:
    """The chosen labels, in the declaration's order, or free text given instead (never both)."""

    TYPE: ClassVar[Literal["choice"]] = "choice"
    chosen: tuple[str, ...] = ()
    other: str | None = None

    def to_data(self) -> dict[str, object]:
        if self.other is not None:
            return {"type": self.TYPE, "other": self.other}
        return {"type": self.TYPE, "value": list(self.chosen)}


type Value = (
    TextValue
    | NumberValue
    | DurationValue
    | DateValue
    | TimeValue
    | DateTimeValue
    | YesNoValue
    | ChoiceValue
)

type Given = str | int | float | Sequence[str] | Other
"""A value as it's given: a string for every type, a JSON number for a number, a list of labels
for a choice, or ``Other`` for a choice's free text."""


# Shared helpers


def _exact(number: Decimal) -> bool:
    """Whether a JSON number holds ``number`` exactly, so recording loses nothing (design D6)."""
    if number == number.to_integral_value():
        return abs(number) <= _EXACT_MAX
    as_float = float(number)
    return math.isfinite(as_float) and Decimal(repr(as_float)) == number


def _number_data(number: Decimal) -> int | float:
    return int(number) if number == number.to_integral_value() else float(number)


def _bounded(type_: str, low: str | None, high: str | None) -> dict[str, object]:
    data: dict[str, object] = {"type": type_}
    if low is not None:
        data["min"] = low
    if high is not None:
        data["max"] = high
    return data


def _offset_text(offset: timedelta) -> str:
    minutes = int(offset.total_seconds()) // 60
    sign = "-" if minutes < 0 else "+"
    hours, minutes = divmod(abs(minutes), 60)
    return f"{sign}{hours:02d}:{minutes:02d}"


def _datetime_text(moment: datetime) -> str:
    offset = moment.utcoffset() or timedelta()  # every DateTimeValue is aware
    return moment.strftime("%Y-%m-%dT%H:%M:%S") + _offset_text(offset)


def _duration_text(seconds: int) -> str:
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{n}{unit}" for n, unit in ((days, "d"), (hours, "h"), (minutes, "m"), (secs, "s"))]
    return "".join(part for part in parts if not part.startswith("0")) or "0s"


def _places(number: Decimal) -> int:
    exponent = number.as_tuple().exponent
    return max(0, -exponent) if isinstance(exponent, int) else 0


def _whole_places(precision: int) -> str:
    return "a whole number" if precision == 0 else f"at most {precision} decimal place(s)"


def _labels_text(labels: Sequence[str]) -> str:
    return ", ".join(labels)


# Reading declarations

_FIELDS: dict[str, tuple[str, ...]] = {
    "text": (),
    "number": ("precision", "min", "max", "unit"),
    "duration": ("min", "max"),
    "date": ("min", "max"),
    "time": ("zone", "min", "max"),
    "datetime": ("min", "max"),
    "yes-no": ("consequences",),
    "choice": ("options", "several", "other"),
}


def read_declaration(data: object, *, field: str) -> Declaration:
    """A type declaration from its JSON (or YAML-loaded) form, or ``DeclarationRefused``."""
    if not isinstance(data, Mapping):
        raise DeclarationRefused(field, data, "isn't a type declaration", "an object with a type")
    type_ = data.get("type", MISSING)
    if type_ is MISSING:
        raise DeclarationRefused(f"{field}.type", MISSING, "is required", _labels_text(TYPES))
    if not isinstance(type_, str) or type_ not in TYPES:
        raise DeclarationRefused(f"{field}.type", type_, "isn't a type", _labels_text(TYPES))
    allowed = _FIELDS[type_]
    for key in data:
        if key != "type" and key not in allowed:
            valid = f"the fields {type_} takes: {_labels_text(allowed)}" if allowed else "none"
            raise DeclarationRefused(
                f"{field}.{key}", data[key], f"isn't a field {type_} takes", valid
            )
    return _READERS[type_](data, field)


def _optional_line(data: Mapping[object, object], key: str, field: str) -> str | None:
    value = data.get(key, MISSING)
    if value is MISSING:
        return None
    if not isinstance(value, str) or not _LINE.match(value):
        raise DeclarationRefused(f"{field}.{key}", value, "isn't valid", _LINE_FORM)
    return value


def _optional_text(
    data: Mapping[object, object], key: str, field: str, pattern: re.Pattern[str], form: str
) -> str | None:
    value = data.get(key, MISSING)
    if value is MISSING:
        return None
    if not isinstance(value, str) or not pattern.match(value):
        raise DeclarationRefused(f"{field}.{key}", value, "isn't valid", form)
    return value


def _declared_number(data: Mapping[object, object], key: str, field: str) -> Decimal | None:
    value = data.get(key, MISSING)
    if value is MISSING:
        return None
    number = _json_number(value) if not isinstance(value, str) else None
    if number is None:
        raise DeclarationRefused(f"{field}.{key}", value, "isn't a number", "a JSON number")
    if not _exact(number):
        raise DeclarationRefused(f"{field}.{key}", value, "can't be recorded exactly", _EXACT_FORM)
    return number


def _read_text(data: Mapping[object, object], field: str) -> Text:
    return Text()


def _read_number(data: Mapping[object, object], field: str) -> Number:
    precision = data.get("precision", MISSING)
    if precision is not MISSING and (
        isinstance(precision, bool) or not isinstance(precision, int) or precision < 0
    ):
        raise DeclarationRefused(
            f"{field}.precision", precision, "isn't valid", "a whole number, 0 or more"
        )
    declared = Number(
        precision=precision if isinstance(precision, int) else None,
        min=_declared_number(data, "min", field),
        max=_declared_number(data, "max", field),
        unit=_optional_line(data, "unit", field),
    )
    for key, bound in (("min", declared.min), ("max", declared.max)):
        if (
            bound is not None
            and declared.precision is not None
            and _places(bound) > declared.precision
        ):
            raise DeclarationRefused(
                f"{field}.{key}",
                data[key],
                "has more decimal places than precision allows",
                _whole_places(declared.precision),
            )
    if declared.min is not None and declared.max is not None and declared.min > declared.max:
        raise _min_above_max(field, data["min"], data["max"])
    return declared


def _min_above_max(field: str, low: object, high: object) -> DeclarationRefused:
    return DeclarationRefused(
        f"{field}.min", low, f"is above {field}.max ({high!r})", "min at most max"
    )


def _read_duration(data: Mapping[object, object], field: str) -> Duration:
    declared = Duration(
        min=_optional_text(data, "min", field, _DURATION, _DURATION_FORM),
        max=_optional_text(data, "max", field, _DURATION, _DURATION_FORM),
    )
    if _above(
        None if declared.min is None else _duration_seconds(declared.min),
        None if declared.max is None else _duration_seconds(declared.max),
    ):
        raise _min_above_max(field, declared.min, declared.max)
    return declared


def _date_bound(data: Mapping[object, object], key: str, field: str) -> str | None:
    value = data.get(key, MISSING)
    if value is MISSING:
        return None
    if isinstance(value, str) and (_TODAY.match(value) or _real_date(value) is not None):
        return value
    raise DeclarationRefused(
        f"{field}.{key}", value, "isn't a date bound", f"{_DATE_FORM}, or {_TODAY_FORM}"
    )


def _real_date(text: str) -> date | None:
    if not _DATE.match(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _today_days(text: str) -> int | None:
    found = _TODAY.match(text)
    if found is None:
        return None
    sign, days = found.groups()
    if days is None:
        return 0
    return -int(days) if sign == "-" else int(days)


def _read_date(data: Mapping[object, object], field: str) -> Date:
    declared = Date(min=_date_bound(data, "min", field), max=_date_bound(data, "max", field))
    low = None if declared.min is None else _comparable_date_bound(declared.min)
    high = None if declared.max is None else _comparable_date_bound(declared.max)
    if _above(low, high):
        raise _min_above_max(field, declared.min, declared.max)
    return declared


def _above(low: object, high: object) -> bool:
    """Whether two bounds of one kind are the wrong way round. Bounds of different kinds need a
    clock, so they're compared only when a value is given."""
    match low, high:
        case int(), int():
            return low > high
        case datetime(), datetime():
            if (low.utcoffset() is None) != (high.utcoffset() is None):
                return False
            return low > high
        case date(), date() if not isinstance(low, datetime) and not isinstance(high, datetime):
            return low > high
        case time(), time():
            return low > high
    return False


def _comparable_date_bound(text: str) -> date | int | None:
    """A date, or a today offset in days: two of the same kind compare without a clock."""
    days = _today_days(text)
    return days if days is not None else _real_date(text)


def _read_time(data: Mapping[object, object], field: str) -> Time:
    zone = data.get("zone", MISSING)
    if zone is not MISSING:
        zone = str(_load_zone(zone, f"{field}.zone", DeclarationRefused).key)
    declared = Time(
        zone=zone if isinstance(zone, str) else None,
        min=_optional_text(data, "min", field, _TIME, _TIME_FORM),
        max=_optional_text(data, "max", field, _TIME, _TIME_FORM),
    )
    if _above(
        None if declared.min is None else _time_of(declared.min),
        None if declared.max is None else _time_of(declared.max),
    ):
        raise DeclarationRefused(
            f"{field}.min",
            declared.min,
            f"is above {field}.max ({declared.max!r}): a time window can't run past midnight",
            "min at most max; write an overnight window as a datetime window, such as "
            "min 2026-12-05T22:00 and max 2026-12-06T06:00",
        )
    return declared


def _datetime_bound(data: Mapping[object, object], key: str, field: str) -> str | None:
    value = data.get(key, MISSING)
    if value is MISSING:
        return None
    if isinstance(value, str) and (_TODAY.match(value) or _datetime_parts(value) is not None):
        return value
    raise DeclarationRefused(
        f"{field}.{key}", value, "isn't a datetime bound", f"{_DATETIME_FORM}, or {_TODAY_FORM}"
    )


def _read_datetime(data: Mapping[object, object], field: str) -> DateTime:
    declared = DateTime(
        min=_datetime_bound(data, "min", field), max=_datetime_bound(data, "max", field)
    )
    low = None if declared.min is None else _comparable_datetime_bound(declared.min)
    high = None if declared.max is None else _comparable_datetime_bound(declared.max)
    if _above(low, high):
        raise _min_above_max(field, declared.min, declared.max)
    return declared


def _comparable_datetime_bound(text: str) -> datetime | int | None:
    days = _today_days(text)
    if days is not None:
        return days
    parts = _datetime_parts(text)
    return None if parts is None else parts[0]


def _read_yes_no(data: Mapping[object, object], field: str) -> YesNo:
    consequences = data.get("consequences", MISSING)
    if consequences is MISSING:
        return YesNo()
    where = f"{field}.consequences"
    if not isinstance(consequences, Mapping) or not consequences:
        raise DeclarationRefused(
            where, consequences, "isn't valid", "an object with yes, no or both"
        )
    for key in consequences:
        if key not in ("yes", "no"):
            raise DeclarationRefused(
                f"{where}.{key}", consequences[key], "isn't a side of a yes-no", "yes, no"
            )
    return YesNo(
        yes=_optional_line(consequences, "yes", where),
        no=_optional_line(consequences, "no", where),
    )


def _read_choice(data: Mapping[object, object], field: str) -> Choice:
    options = data.get("options", MISSING)
    if isinstance(options, str) or not isinstance(options, Sequence) or len(options) < 2:
        raise DeclarationRefused(
            f"{field}.options", options, "needs two or more options", "a list of two or more"
        )
    read = tuple(_read_option(option, f"{field}.options[{i}]") for i, option in enumerate(options))
    seen: dict[str, str] = {}
    for i, option in enumerate(read):
        folded = option.label.casefold()
        if folded in seen:
            raise DeclarationRefused(
                f"{field}.options[{i}].label",
                option.label,
                f"repeats the label {seen[folded]!r}, ignoring case",
                "labels that differ even ignoring case",
            )
        seen[folded] = option.label
    several = data.get("several", MISSING)
    if several is not MISSING and not isinstance(several, bool):
        raise DeclarationRefused(f"{field}.several", several, "isn't valid", "true or false")
    other = data.get("other", MISSING)
    if other is not MISSING and other != "allowed":
        raise DeclarationRefused(f"{field}.other", other, "isn't valid", "allowed")
    return Choice(
        options=read,
        several=several if isinstance(several, bool) else None,
        other=None if other is MISSING else "allowed",
    )


def _read_option(data: object, field: str) -> Option:
    if not isinstance(data, Mapping):
        raise DeclarationRefused(field, data, "isn't an option", "an object with a label")
    for key in data:
        if key not in ("label", "consequence"):
            raise DeclarationRefused(
                f"{field}.{key}", data[key], "isn't a field an option takes", "label, consequence"
            )
    label = data.get("label", MISSING)
    if label is MISSING:
        raise DeclarationRefused(f"{field}.label", MISSING, "is required", _LINE_FORM)
    if not isinstance(label, str) or not _LINE.match(label):
        raise DeclarationRefused(f"{field}.label", label, "isn't a label", _LINE_FORM)
    return Option(label=label, consequence=_optional_line(data, "consequence", field))


_READERS: dict[str, Callable[[Mapping[Any, Any], str], Declaration]] = {
    "text": _read_text,
    "number": _read_number,
    "duration": _read_duration,
    "date": _read_date,
    "time": _read_time,
    "datetime": _read_datetime,
    "yes-no": _read_yes_no,
    "choice": _read_choice,
}


# Zones


def _load_zone(name: object, field: str, refusal: type[Refused]) -> zoneinfo.ZoneInfo:
    """The zone by its IANA name. A machine with no zone database can't tell a name is unknown,
    and says so (design D9)."""
    if not isinstance(name, str) or len(name) > _ZONE_MAX or not _ZONE.match(name):
        raise refusal(field, name, "isn't a zone name", _ZONE_FORM)
    try:
        zone = zoneinfo.ZoneInfo(name)
    except zoneinfo.ZoneInfoNotFoundError, ValueError:
        if not zoneinfo.available_timezones():
            raise refusal(
                field,
                name,
                "can't be checked: this machine has no zone database",
                "any zone, once the tzdata package is installed",
            ) from None
        raise refusal(field, name, _UNKNOWN_ZONE, _ZONE_FORM) from None
    if name not in _known_zones():
        # A case-insensitive filesystem (macOS, Windows) loads europe/london, which Linux
        # wouldn't: the name must be one the database lists, exactly.
        raise refusal(field, name, _UNKNOWN_ZONE, _ZONE_FORM)
    return zone


@cache
def _known_zones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())


# Parsing given values


def parse(declaration: Declaration, given: Given, *, field: str, recording: Recording) -> Value:
    """``given`` as a value of ``declaration``'s type, checked against it, or a refusal."""
    value = _parse_given(declaration, given, field, recording)
    _check(declaration, value, field, recording, given)
    return value


def _parse_given(declaration: Declaration, given: Given, field: str, recording: Recording) -> Value:
    match declaration:
        case Text():
            return _parse_text(given, field)
        case Number():
            return _parse_number(declaration, given, field)
        case Duration():
            return _parse_duration(given, field)
        case Date():
            return _parse_date(given, field)
        case Time():
            zone = declaration.zone if declaration.zone is not None else recording.zone_name
            return TimeValue(_parse_time_of_day(given, field), zone)
        case DateTime():
            return _parse_datetime(given, field, recording)
        case YesNo():
            return _parse_yes_no(given, field)
        case Choice():
            return _parse_choice(declaration, given, field)


def _given_text(given: Given, field: str, form: str) -> str:
    if not isinstance(given, str):
        raise ValueRefused(field, _shown_given(given), "isn't valid", form)
    return given


def _shown_given(given: Given) -> object:
    if isinstance(given, Other):
        return given.text
    if isinstance(given, str | int | float):
        return given
    return list(given)


def _parse_text(given: Given, field: str) -> Value:
    text = _given_text(given, field, "text that isn't blank")
    if not _NOT_BLANK.search(text):
        raise ValueRefused(field, text, "is blank", "text that isn't blank")
    return TextValue(text)


def _json_number(value: object) -> Decimal | None:
    """A JSON number as a Decimal, through its shortest repr; None for anything else."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _parse_number(declaration: Number, given: Given, field: str) -> Value:
    if isinstance(given, str):
        if not _NUMBER.match(given):
            raise ValueRefused(field, given, "isn't a bare number", _number_valid(declaration))
        number: Decimal | None = Decimal(given)
    else:
        number = _json_number(given)
    if number is None:
        raise ValueRefused(field, _shown_given(given), "isn't a number", _number_valid(declaration))
    if not _exact(number):
        raise ValueRefused(field, _shown_given(given), "can't be recorded exactly", _EXACT_FORM)
    return NumberValue(number)


def _number_valid(declaration: Number) -> str:
    if declaration.unit is not None:
        return f"{_NUMBER_FORM} (the unit, {declaration.unit}, is only a label)"
    return _NUMBER_FORM


def _duration_seconds(text: str) -> int:
    found = _DURATION.match(text)
    if found is None:  # checked by every caller
        raise ValueError(f"not a duration: {text!r}")
    days, hours, minutes, seconds = (int(part) if part else 0 for part in found.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _parse_duration(given: Given, field: str) -> Value:
    text = _given_text(given, field, _DURATION_FORM)
    if not _DURATION.match(text):
        raise ValueRefused(field, text, "isn't a duration", _DURATION_FORM)
    return DurationValue(_duration_seconds(text))


def _parse_date(given: Given, field: str) -> Value:
    text = _given_text(given, field, _DATE_FORM)
    if not _DATE.match(text):
        raise ValueRefused(field, text, "isn't a date", _DATE_FORM)
    found = _real_date(text)
    if found is None:
        raise ValueRefused(field, text, "isn't a date that exists", _DATE_FORM)
    return DateValue(found)


def _time_of(text: str) -> time:
    found = _TIME.match(text)
    if found is None:  # checked by every caller
        raise ValueError(f"not a time of day: {text!r}")
    hours, minutes, seconds = found.groups()
    return time(int(hours), int(minutes), int(seconds or 0))


def _parse_time_of_day(given: Given, field: str) -> time:
    text = _given_text(given, field, _TIME_FORM)
    if not _TIME.match(text):
        raise ValueRefused(field, text, "isn't a time of day", _TIME_FORM)
    return _time_of(text)


def _datetime_parts(text: str) -> tuple[datetime, bool] | None:
    """The datetime in ``text`` (naive without an offset) and whether it had one; None if it isn't
    one."""
    found = _DATETIME.match(text)
    if found is None:
        return None
    day = _real_date(found.group(1))
    if day is None:
        return None
    hours, minutes, seconds, offset = found.group(2, 3, 4, 5)
    moment = datetime.combine(day, time(int(hours), int(minutes), int(seconds or 0)))
    if offset is None:
        return moment, False
    if offset == "Z":
        return moment.replace(tzinfo=UTC), True
    sign = -1 if offset[0] == "-" else 1
    delta = timedelta(hours=int(offset[1:3]), minutes=int(offset[4:6]))
    return moment.replace(tzinfo=timezone(sign * delta)), True


def _place(
    moment: datetime, text: str, field: str, recording: Recording, refusal: type[Refused]
) -> datetime:
    """A naive datetime placed in the recording zone at its fixed offset there, as RFC 5545 does
    (design D10): ``fold=0`` read through UTC moves a skipped time forward by the gap and takes a
    repeated time's first occurrence."""
    zone = recording.zone
    try:
        placed = moment.replace(tzinfo=zone, fold=0).astimezone(UTC).astimezone(zone)
        offset = placed.utcoffset() or timedelta()  # placed in a zone, so never None
    except OverflowError:
        raise refusal(field, text, "is out of range", _DATETIME_FORM) from None
    if offset % timedelta(minutes=1):
        raise refusal(
            field, text, f"has an offset in {zone.key} that isn't whole minutes", _OFFSET_FIX
        )
    return placed.replace(tzinfo=timezone(offset))


def _parse_datetime(given: Given, field: str, recording: Recording) -> Value:
    text = _given_text(given, field, _DATETIME_FORM)
    parts = _datetime_parts(text)
    if parts is None:
        raise ValueRefused(field, text, "isn't a datetime", _DATETIME_FORM)
    moment, has_offset = parts
    if not has_offset:
        moment = _place(moment, text, field, recording, ValueRefused)
    return DateTimeValue(moment)


def _parse_yes_no(given: Given, field: str) -> Value:
    if given == "yes":
        return YesNoValue("yes")
    if given == "no":
        return YesNoValue("no")
    raise ValueRefused(field, _shown_given(given), "is not yes or no", "yes, no")


def _parse_choice(declaration: Choice, given: Given, field: str) -> Value:
    if isinstance(given, Other):
        return ChoiceValue(other=given.text)
    if isinstance(given, int | float):
        raise ValueRefused(field, given, "isn't an option", _choice_valid(declaration))
    labels: Sequence[object] = [given] if isinstance(given, str) else list(given)
    for label in labels:
        if not isinstance(label, str) or label not in declaration.labels:
            raise ValueRefused(field, label, "isn't an option", _choice_valid(declaration))
    if len(set(labels)) != len(labels):
        raise ValueRefused(field, list(labels), "repeats an option", "each option at most once")
    return ChoiceValue(chosen=tuple(label for label in declaration.labels if label in labels))


def _choice_valid(declaration: Choice) -> str:
    labels = _labels_text(declaration.labels)
    if declaration.other is not None:
        return f"{labels}, or other text"
    return labels


# Checking typed values


def check(declaration: Declaration, value: Value, *, field: str, recording: Recording) -> None:
    """Refuses ``value`` unless it fits ``declaration`` now: its type, bounds, precision, options
    and zone."""
    _check(declaration, value, field, recording, MISSING)


def _shown(value: Value) -> object:
    """A value as a person would write it, for a refusal of a value nobody typed."""
    match value:
        case DurationValue(seconds=seconds):
            return _duration_text(seconds)
        case NumberValue(value=number):
            return str(number)
        case ChoiceValue(chosen=chosen, other=other):
            return other if other is not None else list(chosen)
        case DateTimeValue(value=moment):
            return _datetime_text(moment)
        case TimeValue(value=at, zone=zone):
            return f"{at.strftime('%H:%M:%S')} {zone}"
        case DateValue(value=day):
            return day.isoformat()
        case TextValue(value=text):
            return text
        case YesNoValue(value=answer):
            return answer


def _check(
    declaration: Declaration,
    value: Value,
    field: str,
    recording: Recording,
    given: Given | _Missing,
) -> None:
    shown = _shown(value) if isinstance(given, _Missing) else _shown_given(given)
    match declaration, value:
        case Text(), TextValue():
            _check_not_blank(value.value, field, shown, "text that isn't blank")
        case Number(), NumberValue():
            _check_number(declaration, value, field, shown)
        case Duration(), DurationValue():
            _check_duration(declaration, value, field, shown)
        case Date(), DateValue():
            _check_day(
                value.value, declaration.min, declaration.max, field, recording, shown, "date"
            )
        case Time(), TimeValue():
            _check_time(declaration, value, field, shown)
        case DateTime(), DateTimeValue():
            _check_datetime(declaration, value, field, recording, shown)
        case YesNo(), YesNoValue():
            if value.value not in ("yes", "no"):
                raise ValueRefused(field, shown, "is not yes or no", "yes, no")
        case Choice(), ChoiceValue():
            _check_choice(declaration, value, field, shown)
        case _:
            raise ValueRefused(
                field, shown, f"is a {value.TYPE} value", f"a {declaration.TYPE} value"
            )


def _check_not_blank(text: str, field: str, shown: object, valid: str) -> None:
    if not _NOT_BLANK.search(text):
        raise ValueRefused(field, shown, "is blank", valid)


def _range_text(low: object, high: object, unit: str = "") -> str:
    if low is not None and high is not None:
        return f"from {low}{unit} to {high}{unit}"
    if low is not None:
        return f"at least {low}{unit}"
    return f"at most {high}{unit}"


def _outside(value: Any, low: Any, high: Any) -> bool:  # noqa: ANN401 - any ordered values
    return (low is not None and value < low) or (high is not None and value > high)


def _check_number(declaration: Number, value: NumberValue, field: str, shown: object) -> None:
    if declaration.precision is not None and _places(value.value) > declaration.precision:
        raise ValueRefused(
            field,
            shown,
            "has more decimal places than allowed",
            _whole_places(declaration.precision),
        )
    if _outside(value.value, declaration.min, declaration.max):
        unit = f" {declaration.unit}" if declaration.unit is not None else ""
        span = _range_text(declaration.min, declaration.max, unit)
        raise ValueRefused(field, shown, "is out of range", f"a number {span}")


def _check_duration(declaration: Duration, value: DurationValue, field: str, shown: object) -> None:
    low = None if declaration.min is None else _duration_seconds(declaration.min)
    high = None if declaration.max is None else _duration_seconds(declaration.max)
    if _outside(value.seconds, low, high):
        span = _range_text(declaration.min, declaration.max)
        raise ValueRefused(field, shown, "is out of range", f"a duration {span}")


def _bound_date(text: str, field: str, recording: Recording) -> date:
    days = _today_days(text)
    if days is None:
        found = _real_date(text)
        if found is None:  # checked when the declaration was read
            raise ValueError(f"not a date bound: {text!r}")
        return found
    try:
        return recording.today + timedelta(days=days)
    except OverflowError:
        raise DeclarationRefused(field, text, "is out of range", _TODAY_FORM) from None


def _bound_shown(text: str | None, field: str, recording: Recording) -> str | None:
    if text is None or _today_days(text) is None:
        return text
    return f"{text} ({_bound_date(text, field, recording).isoformat()})"


def _check_day(
    day: date,
    low: str | None,
    high: str | None,
    field: str,
    recording: Recording,
    shown: object,
    kind: str,
) -> None:
    low_date = None if low is None else _bound_date(low, f"{field}.min", recording)
    high_date = None if high is None else _bound_date(high, f"{field}.max", recording)
    if _outside(day, low_date, high_date):
        span = _range_text(
            _bound_shown(low, f"{field}.min", recording),
            _bound_shown(high, f"{field}.max", recording),
        )
        raise ValueRefused(field, shown, "is out of range", f"a {kind} {span}")


def _check_time(declaration: Time, value: TimeValue, field: str, shown: object) -> None:
    if declaration.zone is not None and value.zone != declaration.zone:
        raise ValueRefused(
            field, shown, f"is in {value.zone}", f"a time of day in {declaration.zone}"
        )
    low = None if declaration.min is None else _time_of(declaration.min)
    high = None if declaration.max is None else _time_of(declaration.max)
    if _outside(value.value, low, high):
        span = _range_text(declaration.min, declaration.max)
        raise ValueRefused(field, shown, "is out of range", f"a time of day {span}")


def _datetime_bound_instant(text: str, field: str, recording: Recording) -> datetime:
    parts = _datetime_parts(text)
    if parts is None:  # checked when the declaration was read
        raise ValueError(f"not a datetime bound: {text!r}")
    moment, has_offset = parts
    return moment if has_offset else _place(moment, text, field, recording, DeclarationRefused)


def _check_datetime(
    declaration: DateTime, value: DateTimeValue, field: str, recording: Recording, shown: object
) -> None:
    try:
        day = value.value.astimezone(recording.zone).date()
    except OverflowError:
        raise ValueRefused(field, shown, "is out of range", _DATETIME_FORM) from None
    for key, bound in (("min", declaration.min), ("max", declaration.max)):
        if bound is None:
            continue
        low, high = (bound, None) if key == "min" else (None, bound)
        if _today_days(bound) is not None:
            _check_day(day, low, high, field, recording, shown, "datetime on a date")
            continue
        instant = _datetime_bound_instant(bound, f"{field}.{key}", recording)
        low_at, high_at = (instant, None) if key == "min" else (None, instant)
        if _outside(value.value, low_at, high_at):
            span = _range_text(declaration.min, declaration.max)
            raise ValueRefused(field, shown, "is out of range", f"a datetime {span}")


def _check_choice(declaration: Choice, value: ChoiceValue, field: str, shown: object) -> None:
    if value.other is not None:
        if declaration.other is None:
            raise ValueRefused(
                field,
                shown,
                "is other text, and only the options are accepted",
                _choice_valid(declaration),
            )
        _check_not_blank(value.other, field, shown, "other text that isn't blank")
        return
    if not value.chosen:
        raise ValueRefused(field, shown, "chooses no option", "at least one option")
    for label in value.chosen:
        if label not in declaration.labels:
            raise ValueRefused(field, label, "isn't an option", _choice_valid(declaration))
    if len(set(value.chosen)) != len(value.chosen):
        raise ValueRefused(field, shown, "repeats an option", "each option at most once")
    if not declaration.several and len(value.chosen) > 1:
        raise ValueRefused(
            field, shown, "chooses more than one option", "only one option may be chosen"
        )


# Reading recorded values


def read_value(data: object, *, field: str) -> Value:
    """A recorded typed value (design D2), or ``ValueRefused`` naming where it breaks the
    schema."""
    if not isinstance(data, Mapping):
        raise ValueRefused(field, data, "isn't a typed value", "an object with a type")
    type_ = data.get("type", MISSING)
    if not isinstance(type_, str) or type_ not in TYPES:
        raise ValueRefused(f"{field}.type", type_, "isn't a type", _labels_text(TYPES))
    allowed = {"type", *_RECORDED_FIELDS[type_]}
    for key in data:
        if key not in allowed:
            raise ValueRefused(
                f"{field}.{key}",
                data[key],
                f"isn't a field a recorded {type_} has",
                _labels_text(sorted(allowed)),
            )
    return _VALUE_READERS[type_](data, field)


_RECORDED_FIELDS: dict[str, tuple[str, ...]] = {
    "text": ("value",),
    "number": ("value",),
    "duration": ("value",),
    "date": ("value",),
    "time": ("value", "zone"),
    "datetime": ("value",),
    "yes-no": ("value",),
    "choice": ("value", "other"),
}


def _recorded(data: Mapping[object, object], key: str, field: str) -> object:
    value = data.get(key, MISSING)
    if value is MISSING:
        raise ValueRefused(f"{field}.{key}", MISSING, "is required", f"a recorded {key}")
    return value


def _recorded_string(
    data: Mapping[object, object], key: str, field: str, pattern: re.Pattern[str], form: str
) -> str:
    value = _recorded(data, key, field)
    if not isinstance(value, str) or not pattern.search(value):
        raise ValueRefused(f"{field}.{key}", value, "isn't valid", form)
    return value


def _read_text_value(data: Mapping[object, object], field: str) -> Value:
    return TextValue(_recorded_string(data, "value", field, _NOT_BLANK, "text that isn't blank"))


def _read_number_value(data: Mapping[object, object], field: str) -> Value:
    value = _recorded(data, "value", field)
    number = _json_number(value)
    if number is None:
        raise ValueRefused(f"{field}.value", value, "isn't a number", "a JSON number")
    if not _exact(number):
        raise ValueRefused(f"{field}.value", value, "can't be recorded exactly", _EXACT_FORM)
    return NumberValue(number)


def _read_duration_value(data: Mapping[object, object], field: str) -> Value:
    value = _recorded(data, "value", field)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= _EXACT_MAX:
        raise ValueRefused(
            f"{field}.value", value, "isn't valid", f"whole seconds, from 0 to {_EXACT_MAX}"
        )
    return DurationValue(value)


def _read_date_value(data: Mapping[object, object], field: str) -> Value:
    text = _recorded_string(data, "value", field, _DATE, _DATE_FORM)
    found = _real_date(text)
    if found is None:
        raise ValueRefused(f"{field}.value", text, "isn't a date that exists", _DATE_FORM)
    return DateValue(found)


def _read_time_value(data: Mapping[object, object], field: str) -> Value:
    text = _recorded_string(data, "value", field, _RECORDED_TIME, "a time of day as HH:MM:SS")
    zone = _recorded(data, "zone", field)
    if not isinstance(zone, str) or len(zone) > _ZONE_MAX or not _ZONE.match(zone):
        raise ValueRefused(f"{field}.zone", zone, "isn't a zone name", _ZONE_FORM)
    return TimeValue(_time_of(text), zone)


def _read_datetime_value(data: Mapping[object, object], field: str) -> Value:
    form = "a datetime as YYYY-MM-DDTHH:MM:SS+HH:MM"
    text = _recorded_string(data, "value", field, _RECORDED_DATETIME, form)
    parts = _datetime_parts(text)
    if parts is None:
        raise ValueRefused(f"{field}.value", text, "isn't a datetime that exists", form)
    return DateTimeValue(parts[0])


def _read_yes_no_value(data: Mapping[object, object], field: str) -> Value:
    value = _recorded(data, "value", field)
    if value == "yes" or value == "no":
        return YesNoValue(value)
    raise ValueRefused(f"{field}.value", value, "is not yes or no", "yes, no")


def _read_choice_value(data: Mapping[object, object], field: str) -> Value:
    has_value, has_other = "value" in data, "other" in data
    if has_value == has_other:
        raise ValueRefused(
            field, dict(data), "must have exactly one of value and other", "value, or other"
        )
    if has_other:
        return ChoiceValue(other=_recorded_string(data, "other", field, _NOT_BLANK, "other text"))
    labels = data["value"]
    if isinstance(labels, str) or not isinstance(labels, Sequence) or not labels:
        raise ValueRefused(f"{field}.value", labels, "isn't valid", "a list of one or more labels")
    for i, label in enumerate(labels):
        if not isinstance(label, str) or not _LINE.match(label):
            raise ValueRefused(f"{field}.value[{i}]", label, "isn't a label", _LINE_FORM)
    if len(set(labels)) != len(labels):
        raise ValueRefused(f"{field}.value", list(labels), "repeats a label", "each label once")
    return ChoiceValue(chosen=tuple(labels))


_VALUE_READERS: dict[str, Callable[[Mapping[Any, Any], str], Value]] = {
    "text": _read_text_value,
    "number": _read_number_value,
    "duration": _read_duration_value,
    "date": _read_date_value,
    "time": _read_time_value,
    "datetime": _read_datetime_value,
    "yes-no": _read_yes_no_value,
    "choice": _read_choice_value,
}
