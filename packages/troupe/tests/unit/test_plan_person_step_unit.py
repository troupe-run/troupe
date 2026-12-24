"""A step whose performer is a role only people hold is planned as a person's step: its role,
holders, deadline and exits, and no actor (person-steps design D8)."""

from pathlib import Path

import pytest

from resumetesting import SYDNEY, files_theatre
from troupe.core.config.stream import read as read_config
from troupe.core.runs.plan import _PersonStepPlan, plan_steps
from troupe.core.settings import read_step_visits


def _planned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, review: dict[str, object]
) -> _PersonStepPlan:
    theatre = files_theatre(tmp_path, monkeypatch)
    theatre.configure(["roles"], {"editor": {"description": "Edits drafts"}})
    theatre.configure(["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]})
    theatre.configure(["people", "kim"], {"emails": ["kim@example.com"], "roles": ["editor"]})
    theatre.configure(["flows", "publish"], {"start": "review", "steps": {"review": review}})
    _, plan = plan_steps(
        read_config(theatre.store()),
        "publish",
        theatre.now,
        lambda: SYDNEY,
        visits=read_step_visits({}),
    )
    [step] = plan.steps.values()
    assert isinstance(step, _PersonStepPlan)
    return step


def test_a_person_step_plans_its_role_holders_deadline_and_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    review: dict[str, object] = {
        "performer": "editor",
        "direction": "Check the post reads well",
        "timeout": "2d",
        "next": {"approve": "land", "reject": "discard"},
    }
    step = _planned(tmp_path, monkeypatch, review)
    assert (step.role, step.step_id, step.own_direction, step.timeout) == (
        "editor",
        "review",
        "Check the post reads well",
        "2d",
    )
    assert sorted(step.holders) == ["kim", "sam"]
    assert step.exits == ("approve", "reject")
    recorded = step.recorded()
    assert (recorded["performer"], recorded["role"]) == ("editor", "editor")
    assert "actor" not in recorded
    # Its choosable exits, beside the failed and timeout exits every step has.
    assert {"approve", "reject"} <= set(recorded["exits"])


def test_a_person_step_with_one_way_on_has_no_exit_to_choose_and_no_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    step = _planned(tmp_path, monkeypatch, {"performer": "editor", "next": "land"})
    assert (step.exits, step.timeout, step.own_direction) == ((), None, None)
