"""A question's time limit in config: the ask step's and the theatre's settings (spec:
question-limits, "A question's time limit is set only in config"; config, "The theatre sets a
question's default time limit"; question-timeouts design D1, D3; flow-steps-map design D10). An ask
step's deadline takes its timeout exit, so the step takes no onTimeout, and config no longer checks
that a limit taking the recommendation has one (step-exits design D9)."""

from typing import Any

import pytest

from flowmaps import as_map
from troupe.core.config.kinds import Problem, problems

SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}
RECOMMENDED: dict[str, Any] = {**SHIP, "recommendation": {"answer": "yes", "rationale": "green"}}


def _config(*steps: dict[str, Any], theatre: dict[str, Any] | None = None) -> dict[str, Any]:
    whole: dict[str, Any] = {"flows": {"review": as_map(steps)}}
    if theatre is not None:
        whole["theatre"] = {"questions": theatre}
    return whole


def _ask(question: dict[str, Any] = SHIP, **limit: str) -> dict[str, Any]:
    return {"tool": "ask", **limit, "with": question}


def _found(config: dict[str, Any]) -> list[Problem]:
    return problems(config, touched=())


# Requirement: A question's time limit is set only in config


def test_an_ask_step_with_a_limit_and_its_timeout_exit_routed_is_valid() -> None:
    step = {**_ask(timeout="2d"), "next": {"yes": "land", "no": "discard", "timeout": "discard"}}
    assert _found(_config(step)) == []


@pytest.mark.parametrize("on_timeout", ["recommendation", "fail", "ignore"])
def test_an_ask_steps_on_timeout_is_refused_with_the_fix_that_routes_its_timeout_exit(
    on_timeout: str,
) -> None:
    whole: dict[str, Any] = {
        "flows": {"post": {"start": "confirm", "steps": {"confirm": _ask(RECOMMENDED)}}}
    }
    whole["flows"]["post"]["steps"]["confirm"]["onTimeout"] = on_timeout
    [found] = _found(whole)
    assert found.path == ("flows", "post", "steps", "confirm", "onTimeout")
    assert found.rule == (
        "step confirm (ask)'s onTimeout: a step's deadline takes its timeout exit, which next can "
        "route"
    )
    assert found.fix.endswith(
        "troupe config set flows.post.steps.confirm.next.timeout <step or end>"
    )
    assert on_timeout not in found.rule + found.fix


def test_an_ask_step_with_never_is_valid() -> None:
    assert _found(_config(_ask(timeout="never"), theatre={"timeout": "1h"})) == []


def test_a_limit_inside_the_question_is_refused_saying_it_goes_on_the_step() -> None:
    [found] = _found(_config(_ask({**SHIP, "timeout": "2d"})))
    assert found.rule.startswith("step ask's with.timeout isn't a field a question has")
    assert (
        "set on the step itself, beside tool: timeout, and its deadline takes the step's timeout "
        "exit" in found.rule
    )


@pytest.mark.parametrize(
    ("timeout", "problem"),
    [("soon", "isn't a duration"), ("0s", "isn't longer than zero"), ("10 miles", "isn't a")],
)
def test_a_steps_timeout_that_isnt_a_duration_is_refused_naming_the_form_and_never(
    timeout: str, problem: str
) -> None:
    [found] = _found(_config(_ask(timeout=timeout)))
    assert found.path == ("flows", "review", "steps", "ask", "timeout")
    assert found.rule.startswith(f"step ask's timeout {problem}")
    assert "a duration such as 90s, 10m, 1h30m or 2d" in found.rule
    assert "or never for no limit" in found.rule
    assert f" {timeout}" not in found.rule.split(": it takes")[0]
    assert timeout not in found.fix.replace("90s", "")


THEATRE_FORM = "a duration such as 90s, 10m, 1h30m or 2d, longer than zero"


@pytest.mark.parametrize(
    ("timeout", "problem"),
    [
        ("soon", "it isn't a duration"),
        ("0s", "it isn't longer than zero"),
        ("never", "it can't be never"),
        ("10 miles", "it isn't a duration"),
    ],
)
def test_a_theatre_timeout_that_isnt_a_duration_is_refused_naming_its_path(
    timeout: str, problem: str
) -> None:
    [found] = _found({"theatre": {"questions": {"timeout": timeout}}})
    assert found.path == ("theatre", "questions", "timeout")
    assert found.rule.startswith(problem)
    assert "or unset it for no limit" in found.fix
    if timeout != "never":  # never is a keyword the rule names, not a value it repeats
        # The form's own examples (90s contains 0s) aside, neither message repeats the value.
        for said in (found.rule, found.fix):
            assert timeout not in said.replace(THEATRE_FORM, "")


def test_a_theatre_on_timeout_it_doesnt_take_is_refused_naming_both() -> None:
    [found] = _found({"theatre": {"questions": {"onTimeout": "ignore"}}})
    assert found.path == ("theatre", "questions", "onTimeout")
    assert "'recommendation', 'fail'" in found.rule
    assert "ignore" not in found.rule


def test_the_theatres_limit_and_choice_are_valid_alone() -> None:
    theatre = {"questions": {"timeout": "2d", "onTimeout": "recommendation", "to": "director"}}
    assert _found({"theatre": theatre}) == []


# An ask step's limit no longer needs a recommendation: its deadline takes the timeout exit
# (step-exits design D9; the question-limits REMOVED requirement "A limit that takes a
# recommendation needs one")


def test_the_steps_limit_with_no_recommendation_is_valid() -> None:
    assert _found(_config(_ask(timeout="1h"))) == []


def test_the_theatres_on_timeout_doesnt_reach_an_ask_step_with_no_recommendation() -> None:
    theatre = {"timeout": "1h", "onTimeout": "recommendation"}
    assert _found(_config(_ask(), theatre=theatre)) == []


def test_a_step_that_opts_out_is_valid_under_the_theatres_limit() -> None:
    theatre = {"timeout": "1h", "onTimeout": "recommendation"}
    assert _found(_config(_ask(timeout="never"), theatre=theatre)) == []


def test_a_malformed_timeout_is_refused_once() -> None:
    [found] = _found(_config(_ask(timeout="soon")))
    assert "timeout isn't a duration" in found.rule


# Requirement: An actor's question settings are checked when they're set (config; mid-step-ask D6)


def _actor(questions: dict[str, Any]) -> dict[str, Any]:
    from configtesting import TESTER

    return {"actors": {"tester": {**TESTER, "tools": ["ask"], "questions": questions}}}


def test_an_actors_question_settings_are_valid_never_included() -> None:
    questions = {"to": "director", "timeout": "never", "onTimeout": "recommendation"}
    assert _found(_actor(questions)) == []
    assert _found(_actor({"timeout": "2d", "onTimeout": "fail"})) == []


@pytest.mark.parametrize(
    ("timeout", "problem"),
    [("soon", "it isn't a duration"), ("0s", "it isn't longer than zero")],
)
def test_an_actors_timeout_that_isnt_a_duration_is_refused_naming_its_path_and_never(
    timeout: str, problem: str
) -> None:
    [found] = _found(_actor({"timeout": timeout}))
    assert found.path == ("actors", "tester", "questions", "timeout")
    assert found.rule.startswith(problem)
    assert "or never for no limit" in found.rule
    assert "or unset it for the theatre's" in found.fix
    for said in (found.rule, found.fix):
        assert timeout not in said.replace(THEATRE_FORM, "")


def test_an_actors_role_that_isnt_declared_is_refused_naming_the_roles_without_repeating_it() -> (
    None
):
    [found] = _found(_actor({"to": "reviewers"}))
    assert found.path == ("actors", "tester", "questions", "to")
    assert found.rule == "it isn't a declared role: the roles declared are director"
    assert "reviewers" not in found.rule + found.fix
    assert found.related == (("roles", "reviewers"),)


def test_an_actors_on_timeout_it_doesnt_take_is_refused_naming_both() -> None:
    [found] = _found(_actor({"onTimeout": "ignore"}))
    assert found.path == ("actors", "tester", "questions", "onTimeout")
    assert "'recommendation', 'fail'" in found.rule
    assert "ignore" not in found.rule


def test_an_actors_question_settings_take_no_other_field() -> None:
    [found] = _found(_actor({"grace": "1h"}))
    assert found.path[:3] == ("actors", "tester", "questions")
