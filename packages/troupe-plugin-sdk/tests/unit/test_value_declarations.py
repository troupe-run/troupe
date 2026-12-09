"""Reading type declarations: the nine types, and every way a declaration is refused
(spec: value-types; value-types design D1, D3, D5, D9, D11, D12, D13)."""

import re
import zoneinfo
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given

from sdk_values import declaration_validator, declarations
from troupe_plugin_sdk import value_forms, value_lists, value_zones
from troupe_plugin_sdk import values as v
from troupe_plugin_sdk.values import (
    TYPES,
    Choice,
    Date,
    DateTime,
    Declaration,
    DeclarationRefused,
    Duration,
    Number,
    Option,
    Refused,
    Text,
    Time,
    ValueRefused,
    YesNo,
    Zone,
    read_declaration,
)


def _refused(data: object, field: str = "inputs.x") -> DeclarationRefused:
    with pytest.raises(DeclarationRefused) as caught:
        read_declaration(data, field=field)
    return caught.value


# Requirement: There are nine value types


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"type": "text"}, Text()),
        ({"type": "number"}, Number()),
        ({"type": "duration"}, Duration()),
        ({"type": "date"}, Date()),
        ({"type": "time"}, Time()),
        ({"type": "datetime"}, DateTime()),
        ({"type": "zone"}, Zone()),
        ({"type": "yes-no"}, YesNo()),
        (
            {"type": "choice", "options": [{"label": "Keep"}, {"label": "Discard"}]},
            Choice(options=(Option("Keep"), Option("Discard"))),
        ),
    ],
)
def test_each_of_the_nine_types_reads_as_its_declaration(
    data: dict[str, Any], expected: Declaration
) -> None:
    assert read_declaration(data, field="inputs.x") == expected


def test_the_sdk_names_exactly_the_nine_types_in_the_schemas_order() -> None:
    assert TYPES == (
        "text",
        "number",
        "duration",
        "date",
        "time",
        "datetime",
        "zone",
        "yes-no",
        "choice",
    )


def test_an_unknown_type_is_refused_naming_the_field_the_type_and_the_nine_types() -> None:
    refusal = _refused({"type": "boolean"}, field="inputs.ok")
    assert refusal.field == "inputs.ok.type"
    assert refusal.value == "boolean"
    assert refusal.valid == ", ".join(TYPES)


def test_a_declaration_with_no_type_is_refused_naming_type_as_required() -> None:
    refusal = _refused({"min": 1})
    assert refusal.field == "inputs.x.type"
    assert refusal.value is v.MISSING
    assert refusal.problem == "is required"


def test_a_declaration_that_isnt_an_object_is_refused() -> None:
    assert _refused("number").field == "inputs.x"


# Requirement: The schema defines declarations and recorded values


@given(declarations)
def test_every_declaration_the_sdk_writes_validates_and_reads_back_equal(
    declaration: Declaration,
) -> None:
    data = declaration.to_data()
    declaration_validator().validate(data)
    assert read_declaration(data, field="d") == declaration


@pytest.mark.parametrize(
    "data",
    [
        {"type": "text", "max": 5},
        {"type": "number", "zone": "UTC"},
        {"type": "yes-no", "other": "allowed"},
        {"type": "yes-no", "options": [{"label": "a"}, {"label": "b"}]},
        {"type": "choice", "options": [{"label": "a"}, {"label": "b"}], "min": 1},
        {"type": "choice", "options": [{"label": "a", "colour": "red"}, {"label": "b"}]},
    ],
)
def test_a_field_the_type_doesnt_take_is_refused_by_the_sdk_and_by_the_schema(
    data: dict[str, Any],
) -> None:
    refusal = _refused(data)
    assert "isn't a field" in refusal.problem
    assert not declaration_validator().is_valid(data)


@pytest.mark.parametrize(
    "data",
    [
        {"type": "number", "min": 10, "max": 2},
        {"type": "number", "precision": 0, "min": 0.5},
        {"type": "number", "precision": -1},
        {"type": "number", "precision": True},
        {"type": "number", "max": "10"},
        {"type": "number", "unit": " files"},
        {"type": "duration", "max": "ten minutes"},
        {"type": "duration", "min": "30m1h"},
        {"type": "date", "min": "2026-02-30"},
        {"type": "date", "max": "tomorrow"},
        {"type": "time", "min": "today"},
        {"type": "time", "max": "24:00"},
        {"type": "time", "zone": "../etc/passwd"},
        {"type": "datetime", "min": "2026-12-24 09:00"},
        {"type": "datetime", "offset": "optional"},
        {"type": "datetime", "offset": True},
        {"type": "yes-no", "consequences": {}},
        {"type": "yes-no", "consequences": {"maybe": "waits"}},
        {"type": "yes-no", "consequences": {"yes": ""}},
        {"type": "choice", "options": [{"label": "Keep"}]},
        {"type": "choice", "options": "Keep, Discard"},
        {"type": "choice", "options": [{"label": "Keep"}, {"label": "keep"}]},
        {"type": "choice", "options": [{"label": "Keep "}, {"label": "Drop"}]},
        {"type": "choice", "options": [{"label": "Keep"}, {"consequence": "x"}]},
        {"type": "choice", "options": [{"label": "a"}, {"label": "b"}], "several": "yes"},
        {"type": "choice", "options": [{"label": "a"}, {"label": "b"}], "other": True},
    ],
)
def test_a_malformed_declaration_is_refused_by_the_sdk_and_by_the_schema_where_it_can_tell(
    data: dict[str, Any],
) -> None:
    _refused(data)
    # The schema can't compare two bounds, count decimal places or know a calendar or the zone
    # database: those the SDK alone refuses.
    sdk_only = (
        {"type": "number", "min": 10, "max": 2},
        {"type": "number", "precision": 0, "min": 0.5},
        {"type": "date", "min": "2026-02-30"},
        {"type": "choice", "options": [{"label": "Keep"}, {"label": "keep"}]},
    )
    if data not in sdk_only:
        assert not declaration_validator().is_valid(data)


# Requirement: A malformed declaration is refused, never a fall-through


def test_number_bounds_the_wrong_way_round_name_min_max_and_both_values() -> None:
    refusal = _refused({"type": "number", "min": 10, "max": 2})
    assert refusal.field == "inputs.x.min"
    assert refusal.value == 10
    assert "inputs.x.max (2)" in refusal.problem


def test_a_duration_bound_in_words_is_refused_naming_max_and_the_duration_form() -> None:
    refusal = _refused({"type": "duration", "max": "ten minutes"})
    assert (refusal.field, refusal.value) == ("inputs.x.max", "ten minutes")
    assert "1h30m" in refusal.valid


@pytest.mark.parametrize(
    "data",
    [
        {"type": "duration", "max": "9" * 5000 + "s"},
        {"type": "duration", "min": "99999999999999999999d"},
        {"type": "date", "max": "today+" + "9" * 5000 + "d"},
        {"type": "datetime", "min": "today-1234567890d"},
    ],
)
def test_a_bound_with_a_part_over_nine_digits_is_refused_and_the_schema_agrees(
    data: dict[str, Any],
) -> None:
    refusal = _refused(data)
    assert refusal.field in {"inputs.x.min", "inputs.x.max"}
    assert "up to 9 digits" in refusal.valid
    assert not declaration_validator().is_valid(data)


@pytest.mark.parametrize("bound", [2**53, 1e300, 0.1 + 0.2 + 2**60])
def test_a_number_bound_a_json_number_cant_hold_exactly_is_refused(bound: float) -> None:
    refusal = _refused({"type": "number", "max": bound})
    assert (refusal.field, refusal.problem) == ("inputs.x.max", "can't be recorded exactly")


@pytest.mark.parametrize(
    "data",
    [
        {"type": "duration", "min": "2h", "max": "90m"},
        {"type": "date", "min": "2026-12-25", "max": "2026-12-24"},
        {"type": "date", "min": "today+3d", "max": "today"},
        {"type": "datetime", "min": "2026-12-24T10:00Z", "max": "2026-12-24T09:00Z"},
        {"type": "datetime", "min": "today+1d", "max": "today-1d"},
    ],
)
def test_bounds_of_one_kind_the_wrong_way_round_are_refused(data: dict[str, Any]) -> None:
    assert _refused(data).field == "inputs.x.min"


@pytest.mark.parametrize(
    "data",
    [
        {"type": "date", "min": "today", "max": "2026-12-24"},
        {"type": "datetime", "min": "2026-12-24T10:00", "max": "2026-12-24T09:00Z"},
        {"type": "datetime", "min": "today", "max": "2026-12-24T09:00Z"},
    ],
)
def test_bounds_of_different_kinds_are_left_to_be_compared_when_a_value_is_given(
    data: dict[str, Any],
) -> None:
    read_declaration(data, field="inputs.x")


def test_a_number_bound_finer_than_the_precision_names_min_and_a_whole_number() -> None:
    refusal = _refused({"type": "number", "precision": 0, "min": 0.5})
    assert refusal.field == "inputs.x.min"
    assert refusal.valid == "a whole number"


def test_number_bounds_are_read_exactly_from_their_shortest_repr() -> None:
    declared = read_declaration({"type": "number", "min": 0.1, "max": 7}, field="n")
    assert declared == Number(min=Decimal("0.1"), max=Decimal(7))


# Requirement: Every refusal names the field, the value and what's valid


def test_a_refusal_carries_its_parts_and_its_message_names_all_four() -> None:
    refusal = ValueRefused("answer", "12 files", "isn't a bare number", "a number such as 12")
    assert (refusal.field, refusal.value, refusal.problem, refusal.valid) == (
        "answer",
        "12 files",
        "isn't a bare number",
        "a number such as 12",
    )
    assert str(refusal) == "answer: '12 files' isn't a bare number; valid: a number such as 12"


def test_a_refusal_for_a_missing_field_leaves_the_value_out_of_its_message() -> None:
    assert str(DeclarationRefused("d.type", v.MISSING, "is required", "text")) == (
        "d.type: is required; valid: text"
    )


def test_a_declarations_refusal_and_a_values_refusal_are_different_kinds_of_one_refusal() -> None:
    assert issubclass(DeclarationRefused, Refused)
    assert issubclass(ValueRefused, Refused)
    assert not issubclass(DeclarationRefused, ValueRefused)
    assert not issubclass(ValueRefused, DeclarationRefused)


# Requirement: A time is a time of day in a zone (the declaration's zone)


def test_an_unknown_zone_is_refused_naming_zone_the_name_and_the_iana_form() -> None:
    refusal = _refused({"type": "time", "zone": "Mars/Olympus"})
    assert (refusal.field, refusal.value) == ("inputs.x.zone", "Mars/Olympus")
    assert refusal.problem == "isn't a known zone (names are case-sensitive)"
    assert "IANA" in refusal.valid


def test_a_zone_name_in_the_wrong_case_is_refused_on_every_platform() -> None:
    refusal = _refused({"type": "time", "zone": "europe/london"})
    assert refusal.problem == "isn't a known zone (names are case-sensitive)"


def test_a_zone_the_filesystem_cant_find_is_refused_as_unknown_as_on_linux(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def case_sensitive(key: str) -> zoneinfo.ZoneInfo:
        raise zoneinfo.ZoneInfoNotFoundError(key)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", case_sensitive)
    refusal = _refused({"type": "time", "zone": "europe/london"})
    assert refusal.problem == "isn't a known zone (names are case-sensitive)"


def test_a_zone_the_filesystem_loads_but_the_database_doesnt_list_is_refused_as_on_macos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(value_zones, "known_zones", lambda: frozenset({"Europe/London"}))
    refusal = _refused({"type": "time", "zone": "UTC"})
    assert refusal.problem == "isn't a known zone (names are case-sensitive)"


def test_a_known_zone_is_kept_by_its_name() -> None:
    declared = read_declaration({"type": "time", "zone": "Europe/London"}, field="t")
    assert declared == Time(zone="Europe/London")


def test_a_zone_that_cant_be_checked_for_want_of_a_database_says_so_and_names_tzdata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_database(key: str) -> zoneinfo.ZoneInfo:
        raise zoneinfo.ZoneInfoNotFoundError(key)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", no_database)
    monkeypatch.setattr(zoneinfo, "available_timezones", set)
    refusal = _refused({"type": "time", "zone": "Europe/London"})
    assert refusal.problem == "can't be checked: this machine has no zone database"
    assert "tzdata" in refusal.valid


# Requirement: A time's bounds are times in its zone


def test_a_time_window_past_midnight_is_refused_naming_a_datetime_window_as_the_fix() -> None:
    refusal = _refused({"type": "time", "min": "22:00", "max": "06:00"})
    assert refusal.field == "inputs.x.min"
    assert "past midnight" in refusal.problem
    assert "datetime window" in refusal.valid


# Requirement: Each side of a yes-no can have a consequence


def test_a_yes_no_with_consequences_on_both_sides_keeps_both() -> None:
    declared = read_declaration(
        {"type": "yes-no", "consequences": {"yes": "merges the PR", "no": "closes it"}},
        field="q",
    )
    assert declared == YesNo(yes="merges the PR", no="closes it")


def test_free_text_on_a_yes_no_is_refused_naming_other() -> None:
    refusal = _refused({"type": "yes-no", "other": "allowed"})
    assert refusal.field == "inputs.x.other"
    assert refusal.problem == "isn't a field yes-no takes"


# Requirement: A choice has two or more labelled options


def test_a_choice_with_one_option_is_refused_naming_options_and_two_or_more() -> None:
    refusal = _refused({"type": "choice", "options": [{"label": "Keep"}]})
    assert refusal.field == "inputs.x.options"
    assert refusal.problem == "needs two or more options"


def test_labels_that_differ_only_in_case_are_refused_naming_both() -> None:
    refusal = _refused({"type": "choice", "options": [{"label": "Keep"}, {"label": "keep"}]})
    assert refusal.field == "inputs.x.options[1].label"
    assert refusal.value == "keep"
    assert "'Keep'" in refusal.problem


@pytest.mark.parametrize(
    "data",
    [
        {"type": "date", "min": "today\n"},
        {"type": "date", "max": "2026-12-24\n"},
        {"type": "datetime", "min": "today+1d\n"},
        {"type": "duration", "max": "2h\n"},
        {"type": "time", "min": "09:00\n"},
        {"type": "time", "zone": "UTC\n"},
        {"type": "number", "unit": "files\n"},
        {"type": "choice", "options": [{"label": "Keep\n"}, {"label": "Drop"}]},
    ],
)
def test_a_declaration_with_a_trailing_newline_in_a_field_is_refused(data: dict[str, Any]) -> None:
    _refused(data)


def test_no_pattern_in_the_value_modules_ends_in_a_dollar_which_python_lets_a_newline_past() -> (
    None
):
    for module in (v, value_forms, value_lists, value_zones):
        patterns = [value for value in vars(module).values() if isinstance(value, re.Pattern)]
        assert [p.pattern for p in patterns if p.pattern.endswith("$")] == [], module.__name__
    assert [value for value in vars(value_forms).values() if isinstance(value, re.Pattern)]


# Requirement: A zone is an IANA zone name


def test_a_field_a_zone_doesnt_take_is_refused_naming_it() -> None:
    refusal = _refused({"type": "zone", "min": "UTC"})
    assert refusal.field == "inputs.x.min"
    assert refusal.problem == "isn't a field zone takes"
    assert refusal.valid == "none"
    assert not declaration_validator().is_valid({"type": "zone", "min": "UTC"})
