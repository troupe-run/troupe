"""Run limits in config: the ``runs`` group on the theatre, an actor and a flow's actor step,
checked when config is set or swept (spec: config, "The theatre, an actor and a flow's actor step
take run limits"; run-limits, "A malformed run limit is refused, never a fall-through", "The cancel
grace has a floor"; run-limits design D1, D2, D6; flow-steps-map design D2: a step's run timeout is
its timeout)."""

from typing import Any

import pytest

from flowmaps import as_map
from troupe.core.config.kinds import Problem, problems
from troupe.core.runners.limit_settings import DURATION_FORM, SIZE_FORM

CODER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
}


def _found(config: dict[str, Any]) -> list[Problem]:
    return problems(config, touched=())


def _actor(**runs: object) -> dict[str, Any]:
    return {"actors": {"coder": {**CODER, "runs": runs}}}


def _theatre(**runs: object) -> dict[str, Any]:
    return {"theatre": {"runs": runs}}


def _flow(step: dict[str, Any]) -> dict[str, Any]:
    return {"actors": {"coder": CODER}, "flows": {"review": as_map([step])}}


def test_an_actor_with_every_run_limit_is_valid() -> None:
    assert (
        _found(
            _actor(
                timeout="3h",
                startTimeout="1m",
                silenceAnnounce="2m",
                cancelGrace="30s",
                transcriptMax="2GiB",
                stderrMax="4MiB",
                failFastOnAuthRetry=False,
            )
        )
        == []
    )


def test_the_theatre_and_an_actor_step_take_run_limits() -> None:
    assert _found(_theatre(timeout="2h", transcriptMax="512MiB")) == []
    assert _found(_flow({"actor": "coder", "timeout": "2h", "runs": {"startTimeout": "1m"}})) == []


def test_a_steps_runs_timeout_is_refused_with_the_fix_that_sets_its_timeout() -> None:
    [found] = _found(_flow({"actor": "coder", "runs": {"timeout": "2h"}}))
    assert found.path == ("flows", "review", "steps", "coder", "runs", "timeout")
    assert found.rule == "step coder's runs.timeout: a step's run timeout is its timeout"
    assert found.fix == (
        "troupe config set flows.review.steps.coder.timeout 2h, and unset "
        "flows.review.steps.coder.runs.timeout"
    )


@pytest.mark.parametrize(("value", "problem"), [("3hours", "isn't a"), ("0s", "isn't longer")])
def test_an_actors_timeout_that_isnt_a_duration_is_refused_naming_its_path_and_the_form(
    value: str, problem: str
) -> None:
    [found] = _found(_actor(timeout=value))
    assert found.path == ("actors", "coder", "runs", "timeout")
    assert found.rule.startswith(f"it {problem}")
    assert DURATION_FORM in found.rule
    assert value not in found.rule.split(": it takes")[0]
    assert "actors.coder.runs.timeout" in found.fix


def test_a_field_runs_doesnt_take_is_refused_listing_the_fields_it_does() -> None:
    [found] = _found(_theatre(maxTimeout="2h"))
    assert found.path == ("theatre", "runs", "maxTimeout")
    assert "isn't a run limit: runs takes timeout, startTimeout" in found.rule
    assert "failFastOnAuthRetry" in found.rule


def test_a_decimal_size_unit_is_refused_naming_the_binary_unit() -> None:
    [found] = _found(_theatre(transcriptMax="500MB"))
    assert "use the binary unit MiB" in found.rule
    assert SIZE_FORM in found.rule
    assert "500" not in found.rule


@pytest.mark.parametrize(
    ("config", "path"),
    [
        (_actor(cancelGrace="5s"), ("actors", "coder", "runs", "cancelGrace")),
        (_theatre(cancelGrace="5s"), ("theatre", "runs", "cancelGrace")),
        (
            _flow({"actor": "coder", "runs": {"cancelGrace": "5s"}}),
            ("flows", "review", "steps", "coder", "runs", "cancelGrace"),
        ),
    ],
    ids=["actor", "theatre", "step"],
)
def test_a_cancel_grace_below_the_floor_is_refused_at_every_layer_naming_the_floor(
    config: dict[str, Any], path: tuple[str, ...]
) -> None:
    [found] = _found(config)
    assert found.path == path
    assert "below the floor of 10s" in found.rule


def test_fail_fast_given_as_text_is_refused() -> None:
    [found] = _found(_actor(failFastOnAuthRetry="no"))
    assert "isn't true or false" in found.rule


def test_a_steps_malformed_run_timeout_is_refused_naming_the_step() -> None:
    [found] = _found(_flow({"actor": "coder", "timeout": "soon"}))
    assert found.path == ("flows", "review", "steps", "coder", "timeout")
    assert found.rule.startswith("step coder's timeout isn't a duration")


def test_a_tool_step_cant_take_run_limits() -> None:
    [found] = _found(_flow({"tool": "wait", "with": {"for": "1h"}, "runs": {"timeout": "1h"}}))
    assert found.path == ("flows", "review", "steps", "wait", "runs")
    assert "is a tool step with runs" in found.rule
    assert "only an actor step takes runs" in found.rule


TAKES = (
    "timeout, startTimeout, silenceAnnounce, cancelGrace, transcriptMax, stderrMax, "
    "failFastOnAuthRetry"
)


def test_each_field_runs_doesnt_take_is_refused_with_the_fix_to_unset_it() -> None:
    found = _found(_theatre(maxTimeout="2h", minTimeout="1m"))
    assert [(problem.path, problem.fix) for problem in found] == [
        (
            ("theatre", "runs", "maxTimeout"),
            f"Unset theatre.runs.maxTimeout, and set one of {TAKES}.",
        ),
        (
            ("theatre", "runs", "minTimeout"),
            f"Unset theatre.runs.minTimeout, and set one of {TAKES}.",
        ),
    ]


def test_a_malformed_field_after_a_valid_one_is_still_refused() -> None:
    [found] = _found(_actor(timeout="3h", stderrMax="lots"))
    assert found.path == ("actors", "coder", "runs", "stderrMax")


def test_fail_fast_given_as_the_text_true_is_refused_in_config_naming_true_or_false() -> None:
    [found] = _found(_actor(failFastOnAuthRetry="true"))
    assert found.rule == "it isn't true or false: it takes true or false"


def test_the_theatres_runs_problems_are_named_beside_its_others() -> None:
    found = _found({"theatre": {"$schema": "x", "runs": {"timeout": "soon"}}})
    assert [problem.path for problem in found] == [
        ("theatre", "$schema"),
        ("theatre", "runs", "timeout"),
    ]
