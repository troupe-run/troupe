"""The forms a settable run limit takes (spec: run-limits, "The settable run limits and their
forms", "The cancel grace has a floor", "A malformed run limit is refused, never a fall-through";
run-limits design D1, D2, D6)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.core import defaults
from troupe.core.runners import limit_settings
from troupe.core.runners.limit_settings import BY_NAME, FIELDS, Malformed, parse
from troupe.core.runners.limits import RunLimits

TIMEOUT = BY_NAME["timeout"]
GRACE = BY_NAME["cancelGrace"]
TRANSCRIPT = BY_NAME["transcriptMax"]
FAIL_FAST = BY_NAME["failFastOnAuthRetry"]


def test_every_field_sets_a_limit_run_limits_has_and_the_protocol_sizes_stay_built_in() -> None:
    limits = set(RunLimits().to_data())
    assert {field.limit for field in FIELDS} == limits - {"max_message_bytes", "event_max_bytes"}


def test_each_fields_variable_is_its_name_in_capitals_split_by_underscores() -> None:
    assert [field.variable for field in FIELDS] == [
        "TROUPE_SETTING_RUN_TIMEOUT",
        "TROUPE_SETTING_RUN_START_TIMEOUT",
        "TROUPE_SETTING_RUN_SILENCE_ANNOUNCE",
        "TROUPE_SETTING_RUN_CANCEL_GRACE",
        "TROUPE_SETTING_RUN_TRANSCRIPT_MAX",
        "TROUPE_SETTING_RUN_STDERR_MAX",
        "TROUPE_SETTING_RUN_FAIL_FAST_ON_AUTH_RETRY",
    ]


def test_a_duration_is_its_seconds_whichever_way_it_is_written() -> None:
    assert parse(TIMEOUT, "3h") == parse(TIMEOUT, "180m") == 10800.0


@pytest.mark.parametrize("given", ["3hours", "0s", "", "never", "-1h", "1.5h"])
def test_a_timeout_that_isnt_a_duration_longer_than_zero_is_malformed(given: str) -> None:
    with pytest.raises(Malformed) as refused:
        parse(TIMEOUT, given)
    assert refused.value.valid == limit_settings.DURATION_FORM
    if given:
        assert given not in refused.value.problem


@pytest.mark.parametrize("given", [3600, 1.5, None, True])
def test_a_duration_that_isnt_text_is_malformed(given: object) -> None:
    with pytest.raises(Malformed, match="isn't a duration"):
        parse(TIMEOUT, given)


def test_a_size_in_binary_units_is_its_bytes() -> None:
    assert parse(TRANSCRIPT, "4MiB") == 4 * 1024 * 1024
    assert parse(TRANSCRIPT, "2GiB") == 2 * 1024**3
    assert parse(TRANSCRIPT, "512KiB") == 512 * 1024
    assert parse(TRANSCRIPT, "100B") == 100


@pytest.mark.parametrize(("given", "binary"), [("500MB", "MiB"), ("2GB", "GiB"), ("64kB", "KiB")])
def test_a_decimal_size_unit_is_refused_with_the_binary_unit_named(given: str, binary: str) -> None:
    with pytest.raises(Malformed) as refused:
        parse(TRANSCRIPT, given)
    assert f"use the binary unit {binary}" in refused.value.problem
    assert refused.value.valid == limit_settings.SIZE_FORM


@pytest.mark.parametrize("given", ["0MiB", "1.5GiB", "lots", "2 GiB", "MiB", "2gib"])
def test_a_size_that_isnt_a_whole_number_and_a_binary_unit_above_zero_is_malformed(
    given: str,
) -> None:
    with pytest.raises(Malformed):
        parse(TRANSCRIPT, given)


def test_a_boolean_takes_yaml_booleans_and_exactly_true_or_false_as_text() -> None:
    assert parse(FAIL_FAST, False) is False
    assert parse(FAIL_FAST, "true") is True
    assert parse(FAIL_FAST, "false") is False


@pytest.mark.parametrize("given", ["yes", "True", "0", 0, ""])
def test_a_boolean_that_isnt_true_or_false_is_malformed(given: object) -> None:
    with pytest.raises(Malformed, match="isn't true or false"):
        parse(FAIL_FAST, given)


def test_a_cancel_grace_below_the_floor_is_refused_naming_the_floor() -> None:
    with pytest.raises(Malformed) as refused:
        parse(GRACE, "5s")
    assert "below the floor of 10s" in refused.value.problem
    assert "at least 10s" in refused.value.valid


def test_the_cancel_grace_floor_is_the_default_so_only_longer_graces_are_offered() -> None:
    assert defaults.RUNNER_CANCEL_GRACE_FLOOR_SECONDS == defaults.RUNNER_CANCEL_GRACE_SECONDS
    assert parse(GRACE, "10s") == 10.0
    assert parse(GRACE, "30s") == 30.0


@given(st.integers(min_value=1, max_value=10**9), st.sampled_from(sorted(limit_settings.UNITS)))
def test_every_whole_size_in_a_binary_unit_parses_to_its_bytes(count: int, unit: str) -> None:
    assert parse(TRANSCRIPT, f"{count}{unit}") == count * limit_settings.UNITS[unit]


@given(st.text(max_size=12))
def test_any_text_is_a_size_or_malformed_never_anything_else(given: str) -> None:
    try:
        found = parse(TRANSCRIPT, given)
    except Malformed:
        return
    assert isinstance(found, int)
    assert found > 0


@given(st.integers(min_value=1, max_value=10**6))
def test_a_duration_shown_parses_back_to_its_seconds(seconds: int) -> None:
    assert parse(TIMEOUT, limit_settings.shown_seconds(seconds)) == seconds


@given(st.integers(min_value=1, max_value=2**40))
def test_a_size_shown_parses_back_to_its_bytes(size: int) -> None:
    assert parse(TRANSCRIPT, limit_settings.shown_bytes(size)) == size
