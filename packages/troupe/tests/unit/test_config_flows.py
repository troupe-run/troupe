"""The flows config kind: its rules, its file, and how renames treat it (spec: flows, config-files,
config-renames; actor-sequences design D1; flow-steps-map design D10). Each flow is written as its
steps in the order they run (``flowmaps.as_map``), each step named for its actor or tool."""

from pathlib import Path
from typing import Any

import pytest

from declarations import declared
from flowmaps import as_map
from troupe.core.config.changes import Rename, apply, change, value_hash
from troupe.core.config.kinds import check, file_kind, flow_file, problems
from troupe.core.config.moves import files_of, refuse_move
from troupe.core.config.projection import render, render_flow
from troupe.core.errors import TroupeError

OPTIONS: dict[str, Any] = {"script": {"steps": [{"exit": 0}]}}
WRITER: dict[str, Any] = {
    "runner": "scripted",
    "options": OPTIONS,
    "expect": [],
    "workspace": "worktree",
}
REVIEWER: dict[str, Any] = {"runner": "scripted", "options": OPTIONS, "expect": []}


def config(*steps: dict[str, Any], **actors: dict[str, Any]) -> dict[str, Any]:
    return {
        "actors": actors or {"writer": WRITER, "reviewer": REVIEWER},
        "flows": {"review": as_map(steps)},
    }


# Requirement: A flow is a config kind of its own


def test_a_flow_of_known_worktree_actors_is_valid() -> None:
    check(config({"actor": "writer"}, {"actor": "reviewer", "direction": "review it"}))


def test_a_flow_naming_the_same_actor_twice_is_valid() -> None:
    check(config({"actor": "writer"}, {"actor": "reviewer"}, {"actor": "writer"}))


def test_a_steps_approvers_are_refused_saying_an_approval_is_a_step() -> None:
    found = problems(config({"actor": "writer", "approvers": ["director"]}))
    assert [(p.path, p.rule, p.fix) for p in found] == [
        (
            ("flows", "review", "steps", "writer", "approvers"),
            "step writer's approvers: a step has no approvers: an approval is a step whose exits "
            "are its outcomes",
            "Unset flows.review.steps.writer.approvers, and add a step that approves, as the "
            "audition's review flow does (troupe init --audition).",
        )
    ]


def test_a_steps_id_and_actor_are_refused_naming_the_field_that_replaces_each() -> None:
    whole = {
        "actors": {"writer": WRITER},
        "flows": {"review": {"steps": {"write": {"actor": "writer", "id": "write"}}}},
    }
    assert [(p.path, p.fix) for p in problems(whole)] == [
        (
            ("flows", "review", "steps", "write", "actor"),
            "Set flows.review.steps.write.performer to the actor, and unset "
            "flows.review.steps.write.actor.",
        ),
        (
            ("flows", "review", "steps", "write", "id"),
            "Unset flows.review.steps.write.id: the step is named write.",
        ),
    ]


def test_a_list_of_steps_is_refused_with_the_map_that_replaces_it() -> None:
    whole = {
        "actors": {"writer": WRITER, "reviewer": REVIEWER},
        "flows": {"review": {"steps": [{"actor": "writer"}, {"actor": "reviewer", "id": "rev"}]}},
    }
    [problem] = problems(whole)
    assert problem.path == ("flows", "review", "steps")
    assert problem.rule == (
        "steps is a map of steps by id, each going on to the one its next names, not a list"
    )
    assert problem.fix.endswith(
        '{"start": "writer", "steps": {"writer": {"performer": "writer", "next": "rev"}, '
        '"rev": {"performer": "reviewer"}}}'
    )


# Requirement: A flow's steps must be performable


def test_a_step_naming_a_missing_actor_is_refused_naming_flow_step_and_rule() -> None:
    with pytest.raises(TroupeError) as caught:
        check(config({"actor": "writer"}, {"actor": "nobody"}))
    assert caught.value.code == "config.invalid"
    assert caught.value.details["path"] == ["flows", "review", "steps", "nobody", "performer"]
    assert (
        "step nobody's performer nobody isn't an actor or a role config has" in caught.value.problem
    )


def test_removing_an_actor_a_flow_uses_leaves_config_invalid_naming_the_flow() -> None:
    whole = config({"actor": "writer"})
    del whole["actors"]["writer"]
    [found] = problems(whole)
    assert found.path == ("flows", "review", "steps", "writer", "performer")
    assert found.related == (("actors", "writer"), ("roles", "writer"))


def test_a_step_whose_actor_works_in_the_theatre_is_refused() -> None:
    found = problems(
        config({"actor": "writer"}, writer={**WRITER, "workspace": "theatre"}, reviewer=REVIEWER)
    )
    assert [p.path for p in found] == [("flows", "review", "steps", "writer", "performer")]
    assert "works in the theatre" in found[0].rule
    assert found[0].related == (("actors", "writer", "workspace"),)


def test_a_flow_of_no_steps_is_refused() -> None:
    found = problems({"actors": {"writer": WRITER}, "flows": {"review": {"steps": {}}}})
    assert [p.path for p in found] == [("flows", "review", "steps")]


# Requirement: Each flow is projected to its own file


def test_a_flow_is_written_to_its_own_file_with_its_start_then_its_steps() -> None:
    whole = config({"actor": "writer"}, {"actor": "reviewer", "direction": "review it"})
    files = render(whole)
    text = files[flow_file("review")].decode()
    assert text.startswith("# yaml-language-server: $schema=")
    assert "config/flow.schema.json" in text
    assert text.index("start: writer") < text.index("steps:")
    assert "performer: writer" in text
    assert "next: reviewer" in text
    assert "performer: reviewer" in text
    assert "direction: review it" in text
    assert files[flow_file("review")] == render_flow(whole["flows"]["review"])


def test_a_flows_file_is_recognised_as_a_flow_file() -> None:
    kind = file_kind("flows/review.yaml")
    assert kind is not None
    assert kind.kind == "flows"
    assert files_of("flows", "review") == ("flows/review.yaml",)


# Requirement: Only a whole actor, runtime, flow, role or person can be renamed; An actor's rename
# carries the flows that name it


def test_a_flow_can_be_renamed() -> None:
    whole = config({"actor": "writer"})
    refuse_move(whole, ("flows", "check"), ("flows", "review"))
    after = apply(whole, change(whole, [(("flows", "check"), Rename(("flows", "review")))]))
    assert after["flows"] == {
        "check": {"start": "writer", "steps": {"writer": {"performer": "writer"}}}
    }


def test_a_value_path_is_not_a_renameable_entity_naming_flows() -> None:
    with pytest.raises(TroupeError) as caught:
        refuse_move(config(), ("flows", "review", "x"), ("flows", "review", "steps"))
    assert caught.value.code == "config.move-not-entity"
    assert "flows.<name>" in caught.value.problem


def test_an_actors_rename_sets_the_performer_of_every_step_it_performs() -> None:
    whole = config(
        {"actor": "writer"}, {"actor": "reviewer"}, {"actor": "writer", "direction": "d"}
    )
    entries = change(whole, [(("actors", "author"), Rename(("actors", "writer")))])
    carried = [entry for entry in entries if "renamedFrom" not in entry]
    assert carried == [
        {
            "path": ["flows", "review", "steps", step, "performer"],
            "before": value_hash("writer"),
            "after": "author",
        }
        for step in ("writer", "writer-2")
    ]
    after = apply(whole, entries)
    assert after["flows"]["review"]["steps"]["writer"] == {
        "performer": "author",
        "next": "reviewer",
    }
    assert after["flows"]["review"]["steps"]["writer-2"] == {
        "performer": "author",
        "direction": "d",
    }
    check(after)


# spec: tools. Requirement: A step names an actor or a tool

WAIT_10M: dict[str, Any] = {"tool": "wait", "with": {"for": "10m"}}


def _rules(*steps: dict[str, Any]) -> list[str]:
    found = problems(config(*steps))
    assert all(p.path[:3] == ("flows", "review", "steps") and len(p.path) > 3 for p in found)
    return [p.rule for p in found]


def test_a_flow_with_a_tool_step_between_two_actors_is_valid() -> None:
    check(config({"actor": "writer"}, WAIT_10M, {"actor": "reviewer"}))


def test_a_step_naming_both_a_performer_and_a_tool_is_refused_naming_the_step() -> None:
    assert _rules({"performer": "writer", "tool": "wait"}) == [
        "step writer names both a performer and a tool: a step names exactly one of performer or "
        "tool"
    ]


def test_a_step_naming_neither_a_performer_nor_a_tool_is_refused_naming_the_step() -> None:
    assert _rules({"actor": "writer"}, {"id": "later", "with": {"for": "1m"}}) == [
        "step later names neither a performer nor a tool: a step names exactly one of performer "
        "or tool"
    ]


def test_approvers_on_a_tool_step_are_refused_as_on_any_step() -> None:
    assert _rules({**WAIT_10M, "approvers": ["director"]}) == [
        "step wait's approvers: a step has no approvers: an approval is a step whose exits are "
        "its outcomes"
    ]


def test_an_actor_steps_tools_name_each_problem_with_the_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with declared(tmp_path, monkeypatch, not_mid_step=("wait-for",)):
        found = _rules({"actor": "writer", "tools": ["wait", "wait-for", "wait", "run", "wait"]})
    assert found == [
        "step writer's tools: wait-for can't be called mid-step yet; wait, wait-until, ask can",
        "step writer's tools: wait is listed twice; list each tool once",
        "step writer's tools: no tool named run; tools an agent can be offered are wait, "
        "wait-until, ask",
    ]


def test_an_actor_step_with_tools_it_can_be_offered_is_valid() -> None:
    check(
        config(
            {"actor": "writer", "tools": ["wait-until", "ask", "wait", "wait-for"]},
            {"actor": "reviewer", "tools": []},
        )
    )


def test_tools_on_a_tool_step_are_refused_as_a_tool_step_takes_none() -> None:
    assert _rules({**WAIT_10M, "id": "pause", "tools": ["wait"]}) == [
        "step pause (wait) is a tool step with tools: a tool step takes no tools: an actor step's "
        "tools are what its agent can call mid-step"
    ]


@pytest.mark.parametrize("tool", ["API KEY sk-123", {"name": "wait"}])
def test_a_tool_step_refusal_never_repeats_a_tool_value_that_isnt_a_name(tool: object) -> None:
    # Checked before the schema's pattern: a value not shaped like a name may be anything, a
    # secret included, so it's left out (config-commands, "A refused config value is repeated
    # nowhere").
    found = problems(config({"id": "pause", "tool": tool, "direction": "x"}))
    rules = " ".join(p.rule for p in found)
    assert "step pause is a tool step with direction" in rules
    assert "sk-123" not in rules
    assert "{" not in rules


def test_a_direction_on_a_tool_step_is_refused() -> None:
    [rule] = _rules({**WAIT_10M, "direction": "wait a bit"})
    assert rule.startswith("step wait is a tool step with direction")


# spec: tools. Requirement: There are four tool names, all available


def test_a_tool_that_doesnt_exist_is_refused_naming_the_four() -> None:
    assert _rules({"id": "go", "tool": "run"}) == [
        "step go (run): no tool named run; tools are wait, wait-until, ask, wait-for"
    ]


def test_a_tool_not_built_yet_is_refused_naming_those_that_are(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with declared(tmp_path, monkeypatch, without=("wait-for",)):
        found = _rules({"tool": "wait-for"})
    assert found == [
        "step wait-for: wait-for isn't available yet: this troupe has wait, wait-until, ask"
    ]


# spec: tools. Requirement: A tool step's inputs are checked when the flow is set or swept


def test_a_duration_in_words_is_refused_naming_the_field_and_form_without_the_value() -> None:
    [rule] = _rules({"tool": "wait", "with": {"for": "soon"}})
    assert rule.startswith("step wait's with.for isn't a duration: it takes a duration")
    assert "10m" in rule
    assert "1h30m" in rule
    assert "soon" not in rule


def test_a_missing_required_input_is_refused_naming_it() -> None:
    [rule] = _rules({"tool": "wait"})
    assert rule.startswith("step wait's with.for is required")


def test_an_input_wait_doesnt_take_is_refused_naming_what_it_takes() -> None:
    assert _rules({"tool": "wait", "with": {"for": "10m", "until": "09:00"}}) == [
        "step wait's with.until: wait doesn't take until (it takes for)"
    ]


def test_refusing_a_tool_steps_input_records_nothing() -> None:
    with pytest.raises(TroupeError) as caught:
        check(config({"tool": "wait", "with": {"for": "10 minutes"}}))
    assert caught.value.code == "config.invalid"
    assert "10 minutes" not in caught.value.problem


# spec: tools. Requirement: wait waits for a duration


def test_a_thirty_day_wait_is_valid() -> None:
    check(config({"tool": "wait", "with": {"for": "30d"}}))


# spec: flows. Requirement: Only a flow's actor steps are checked as actors


def test_a_flow_of_a_wait_alone_is_valid() -> None:
    check(config({"tool": "wait", "with": {"for": "1h"}}))


def test_a_tool_step_after_the_last_actor_step_is_valid() -> None:
    check(config({"actor": "writer"}, {"tool": "wait", "with": {"for": "1m"}}))


def test_a_flows_file_keeps_a_tool_steps_with() -> None:
    whole = config({"actor": "writer"}, WAIT_10M)
    text = render_flow(whole["flows"]["review"]).decode("utf-8")
    assert "tool: wait" in text
    assert "for: 10m" in text


# spec: tools. wait-until's requirements, as config checks them


def _until(**given: object) -> dict[str, Any]:
    return {"tool": "wait-until", "with": given}


@pytest.mark.parametrize(
    "given",
    [
        {"until": "09:00"},
        {"until": "09:00:30"},
        {"until": "2026-12-12T09:00"},
        {"until": "2026-12-12T09:00+11:00"},
        {"until": "2026-12-12T09:00Z"},
        {"until": "09:00", "zone": "Europe/London"},
        {"until": "2026-12-12T09:00", "zone": "Europe/London"},
    ],
    ids=str,
)
def test_a_wait_until_of_either_form_is_valid(given: dict[str, object]) -> None:
    check(config({"actor": "writer"}, _until(**given)))


def test_until_in_neither_form_is_refused_naming_both_forms_without_the_value() -> None:
    [rule] = _rules(_until(until="9am"))
    assert rule.startswith(
        "step wait-until's with.until isn't in any of the forms it takes: it takes a time of "
        "day in the form HH:MM"
    )
    assert ", or a datetime in the form YYYY-MM-DDTHH:MM" in rule
    assert "9am" not in rule


def test_a_timestamp_that_doesnt_exist_is_refused_as_a_datetime() -> None:
    [rule] = _rules(_until(until="2026-02-30T09:00"))
    assert rule.startswith("step wait-until's with.until isn't a datetime")


def test_wait_until_without_until_is_refused_naming_it_as_required() -> None:
    [rule] = _rules(_until(zone="UTC"))
    assert rule.startswith("step wait-until's with.until is required")


def test_a_zone_beside_an_offset_is_refused_naming_zone_and_until() -> None:
    found = problems(
        config({"id": "monday", **_until(until="2026-12-12T09:00+11:00", zone="Europe/London")})
    )
    assert [(p.rule, p.fix) for p in found] == [
        (
            "step monday (wait-until)'s with.zone can't be given with an until that has an "
            "offset: the offset already fixes the instant",
            "Step monday: Take with.zone off, or give with.until without its offset.",
        )
    ]


def test_an_unknown_zone_is_refused_naming_the_iana_form_without_the_value() -> None:
    [rule] = _rules(_until(until="09:00", zone="Mars/Olympus"))
    assert rule == (
        "step wait-until's with.zone isn't a known zone (names are case-sensitive): it takes "
        "an IANA zone name, such as Europe/London or UTC"
    )


def test_an_unknown_zone_beside_an_offset_is_refused_for_the_zone_alone() -> None:
    assert _rules(_until(until="2026-12-12T09:00Z", zone="Mars/Olympus")) == [
        "step wait-until's with.zone isn't a known zone (names are case-sensitive): it takes "
        "an IANA zone name, such as Europe/London or UTC"
    ]


def test_a_flows_file_keeps_a_wait_untils_with_as_strings() -> None:
    whole = config({"actor": "writer"}, _until(until="2026-12-12T09:00:00Z", zone="UTC"))
    text = render_flow(whole["flows"]["review"]).decode("utf-8")
    assert "tool: wait-until" in text
    # Quoted, so YAML reads it back as the string written rather than as a timestamp.
    assert "until: '2026-12-12T09:00:00Z'" in text


# spec: questions. Requirement: An ask step is checked when the flow is set or swept

SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}
KEEP_OR_DISCARD = {"type": "choice", "options": [{"label": "Keep"}, {"label": "Discard"}]}


def test_a_flow_with_an_ask_step_is_valid() -> None:
    check(config({"tool": "ask", "with": SHIP}, {"actor": "reviewer"}))


def test_an_ask_step_with_every_field_is_valid() -> None:
    question = {
        **SHIP,
        "detail": [{"ref": "diff"}, {"path": "src/cli.py"}, {"url": "https://e.com/1"}],
        "recommendation": {"answer": "yes", "rationale": "the tests pass"},
        "to": "director",
    }
    check(config({"tool": "ask", "with": question}))


def test_an_ask_steps_headline_alone_is_refused_saying_a_question_needs_a_synopsis_or_detail() -> (
    None
):
    [rule] = _rules({"tool": "ask", "with": {"headline": "Ship?", "answer": {"type": "yes-no"}}})
    assert rule.startswith("step ask's with.synopsis is missing, and so is detail")
    assert "needs a synopsis or detail" in rule


def test_an_ask_step_with_no_with_is_refused_naming_the_headline_and_the_answer() -> None:
    rules = _rules({"tool": "ask"})
    assert any(rule.startswith("step ask's with.headline is required") for rule in rules)
    assert any(rule.startswith("step ask's with.answer is required") for rule in rules)


def test_a_recommendation_that_isnt_an_option_is_refused_naming_the_options_not_the_value() -> None:
    question = {
        **SHIP,
        "answer": KEEP_OR_DISCARD,
        "recommendation": {"answer": "Maybe", "rationale": "unsure"},
    }
    [rule] = _rules({"tool": "ask", "with": question})
    assert rule.startswith("step ask's with.recommendation.answer isn't an option")
    assert "Keep" in rule
    assert "Discard" in rule
    assert "Maybe" not in rule


def test_a_recommendation_outside_a_numbers_bounds_is_refused_naming_the_range_not_the_value() -> (
    None
):
    question = {
        **SHIP,
        "answer": {"type": "number", "max": 10},
        "recommendation": {"answer": 12, "rationale": "a dozen"},
    }
    [rule] = _rules({"tool": "ask", "with": question})
    assert rule.startswith("step ask's with.recommendation.answer")
    assert "10" in rule
    assert "12" not in rule


def test_an_ask_step_naming_a_role_that_isnt_declared_is_refused_naming_the_roles() -> None:
    [rule] = _rules({"id": "confirm", "tool": "ask", "with": {**SHIP, "to": "reviewer"}})
    assert rule == (
        "step confirm (ask)'s with.to isn't a declared role: it takes one of the declared roles: "
        "director"
    )


def test_an_ask_step_with_approvers_is_refused_as_any_step_is() -> None:
    [rule] = _rules({"tool": "ask", "with": SHIP, "approvers": ["director"]})
    assert rule.startswith("step ask's approvers: a step has no approvers")


def test_refusing_an_ask_step_records_nothing() -> None:
    with pytest.raises(TroupeError) as caught:
        check(config({"tool": "ask", "with": {**SHIP, "to": "reviewer"}}))
    assert caught.value.code == "config.invalid"


def test_the_flow_schemas_ask_role_is_a_role_name_never_troupe() -> None:
    from troupe.core import schemas

    flow = schemas.validator("https://troupe.run/protocol/config/flow.schema.json")
    for role in ("director", "qa"):
        assert flow.is_valid({"steps": {"ask": {"tool": "ask", "with": {**SHIP, "to": role}}}})
    for role in ("Reviewer", "troupe"):
        assert not flow.is_valid({"steps": {"ask": {"tool": "ask", "with": {**SHIP, "to": role}}}})
