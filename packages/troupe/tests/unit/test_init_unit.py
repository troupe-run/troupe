"""troupe init, and troupe init --audition, in the core (spec: init, auditions, client-protocol;
init-and-audition design D1, D2, D6, D8).

Its tests that start a process, open a socket or use a git theatre are in integration/test_init.py.
"""

from importlib.metadata import version

import pytest

from troupe.core import audition as auditions
from troupe.core import interim
from troupe.core.config.changes import apply, change
from troupe.core.config.kinds import check


def test_the_anthropic_audition_model_is_claude_haiku_5_5() -> None:
    # Claude's cheapest current model (anthropic-runner design D15); this pins the name only.
    assert auditions.ANTHROPIC_AUDITION_MODEL == "claude-haiku-5-5"


def test_the_scripted_init_event_reports_the_installed_runners_version() -> None:
    for actor in auditions.audition("scripted").actors.values():
        init_event = actor["options"]["script"]["steps"][0]["event"]
        assert init_event["runner"] == {
            "name": "scripted",
            "version": version("troupe-runner-scripted"),
        }


# Requirement: The audition's config is valid; every runner has one (design D6)


@pytest.mark.parametrize("runner", sorted(interim.RUNNERS))
def test_every_runner_troupe_knows_has_an_audition_whose_config_is_valid(runner: str) -> None:
    chosen = auditions.audition(runner)
    assert chosen.runner == runner
    after = apply({}, change({}, chosen.operations()))
    check(after)  # the actor and flow schemas, effects and the flow rules
    assert sorted(after["actors"]) == ["lead", "reviewer"]
    assert sorted(after["flows"]) == ["review"]


def test_no_runner_named_means_claude_code() -> None:
    assert auditions.audition(None).runner == "claude-code"


# Requirement: Every audition's actor waits for a person (spec: auditions; manual-gates decision 8;
# flow-steps-map design D7)


@pytest.mark.parametrize("runner", sorted(interim.RUNNERS))
def test_every_auditions_actor_waits_at_a_gate_for_director(runner: str) -> None:
    actors = auditions.audition(runner).actors
    assert list(actors) == ["lead", "reviewer"]
    assert [actor["approvers"] for actor in actors.values()] == [["director"], ["director"]]


# Requirement: The audition defines a review flow (spec: auditions; audition-flow design D1, D4;
# flow-steps-map design D7)


@pytest.mark.parametrize("runner", sorted(interim.RUNNERS))
def test_every_auditions_flow_lets_lead_through_and_waits_for_director_at_reviewer(
    runner: str,
) -> None:
    # A step sets no approvers: lead's own let troupe through, reviewer's wait for director.
    chosen = auditions.audition(runner)
    assert chosen.start == "lead"
    assert chosen.steps == {
        "lead": {"performer": "lead", "next": "reviewer"},
        "reviewer": {"performer": "reviewer", "direction": auditions.REVIEWER_DIRECTION},
    }


def test_the_flow_is_its_start_then_each_steps_values_on_their_own() -> None:
    # Each step its own group (flow-steps-map design D10), so a merge is step by step.
    operations = auditions.audition("scripted").operations()
    flows = [(path, value) for path, value in operations if path[0] == "flows"]
    assert flows == [
        (("flows", "review", "start"), "lead"),
        (("flows", "review", "steps", "lead", "performer"), "lead"),
        (("flows", "review", "steps", "lead", "next"), "reviewer"),
        (("flows", "review", "steps", "reviewer", "performer"), "reviewer"),
        (("flows", "review", "steps", "reviewer", "direction"), auditions.REVIEWER_DIRECTION),
    ]


# Requirement: Each runner's audition has a reviewer like its lead (spec: auditions; design D2)


@pytest.mark.parametrize("runner", sorted(set(interim.RUNNERS) - {"scripted"}))
def test_every_runners_reviewer_is_its_lead_but_for_the_reviewers_character(runner: str) -> None:
    actors = auditions.audition(runner).actors
    lead, reviewer = actors["lead"], actors["reviewer"]
    # Its approvers differ too: lead's let troupe through (flow-steps-map design D7).
    assert {**lead, "character": auditions.REVIEWER_CHARACTER, "approvers": ["director"]} == (
        reviewer
    )
    assert lead["character"] == auditions.CHARACTER
    assert auditions.REVIEWER_CHARACTER.strip()
    assert auditions.REVIEWER_CHARACTER != auditions.CHARACTER


# Requirement: The scripted reviewer rewrites the lead's file (spec: auditions; design D3)


def test_the_scripted_reviewer_rewrites_leads_file_with_other_content() -> None:
    actors = auditions.audition("scripted").actors
    writes = [actor["options"]["script"]["steps"][1]["writeFile"] for actor in actors.values()]
    assert writes == [
        {"path": auditions.FILE, "content": auditions.SCRIPTED_CONTENT},
        {"path": auditions.FILE, "content": auditions.SCRIPTED_REVIEWED_CONTENT},
    ]
    assert auditions.SCRIPTED_REVIEWED_CONTENT != auditions.SCRIPTED_CONTENT
    reviewer = actors["reviewer"]
    assert reviewer["effects"] == {"write": [auditions.FILE]}
    assert reviewer["expect"] == [auditions.FILE]
    assert "character" not in reviewer
    assert "workspace" not in reviewer
