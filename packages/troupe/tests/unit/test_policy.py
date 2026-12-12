"""Policy is read through one seam, with its source (spec: policy; design D6)."""

import pytest

from troupe.core import defaults
from troupe.core.errors import TroupeError
from troupe.core.policy import (
    COMPACTION_VALUES,
    Compaction,
    PolicyCompaction,
    PolicyFlag,
    env_name,
    read_policy,
    read_run_ceilings,
)

VARIABLE = "TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE"


def test_the_variable_is_the_prefix_and_the_settings_name_in_capitals() -> None:
    assert env_name("allow_unenforced_local_stage") == VARIABLE


@pytest.mark.parametrize("env", [{}, {VARIABLE: ""}], ids=["unset", "empty"])
def test_an_absent_value_is_the_default_from_the_default_source(env: dict[str, str]) -> None:
    assert defaults.ALLOW_UNENFORCED_LOCAL_STAGE is False
    assert read_policy(env).allow_unenforced_local_stage == PolicyFlag(
        "allow_unenforced_local_stage", False, "default"
    )


@pytest.mark.parametrize(("raw", "value"), [("true", True), ("false", False)])
def test_true_and_false_are_read_from_the_env_source(raw: str, value: bool) -> None:
    assert read_policy({VARIABLE: raw}).allow_unenforced_local_stage == PolicyFlag(
        "allow_unenforced_local_stage", value, "env"
    )


@pytest.mark.parametrize("raw", ["yes", "TRUE", " true", "1", "true ", "on"])
def test_any_other_value_is_refused_naming_the_variable_the_value_and_the_accepted_ones(
    raw: str,
) -> None:
    with pytest.raises(TroupeError) as caught:
        read_policy({VARIABLE: raw})
    error = caught.value
    assert error.code == "policy.invalid-value"
    assert VARIABLE in error.problem
    assert repr(raw) in error.problem
    assert error.details == {"variable": VARIABLE, "value": raw, "accepted": ["false", "true"]}
    assert "true" in error.fix
    assert "false" in error.fix


MARK = "TROUPE_POLICY_ALLOW_MARK_MERGES_RESOLVED"


@pytest.mark.parametrize("env", [{}, {MARK: ""}], ids=["unset", "empty"])
def test_allow_mark_merges_resolved_defaults_to_true_from_the_default_source(
    env: dict[str, str],
) -> None:
    assert read_policy(env).allow_mark_merges_resolved == PolicyFlag(
        "allow_mark_merges_resolved", True, "default"
    )


def test_allow_mark_merges_resolved_false_is_read_from_the_env_source() -> None:
    assert read_policy({MARK: "false"}).allow_mark_merges_resolved == PolicyFlag(
        "allow_mark_merges_resolved", False, "env"
    )


# Requirement: Policy decides whether actors may compact (compaction-opt-in)

COMPACTION = "TROUPE_POLICY_COMPACTION"


@pytest.mark.parametrize("env", [{}, {COMPACTION: ""}], ids=["unset", "empty"])
def test_compaction_absent_is_actors_from_the_default_source(env: dict[str, str]) -> None:
    assert read_policy(env).compaction == PolicyCompaction("compaction", "actors", "default")


@pytest.mark.parametrize("raw", COMPACTION_VALUES)
def test_each_compaction_value_is_read_from_the_env_source(raw: Compaction) -> None:
    assert read_policy({COMPACTION: raw}).compaction == PolicyCompaction("compaction", raw, "env")


@pytest.mark.parametrize("raw", ["yes", "ALL", " all", "true", "compact"])
def test_any_other_compaction_value_is_refused_naming_the_variable_the_value_and_all_three(
    raw: str,
) -> None:
    with pytest.raises(TroupeError) as caught:
        read_policy({COMPACTION: raw})
    error = caught.value
    assert error.code == "policy.invalid-value"
    assert COMPACTION in error.problem
    assert repr(raw) in error.problem
    assert error.details == {
        "variable": COMPACTION,
        "value": raw,
        "accepted": ["actors", "all", "none"],
    }
    for value in ("actors", "all", "none"):
        assert value in error.problem


def test_a_fail_fast_requirement_that_isnt_true_or_false_is_refused_whole() -> None:
    variable = "TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY"
    with pytest.raises(TroupeError) as caught:
        read_run_ceilings({variable: "yes"})
    assert caught.value.problem == (
        f"The policy variable {variable} is set to 'yes', which isn't true or false."
    )
    assert caught.value.fix == (
        f"Set {variable} to exactly true or false, or unset it so no run is made to fail fast."
    )
