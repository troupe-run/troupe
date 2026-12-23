"""Settings are read through one seam, with their source (spec: settings; mark-config-resolved
design D1, D2)."""

import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from client_schemas import CLIENT_SCHEMAS, is_valid
from troupe.core import defaults
from troupe.core.errors import TroupeError
from troupe.core.runners.limit_settings import SIZE_FORM
from troupe.core.settings import (
    Marking,
    SettingFlag,
    env_name,
    marking,
    read_run_limits,
    read_settings,
)

VARIABLE = "TROUPE_SETTING_MARK_MERGES_RESOLVED"
POLICY = "TROUPE_POLICY_ALLOW_MARK_MERGES_RESOLVED"


def test_the_variable_is_the_prefix_and_the_settings_name_in_capitals() -> None:
    assert env_name("mark_merges_resolved") == VARIABLE


# Requirement: Settings are read through one seam


@pytest.mark.parametrize("env", [{}, {VARIABLE: ""}], ids=["unset", "empty"])
def test_an_absent_value_is_the_default_false_from_the_default_source(
    env: dict[str, str],
) -> None:
    assert defaults.MARK_MERGES_RESOLVED is False
    assert read_settings(env).mark_merges_resolved == SettingFlag(
        "mark_merges_resolved", False, "default"
    )


# Requirement: The environment is a settings source


@pytest.mark.parametrize(("raw", "value"), [("true", True), ("false", False)])
def test_true_and_false_are_read_from_the_env_source(raw: str, value: bool) -> None:
    assert read_settings({VARIABLE: raw}).mark_merges_resolved == SettingFlag(
        "mark_merges_resolved", value, "env"
    )


def _property_names(schema: Any) -> set[str]:  # noqa: ANN401 - any JSON value
    """Every property name a schema declares, at any depth."""
    names: set[str] = set()
    if isinstance(schema, dict):
        names |= set(schema.get("properties", {}))
        for value in schema.values():
            names |= _property_names(value)
    elif isinstance(schema, list):
        for value in schema:
            names |= _property_names(value)
    return names


def test_no_request_schema_declares_a_field_named_for_a_setting() -> None:
    requests = sorted(CLIENT_SCHEMAS.glob("*-request.schema.json"))
    assert requests
    for path in requests:
        names = _property_names(json.loads(path.read_text(encoding="utf-8")))
        assert not names & {"mark_merges_resolved", "markMergesResolved"}, path.name


def test_a_sync_request_carrying_the_setting_is_invalid() -> None:
    assert is_valid({"rehearse": False}, "sync-request.schema.json")
    assert not is_valid({"rehearse": False, "markMergesResolved": True}, "sync-request.schema.json")


# Requirement: A malformed setting is an error


@pytest.mark.parametrize("raw", ["yes", "TRUE", " true", "1", "true ", "on"])
def test_any_other_value_is_refused_naming_the_variable_the_value_and_the_accepted_ones(
    raw: str,
) -> None:
    with pytest.raises(TroupeError) as caught:
        read_settings({VARIABLE: raw})
    error = caught.value
    assert error.code == "settings.invalid-value"
    assert VARIABLE in error.problem
    assert repr(raw) in error.problem
    assert error.details == {"variable": VARIABLE, "value": raw, "accepted": ["false", "true"]}
    assert "true" in error.fix
    assert "false" in error.fix


# Marking: the setting, bounded by policy (config-files, "Policy can forbid marking a file
# resolved"; design D2)


def test_with_the_setting_off_marking_is_off_because_of_the_setting_and_policy_isnt_read() -> None:
    # A malformed policy value would fail if it were read.
    assert marking({POLICY: "nope"}) == Marking(False, "setting")
    assert marking({VARIABLE: "false", POLICY: "nope"}) == Marking(False, "setting")


def test_with_the_setting_on_and_policy_unset_marking_is_on() -> None:
    assert defaults.ALLOW_MARK_MERGES_RESOLVED is True
    assert marking({VARIABLE: "true"}) == Marking(True)


def test_with_the_setting_on_and_policy_false_marking_is_off_because_of_policy() -> None:
    assert marking({VARIABLE: "true", POLICY: "false"}) == Marking(False, "policy")


def test_with_the_setting_on_a_malformed_policy_value_is_refused() -> None:
    with pytest.raises(TroupeError) as caught:
        marking({VARIABLE: "true", POLICY: "nope"})
    assert caught.value.code == "policy.invalid-value"


def test_a_malformed_setting_is_refused_whatever_policy_says() -> None:
    with pytest.raises(TroupeError) as caught:
        marking({VARIABLE: "yes", POLICY: "true"})
    assert caught.value.code == "settings.invalid-value"


def test_a_malformed_run_limit_variables_fix_says_unsetting_it_uses_the_next_layer() -> None:
    with pytest.raises(TroupeError) as caught:
        read_run_limits({"TROUPE_SETTING_RUN_STDERR_MAX": "lots"})
    assert caught.value.fix == (
        f"Set TROUPE_SETTING_RUN_STDERR_MAX to {SIZE_FORM}, or unset it to use the next layer's "
        "value."
    )


# Requirement: The setting step_visits sets every step's visit limit

STEP_VISITS = "TROUPE_SETTING_STEP_VISITS"


def test_step_visits_set_from_the_environment_is_its_value_from_env() -> None:
    from troupe.core.settings import SettingCount, read_step_visits

    assert read_step_visits({STEP_VISITS: "4"}) == SettingCount("step_visits", 4, "env")


@pytest.mark.parametrize("env", [{}, {STEP_VISITS: ""}], ids=["unset", "empty"])
def test_step_visits_absent_is_ten_from_the_default(env: dict[str, str]) -> None:
    from troupe.core.settings import SettingCount, read_step_visits

    assert defaults.STEP_VISITS == 10
    assert read_step_visits(env) == SettingCount("step_visits", 10, "default")


@pytest.mark.parametrize(
    "raw",
    ["0", "-1", "1.5", "ten", " 4", "4 ", "+4", "٤", "00", "9" * 5000],
    ids=["0", "-1", "1.5", "ten", "space-4", "4-space", "+4", "arabic-4", "00", "5000-nines"],
)
def test_step_visits_other_than_a_whole_number_from_1_is_invalid_naming_it(raw: str) -> None:
    from troupe.core.settings import COUNT_FORM, read_step_visits

    with pytest.raises(TroupeError) as raised:
        read_step_visits({STEP_VISITS: raw})
    error = raised.value
    assert error.code == "settings.invalid-value"
    assert error.details == {"variable": STEP_VISITS, "value": raw, "accepted": [COUNT_FORM]}
    assert STEP_VISITS in error.problem


@given(st.one_of(st.integers(-5, 10**6).map(str), st.text(max_size=8)))
def test_step_visits_reads_any_decimal_whole_number_from_1_and_refuses_the_rest(raw: str) -> None:
    from troupe.core.settings import read_step_visits

    whole = raw.isascii() and raw.isdigit() and int(raw) >= 1
    if raw == "":
        assert read_step_visits({STEP_VISITS: raw}).source == "default"
    elif whole:
        found = read_step_visits({STEP_VISITS: raw})
        assert (found.value, found.source) == (int(raw), "env")
    else:
        with pytest.raises(TroupeError) as raised:
            read_step_visits({STEP_VISITS: raw})
        assert raised.value.code == "settings.invalid-value"
