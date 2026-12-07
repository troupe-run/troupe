"""The value schema, protocol/schemas/value.schema.json, as validators for its two definitions
(spec: value-types, "The schema defines declarations and recorded values"), and Hypothesis
strategies for the declarations and given values the SDK's tests draw from."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import jsonschema
from hypothesis import strategies as st

from troupe_plugin_sdk.values import (
    Choice,
    Date,
    DateTime,
    Declaration,
    Duration,
    Number,
    Option,
    Recording,
    Text,
    Time,
    YesNo,
    Zone,
)

TESTS_ROOT = Path(__file__).resolve().parent

SCHEMA_PATH = TESTS_ROOT.parents[2] / "protocol" / "schemas" / "value.schema.json"

SYDNEY = ZoneInfo("Australia/Sydney")
LONDON = ZoneInfo("Europe/London")
NOW = datetime(2026, 12, 5, 10, 0, tzinfo=SYDNEY)
"""Saturday 5 December 2026, 10:00 in Sydney (UTC+11): the instant most tests record at."""

RECORDING = Recording(now=NOW, zone=SYDNEY)


@cache
def schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return loaded


def _validator(definition: str) -> jsonschema.Draft202012Validator:
    whole = schema()
    return jsonschema.Draft202012Validator({**whole, "$ref": f"#/$defs/{definition}"})


def declaration_validator() -> jsonschema.Draft202012Validator:
    return _validator("declaration")


def value_validator() -> jsonschema.Draft202012Validator:
    return _validator("value")


def output_validator() -> jsonschema.Draft202012Validator:
    return _validator("output")


# Strategies

labels = st.from_regex(r"\A[A-Za-z0-9][A-Za-z0-9 ,.'-]{0,18}[A-Za-z0-9]\Z|\A[A-Za-z0-9]\Z")
consequences = st.none() | labels
zones = st.sampled_from(["Australia/Sydney", "Europe/London", "UTC", "America/New_York"])
recordings = st.builds(
    lambda instant, zone: Recording(now=instant.astimezone(ZoneInfo(zone)), zone=ZoneInfo(zone)),
    st.datetimes(
        min_value=datetime(2000, 1, 1),
        max_value=datetime(2090, 1, 1),
        timezones=st.just(UTC),
    ),
    zones,
)


def duration_text(seconds: int) -> str:
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{n}{u}" for n, u in ((days, "d"), (hours, "h"), (minutes, "m"), (secs, "s")) if n]
    return "".join(parts) or "0s"


@st.composite
def numbers(draw: st.DrawFn) -> Number:
    precision = draw(st.none() | st.integers(0, 4))
    places = 4 if precision is None else precision
    bound = st.none() | st.decimals(
        min_value=-10_000, max_value=10_000, places=places, allow_nan=False
    ).map(lambda d: Decimal(repr(float(d))))
    low, high = draw(bound), draw(bound)
    if low is not None and high is not None and low > high:
        low, high = high, low
    if precision is not None:
        low = None if low is None or _over(low, precision) else low
        high = None if high is None or _over(high, precision) else high
    unit = draw(st.none() | st.sampled_from(["files", "%", "PRs"]))
    return Number(precision=precision, min=low, max=high, unit=unit)


def _over(number: Decimal, precision: int) -> bool:
    exponent = number.as_tuple().exponent
    return isinstance(exponent, int) and -exponent > precision


@st.composite
def durations(draw: st.DrawFn) -> Duration:
    low = draw(st.none() | st.integers(0, 10 * 86400))
    high = draw(st.none() | st.integers(0, 10 * 86400))
    if low is not None and high is not None and low > high:
        low, high = high, low
    return Duration(
        min=None if low is None else duration_text(low),
        max=None if high is None else duration_text(high),
    )


_today = st.integers(-30, 30).map(lambda n: "today" if n == 0 else f"today{n:+d}d")


@st.composite
def dates(draw: st.DrawFn) -> Date:
    kind = draw(st.sampled_from(["none", "dates", "today"]))
    if kind == "none":
        return Date()
    if kind == "today":
        low, high = sorted(draw(st.lists(st.integers(-30, 30), min_size=2, max_size=2)))
        return Date(min=_today_text(low), max=_today_text(high))
    first, second = sorted(draw(st.lists(st.dates(), min_size=2, max_size=2)))
    return Date(min=first.isoformat(), max=second.isoformat())


def _today_text(days: int) -> str:
    return "today" if days == 0 else f"today{days:+d}d"


@st.composite
def times(draw: st.DrawFn) -> Time:
    zone = draw(st.none() | zones)
    pair = sorted(draw(st.lists(st.times().map(lambda t: t.replace(microsecond=0)), min_size=2)))
    use = draw(st.booleans())
    return Time(
        zone=zone,
        min=pair[0].strftime("%H:%M:%S") if use else None,
        max=pair[-1].strftime("%H:%M") if use and pair[-1].second == 0 else None,
    )


@st.composite
def datetimes_declared(draw: st.DrawFn) -> DateTime:
    kind = draw(st.sampled_from(["none", "offset", "instants", "today", "min-today"]))
    if kind == "none":
        return DateTime()
    if kind == "offset":
        return DateTime(offset="required")
    if kind == "today":
        low, high = sorted(draw(st.lists(st.integers(-30, 30), min_size=2, max_size=2)))
        return DateTime(min=_today_text(low), max=_today_text(high))
    if kind == "min-today":
        return DateTime(min=draw(_today))
    first = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=draw(st.integers(0, 10**6)))
    second = first + timedelta(minutes=draw(st.integers(0, 10**6)))
    return DateTime(
        min=first.strftime("%Y-%m-%dT%H:%MZ"), max=second.strftime("%Y-%m-%dT%H:%M+00:00")
    )


@st.composite
def choices(draw: st.DrawFn) -> Choice:
    names = draw(st.lists(labels, min_size=2, max_size=5, unique_by=lambda label: label.casefold()))
    options = tuple(Option(label=name, consequence=draw(consequences)) for name in names)
    return Choice(
        options=options,
        several=draw(st.none() | st.booleans()),
        other=draw(st.none() | st.just("allowed")),
    )


declarations: st.SearchStrategy[Declaration] = st.one_of(
    st.just(Text()),
    numbers(),
    durations(),
    dates(),
    times(),
    datetimes_declared(),
    st.just(Zone()),
    st.builds(YesNo, yes=consequences, no=consequences),
    choices(),
)


def today_on(recording: Recording) -> date:
    return recording.now.astimezone(recording.zone).date()
