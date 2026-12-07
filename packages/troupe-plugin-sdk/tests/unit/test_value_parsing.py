"""Parsing values as they're given, and checking typed values against a declaration
(spec: value-types; value-types design D3, D4, D6, D7, D8, D10, D12)."""

import re
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from importlib import resources
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from sdk_values import RECORDING, SYDNEY, declarations, duration_text, recordings, today_on
from troupe_plugin_sdk.values import (
    Choice,
    ChoiceValue,
    Date,
    DateTime,
    DateTimeValue,
    DateValue,
    Declaration,
    Duration,
    DurationValue,
    Given,
    Number,
    NumberValue,
    Option,
    Other,
    PlaceError,
    Recording,
    Text,
    TextValue,
    Time,
    TimeValue,
    ValueRefused,
    YesNo,
    YesNoValue,
    Zone,
    ZoneValue,
    check,
    has_offset,
    parse,
    place,
    read_declaration,
)


def _parse(declaration: Declaration, value: Given, recording: Recording = RECORDING) -> object:
    return parse(declaration, value, field="answer", recording=recording)


def _refused(
    declaration: Declaration, value: Given, recording: Recording = RECORDING
) -> ValueRefused:
    with pytest.raises(ValueRefused) as caught:
        parse(declaration, value, field="answer", recording=recording)
    assert caught.value.field == "answer"
    return caught.value


def _choice(*labels: str, several: bool | None = None, other: bool = False) -> Choice:
    return Choice(
        options=tuple(Option(label) for label in labels),
        several=several,
        other="allowed" if other else None,
    )


# Requirement: A text value is any non-empty string


def test_text_is_recorded_exactly_as_given() -> None:
    assert _parse(Text(), "  Keep the v1 flag\n") == TextValue("  Keep the v1 flag\n")


@pytest.mark.parametrize("blank", ["", "   ", "\n\t"])
def test_empty_or_blank_text_is_refused_as_blank(blank: str) -> None:
    assert _refused(Text(), blank).problem == "is blank"


def test_text_given_as_a_number_is_refused() -> None:
    assert _refused(Text(), 12).value == 12


# Requirement: A number is a bare decimal


@pytest.mark.parametrize(
    ("given_value", "expected"),
    [("12.5", Decimal("12.5")), ("-3", Decimal(-3)), ("0", Decimal(0)), (12, Decimal(12))],
)
def test_a_bare_decimal_or_a_json_number_parses_to_that_number(
    given_value: Given, expected: Decimal
) -> None:
    assert _parse(Number(), given_value) == NumberValue(expected)


def test_a_json_float_is_read_through_its_shortest_repr() -> None:
    assert _parse(Number(precision=1), 0.1) == NumberValue(Decimal("0.1"))


def test_a_number_with_a_unit_attached_names_the_bare_form_and_says_the_unit_is_a_label() -> None:
    refusal = _refused(Number(unit="files"), "12 files")
    assert (refusal.value, refusal.problem) == ("12 files", "isn't a bare number")
    assert "the unit, files, is only a label" in refusal.valid


@pytest.mark.parametrize("bad", ["+5", "1e3", "1,000", ".5", "5.", "NaN", "inf", " 12", "١٢"])
def test_a_number_outside_the_bare_form_is_refused(bad: str) -> None:
    assert _refused(Number(), bad).problem == "isn't a bare number"


@pytest.mark.parametrize("bad", [True, False, float("nan"), float("inf")])
def test_a_boolean_or_a_number_that_isnt_finite_is_not_a_number(bad: Any) -> None:  # noqa: ANN401
    assert _refused(Number(), bad).problem == "isn't a number"


@given(st.text())
def test_any_string_outside_the_bare_number_form_is_refused(text: str) -> None:
    assume(not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", text, flags=re.ASCII))
    with pytest.raises(ValueRefused):
        _parse(Number(), text)


# Requirement: A number's precision, bounds and unit


def test_too_many_decimal_places_are_refused_never_rounded() -> None:
    refusal = _refused(Number(precision=0), "2.5")
    assert refusal.valid == "a whole number"


def test_precision_counts_the_places_as_written() -> None:
    assert _refused(Number(precision=1), "2.50").valid == "at most 1 decimal place(s)"
    assert _parse(Number(precision=2), "2.50") == NumberValue(Decimal("2.5"))


@pytest.mark.parametrize(
    "given_value",
    ["9007199254740992", "0.12345678901234567", 2**53, "1" + "0" * 400, 1e300],
)
def test_a_number_a_json_number_cant_hold_exactly_is_refused_not_rounded(
    given_value: Given,
) -> None:
    refusal = _refused(Number(), given_value)
    assert refusal.problem == "can't be recorded exactly"
    assert "9007199254740991" in refusal.valid


@pytest.mark.parametrize("given_value", ["9007199254740991", "-9007199254740991", "0.1", 0.1])
def test_a_number_a_json_number_holds_exactly_is_accepted(given_value: Given) -> None:
    assert _parse(Number(), given_value) == NumberValue(Decimal(str(given_value)))


def test_a_number_above_the_maximum_names_the_range() -> None:
    refusal = _refused(Number(max=Decimal(10)), "12")
    assert refusal.problem == "is out of range"
    assert refusal.valid == "a number at most 10"


def test_a_range_names_both_bounds_with_the_unit() -> None:
    refusal = _refused(Number(min=Decimal(1), max=Decimal(10), unit="files"), "0")
    assert refusal.valid == "a number from 1 files to 10 files"


# Requirement: A duration is written in units that combine


def test_ninety_minutes_and_one_hour_thirty_are_both_5400_seconds_and_equal() -> None:
    assert _parse(Duration(), "90m") == _parse(Duration(), "1h30m") == DurationValue(5400)


@pytest.mark.parametrize(
    ("text", "seconds"), [("90s", 90), ("10m", 600), ("2d", 172800), ("0s", 0), ("1d1h1m1s", 90061)]
)
def test_each_unit_counts_its_seconds(text: str, seconds: int) -> None:
    assert _parse(Duration(), text) == DurationValue(seconds)


@pytest.mark.parametrize("bad", ["10 minutes", "30m1h", "1h1h", "", "10", "1.5h", "1w", "-5m"])
def test_a_duration_outside_the_form_is_refused_naming_the_form(bad: str) -> None:
    refusal = _refused(Duration(), bad)
    assert refusal.value == bad
    assert "1h30m" in refusal.valid


@given(st.integers(0, 10**7))
def test_any_duration_written_in_the_form_parses_to_its_seconds(seconds: int) -> None:
    assert _parse(Duration(), duration_text(seconds)) == DurationValue(seconds)


@given(st.integers(0, 10**4))
def test_minutes_alone_equal_the_hours_and_minutes_spelling_of_the_same_length(
    minutes: int,
) -> None:
    hours, rest = divmod(minutes, 60)
    spelled = f"{hours}h{rest}m" if hours else f"{rest}m"
    assert _parse(Duration(), f"{minutes}m") == _parse(Duration(), spelled)


@pytest.mark.parametrize("bad", ["9" * 5000 + "s", "1234567890s", "99999999999999999999d"])
def test_a_duration_part_over_nine_digits_is_refused_naming_the_form(bad: str) -> None:
    refusal = _refused(Duration(), bad)
    assert refusal.value == bad
    assert "up to 9 digits" in refusal.valid


def test_the_longest_duration_in_the_form_parses_exactly() -> None:
    text = "999999999d999999999h999999999m999999999s"
    seconds = 999999999 * (86400 + 3600 + 60 + 1)
    assert _parse(Duration(), text) == DurationValue(seconds)


# Requirement: A duration's bounds are durations


def test_a_duration_under_the_minimum_names_the_minimum_as_written() -> None:
    refusal = _refused(Duration(min="1m"), "30s")
    assert refusal.valid == "a duration at least 1m"


# Requirement: A date is a calendar date with no zone


def test_a_date_parses_to_that_day() -> None:
    assert _parse(Date(), "2026-12-24") == DateValue(date(2026, 12, 24))


def test_a_date_that_doesnt_exist_is_refused_naming_it() -> None:
    refusal = _refused(Date(), "2026-02-30")
    assert (refusal.value, refusal.problem) == ("2026-02-30", "isn't a date that exists")


@pytest.mark.parametrize("bad", ["24/12/2026", "2026-12-24T00:00", "20261224", "today"])
def test_a_date_in_another_form_is_refused_naming_yyyy_mm_dd(bad: str) -> None:
    assert "YYYY-MM-DD" in _refused(Date(), bad).valid


# Requirement: Today-relative bounds are worked out when the value is given


def test_a_date_before_today_is_refused_naming_today_and_the_date_it_means() -> None:
    refusal = _refused(Date(min="today"), "2026-12-04")
    assert refusal.valid == "a date at least today (2026-12-05)"


def test_a_date_within_a_week_of_today_is_accepted() -> None:
    assert _parse(Date(max="today+7d"), "2026-12-12") == DateValue(date(2026, 12, 12))


def test_today_is_worked_out_in_the_recording_zone_not_utc() -> None:
    # 23:30 UTC on 4 December is already 5 December in Sydney.
    late = Recording(now=datetime(2026, 12, 4, 23, 30, tzinfo=UTC), zone=SYDNEY)
    assert _parse(Date(min="today"), "2026-12-05", late) == DateValue(date(2026, 12, 5))
    with pytest.raises(ValueRefused):
        _parse(Date(min="today"), "2026-12-04", late)


def test_the_same_bound_gives_a_different_answer_on_a_different_day() -> None:
    later = Recording(now=RECORDING.now + timedelta(days=10), zone=SYDNEY)
    declared = Date(max="today+7d")
    with pytest.raises(ValueRefused):
        _parse(declared, "2026-12-22", RECORDING)
    assert _parse(declared, "2026-12-22", later) == DateValue(date(2026, 12, 22))


@given(recordings, st.integers(-400, 400))
def test_a_today_offset_bound_admits_exactly_the_days_up_to_it(
    recording: Recording, days: int
) -> None:
    bound = today_on(recording) + timedelta(days=days)
    declared = read_declaration({"type": "date", "max": f"today{days:+d}d"}, field="d")
    assert _parse(declared, bound.isoformat(), recording) == DateValue(bound)
    with pytest.raises(ValueRefused):
        _parse(declared, (bound + timedelta(days=1)).isoformat(), recording)


# Requirement: A time is a time of day in a zone


def test_a_time_takes_the_recording_machines_zone() -> None:
    assert _parse(Time(), "12:00") == TimeValue(time(12, 0), "Australia/Sydney")


def test_a_time_takes_the_declarations_zone_when_it_names_one() -> None:
    assert _parse(Time(zone="Europe/London"), "09:00") == TimeValue(time(9, 0), "Europe/London")


def test_a_time_with_seconds_keeps_them() -> None:
    assert _parse(Time(), "12:00:30") == TimeValue(time(12, 0, 30), "Australia/Sydney")


@pytest.mark.parametrize("bad", ["25:00", "9am", "9:00", "12:60", "12:00:00.5", "12:00Z"])
def test_a_value_that_isnt_a_time_of_day_is_refused_naming_the_form(bad: str) -> None:
    assert "HH:MM or HH:MM:SS" in _refused(Time(), bad).valid


# Requirement: A time's bounds are times in its zone


def test_a_time_outside_working_hours_names_the_window() -> None:
    refusal = _refused(Time(min="09:00", max="17:00"), "18:30")
    assert refusal.valid == "a time of day from 09:00 to 17:00"


def test_a_recorded_time_in_another_zone_than_the_declared_one_is_refused() -> None:
    with pytest.raises(ValueRefused) as caught:
        check(
            Time(zone="Europe/London"),
            TimeValue(time(9), "Australia/Sydney"),
            field="answer",
            recording=RECORDING,
        )
    assert caught.value.valid == "a time of day in Europe/London"


# Requirement: A datetime is an instant


def test_a_datetime_with_an_offset_is_that_instant() -> None:
    parsed = _parse(DateTime(), "2026-12-24T09:00+11:00")
    assert parsed == DateTimeValue(datetime(2026, 12, 23, 22, 0, tzinfo=UTC))
    assert isinstance(parsed, DateTimeValue)
    assert parsed.to_data()["value"] == "2026-12-24T09:00:00+11:00"


def test_a_datetime_in_utc_is_recorded_at_offset_zero() -> None:
    parsed = _parse(DateTime(), "2026-12-24T09:00:15Z")
    assert isinstance(parsed, DateTimeValue)
    assert parsed.to_data()["value"] == "2026-12-24T09:00:15+00:00"


def test_a_datetime_without_an_offset_takes_the_recording_zones_offset() -> None:
    parsed = _parse(DateTime(), "2026-12-24T09:00")
    assert isinstance(parsed, DateTimeValue)
    assert parsed.to_data()["value"] == "2026-12-24T09:00:00+11:00"


def test_a_datetime_in_winter_without_an_offset_takes_the_winter_offset() -> None:
    parsed = _parse(DateTime(), "2026-07-01T09:00")
    assert isinstance(parsed, DateTimeValue)
    assert parsed.to_data()["value"] == "2026-07-01T09:00:00+10:00"


@pytest.mark.parametrize(
    "bad",
    ["2026-12-24 09:00", "2026-12-24", "2026-12-24T09", "2026-02-30T09:00", "2026-12-24t09:00"],
)
def test_a_value_that_isnt_a_datetime_is_refused_naming_the_form(bad: str) -> None:
    assert "YYYY-MM-DDTHH:MM" in _refused(DateTime(), bad).valid


# Requirement: A datetime declaration can require an offset


def test_a_datetime_with_an_offset_where_one_is_required_is_that_instant() -> None:
    parsed = _parse(DateTime(offset="required"), "2026-12-08T09:00+11:00")
    assert parsed == DateTimeValue(datetime(2026, 12, 7, 22, 0, tzinfo=UTC))


def test_a_datetime_without_an_offset_where_one_is_required_names_the_same_time_with_one() -> None:
    refusal = _refused(DateTime(offset="required"), "2026-12-08T09:00")
    assert refusal.problem == "has no offset"
    assert "2026-12-08T09:00+11:00" in refusal.valid


@pytest.mark.parametrize("bad", ["09:00", "2026-12-08", "soon"])
def test_a_value_that_isnt_a_datetime_where_an_offset_is_required_names_the_offset_form(
    bad: str,
) -> None:
    refusal = _refused(DateTime(offset="required"), bad)
    assert refusal.valid.startswith("a datetime with an offset")


# Requirement: A local datetime in a clock change is resolved as RFC 5545 does


def test_a_time_the_clocks_skipped_moves_forward_by_the_gap() -> None:
    parsed = _parse(DateTime(), "2026-10-04T02:30")
    assert isinstance(parsed, DateTimeValue)
    assert parsed.to_data()["value"] == "2026-10-04T03:30:00+11:00"


def test_a_time_that_happens_twice_is_its_first_occurrence() -> None:
    parsed = _parse(DateTime(), "2026-04-05T02:30")
    assert isinstance(parsed, DateTimeValue)
    assert parsed.to_data()["value"] == "2026-04-05T02:30:00+11:00"


def test_place_moves_a_skipped_local_time_forward_by_the_gap() -> None:
    placed = place(datetime(2026, 10, 4, 2, 30), SYDNEY)
    assert placed.isoformat() == "2026-10-04T03:30:00+11:00"


def test_place_takes_a_repeated_local_times_first_occurrence() -> None:
    placed = place(datetime(2026, 4, 5, 2, 30), SYDNEY)
    assert placed.isoformat() == "2026-04-05T02:30:00+11:00"


def test_place_refuses_a_time_past_the_calendars_end_as_out_of_range() -> None:
    with pytest.raises(PlaceError) as raised:
        place(datetime(9999, 12, 31, 23, 0), ZoneInfo("Pacific/Pago_Pago"))
    assert raised.value.out_of_range


def test_place_refuses_an_offset_that_isnt_whole_minutes() -> None:
    # Monrovia kept -00:44:30 until 1972.
    with pytest.raises(PlaceError) as raised:
        place(datetime(1920, 6, 1, 12, 0), ZoneInfo("Africa/Monrovia"))
    assert not raised.value.out_of_range
    assert "whole minutes" in str(raised.value)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-12T09:00Z", True),
        ("2026-12-12T09:00:30+11:00", True),
        ("2026-12-12T09:00-05:00", True),
        ("2026-12-12T09:00", False),
        ("09:00", False),
        ("not a datetime +11:00", False),
    ],
)
def test_has_offset_is_true_only_for_a_datetime_that_writes_its_offset(
    text: str, expected: bool
) -> None:
    assert has_offset(text) is expected


def test_london_resolves_its_own_clock_changes_the_same_way() -> None:
    london = Recording(now=RECORDING.now, zone=ZoneInfo("Europe/London"))
    skipped = _parse(DateTime(), "2026-03-29T01:30", london)
    repeated = _parse(DateTime(), "2026-10-25T01:30", london)
    assert isinstance(skipped, DateTimeValue)
    assert isinstance(repeated, DateTimeValue)
    assert skipped.to_data()["value"] == "2026-03-29T02:30:00+01:00"
    assert repeated.to_data()["value"] == "2026-10-25T01:30:00+01:00"


def test_a_local_datetime_at_an_offset_that_isnt_whole_minutes_asks_for_an_offset() -> None:
    # Sydney kept local mean time, UTC+10:04:52, until 1895.
    refusal = _refused(DateTime(), "1890-01-01T12:00")
    assert "isn't whole minutes" in refusal.problem
    assert "offset" in refusal.valid


# Requirement: A datetime's bounds


def test_a_datetime_before_the_minimum_instant_names_the_minimum() -> None:
    refusal = _refused(DateTime(min="2026-12-24T09:00+11:00"), "2026-12-24T08:00+11:00")
    assert refusal.valid == "a datetime at least 2026-12-24T09:00+11:00"


def test_a_minimum_instant_written_in_another_offset_compares_as_an_instant() -> None:
    declared = DateTime(min="2026-12-23T22:00Z")
    assert _parse(declared, "2026-12-24T09:00+11:00") == _parse(DateTime(), "2026-12-23T22:00Z")
    with pytest.raises(ValueRefused):
        _parse(declared, "2026-12-24T08:59+11:00")


def test_a_bound_without_an_offset_takes_the_recording_zone() -> None:
    declared = DateTime(max="2026-12-24T09:00")
    with pytest.raises(ValueRefused):
        _parse(declared, "2026-12-23T22:01Z")
    _parse(declared, "2026-12-23T22:00Z")


def test_late_on_the_last_allowed_day_is_within_a_today_offset_maximum() -> None:
    assert _parse(DateTime(max="today+7d"), "2026-12-12T23:00") == _parse(
        DateTime(), "2026-12-12T23:00+11:00"
    )
    with pytest.raises(ValueRefused):
        _parse(DateTime(max="today+7d"), "2026-12-13T00:00")


def test_a_today_minimum_on_a_datetime_admits_all_of_today() -> None:
    _parse(DateTime(min="today"), "2026-12-05T00:00")
    refusal = _refused(DateTime(min="today"), "2026-12-04T23:59")
    assert "today (2026-12-05)" in refusal.valid


# Requirement: A zone is an IANA zone name


def test_a_zone_is_parsed_as_its_name() -> None:
    assert _parse(Zone(), "Europe/London") == ZoneValue("Europe/London")


def test_an_unknown_zone_is_refused_naming_the_field_and_the_zone_form() -> None:
    refusal = _refused(Zone(), "Mars/Olympus")
    assert (refusal.field, refusal.value) == ("answer", "Mars/Olympus")
    assert refusal.valid == "an IANA zone name, such as Europe/London or UTC"


def test_a_zone_in_the_wrong_case_is_refused_as_unknown_on_any_platform() -> None:
    refusal = _refused(Zone(), "europe/london")
    assert "case-sensitive" in refusal.problem


@pytest.mark.parametrize("given", [12, "Europe/../London", ""])
def test_what_isnt_a_zone_name_is_refused(given: Given) -> None:
    assert _refused(Zone(), given).valid == "an IANA zone name, such as Europe/London or UTC"


def test_a_recorded_zone_the_database_doesnt_know_fails_its_check() -> None:
    with pytest.raises(ValueRefused):
        check(Zone(), ZoneValue("Mars/Olympus"), field="x", recording=RECORDING)
    check(Zone(), ZoneValue("UTC"), field="x", recording=RECORDING)


# Requirement: A yes-no value is yes or no only


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_yes_and_no_are_the_answers(answer: str) -> None:
    assert _parse(YesNo(), answer) == YesNoValue(answer)  # type: ignore[arg-type]


@pytest.mark.parametrize("alias", ["y", "n", "true", "1", "Yes", "NO", " yes", True, 1])
def test_an_alias_is_refused_as_not_yes_or_no(alias: Given) -> None:
    refusal = _refused(YesNo(), alias)
    assert (refusal.problem, refusal.valid) == ("is not yes or no", "yes, no")


# Requirement: A choice value is one of its options' labels


def test_an_option_is_chosen_by_its_label() -> None:
    assert _parse(_choice("Keep", "Discard"), "Keep") == ChoiceValue(chosen=("Keep",))


def test_a_value_that_isnt_a_label_is_refused_naming_every_label() -> None:
    refusal = _refused(_choice("keep", "drop"), "maybe")
    assert (refusal.value, refusal.problem, refusal.valid) == (
        "maybe",
        "isn't an option",
        "keep, drop",
    )


def test_labels_are_matched_exactly_not_ignoring_case() -> None:
    assert _refused(_choice("Keep", "Discard"), "keep").problem == "isn't an option"


def test_two_labels_for_a_single_choice_are_refused_naming_that_only_one_may_be_chosen() -> None:
    refusal = _refused(_choice("Keep", "Discard"), ["Keep", "Discard"])
    assert refusal.valid == "only one option may be chosen"


# Requirement: Several options can be chosen when the choice says so


def test_several_options_are_recorded_in_the_declarations_order() -> None:
    assert _parse(_choice("A", "B", "C", several=True), ["C", "A"]) == ChoiceValue(
        chosen=("A", "C")
    )


def test_no_option_for_a_several_choice_is_refused_naming_at_least_one() -> None:
    assert _refused(_choice("A", "B", several=True), []).valid == "at least one option"


def test_a_repeated_label_is_refused() -> None:
    assert _refused(_choice("A", "B", several=True), ["A", "A"]).problem == "repeats an option"


# Requirement: Free text instead of an option needs other allowed


def test_other_text_is_recorded_as_other_not_as_a_label() -> None:
    assert _parse(_choice("Keep", "Drop", other=True), Other("Keep both")) == ChoiceValue(
        other="Keep both"
    )


def test_other_text_without_other_allowed_is_refused_naming_the_labels() -> None:
    refusal = _refused(_choice("Keep", "Drop"), Other("Keep both"))
    assert refusal.problem == "is other text, and only the options are accepted"
    assert refusal.valid == "Keep, Drop"


def test_a_string_that_isnt_a_label_is_refused_even_when_other_is_allowed() -> None:
    refusal = _refused(_choice("Keep", "Drop", other=True), "Keep both")
    assert refusal.valid == "Keep, Drop, or other text"


def test_blank_other_text_is_refused() -> None:
    assert _refused(_choice("Keep", "Drop", other=True), Other(" ")).problem == "is blank"


# Requirement: A recorded value is checked against its declaration


def test_a_duration_recommendation_that_fits_passes_the_check() -> None:
    check(Duration(max="2h"), DurationValue(5400), field="recommendation", recording=RECORDING)


def test_a_recommendation_over_the_maximum_is_refused_shown_as_a_duration() -> None:
    with pytest.raises(ValueRefused) as caught:
        check(Duration(max="1h"), DurationValue(5400), field="rec", recording=RECORDING)
    assert caught.value.value == "1h30m"


def test_a_value_of_another_type_is_refused_naming_both_types() -> None:
    with pytest.raises(ValueRefused) as caught:
        check(DateTime(), DateValue(date(2026, 12, 24)), field="rec", recording=RECORDING)
    assert (caught.value.problem, caught.value.valid) == ("is a date value", "a datetime value")


def test_a_checked_choice_naming_a_label_the_declaration_lacks_is_refused() -> None:
    with pytest.raises(ValueRefused):
        check(_choice("A", "B"), ChoiceValue(chosen=("C",)), field="rec", recording=RECORDING)


def test_a_checked_choice_of_two_for_a_single_choice_is_refused() -> None:
    with pytest.raises(ValueRefused):
        check(_choice("A", "B"), ChoiceValue(chosen=("A", "B")), field="rec", recording=RECORDING)


def test_a_checked_value_is_worked_out_against_today_at_the_time_of_the_check() -> None:
    declared = Date(min="today")
    value = DateValue(date(2026, 12, 5))
    check(declared, value, field="rec", recording=RECORDING)
    tomorrow = Recording(now=RECORDING.now + timedelta(days=1), zone=SYDNEY)
    with pytest.raises(ValueRefused):
        check(declared, value, field="rec", recording=tomorrow)


def _given_for(declaration: Declaration, data: st.DataObject) -> Given:
    match declaration:
        case Text():
            return data.draw(st.text(min_size=1).filter(lambda t: bool(t.strip())))
        case Number():
            places = 3 if declaration.precision is None else declaration.precision
            number = data.draw(st.decimals(-(10**6), 10**6, places=places, allow_nan=False))
            return str(number)
        case Duration():
            return duration_text(data.draw(st.integers(0, 20 * 86400)))
        case Date():
            return data.draw(st.dates()).isoformat()
        case Time():
            return data.draw(st.times()).strftime("%H:%M:%S")
        case DateTime():
            moment = data.draw(
                st.datetimes(min_value=datetime(1990, 1, 1), max_value=datetime(2100, 1, 1))
            )
            offset = data.draw(st.sampled_from(["", "Z", "+11:00", "-05:30"]))
            return moment.strftime("%Y-%m-%dT%H:%M:%S") + offset
        case Zone():
            return data.draw(st.sampled_from(["Australia/Sydney", "Europe/London", "UTC"]))
        case YesNo():
            return data.draw(st.sampled_from(["yes", "no"]))
        case Choice():
            free_text = data.draw(st.booleans())
            if declaration.other is not None and free_text:
                return Other(data.draw(st.text(min_size=1).filter(lambda t: bool(t.strip()))))
            if declaration.several:
                return data.draw(
                    st.lists(st.sampled_from(declaration.labels), min_size=1, unique=True)
                )
            return data.draw(st.sampled_from(declaration.labels))


@given(declarations, recordings, st.data())
def test_every_value_parse_accepts_passes_check_against_the_same_declaration(
    declaration: Declaration, recording: Recording, data: st.DataObject
) -> None:
    given_value = _given_for(declaration, data)
    try:
        value = parse(declaration, given_value, field="v", recording=recording)
    except ValueRefused:
        return  # out of the declaration's bounds: refusals are tested above
    check(declaration, value, field="v", recording=recording)


def test_a_parsed_datetime_holds_a_fixed_offset_not_the_zone() -> None:
    parsed = _parse(DateTime(), "2026-12-24T09:00")
    assert isinstance(parsed, DateTimeValue)
    assert parsed.value.tzinfo == timezone(timedelta(hours=11))


def test_a_recording_needs_an_aware_now() -> None:
    with pytest.raises(ValueError, match="aware"):
        Recording(now=datetime(2026, 12, 5, 10), zone=SYDNEY)


def test_a_recording_needs_a_zone_loaded_by_its_name() -> None:
    source = resources.files("tzdata.zoneinfo.Australia").joinpath("Sydney")
    with source.open("rb") as handle:
        keyless = ZoneInfo.from_file(handle)
    with pytest.raises(ValueError, match="IANA name"):
        Recording(now=RECORDING.now, zone=keyless)


# A trailing newline: Python's $ would let it through, where the schema's (ECMA) $ wouldn't.


@pytest.mark.parametrize(
    ("declaration", "text"),
    [
        (Number(), "12\n"),
        (Duration(), "5m\n"),
        (Date(), "2026-12-24\n"),
        (Time(), "12:00\n"),
        (DateTime(), "2026-12-24T09:00\n"),
        (DateTime(), "2026-12-24T09:00+11:00\n"),
        (YesNo(), "yes\n"),
        (Choice(options=(Option("Keep"), Option("Drop"))), "Keep\n"),
    ],
)
def test_a_value_with_a_trailing_newline_is_refused(declaration: Declaration, text: str) -> None:
    _refused(declaration, text)
