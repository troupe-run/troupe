"""The flows config kind: its rules, its file, and how renames treat it (spec: flows, config-files,
config-renames; actor-sequences design D1)."""

from typing import Any

import pytest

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
        "flows": {"review": {"steps": list(steps)}},
    }


# Requirement: A flow is a config kind of its own


def test_a_flow_of_known_worktree_actors_is_valid() -> None:
    check(config({"actor": "writer"}, {"actor": "reviewer", "direction": "review it"}))


def test_a_flow_naming_the_same_actor_twice_is_valid() -> None:
    check(config({"actor": "writer"}, {"actor": "reviewer"}, {"actor": "writer"}))


def test_a_steps_approvers_follow_an_actors_rules() -> None:
    check(config({"actor": "writer", "approvers": ["director"]}))
    found = problems(config({"actor": "writer", "approvers": ["troupe"]}))
    assert [p.path for p in found] == [("flows", "review", "steps")]
    assert "step 1 (writer)'s approvers" in found[0].rule


# Requirement: A flow's steps must be performable


def test_a_step_naming_a_missing_actor_is_refused_naming_flow_step_and_rule() -> None:
    with pytest.raises(TroupeError) as caught:
        check(config({"actor": "writer"}, {"actor": "nobody"}))
    assert caught.value.code == "config.invalid"
    assert caught.value.details["path"] == ["flows", "review", "steps"]
    assert "step 2 (nobody) names an actor config doesn't have" in caught.value.problem


def test_removing_an_actor_a_flow_uses_leaves_config_invalid_naming_the_flow() -> None:
    whole = config({"actor": "writer"})
    del whole["actors"]["writer"]
    [found] = problems(whole)
    assert found.path == ("flows", "review", "steps")
    assert found.related == (("actors", "writer"),)


def test_a_step_whose_actor_works_in_the_theatre_is_refused() -> None:
    found = problems(
        config({"actor": "writer"}, writer={**WRITER, "workspace": "theatre"}, reviewer=REVIEWER)
    )
    assert [p.path for p in found] == [("flows", "review", "steps")]
    assert "works in the theatre" in found[0].rule
    assert found[0].related == (("actors", "writer", "workspace"),)


def test_an_empty_step_list_is_refused() -> None:
    found = problems(config())
    assert [p.path[:2] for p in found] == [("flows", "review")]


# Requirement: Flows and actors share one namespace


def test_a_flow_named_like_an_actor_is_refused_naming_both() -> None:
    whole = config({"actor": "writer"})
    whole["flows"] = {"writer": whole["flows"]["review"]}
    [found] = problems(whole)
    assert found.path == ("flows", "writer")
    assert found.related == (("actors", "writer"),)
    assert "an actor is named 'writer' too" in found.rule


# Requirement: Each flow is projected to its own file


def test_a_flow_is_written_to_its_own_file_with_its_steps_in_order() -> None:
    whole = config({"actor": "writer"}, {"actor": "reviewer", "direction": "review it"})
    files = render(whole)
    text = files[flow_file("review")].decode()
    assert text.startswith("# yaml-language-server: $schema=")
    assert "config/flow.schema.json" in text
    assert text.index("actor: writer") < text.index("actor: reviewer")
    assert "direction: review it" in text
    assert files[flow_file("review")] == render_flow(whole["flows"]["review"])


def test_a_flows_file_is_recognised_as_a_flow_file() -> None:
    kind = file_kind("flows/review.yaml")
    assert kind is not None
    assert kind.kind == "flows"
    assert files_of("flows", "review") == ("flows/review.yaml",)


# Requirement: Only a whole actor, runtime or flow can be renamed; An actor's rename carries the
# flows that name it


def test_a_flow_can_be_renamed() -> None:
    whole = config({"actor": "writer"})
    refuse_move(whole, ("flows", "check"), ("flows", "review"))
    after = apply(whole, change(whole, [(("flows", "check"), Rename(("flows", "review")))]))
    assert after["flows"] == {"check": {"steps": [{"actor": "writer"}]}}


def test_a_value_path_is_not_a_renameable_entity_naming_flows() -> None:
    with pytest.raises(TroupeError) as caught:
        refuse_move(config(), ("flows", "review", "x"), ("flows", "review", "steps"))
    assert caught.value.code == "config.move-not-entity"
    assert "flows.<name>" in caught.value.problem


def test_an_actors_rename_sets_every_flow_step_that_names_it() -> None:
    steps = [{"actor": "writer"}, {"actor": "reviewer"}, {"actor": "writer", "direction": "d"}]
    whole = config(*steps)
    entries = change(whole, [(("actors", "author"), Rename(("actors", "writer")))])
    renamed = [{"actor": "author"}, {"actor": "reviewer"}, {"actor": "author", "direction": "d"}]
    assert {
        "path": ["flows", "review", "steps"],
        "before": value_hash(steps),
        "after": renamed,
    } in (entries)
    after = apply(whole, entries)
    assert after["flows"]["review"]["steps"] == renamed
    check(after)


# spec: tools. Requirement: A step names an actor or a tool

WAIT_10M: dict[str, Any] = {"tool": "wait", "with": {"for": "10m"}}


def _rules(*steps: dict[str, Any]) -> list[str]:
    found = problems(config(*steps))
    assert all(p.path == ("flows", "review", "steps") for p in found)
    return [p.rule for p in found]


def test_a_flow_with_a_tool_step_between_two_actors_is_valid() -> None:
    check(config({"actor": "writer"}, WAIT_10M, {"actor": "reviewer"}))


def test_a_step_naming_both_an_actor_and_a_tool_is_refused_naming_the_step() -> None:
    assert _rules({"actor": "writer", "tool": "wait"}) == [
        "step 1 names both an actor and a tool: a step names exactly one of actor or tool"
    ]


def test_a_step_naming_neither_an_actor_nor_a_tool_is_refused_naming_the_step() -> None:
    assert _rules({"actor": "writer"}, {"with": {"for": "1m"}}) == [
        "step 2 names neither an actor nor a tool: a step names exactly one of actor or tool"
    ]


def test_approvers_on_a_tool_step_are_refused_as_a_tool_step_reaches_no_gate() -> None:
    assert _rules({**WAIT_10M, "approvers": ["director"]}) == [
        "step 1 (wait) is a tool step with approvers: a tool step changes no files, so it "
        "reaches no gate"
    ]


@pytest.mark.parametrize("tool", ["API KEY sk-123", {"name": "wait"}])
def test_a_tool_step_refusal_never_repeats_a_tool_value_that_isnt_a_name(tool: object) -> None:
    # Checked before the schema's pattern: a value not shaped like a name may be anything, a
    # secret included, so it's left out (config, "A refused config value is repeated nowhere").
    found = problems(config({"tool": tool, "direction": "x"}))
    rules = " ".join(p.rule for p in found)
    assert "step 1 is a tool step with direction" in rules
    assert "sk-123" not in rules
    assert "{" not in rules


def test_a_direction_on_a_tool_step_is_refused() -> None:
    [rule] = _rules({**WAIT_10M, "direction": "wait a bit"})
    assert rule.startswith("step 1 (wait) is a tool step with direction")


# spec: tools. Requirement: There are four tool names


def test_a_tool_that_doesnt_exist_is_refused_naming_the_four() -> None:
    assert _rules({"tool": "run"}) == [
        "step 1 (run): no tool named run; tools are wait, wait-until, ask, wait-for"
    ]


def test_a_tool_not_built_yet_is_refused_naming_wait() -> None:
    assert _rules({"tool": "ask"}) == [
        "step 1 (ask): ask isn't available yet: this troupe has wait"
    ]


# spec: tools. Requirement: A tool step's inputs are checked when the flow is set or swept


def test_a_duration_in_words_is_refused_naming_the_field_and_form_without_the_value() -> None:
    [rule] = _rules({"tool": "wait", "with": {"for": "soon"}})
    assert rule.startswith("step 1 (wait)'s with.for isn't a duration: it takes a duration")
    assert "10m" in rule
    assert "1h30m" in rule
    assert "soon" not in rule


def test_a_missing_required_input_is_refused_naming_it() -> None:
    [rule] = _rules({"tool": "wait"})
    assert rule.startswith("step 1 (wait)'s with.for is required")


def test_an_input_wait_doesnt_take_is_refused_naming_what_it_takes() -> None:
    assert _rules({"tool": "wait", "with": {"for": "10m", "until": "09:00"}}) == [
        "step 1 (wait)'s with.until: wait doesn't take until (it takes for)"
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
