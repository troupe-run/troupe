"""What a rehearsed ``troupe done`` prints of what it would record, for an override of a visit
limit (spec: person-steps, "An exit to a step at its visit limit"; person-steps design D6, D19)."""

from typing import Any

from troupe.cli.done import doing_lines

DOING: dict[str, Any] = {
    "step": "review",
    "role": "editor",
    "by": "sam",
    "holder": True,
    "exit": "failed",
    "goes": "failed",
    "branch": "troupe/3f2a9c1e/review-1",
    "added": 0,
    "modified": 0,
    "deleted": 0,
    "visitLimit": {"step": "write", "visit": 2, "limit": 1, "chose": "amend"},
}


def test_an_override_of_a_visit_limit_says_the_exit_chosen_and_the_step_failing() -> None:
    assert doing_lines("3f2a9c1e", DOING)[1:] == [
        "  changes: none: the step changed nothing",
        "  exit chosen: amend, to step write, which has already run 1 time, its visit limit: so "
        "step review would exit failed (reason visit-limit)",
        "  exit: failed → failed: the performance would fail, its work held",
    ]


def test_a_failed_exit_routed_on_says_where_it_goes() -> None:
    lines = doing_lines("3f2a9c1e", DOING | {"goes": "triage"})
    assert lines[-1] == "  exit: failed → triage, then:"
