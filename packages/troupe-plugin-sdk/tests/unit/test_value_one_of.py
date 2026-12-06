"""A place that takes one of several types: reading the list, and parsing a value as the one type
whose form it's written in (spec: tools, "An input of several types takes a value of any of them";
wait-until design D1)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sdk_values import RECORDING
from troupe_plugin_sdk.value_lists import ONE_OF_TYPES, parse_one_of, read_one_of
from troupe_plugin_sdk.values import (
    Date,
    DateTime,
    DateTimeValue,
    Declaration,
    DeclarationRefused,
    Duration,
    Number,
    Time,
    TimeValue,
    ValueRefused,
    YesNo,
    parse,
)

UNTIL = (Time(), DateTime())


def _parse(given: object, declarations: tuple[Any, ...] = UNTIL) -> object:
    return parse_one_of(declarations, given, field="with.until", recording=RECORDING)  # type: ignore[arg-type]


def _refused(given: object, declarations: tuple[Any, ...] = UNTIL) -> ValueRefused:
    with pytest.raises(ValueRefused) as caught:
        _parse(given, declarations)
    return caught.value


# Reading


def test_one_declaration_reads_as_itself() -> None:
    assert read_one_of({"type": "time"}, field="value") == (Time(),)


def test_a_list_reads_as_each_of_its_types_in_order() -> None:
    assert read_one_of([{"type": "time"}, {"type": "datetime"}], field="value") == UNTIL


def test_a_list_of_one_type_is_refused() -> None:
    with pytest.raises(DeclarationRefused) as caught:
        read_one_of([{"type": "time"}], field="value")
    assert caught.value.problem == "lists fewer than two types"


@pytest.mark.parametrize("type_", ["text", "zone"])
def test_a_type_whose_form_overlaps_others_cant_be_listed(type_: str) -> None:
    with pytest.raises(DeclarationRefused) as caught:
        read_one_of([{"type": "time"}, {"type": type_}], field="value")
    assert caught.value.field == "value[1].type"
    assert caught.value.valid == ", ".join(ONE_OF_TYPES)


def test_a_choice_cant_be_listed() -> None:
    choice = {"type": "choice", "options": [{"label": "09:00"}, {"label": "later"}]}
    with pytest.raises(DeclarationRefused) as caught:
        read_one_of([{"type": "time"}, choice], field="value")
    assert caught.value.field == "value[1].type"


def test_a_type_listed_twice_is_refused() -> None:
    with pytest.raises(DeclarationRefused) as caught:
        read_one_of([{"type": "time"}, {"type": "time", "zone": "UTC"}], field="value")
    assert (caught.value.field, caught.value.problem) == ("value[1].type", "is listed twice")


def test_a_malformed_declaration_in_a_list_is_refused_naming_its_place() -> None:
    with pytest.raises(DeclarationRefused) as caught:
        read_one_of([{"type": "time"}, {"type": "datetime", "zone": "UTC"}], field="value")
    assert caught.value.field == "value[1].zone"


# Parsing


def test_a_time_of_day_is_parsed_as_a_time() -> None:
    assert isinstance(_parse("09:00"), TimeValue)


def test_a_timestamp_is_parsed_as_a_datetime() -> None:
    assert isinstance(_parse("2026-12-12T09:00+11:00"), DateTimeValue)


def test_a_value_in_neither_form_is_refused_naming_both_forms() -> None:
    refusal = _refused("9am")
    assert (refusal.field, refusal.value) == ("with.until", "9am")
    assert refusal.problem == "isn't in any of the forms it takes"
    assert "a time of day in the form HH:MM" in refusal.valid
    assert ", or a datetime in the form YYYY-MM-DDTHH:MM" in refusal.valid


def test_a_value_in_one_types_form_keeps_that_types_refusal() -> None:
    refusal = _refused("2026-02-30T09:00")
    assert refusal.problem == "isn't a datetime"


def test_a_value_in_one_types_form_is_checked_against_its_bounds() -> None:
    refusal = _refused("08:00", (Time(min="09:00"), DateTime()))
    assert refusal.problem == "is out of range"


def test_a_json_number_fits_a_number_in_the_list() -> None:
    assert _parse(12, (Number(), Duration())) == parse(Number(), 12, field="v", recording=RECORDING)


def test_a_json_number_fits_nothing_else() -> None:
    assert _refused(12).problem == "isn't in any of the forms it takes"


def test_one_declaration_parses_as_parse_does() -> None:
    assert _refused("9am", (Time(),)).problem == "isn't a time of day"


_PARTS: st.SearchStrategy[Declaration] = st.sampled_from(
    [Number(), Duration(), Date(), Time(), DateTime(), YesNo()]
)


_WRITTEN = st.one_of(
    st.text(max_size=30),
    st.from_regex(r"-?[0-9]{1,6}(\.[0-9]{1,3})?", fullmatch=True),
    st.from_regex(r"([0-9]{1,3}d)?([0-9]{1,3}h)?([0-9]{1,3}m)?([0-9]{1,3}s)?", fullmatch=True),
    st.dates().map(lambda d: d.isoformat()),
    st.from_regex(r"([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?", fullmatch=True),
    st.datetimes().map(lambda d: d.strftime("%Y-%m-%dT%H:%M")),
    st.sampled_from(["yes", "no", "UTC", "Europe/London"]),
)


@given(st.lists(_PARTS, min_size=2, unique_by=lambda d: d.TYPE), _WRITTEN)
def test_at_most_one_listed_type_takes_any_text(declarations: list[Any], text: str) -> None:
    taken = []
    for declaration in declarations:
        try:
            parse(declaration, text, field="v", recording=RECORDING)
        except ValueRefused:
            continue
        taken.append(declaration.TYPE)
    assert len(taken) <= 1
