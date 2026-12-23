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


# No audition's actor has approvers (spec: actors, "An actor has no approvers")


@pytest.mark.parametrize("runner", sorted(interim.RUNNERS))
def test_no_auditions_actor_has_approvers(runner: str) -> None:
    # spec: actors, "An actor has no approvers" (remove-gates design D1)
    actors = auditions.audition(runner).actors
    assert list(actors) == ["lead", "reviewer"]
    assert all("approvers" not in actor for actor in actors.values())


# Requirement: The audition's review flow ends in an approval step (spec: auditions; audition-flow
# design D1, D4; flow-steps-map design D7; remove-gates design D8)

SYNOPSIS = "lead and reviewer changed your files in their worktrees."
OPTIONS = [
    {"label": "keep", "consequence": "applied to your files, unstaged"},
    {"label": "throw-away", "consequence": "worktrees removed, your files unchanged"},
]
APPROVE = {
    "tool": "ask",
    "with": {
        "to": "director",
        "headline": "Keep the flow's work?",
        "synopsis": SYNOPSIS,
        "detail": [{"ref": "diff"}],
        "answer": {"type": "choice", "options": OPTIONS},
    },
    "next": {"keep": "land", "throw-away": "discard"},
}


@pytest.mark.parametrize("runner", sorted(interim.RUNNERS))
def test_every_auditions_flow_runs_lead_then_reviewer_then_asks_director_to_keep_it(
    runner: str,
) -> None:
    # spec: auditions, "The flow's file": no actor has approvers, so lead's work goes on to
    # reviewer with no wait, and the flow waits once, at approve (remove-gates D2, D8).
    chosen = auditions.audition(runner)
    assert chosen.start == "lead"
    assert chosen.steps == {
        "lead": {"performer": "lead", "next": "reviewer"},
        "reviewer": {
            "performer": "reviewer",
            "direction": auditions.REVIEWER_DIRECTION,
            "next": "approve",
        },
        "approve": APPROVE,
    }


def test_the_approve_step_routes_no_timeout() -> None:
    # With no theatre-wide question limit, it waits until answered (remove-gates design D8).
    assert set(auditions.audition("scripted").steps["approve"]["next"]) == {"keep", "throw-away"}


def test_the_flow_is_its_start_then_each_steps_values_on_their_own() -> None:
    # Each step its own group (flow-steps-map design D10), so a merge is step by step.
    operations = auditions.audition("scripted").operations()
    flows = [(path, value) for path, value in operations if path[0] == "flows"]
    approve = ("flows", "review", "steps", "approve")
    assert flows == [
        (("flows", "review", "start"), "lead"),
        (("flows", "review", "steps", "lead", "performer"), "lead"),
        (("flows", "review", "steps", "lead", "next"), "reviewer"),
        (("flows", "review", "steps", "reviewer", "performer"), "reviewer"),
        (("flows", "review", "steps", "reviewer", "direction"), auditions.REVIEWER_DIRECTION),
        (("flows", "review", "steps", "reviewer", "next"), "approve"),
        ((*approve, "tool"), "ask"),
        ((*approve, "with", "to"), "director"),
        ((*approve, "with", "headline"), "Keep the flow's work?"),
        ((*approve, "with", "synopsis"), SYNOPSIS),
        ((*approve, "with", "detail"), [{"ref": "diff"}]),
        ((*approve, "with", "answer", "type"), "choice"),
        ((*approve, "with", "answer", "options"), OPTIONS),
        ((*approve, "next", "keep"), "land"),
        ((*approve, "next", "throw-away"), "discard"),
    ]


# Requirement: Each runner's audition has a reviewer like its lead (spec: auditions; design D2)


@pytest.mark.parametrize("runner", sorted(set(interim.RUNNERS) - {"scripted"}))
def test_every_runners_reviewer_is_its_lead_but_for_the_reviewers_character(runner: str) -> None:
    actors = auditions.audition(runner).actors
    lead, reviewer = actors["lead"], actors["reviewer"]
    assert {**lead, "character": auditions.REVIEWER_CHARACTER} == reviewer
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
