"""The pass-through list's setting and policy, each read through its seam with its source (spec:
settings, policy; env-passthrough design D2, D7)."""

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from protocol_schemas import check_error
from troupe.core import defaults, env_names
from troupe.core.errors import TroupeError
from troupe.core.policy import PolicyNames, RunnerEnvPolicy
from troupe.core.policy import read_runner_env as read_policy
from troupe.core.settings import SettingNames
from troupe.core.settings import read_runner_env as read_setting

SETTING = "TROUPE_SETTING_RUNNER_ENV"
ALLOWED = "TROUPE_POLICY_RUNNER_ENV_ALLOWED"
FORBIDDEN = "TROUPE_POLICY_RUNNER_ENV_FORBIDDEN"
PROTOCOL = Path(__file__).parents[4] / "protocol" / "schemas" / "config"

names = st.from_regex(env_names.NAME, fullmatch=True)


def _unique(items: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for item in items:
        seen.setdefault(env_names.folded(item), item)
    return list(seen.values())


# Requirement: The setting runner_env lists the variables actors pass through


def test_the_setting_set_from_the_environment_is_its_names_from_env() -> None:
    assert read_setting({SETTING: "AWS_PROFILE, VIRTUAL_ENV"}) == SettingNames(
        "runner_env", ("AWS_PROFILE", "VIRTUAL_ENV"), "env"
    )


@pytest.mark.parametrize("env", [{}, {SETTING: ""}], ids=["unset", "empty"])
def test_an_unset_or_empty_setting_is_absent_from_the_default_source(env: dict[str, str]) -> None:
    assert read_setting(env) == SettingNames("runner_env", None, "default")


@pytest.mark.parametrize(
    ("raw", "said"),
    [
        pytest.param("AWS_PROFILE,,VIRTUAL_ENV", "is empty (<item 2>)", id="an empty item"),
        pytest.param("VIRTUAL-ENV", "isn't a variable's name (<item 1>)", id="a dash"),
        pytest.param("A,a", "names A twice, as A and a", id="a name twice in another case"),
        pytest.param(",".join(f"N{i}" for i in range(65)), "more than 64", id="65 names"),
    ],
)
def test_a_malformed_setting_is_settings_invalid_value_naming_the_variable(
    raw: str, said: str
) -> None:
    with pytest.raises(TroupeError) as caught:
        read_setting({SETTING: raw})
    data = caught.value.to_data()
    check_error(data)
    assert data["code"] == "settings.invalid-value"
    assert data["details"]["variable"] == SETTING
    assert said in data["problem"]


def test_a_value_pasted_into_the_setting_is_never_repeated_in_its_refusal() -> None:
    with pytest.raises(TroupeError) as caught:
        read_setting({SETTING: "VIRTUAL_ENV,GITHUB_TOKEN=ghp_s3cretvalue"})
    shown = json.dumps(caught.value.to_data())
    assert "ghp_s3cretvalue" not in shown
    assert "VIRTUAL_ENV,<item 2>" in shown


@given(st.lists(names, min_size=1, max_size=defaults.RUNNER_ENV_MAX_NAMES).map(_unique))
def test_any_list_of_distinct_names_round_trips_through_the_setting(items: list[str]) -> None:
    assert read_setting({SETTING: " , ".join(items)}).value == tuple(items)


# Requirement: Policy bounds the variables an actor may pass through


def test_unset_policy_allows_every_name_from_the_default_source() -> None:
    policy = read_policy({})
    assert policy == RunnerEnvPolicy(
        PolicyNames("runner_env_allowed", None, "default"),
        PolicyNames("runner_env_forbidden", None, "default"),
    )
    assert policy.refusal("GITHUB_TOKEN") is None


def test_a_forbidden_prefix_refuses_a_name_it_starts_naming_the_pattern() -> None:
    policy = read_policy({FORBIDDEN: "AWS_*"})
    assert policy.forbidden.source == "env"
    assert policy.refusal("AWS_SECRET_ACCESS_KEY") == (FORBIDDEN, "AWS_*")
    assert policy.refusal("GITHUB_TOKEN") is None


def test_a_name_outside_the_allowed_list_is_refused_by_it_with_no_pattern() -> None:
    policy = read_policy({ALLOWED: "VIRTUAL_ENV"})
    assert policy.refusal("GITHUB_TOKEN") == (ALLOWED, None)
    assert policy.refusal("VIRTUAL_ENV") is None


def test_forbidden_wins_over_allowed() -> None:
    assert read_policy({ALLOWED: "*", FORBIDDEN: "GITHUB_TOKEN"}).refusal("GITHUB_TOKEN") == (
        FORBIDDEN,
        "GITHUB_TOKEN",
    )


def test_a_star_alone_forbids_every_name() -> None:
    assert read_policy({FORBIDDEN: "*"}).refusal("VIRTUAL_ENV") == (FORBIDDEN, "*")


def test_policy_matching_ignores_case() -> None:
    assert read_policy({FORBIDDEN: "github_token"}).refusal("GITHUB_TOKEN") == (
        FORBIDDEN,
        "github_token",
    )


@pytest.mark.parametrize("raw", ["AWS_*_KEY", ",", "*X", "A,,B", "GITHUB_TOKEN=ghp_secretvalue"])
def test_a_malformed_policy_pattern_is_policy_invalid_value_naming_the_variable(raw: str) -> None:
    with pytest.raises(TroupeError) as caught:
        read_policy({ALLOWED: raw})
    data = caught.value.to_data()
    check_error(data)
    assert data["code"] == "policy.invalid-value"
    assert data["details"]["variable"] == ALLOWED
    assert "ghp_secretvalue" not in json.dumps(data)


@pytest.mark.parametrize(
    ("raw", "place", "text"),
    [("AWS_*_KEY", "<item 1>", "AWS_*_KEY"), ("VIRTUAL_ENV,*X", "<item 2>", "*X")],
)
def test_a_malformed_policy_item_is_named_by_its_place_never_its_text(
    raw: str, place: str, text: str
) -> None:
    with pytest.raises(TroupeError) as caught:
        read_policy({ALLOWED: raw})
    data = caught.value.to_data()
    assert data["code"] == "policy.invalid-value"
    assert place in data["problem"]
    assert text not in json.dumps(data)


@given(name=names, pattern=st.one_of(names, names.map(lambda n: n + "*"), st.just("*")))
def test_a_name_matches_a_pattern_exactly_when_it_equals_it_or_starts_with_its_prefix(
    name: str, pattern: str
) -> None:
    key, folded = name.upper(), pattern.upper()
    expected = key == folded or (folded.endswith("*") and key.startswith(folded[:-1]))
    assert (PolicyNames("runner_env_forbidden", (pattern,), "env").matching(name) is not None) == (
        expected
    )


# The schema and the default agree (env-passthrough design D1).


@pytest.mark.parametrize("kind", ["actor", "theatre"])
def test_the_config_schemas_env_takes_the_names_and_count_troupe_reads(kind: str) -> None:
    env = json.loads((PROTOCOL / f"{kind}.schema.json").read_text("utf-8"))["properties"]["env"]
    assert env["maxItems"] == defaults.RUNNER_ENV_MAX_NAMES
    defs = json.loads((PROTOCOL / "actor.schema.json").read_text("utf-8"))["$defs"]
    refs = [item["$ref"].rpartition("/")[2] for item in env["items"]["oneOf"]]
    assert refs == ["passedName", "passedVariable"]
    form = "^" + env_names.NAME.pattern + "$"
    assert defs["passedName"]["pattern"] == form
    assert defs["passedVariable"]["properties"]["name"]["pattern"] == form
