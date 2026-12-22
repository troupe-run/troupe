"""A rehearsed tool step as the CLI shows it: its tool and inputs, read as every surface reads them
(an ask's answer by its type), and a line for each thing its start would resolve (spec: tools,
"Rehearsing a flow shows its tool steps"; rehearse-every-cue design D6; ask-inputs-text D7)."""

from typing import Any

from troupe.cli.rehearsal_lines import tool_lines

QUESTION = "https://troupe.run/protocol/question.schema.json#/$defs/"
VALUE = "https://troupe.run/protocol/value.schema.json#/$defs/"
LIMIT = {"timeout": 7200, "timeoutSource": "step"}
"""A tool step's limit: its deadline takes its timeout exit (step-exits design D9)."""
ENDPOINT = {"value": "https://api.github.com", "source": "default"}
NOTICE = {
    "code": "wait-for.no-such-pr",
    "problem": "wait-for can't wait for PR #12: there's no origin remote.",
    "fix": "Add one.",
}


def _ask(**more: Any) -> dict[str, Any]:  # noqa: ANN401
    inputs = {
        "headline": {"shape": QUESTION + "headline", "data": "Ship it?"},
        "answer": {"shape": VALUE + "declaration", "data": {"type": "yes-no"}},
        "recommendation": {
            "shape": QUESTION + "recommendation",
            "data": {"answer": "yes", "rationale": "It's green."},
        },
        "detail": {"shape": QUESTION + "detail", "data": ["one", {"url": "https://x.test"}]},
    }
    return {
        "tool": {"name": "ask", "inputs": inputs},
        "to": {"role": "director", "source": "theatre"},
        **more,
    }


def _wait_for(source: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    inputs = {
        "source": {"type": "text", "value": "github"},
        "pr": {"type": "number", "value": 12},
    }
    return {"tool": {"name": "wait-for", "inputs": inputs}, "source": source, **more}


def test_an_asks_answer_recommendation_and_detail_read_by_their_shape() -> None:
    [first, *_] = tool_lines(_ask())
    assert first == (
        "would run the tool ask (answer yes-no, detail 2 items, headline Ship it?, "
        "recommendation yes (It's green.))"
    )


def test_an_ask_with_a_choice_shows_its_options_and_the_recommended_label() -> None:
    # spec: tools, "Rehearsing an ask with a choice and a recommendation"; ask-inputs-text D7.
    ask = _ask()
    choice = {"type": "choice", "options": [{"label": "ship"}, {"label": "hold"}]}
    ask["tool"]["inputs"]["answer"]["data"] = choice
    ask["tool"]["inputs"]["recommendation"]["data"]["answer"] = "ship"
    first = tool_lines(ask)[0]
    assert "answer choice: ship, hold," in first
    assert "recommendation ship (It's green.)" in first


def test_an_ask_with_one_detail_says_item_not_items() -> None:
    ask = _ask()
    ask["tool"]["inputs"]["detail"]["data"] = ["one"]
    assert "detail 1 item," in tool_lines(ask)[0]


def test_an_ask_shows_its_role_and_no_limit() -> None:
    assert tool_lines(_ask())[1:] == ["  to: director (theatre)", "  timeout: none"]


def test_an_ask_shows_its_limit_with_each_settings_source() -> None:
    assert tool_lines(_ask(timeout=LIMIT))[2] == "  timeout: 2h (step), then exits timeout"


def test_a_step_id_is_shown_first() -> None:
    lines = tool_lines({"tool": {"name": "wait", "inputs": {}}, "id": "pause"})
    assert lines == ["would run the tool wait", "  id: pause"]


def test_a_wait_shows_no_limit_line() -> None:
    assert tool_lines({"tool": {"name": "wait", "inputs": {}}}) == ["would run the tool wait"]


def test_a_wait_for_shows_its_source_repository_and_credential() -> None:
    source = {
        "name": "github",
        "endpoint": ENDPOINT,
        "repository": {"value": "troupe-run/website", "source": "step"},
        "credential": {
            "env": {"value": "GITHUB_TOKEN", "source": "default"},
            "set": True,
            "login": {"value": "gh", "source": "theatre"},
        },
    }
    assert tool_lines(_wait_for(source, timeout=LIMIT))[1:] == [
        "  timeout: 2h (step), then exits timeout",
        "  source: github at https://api.github.com (default)",
        "  repository: troupe-run/website (step)",
        "  credential: GITHUB_TOKEN (default, set), else the gh login (theatre, not asked in a "
        "rehearsal)",
    ]


def test_a_wait_for_on_the_origin_remote_says_so() -> None:
    source = {
        "name": "github",
        "endpoint": ENDPOINT,
        "repository": {"value": "https://github.com/troupe-run/troupe.git", "source": "remote"},
    }
    lines = tool_lines(_wait_for(source))
    assert "  repository: https://github.com/troupe-run/troupe.git (origin remote)" in lines


def test_a_variable_the_environment_names_is_shown_by_what_named_it() -> None:
    credential = {
        "env": {"namedBy": "TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV", "source": "env"},
        "set": False,
    }
    lines = tool_lines(
        _wait_for({"name": "github", "endpoint": ENDPOINT, "credential": credential})
    )
    assert lines[-1] == (
        "  credential: the variable TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV names (env, not set)"
    )


def test_a_wait_for_that_would_fail_says_so_with_its_code() -> None:
    source = {"name": "github", "endpoint": ENDPOINT, "notice": {"would": "fail", "notice": NOTICE}}
    assert tool_lines(_wait_for(source))[-1] == (
        "  would fail: wait-for.no-such-pr: wait-for can't wait for PR #12: there's no origin "
        "remote."
    )


def test_a_source_an_earlier_step_names_is_said_to_be_resolved_later() -> None:
    lines = tool_lines(_wait_for({}))
    assert lines[-1] == "  source: from an earlier step's output, resolved when the step starts"
