"""A run's limits through the layers (spec: run-limits, "Each run limit resolves through the layers
on its own", "A run records every limit's value and source when it starts", "A malformed run limit
is refused, never a fall-through"; settings, "The environment sets run limits"; run-limits design
D3, D5, D8)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.core import defaults
from troupe.core.errors import TroupeError
from troupe.core.policy import read_run_ceilings
from troupe.core.runners import limit_settings
from troupe.core.runners.limit_layers import (
    ConfigLayer,
    Flag,
    LayerMalformed,
    Layers,
    PolicyExceeded,
    ResolvedLimit,
    ResolvedLimits,
    Source,
    capped,
    config_layers,
    how_to_change,
    resolve,
    source_details,
)
from troupe.core.runners.limit_settings import FIELDS
from troupe.core.runners.limits import RunLimits
from troupe.core.runs import run_limits
from troupe.core.settings import read_run_limits


def layers(
    *,
    step: dict[str, Any] | None = None,
    actor: dict[str, Any] | None = None,
    theatre: dict[str, Any] | None = None,
) -> Layers:
    """The layers for coder's run: ``step`` the fields of its step ``code`` in flow ``review``,
    whose ``timeout`` is its run's timeout (flow-steps-map D2); ``actor`` and ``theatre`` their
    ``runs`` groups."""
    return config_layers(
        actor="coder",
        actor_node={"runs": actor} if actor is not None else {},
        theatre_node={"runs": theatre} if theatre is not None else None,
        step=("review", "code", {"performer": "coder", **step}) if step is not None else None,
    )


def test_nothing_set_resolves_every_limit_to_its_default() -> None:
    resolved = resolve(layers(), {})
    assert resolved.limits == RunLimits()
    assert {limit.source for limit in resolved.by_limit.values()} == {"default"}
    assert all(limit.set_by is None and limit.env is None for limit in resolved.by_limit.values())


def test_the_actors_timeout_beats_the_theatres() -> None:
    resolved = resolve(layers(actor={"timeout": "3h"}, theatre={"timeout": "2h"}), {})
    assert resolved["run_timeout"] == ResolvedLimit(10800.0, "actor", "actors.coder.runs.timeout")


def test_the_theatres_timeout_beats_the_environments_and_records_it() -> None:
    resolved = resolve(layers(theatre={"timeout": "2h"}), {"timeout": 1800.0})
    assert resolved["run_timeout"] == ResolvedLimit(
        7200.0, "theatre", "theatre.runs.timeout", 1800.0
    )


def test_the_steps_timeout_beats_the_actors_and_names_the_step() -> None:
    resolved = resolve(layers(step={"timeout": "2h"}, actor={"timeout": "3h"}), {})
    assert resolved["run_timeout"] == ResolvedLimit(
        7200.0, "step", "flows.review.steps.code.timeout"
    )


def test_the_flag_beats_every_layer() -> None:
    resolved = resolve(layers(step={"timeout": "2h"}), {"timeout": 60.0}, Flag(14400.0))
    assert resolved["run_timeout"] == ResolvedLimit(14400.0, "flag", "--timeout", 60.0)


def test_the_flag_sets_only_the_run_timeout() -> None:
    resolved = resolve(layers(), {}, Flag(14400.0))
    assert resolved["start_timeout"].source == "default"


def test_the_environment_sets_a_limit_no_config_layer_sets() -> None:
    resolved = resolve(layers(), {"timeout": 7200.0})
    assert resolved["run_timeout"] == ResolvedLimit(7200.0, "env", "TROUPE_SETTING_RUN_TIMEOUT")


def test_limits_resolve_one_by_one() -> None:
    resolved = resolve(layers(actor={"timeout": "1h"}, theatre={"transcriptMax": "2GiB"}), {})
    assert resolved["run_timeout"].source == "actor"
    assert resolved["transcript_max_bytes"] == ResolvedLimit(
        2 * 1024**3, "theatre", "theatre.runs.transcriptMax"
    )
    assert resolved["start_timeout"] == ResolvedLimit(
        defaults.RUNNER_START_TIMEOUT_SECONDS, "default"
    )


def test_the_protocol_limits_are_always_the_defaults() -> None:
    resolved = resolve(layers(actor={"timeout": "1h"}), {})
    assert resolved["max_message_bytes"] == ResolvedLimit(
        defaults.RUNNER_MAX_MESSAGE_BYTES, "default"
    )
    assert resolved["event_max_bytes"] == ResolvedLimit(defaults.RUN_EVENT_MAX_BYTES, "default")


def test_a_malformed_config_value_is_refused_naming_its_path_never_falling_through() -> None:
    with pytest.raises(LayerMalformed) as refused:
        resolve(layers(actor={"timeout": "soon"}, theatre={"timeout": "2h"}), {})
    assert refused.value.where == "actors.coder.runs.timeout"
    assert refused.value.source == "actor"


def test_a_boolean_from_config_turns_fail_fast_off() -> None:
    resolved = resolve(layers(actor={"failFastOnAuthRetry": False}), {})
    assert resolved.limits.fail_fast_on_auth_retry is False


def test_every_limit_is_recorded_with_its_value_and_source() -> None:
    data = resolve(layers(actor={"timeout": "2h"}), {"timeout": 1800.0}).to_data()
    assert list(data) == list(RunLimits().to_data())
    assert data["run_timeout"] == {
        "value": 7200.0,
        "source": "actor",
        "set_by": "actors.coder.runs.timeout",
        "env": 1800.0,
    }
    assert data["start_timeout"] == {"value": 30.0, "source": "default"}


def test_recorded_limits_read_back_as_they_were() -> None:
    resolved = resolve(layers(actor={"stderrMax": "4MiB"}), {"timeout": 60.0}, Flag(90.0))
    assert ResolvedLimits.read(resolved.to_data(), "coder") == resolved


def test_a_callers_own_limits_are_its_where_they_differ_from_the_defaults() -> None:
    resolved = ResolvedLimits.given(RunLimits(run_timeout=5.0))
    assert resolved["run_timeout"] == ResolvedLimit(5.0, "caller")
    assert resolved["cancel_grace"].source == "default"


def test_a_callers_own_limits_stand_below_every_layer() -> None:
    base = RunLimits(run_timeout=5.0, start_timeout=3.0)
    resolved = resolve(layers(actor={"timeout": "2h"}), {"startTimeout": 40.0}, None, base)
    assert resolved["run_timeout"] == ResolvedLimit(7200.0, "actor", "actors.coder.runs.timeout")
    assert resolved["start_timeout"] == ResolvedLimit(
        40.0, "env", "TROUPE_SETTING_RUN_START_TIMEOUT"
    )
    assert resolve(layers(), {}, None, base)["run_timeout"] == ResolvedLimit(5.0, "caller")


def test_a_callers_own_limits_dont_hide_a_malformed_layer() -> None:
    with pytest.raises(LayerMalformed):
        resolve(layers(actor={"timeout": "soon"}), {}, None, RunLimits(run_timeout=5.0))


def test_a_later_parts_timeout_keeps_its_source() -> None:
    resolved = resolve(layers(actor={"timeout": "2h"}), {})
    assert resolved.with_value("run_timeout", 3600.0)["run_timeout"] == ResolvedLimit(
        3600.0, "actor", "actors.coder.runs.timeout"
    )


@given(
    st.booleans(),
    st.booleans(),
    st.booleans(),
    st.booleans(),
    st.booleans(),
)
def test_the_source_is_always_the_nearest_layer_that_sets_the_timeout(
    flag: bool, step: bool, actor: bool, theatre: bool, env: bool
) -> None:
    resolved = resolve(
        layers(
            step={"timeout": "1m"} if step else {},
            actor={"timeout": "2m"} if actor else {},
            theatre={"timeout": "3m"} if theatre else {},
        ),
        {"timeout": 240.0} if env else {},
        Flag(300.0) if flag else None,
    )
    order = [("flag", flag), ("step", step), ("actor", actor), ("theatre", theatre), ("env", env)]
    expected = next((name for name, sets in order if sets), "default")
    assert resolved["run_timeout"].source == expected
    beaten = env and expected != "env"
    assert resolved["run_timeout"].env == (240.0 if beaten else None)


def test_a_layer_without_a_runs_group_sets_nothing() -> None:
    assert ConfigLayer.of("actor", {"runner": "x"}, ("actors", "x", "runs")).runs == {}


# The environment, through the settings seam.


def test_the_environment_sets_each_run_limit_by_its_variable() -> None:
    found = read_run_limits(
        {
            "TROUPE_SETTING_RUN_TIMEOUT": "2h",
            "TROUPE_SETTING_RUN_TRANSCRIPT_MAX": "2GiB",
            "TROUPE_SETTING_RUN_FAIL_FAST_ON_AUTH_RETRY": "false",
        }
    )
    assert found == {"timeout": 7200.0, "transcriptMax": 2 * 1024**3, "failFastOnAuthRetry": False}


def test_an_empty_run_limit_variable_is_absent() -> None:
    assert read_run_limits({"TROUPE_SETTING_RUN_TIMEOUT": ""}) == {}


def test_a_malformed_run_limit_variable_is_settings_invalid_value() -> None:
    with pytest.raises(TroupeError) as refused:
        read_run_limits({"TROUPE_SETTING_RUN_TIMEOUT": "two hours"})
    error = refused.value
    assert error.code == "settings.invalid-value"
    assert error.details["variable"] == "TROUPE_SETTING_RUN_TIMEOUT"
    assert error.details["value"] == "two hours"
    assert "1h30m" in error.details["accepted"][0]
    assert "TROUPE_SETTING_RUN_TIMEOUT" in error.problem


def test_a_malformed_layer_reaching_perform_is_run_limit_invalid_naming_its_path() -> None:
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(
            layers(step={"timeout": "soon"}), run_limits.FromEnv(), None, RunLimits()
        )
    error = caught.value
    assert error.code == "run.limit-invalid"
    assert error.details["setting"] == "flows.review.steps.code.timeout"
    assert "1h30m" in error.details["valid"]
    assert "soon" not in f"{error.problem} {error.fix}"


@pytest.mark.parametrize("given", ["3hours", "0s", "never", ""])
def test_a_timeout_that_isnt_a_duration_is_refused_naming_the_flag(given: str) -> None:
    with pytest.raises(TroupeError) as caught:
        run_limits.flag_of(given)
    assert caught.value.code == "performance.timeout-refused"
    assert "--timeout" in caught.value.problem


def test_a_timeout_flag_is_its_seconds() -> None:
    assert run_limits.flag_of("1h30m") == Flag(5400.0)
    assert run_limits.flag_of(None) is None


# A limit's fix says how to change it, from its source (spec: run-limits, "A limit's error says how
# to change it"; design D9).

FIXES = [
    ("default", {}, None, ["actors.coder.runs.timeout", "theatre.runs.timeout", "--timeout"]),
    ("actor", {"actor": {"timeout": "2h"}}, None, ["actors.coder.runs.timeout", "--timeout"]),
    ("theatre", {"theatre": {"timeout": "2h"}}, None, ["theatre.runs.timeout", "actors.coder"]),
    ("step", {"step": {"timeout": "2h"}}, None, ["flows.review.steps.code.timeout"]),
    ("env", {}, None, ["TROUPE_SETTING_RUN_TIMEOUT", "actors.coder.runs.timeout"]),
    ("flag", {}, Flag(60.0), ["--timeout"]),
]


@pytest.mark.parametrize(("source", "set_in", "flag", "named"), FIXES, ids=[f[0] for f in FIXES])
def test_the_run_timeouts_fix_names_how_to_change_it_from_its_source(
    source: str, set_in: dict[str, Any], flag: Flag | None, named: list[str]
) -> None:
    env = {"timeout": 60.0} if source == "env" else {}
    resolved = resolve(layers(**set_in), env, flag)
    assert resolved["run_timeout"].source == source
    fix = how_to_change(resolved, "run_timeout")
    for name in named:
        assert name in fix
    assert "RUN_TIMEOUT_SECONDS" not in fix
    details = source_details(resolved, "run_timeout")
    assert details["source"] == source
    assert ("setBy" in details) == (source != "default")


def test_a_theatre_set_transcript_limits_fix_names_the_theatres_field_and_the_actors() -> None:
    resolved = resolve(layers(theatre={"transcriptMax": "2GiB"}), {})
    fix = how_to_change(resolved, "transcript_max_bytes")
    assert "theatre.runs.transcriptMax" in fix
    assert "actors.coder.runs.transcriptMax" in fix
    assert "--timeout" not in fix


def test_a_start_timeout_the_caller_set_still_names_the_config_that_would_set_it() -> None:
    resolved = resolve(layers(), {}, None, RunLimits(start_timeout=3.0))
    fix = how_to_change(resolved, "start_timeout")
    assert "actors.coder.runs.startTimeout" in fix
    assert "theatre.runs.startTimeout" in fix


# Policy caps every run limit (spec: run-limits, "Policy caps every run limit"; design D7).


def test_a_default_beyond_a_ceiling_takes_the_ceiling_with_source_policy() -> None:
    resolved = resolve(layers(), {}, None, None, {"timeout": 1800.0})
    assert resolved["run_timeout"] == ResolvedLimit(
        1800.0, "policy", "TROUPE_POLICY_MAX_RUN_TIMEOUT"
    )


def test_a_callers_own_limit_beyond_a_ceiling_takes_the_ceiling() -> None:
    resolved = resolve(layers(), {}, None, RunLimits(stderr_max_bytes=10**9), {"stderrMax": 1024})
    assert resolved["stderr_max_bytes"].value == 1024
    assert resolved["stderr_max_bytes"].source == "policy"


def test_a_value_within_its_ceiling_is_left_as_it_is() -> None:
    resolved = resolve(layers(actor={"timeout": "1h"}), {}, None, None, {"timeout": 7200.0})
    assert resolved["run_timeout"] == ResolvedLimit(3600.0, "actor", "actors.coder.runs.timeout")


SET_BEYOND = [
    ("flag", {}, {}, Flag(10800.0), "--timeout"),
    ("step", {"step": {"timeout": "3h"}}, {}, None, "flows.review.steps.code.timeout"),
    ("actor", {"actor": {"timeout": "3h"}}, {}, None, "actors.coder.runs.timeout"),
    ("theatre", {"theatre": {"timeout": "3h"}}, {}, None, "theatre.runs.timeout"),
    ("env", {}, {"timeout": 10800.0}, None, "TROUPE_SETTING_RUN_TIMEOUT"),
]


@pytest.mark.parametrize(
    ("source", "set_in", "env", "flag", "where"), SET_BEYOND, ids=[s[0] for s in SET_BEYOND]
)
def test_a_value_a_person_set_beyond_its_ceiling_is_refused_never_clamped(
    source: str, set_in: dict[str, Any], env: dict[str, Any], flag: Flag | None, where: str
) -> None:
    from_env = run_limits.FromEnv(env, {"timeout": 7200.0})
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(layers(**set_in), from_env, flag)
    error = caught.value
    assert error.code == "policy.limit-exceeded"
    assert error.details == {
        "actor": "coder",
        "setting": where,
        "value": "3h",
        "ceiling": "2h",
        "variable": "TROUPE_POLICY_MAX_RUN_TIMEOUT",
    }
    assert where in error.problem
    assert "TROUPE_POLICY_MAX_RUN_TIMEOUT" in error.fix


def test_policy_requiring_fail_fast_refuses_an_actor_turning_it_off() -> None:
    from_env = run_limits.FromEnv({}, {"failFastOnAuthRetry": True})
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(layers(actor={"failFastOnAuthRetry": False}), from_env, None)
    assert caught.value.code == "policy.limit-exceeded"
    assert caught.value.details["setting"] == "actors.coder.runs.failFastOnAuthRetry"
    assert "TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY" in caught.value.problem


def test_policy_requiring_fail_fast_turns_a_callers_off_back_on() -> None:
    base = RunLimits(fail_fast_on_auth_retry=False)
    resolved = resolve(layers(), {}, None, base, {"failFastOnAuthRetry": True})
    assert resolved["fail_fast_on_auth_retry"].value is True
    assert resolved["fail_fast_on_auth_retry"].source == "policy"


def test_policy_names_its_ceilings_after_each_limit() -> None:
    assert [field.policy_variable for field in FIELDS] == [
        "TROUPE_POLICY_MAX_RUN_TIMEOUT",
        "TROUPE_POLICY_MAX_START_TIMEOUT",
        "TROUPE_POLICY_MAX_SILENCE_ANNOUNCE",
        "TROUPE_POLICY_MAX_CANCEL_GRACE",
        "TROUPE_POLICY_MAX_TRANSCRIPT",
        "TROUPE_POLICY_MAX_STDERR",
        "TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY",
    ]


def test_policy_reads_its_ceilings_in_each_limits_form() -> None:
    env = {
        "TROUPE_POLICY_MAX_RUN_TIMEOUT": "2h",
        "TROUPE_POLICY_MAX_TRANSCRIPT": "2GiB",
        "TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY": "true",
        "TROUPE_POLICY_MAX_STDERR": "",
    }
    assert read_run_ceilings(env) == {
        "timeout": 7200,
        "transcriptMax": 2 * 1024**3,
        "failFastOnAuthRetry": True,
    }
    assert read_run_ceilings({"TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY": "false"}) == {}


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("TROUPE_POLICY_MAX_RUN_TIMEOUT", "2 hours"),
        ("TROUPE_POLICY_MAX_CANCEL_GRACE", "5s"),
        ("TROUPE_POLICY_MAX_TRANSCRIPT", "2GB"),
        ("TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY", "yes"),
    ],
)
def test_a_malformed_ceiling_is_policy_invalid_value_naming_its_variable(
    variable: str, value: str
) -> None:
    with pytest.raises(TroupeError) as caught:
        read_run_ceilings({variable: value})
    assert caught.value.code == "policy.invalid-value"
    assert caught.value.details["variable"] == variable


# A run carried on is held to policy's ceilings as they are then (design D7, D8).


@pytest.mark.parametrize(
    ("source", "set_by"),
    [("default", None), ("caller", None), ("policy", "TROUPE_POLICY_MAX_RUN_TIMEOUT")],
)
def test_a_recorded_limit_no_layer_set_takes_a_lower_ceiling(
    source: Source, set_by: str | None
) -> None:
    given_ = ResolvedLimits.given(RunLimits(), "coder")
    recorded = ResolvedLimits(
        {**given_.by_limit, "run_timeout": ResolvedLimit(3600.0, source, set_by)},
        "coder",
    )
    held = capped(recorded, {"timeout": 600.0})
    assert held["run_timeout"] == ResolvedLimit(600.0, "policy", "TROUPE_POLICY_MAX_RUN_TIMEOUT")
    assert {k: v for k, v in held.by_limit.items() if k != "run_timeout"} == {
        k: v for k, v in recorded.by_limit.items() if k != "run_timeout"
    }


@pytest.mark.parametrize("source", ["flag", "step", "actor", "theatre", "env"])
def test_a_recorded_limit_a_person_set_beyond_a_lower_ceiling_is_refused(source: Source) -> None:
    given_ = ResolvedLimits.given(RunLimits(), "coder")
    recorded = ResolvedLimits(
        {**given_.by_limit, "run_timeout": ResolvedLimit(7200.0, source, "where.it.was.set")},
        "coder",
    )
    with pytest.raises(PolicyExceeded) as beyond:
        capped(recorded, {"timeout": 3600.0})
    assert beyond.value.where == "where.it.was.set"
    assert capped(recorded, {"timeout": 7200.0}) == recorded


def test_a_resume_beyond_a_lower_ceiling_says_how_to_carry_the_run_on() -> None:
    given_ = ResolvedLimits.given(RunLimits(), "coder")
    recorded = ResolvedLimits(
        {
            **given_.by_limit,
            "run_timeout": ResolvedLimit(7200.0, "actor", "actors.coder.runs.timeout"),
        },
        "coder",
    )
    env = run_limits.FromEnv(ceilings={"timeout": 3600.0})
    with pytest.raises(TroupeError) as refused:
        run_limits.carried(recorded, env)
    assert refused.value.code == "policy.limit-exceeded"
    assert refused.value.problem == (
        "actors.coder.runs.timeout is 2h, beyond the 1h TROUPE_POLICY_MAX_RUN_TIMEOUT allows, so "
        "coder can't carry on: its start recorded it."
    )
    assert refused.value.fix == (
        "Set TROUPE_POLICY_MAX_RUN_TIMEOUT to allow 2h again to carry the run on, or discard the "
        "performance and perform it again."
    )


# What the resolved limits carry through, and each message whole (#760).


def test_resolved_limits_that_dont_name_every_limit_say_which_they_must() -> None:
    names = sorted(RunLimits().to_data())
    with pytest.raises(ValueError, match=r"^resolved limits must name exactly (.+)$") as refused:
        ResolvedLimits({})
    assert str(refused.value) == f"resolved limits must name exactly {names}"


def test_a_callers_own_limits_keep_the_actor_theyre_for() -> None:
    assert ResolvedLimits.given(RunLimits(), "coder").actor == "coder"


def test_resolved_limits_are_of_the_layers_actor() -> None:
    assert resolve(layers(), {}).actor == "coder"


def test_a_later_parts_timeout_keeps_the_environments_beaten_value_and_the_actor() -> None:
    resolved = resolve(layers(actor={"timeout": "2h"}), {"timeout": 1800.0})
    later = resolved.with_value("run_timeout", 3600.0)
    assert later["run_timeout"] == ResolvedLimit(
        3600.0, "actor", "actors.coder.runs.timeout", 1800.0
    )
    assert later.actor == "coder"


def test_a_malformed_layers_message_names_where_whats_wrong_and_whats_valid() -> None:
    with pytest.raises(LayerMalformed) as refused:
        resolve(layers(actor={"stderrMax": "lots"}), {})
    assert str(refused.value) == (
        f"actors.coder.runs.stderrMax isn't a size: valid is {limit_settings.SIZE_FORM}"
    )


def test_a_value_beyond_its_ceilings_message_names_where_and_the_policy_variable() -> None:
    with pytest.raises(PolicyExceeded) as beyond:
        resolve(layers(actor={"timeout": "3h"}), {}, None, None, {"timeout": 3600.0})
    assert str(beyond.value) == "actors.coder.runs.timeout is beyond TROUPE_POLICY_MAX_RUN_TIMEOUT"


def no_actor(*config: ConfigLayer) -> Layers:
    return Layers(config, None)


HOW_TO_CHANGE = [
    ("flag", resolve(layers(), {}, Flag(60.0)), "Run it again with a longer --timeout."),
    (
        "policy",
        resolve(layers(), {}, None, None, {"timeout": 60.0}),
        "Policy caps it (TROUPE_POLICY_MAX_RUN_TIMEOUT): only a change to that policy raises it.",
    ),
    (
        "actor",
        resolve(layers(actor={"timeout": "2h"}), {}),
        "Raise actors.coder.runs.timeout, or run it again with --timeout <longer>.",
    ),
    (
        "theatre, of no actor",
        resolve(no_actor(ConfigLayer("theatre", {"timeout": "2h"}, ("theatre", "runs"))), {}),
        "Raise theatre.runs.timeout, or run it again with --timeout <longer>.",
    ),
]


@pytest.mark.parametrize(
    ("resolved", "fix"), [h[1:] for h in HOW_TO_CHANGE], ids=[h[0] for h in HOW_TO_CHANGE]
)
def test_the_run_timeouts_whole_fix_for_each_source(resolved: ResolvedLimits, fix: str) -> None:
    assert how_to_change(resolved, "run_timeout") == fix


def test_a_limit_other_than_the_run_timeouts_fix_offers_no_flag() -> None:
    resolved = resolve(layers(actor={"transcriptMax": "2GiB"}), {})
    assert how_to_change(resolved, "transcript_max_bytes") == (
        "Raise actors.coder.runs.transcriptMax."
    )


def test_a_limits_source_details_name_what_set_it() -> None:
    resolved = resolve(layers(actor={"timeout": "2h"}), {})
    assert source_details(resolved, "run_timeout") == {
        "source": "actor",
        "setBy": "actors.coder.runs.timeout",
    }


# perform's resolution and its refusals, whole (#760).


def test_the_environment_gives_both_its_settings_and_its_policys_ceilings() -> None:
    env = {"TROUPE_SETTING_RUN_TIMEOUT": "2h", "TROUPE_POLICY_MAX_RUN_TIMEOUT": "3h"}
    assert run_limits.read_env(env) == run_limits.FromEnv({"timeout": 7200.0}, {"timeout": 10800})


def test_an_actor_steps_limits_stand_on_a_callers_own() -> None:
    resolved = run_limits.resolved_for(
        layers(), run_limits.FromEnv(), None, RunLimits(run_timeout=5.0)
    )
    assert resolved["run_timeout"] == ResolvedLimit(5.0, "caller")


def test_a_malformed_layers_refusal_names_the_actor_where_and_whats_valid() -> None:
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(layers(actor={"stderrMax": "lots"}), run_limits.FromEnv(), None)
    error = caught.value
    assert error.problem == "actors.coder.runs.stderrMax isn't a size, so coder can't run."
    assert error.fix == (
        f"Set actors.coder.runs.stderrMax to {limit_settings.SIZE_FORM}, or unset it for the next "
        "layer's."
    )
    assert error.details["actor"] == "coder"


def test_a_malformed_layer_of_no_actor_is_refused_for_the_actor() -> None:
    theatre = ConfigLayer("theatre", {"stderrMax": "lots"}, ("theatre", "runs"))
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(no_actor(theatre), run_limits.FromEnv(), None)
    assert caught.value.problem == "theatre.runs.stderrMax isn't a size, so the actor can't run."
    assert caught.value.details["actor"] == "the actor"


def test_a_value_beyond_its_ceiling_at_the_start_says_the_actor_cant_run() -> None:
    from_env = run_limits.FromEnv(ceilings={"timeout": 3600.0})
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(layers(actor={"timeout": "2h"}), from_env, None)
    assert caught.value.problem == (
        "actors.coder.runs.timeout is 2h, beyond the 1h TROUPE_POLICY_MAX_RUN_TIMEOUT allows, so "
        "coder can't run."
    )
    assert caught.value.fix == (
        "Set actors.coder.runs.timeout to 1h or less: only a change to "
        "TROUPE_POLICY_MAX_RUN_TIMEOUT raises it."
    )


def test_a_value_beyond_its_ceiling_of_no_actor_is_refused_for_the_actor() -> None:
    theatre = ConfigLayer("theatre", {"timeout": "2h"}, ("theatre", "runs"))
    from_env = run_limits.FromEnv(ceilings={"timeout": 3600.0})
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(no_actor(theatre), from_env, None)
    assert caught.value.details["actor"] == "the actor"
    assert caught.value.problem.endswith(", so the actor can't run.")


def test_policy_requiring_fail_fast_says_whats_required_and_its_ceiling_is_true() -> None:
    from_env = run_limits.FromEnv({}, {"failFastOnAuthRetry": True})
    with pytest.raises(TroupeError) as caught:
        run_limits.resolved_for(layers(actor={"failFastOnAuthRetry": False}), from_env, None)
    error = caught.value
    assert error.problem == (
        "actors.coder.runs.failFastOnAuthRetry is false, but "
        "TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY requires it, so coder can't run."
    )
    assert error.fix == (
        "Unset actors.coder.runs.failFastOnAuthRetry, or set it to true: policy decides this one."
    )
    assert error.details["ceiling"] == "true"


def test_a_carried_on_run_of_no_actor_is_refused_for_the_actor() -> None:
    recorded = ResolvedLimits(
        {
            **ResolvedLimits.given(RunLimits()).by_limit,
            "run_timeout": ResolvedLimit(7200.0, "theatre", "theatre.runs.timeout"),
        }
    )
    with pytest.raises(TroupeError) as caught:
        run_limits.carried(recorded, run_limits.FromEnv(ceilings={"timeout": 3600.0}))
    assert caught.value.details["actor"] == "the actor"
    assert "so the actor can't carry on" in caught.value.problem
