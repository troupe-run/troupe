"""An actor run's pass-through list: how it resolves by layer, and what's refused (spec:
run-runtime, policy; env-passthrough design D2-D7)."""

import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from protocol_schemas import check_error
from troupe.core import env_names
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.policy import read_runner_env as read_policy
from troupe.core.runs.passthrough import NONE, Checks, Passthrough, carried, for_carried, resolve
from troupe.core.runs.plan import _What
from troupe.core.settings import read_runner_env as read_setting

TOKEN = "ghp_0123456789abcdef"  # noqa: S105 - a stand-in token, to show none is kept
VENV = "/work/app/.venv"
ENVIRON = {"GITHUB_TOKEN": TOKEN, "VIRTUAL_ENV": VENV, "AWS_PROFILE": "work-account"}
CHECKS = Checks(read_policy({}), frozenset({"PATH", "HTTPS_PROXY"}))
NO_SETTING = read_setting({})


def _resolve(
    own: list[Any] | None = None,
    theatre: list[Any] | None = None,
    env: dict[str, str] | None = None,
    checks: Checks = CHECKS,
    environ: dict[str, str] | None = None,
) -> Passthrough:
    return resolve(
        "coder",
        env_names.Listing.of(own) if own is not None else None,
        env_names.Listing.of(theatre) if theatre is not None else None,
        read_setting(env or {}),
        checks,
        ENVIRON if environ is None else environ,
    )


def _refusal(**kwargs: Any) -> dict[str, Any]:  # noqa: ANN401
    with pytest.raises(TroupeError) as caught:
        _resolve(**kwargs)
    data = caught.value.to_data()
    check_error(data)
    return data


# Requirement: An actor's pass-through list resolves by layer


def test_the_actor_s_list_wins_whole_over_the_theatre_s() -> None:
    resolved = _resolve(["VIRTUAL_ENV"], ["GITHUB_TOKEN", "VIRTUAL_ENV"])
    assert resolved.names == ("VIRTUAL_ENV",)
    assert resolved.source == "actor"
    assert resolved.set_by == "actors.coder.env"
    assert dict(resolved.passed) == {"VIRTUAL_ENV": VENV}


def test_an_empty_actor_list_opts_out_of_the_theatre_s() -> None:
    resolved = _resolve([], ["GITHUB_TOKEN"])
    assert (resolved.names, resolved.source, dict(resolved.passed)) == ((), "actor", {})


def test_the_theatre_s_list_when_the_actor_sets_none() -> None:
    resolved = _resolve(None, ["GITHUB_TOKEN"])
    assert (resolved.names, resolved.source, resolved.set_by) == (
        ("GITHUB_TOKEN",),
        "theatre",
        "theatre.env",
    )


def test_the_environment_s_list_when_no_config_sets_one() -> None:
    resolved = _resolve(env={"TROUPE_SETTING_RUNNER_ENV": "AWS_PROFILE, VIRTUAL_ENV"})
    assert (resolved.names, resolved.source, resolved.set_by, resolved.env) == (
        ("AWS_PROFILE", "VIRTUAL_ENV"),
        "env",
        "TROUPE_SETTING_RUNNER_ENV",
        None,
    )


def test_config_overriding_the_environment_s_list_records_it() -> None:
    resolved = _resolve(["VIRTUAL_ENV"], env={"TROUPE_SETTING_RUNNER_ENV": "AWS_PROFILE"})
    assert resolved.source == "actor"
    assert resolved.env == ("AWS_PROFILE",)
    assert resolved.to_data()["env"] == ["AWS_PROFILE"]


def test_nothing_setting_a_list_is_none_from_the_default() -> None:
    assert _resolve() == NONE
    assert NONE.to_data() == {
        "names": [],
        "source": "default",
        "unset": [],
        "runner": [],
        "unmasked": [],
    }


def test_an_unset_or_empty_name_is_recorded_as_unset_and_not_passed() -> None:
    resolved = _resolve(
        ["VIRTUAL_ENV", "GITHUB_TOKEN"], environ={"VIRTUAL_ENV": VENV, "GITHUB_TOKEN": ""}
    )
    assert resolved.unset == ("GITHUB_TOKEN",)
    assert dict(resolved.passed) == {"VIRTUAL_ENV": VENV}


def test_a_name_the_runner_already_gets_is_recorded_as_the_runner_s_and_never_masked() -> None:
    resolved = _resolve(
        ["HTTPS_PROXY", "VIRTUAL_ENV"], environ={"HTTPS_PROXY": "http://p:1", "VIRTUAL_ENV": VENV}
    )
    assert resolved.runner == ("HTTPS_PROXY",)
    assert resolved.masked() == (VENV,)


def test_the_record_holds_names_and_never_a_value() -> None:
    data = _resolve(["VIRTUAL_ENV", "GITHUB_TOKEN"]).to_data()
    assert data == {
        "names": ["VIRTUAL_ENV", "GITHUB_TOKEN"],
        "source": "actor",
        "set_by": "actors.coder.env",
        "unset": [],
        "runner": [],
        "unmasked": [],
    }
    assert TOKEN not in json.dumps(data)
    assert VENV not in json.dumps(data)


# Requirement: A pass-through list troupe can't honour is refused


def test_troupe_s_own_variable_is_runner_env_reserved_naming_the_path() -> None:
    data = _refusal(own=["troupe_runtime_credential"])
    assert data["code"] == "runner-env.reserved"
    assert data["details"] == {"setBy": "actors.coder.env", "name": "troupe_runtime_credential"}


def test_a_name_twice_in_another_case_is_runner_env_duplicate_naming_both() -> None:
    data = _refusal(theatre=["Path_Extra", "PATH_EXTRA"])
    assert data["code"] == "runner-env.duplicate"
    assert data["details"] == {"setBy": "theatre.env", "names": ["Path_Extra", "PATH_EXTRA"]}


def test_the_runtime_s_credential_variable_is_runner_env_credential() -> None:
    checks = Checks(CHECKS.policy, CHECKS.runner_names, ("openai", "OPENAI_API_KEY"))
    data = _refusal(
        own=["OPENAI_API_KEY"], checks=checks, environ={"OPENAI_API_KEY": "sk-0123456789"}
    )
    assert data["code"] == "runner-env.credential"
    assert data["details"] == {
        "setBy": "actors.coder.env",
        "name": "OPENAI_API_KEY",
        "runtime": "openai",
    }
    assert "sk-0123456789" not in json.dumps(data)


def test_a_value_too_short_to_mask_is_runner_env_too_short_naming_its_length_not_it() -> None:
    data = _refusal(own=["CI"], environ={"CI": "1"})
    assert data["code"] == "runner-env.too-short"
    assert data["details"] == {"setBy": "actors.coder.env", "name": "CI", "length": 1, "minimum": 8}


def test_an_unset_name_is_never_refused_as_too_short() -> None:
    assert _resolve(["CI"], environ={}).unset == ("CI",)


def test_a_too_short_value_s_fix_offers_mask_false() -> None:
    data = _refusal(own=["CI"], environ={"CI": "1"})
    assert "{name: CI, mask: false}" in data["fix"]


# Requirement: A name listed with mask: false passes unmasked (owner decision on #754)

UNMASKED_CI = {"name": "CI", "mask": False}


def test_a_name_listed_with_mask_false_passes_unmasked_whatever_its_length() -> None:
    resolved = _resolve([UNMASKED_CI, "GITHUB_TOKEN"], environ={"CI": "1", "GITHUB_TOKEN": TOKEN})
    assert dict(resolved.passed) == {"CI": "1", "GITHUB_TOKEN": TOKEN}
    assert resolved.masked() == (TOKEN,)
    assert resolved.to_data() == {
        "names": ["CI", "GITHUB_TOKEN"],
        "source": "actor",
        "set_by": "actors.coder.env",
        "unset": [],
        "runner": [],
        "unmasked": ["CI"],
    }


def test_mask_true_is_the_same_as_the_name_alone() -> None:
    listed = _resolve([{"name": "VIRTUAL_ENV", "mask": True}])
    assert listed == _resolve(["VIRTUAL_ENV"])
    assert listed.masked() == (VENV,)


def test_an_unset_unmasked_name_is_recorded_as_both() -> None:
    resolved = _resolve([UNMASKED_CI], environ={})
    assert (resolved.unset, resolved.unmasked) == (("CI",), ("CI",))


def test_a_name_listed_plain_and_unmasked_is_runner_env_duplicate() -> None:
    data = _refusal(own=["CI", {"name": "ci", "mask": False}], environ={"CI": "1"})
    assert data["code"] == "runner-env.duplicate"
    assert data["details"]["names"] == ["CI", "ci"]


def test_policy_forbidding_mask_false_refuses_the_list_naming_the_layer_and_variable() -> None:
    checks = Checks(read_policy({"TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV": "false"}), frozenset())
    data = _refusal(theatre=[UNMASKED_CI], checks=checks, environ={"CI": "true"})
    assert data["code"] == "policy.runner-env-unmasked"
    assert data["details"] == {
        "setBy": "theatre.env",
        "name": "CI",
        "variable": "TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV",
    }
    assert "true" not in json.dumps(data["details"])


def test_policy_forbidding_mask_false_leaves_a_masked_list_alone() -> None:
    checks = Checks(read_policy({"TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV": "false"}), frozenset())
    assert _resolve(["VIRTUAL_ENV"], checks=checks).passed_names == ("VIRTUAL_ENV",)


def test_a_carried_run_keeps_its_unmasked_names_and_policy_is_rechecked() -> None:
    recorded = _resolve([UNMASKED_CI], environ={"CI": "1"}).to_data()
    again = carried(recorded, CHECKS, {"CI": "2"})
    assert (again.unmasked, again.masked(), dict(again.passed)) == (("CI",), (), {"CI": "2"})
    checks = Checks(read_policy({"TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV": "false"}), frozenset())
    with pytest.raises(TroupeError) as caught:
        carried(recorded, checks, {"CI": "2"})
    assert caught.value.code == "policy.runner-env-unmasked"


def test_a_malformed_unmasked_policy_is_policy_invalid_value() -> None:
    with pytest.raises(TroupeError) as caught:
        read_policy({"TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV": "no"})
    assert caught.value.code == "policy.invalid-value"


def test_a_run_started_before_pass_through_was_recorded_carries_on_passing_none() -> None:
    what = _What("coder", "scripted", {}, m.NoEffectCheck(), None, (), "theatre")
    assert for_carried({}, what, None, ENVIRON) == NONE


# Requirement: A pass-through name policy doesn't allow is refused


def test_a_forbidden_prefix_is_policy_runner_env_forbidden_naming_the_rule() -> None:
    checks = Checks(read_policy({"TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "AWS_*"}), frozenset())
    data = _refusal(own=["AWS_SECRET_ACCESS_KEY"], checks=checks)
    assert data["code"] == "policy.runner-env-forbidden"
    assert data["details"] == {
        "setBy": "actors.coder.env",
        "name": "AWS_SECRET_ACCESS_KEY",
        "variable": "TROUPE_POLICY_RUNNER_ENV_FORBIDDEN",
        "pattern": "AWS_*",
    }


def test_a_name_outside_the_allowed_list_is_refused_naming_the_theatre_s_path() -> None:
    checks = Checks(read_policy({"TROUPE_POLICY_RUNNER_ENV_ALLOWED": "VIRTUAL_ENV"}), frozenset())
    data = _refusal(theatre=["GITHUB_TOKEN"], checks=checks)
    assert data["details"] == {
        "setBy": "theatre.env",
        "name": "GITHUB_TOKEN",
        "variable": "TROUPE_POLICY_RUNNER_ENV_ALLOWED",
    }


def test_forbidding_every_name_refuses_the_environment_s_list_naming_its_variable() -> None:
    checks = Checks(read_policy({"TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "*"}), frozenset())
    data = _refusal(env={"TROUPE_SETTING_RUNNER_ENV": "VIRTUAL_ENV"}, checks=checks)
    assert data["details"]["setBy"] == "TROUPE_SETTING_RUNNER_ENV"


def test_policy_never_polices_the_runner_s_own_names_when_nothing_is_listed() -> None:
    checks = Checks(read_policy({"TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "*"}), frozenset({"PATH"}))
    assert _resolve(checks=checks) == NONE


# Requirement: A run carried on keeps its pass-through names


def test_a_carried_run_passes_its_recorded_names_with_today_s_values() -> None:
    recorded = _resolve(["VIRTUAL_ENV"]).to_data()
    again = carried(recorded, CHECKS, {"VIRTUAL_ENV": "/elsewhere/.venv", "GITHUB_TOKEN": TOKEN})
    assert again.names == ("VIRTUAL_ENV",)
    assert dict(again.passed) == {"VIRTUAL_ENV": "/elsewhere/.venv"}


def test_a_carried_run_is_refused_by_today_s_policy() -> None:
    recorded = _resolve(["GITHUB_TOKEN"]).to_data()
    checks = Checks(
        read_policy({"TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "GITHUB_TOKEN"}), frozenset()
    )
    with pytest.raises(TroupeError) as caught:
        carried(recorded, checks, ENVIRON)
    assert caught.value.code == "policy.runner-env-forbidden"


# No refusal ever holds a value.


names = st.from_regex(env_names.NAME, fullmatch=True)


@given(
    listed=st.lists(names, min_size=1, max_size=6),
    values=st.lists(st.text(min_size=1, max_size=12), min_size=6, max_size=6),
    forbidden=st.sampled_from(["", "*", "A*", "TROUPE_X"]),
)
def test_no_refusal_or_record_ever_holds_a_value_of_the_environment(
    listed: list[str], values: list[str], forbidden: str
) -> None:
    environ = {name: f"=value{i}={values[i]}=" for i, name in enumerate(listed)}
    checks = Checks(
        read_policy({"TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": forbidden}),
        frozenset({"PATH"}),
        ("rt", "SECRET_KEY"),
    )
    try:
        shown = json.dumps(_resolve(listed, checks=checks, environ=environ).to_data())
    except TroupeError as error:
        shown = json.dumps(error.to_data())
    for value in environ.values():
        assert value not in shown
