"""Status and logs name the person beside a human actor's identity (spec: status-and-logs, "Status
and logs name the person beside a human actor"; lineage-person design D5)."""

from typing import Any

import pytest

from troupe.cli.render import actor_said, render_landing, render_logged_pause, render_pause

AT = "2026-12-19T09:00:00.000Z"
ADA = {
    "kind": "human",
    "id": "ada@personal.dev",
    "source": "vcs",
    "person": {"kind": "person", "handle": "ada"},
}
BOB = {"kind": "human", "id": "bob@example.com", "source": "env", "person": {"kind": "none"}}
PLAIN = {"kind": "human", "id": "ada@example.com", "source": "env"}
TROUPE = {"kind": "system", "id": "core@build-01"}


@pytest.mark.parametrize(
    ("actor", "said"),
    [
        (ADA, "ada@personal.dev (person ada)"),
        (BOB, "bob@example.com (no person)"),
        (PLAIN, "ada@example.com"),
        ({"kind": "agent", "id": "tester", "source": "troupe"}, "tester"),
        (TROUPE, "core@build-01"),
        ({"kind": "unknown"}, "unknown"),
    ],
    ids=["person", "none", "no people", "agent", "system", "unknown"],
)
def test_an_actor_is_shown_by_its_id_and_its_recorded_person(
    actor: dict[str, Any], said: str
) -> None:
    assert actor_said(actor) == said


def _settled(actor: dict[str, Any]) -> list[str]:
    landing = {
        "outcome": "conflict",
        "files": ["src/a.txt"],
        "at": AT,
        "settled": {"by": "accepted", "actor": actor, "role": "director", "holder": True, "at": AT},
    }
    return render_landing({"landing": landing})


def test_a_landing_conflicts_settling_names_the_person() -> None:
    said = f"for director, holding it at {AT}"
    assert f"  landing: accepted by bob@example.com (no person) {said}" in _settled(BOB)
    assert f"  landing: accepted by ada@example.com {said}" in _settled(PLAIN)
    assert f"  landing: accepted by core@build-01 {said}" in _settled(TROUPE)


def test_a_questions_answer_names_the_person() -> None:
    sam = {**ADA, "id": "sam@example.com", "person": {"kind": "person", "handle": "sam"}}
    pause = {
        "pausedAt": AT,
        "cue": {"kind": "answer", "question": {"to": "qa", "headline": "Ship it?"}},
        "answered": {
            "by": sam,
            "at": AT,
            "role": "qa",
            "answer": {"type": "text", "value": "yes"},
            "reason": "tested",
            "holder": True,
            "recommended": False,
        },
    }
    [_, answered] = render_pause({"pause": pause})
    assert "by sam@example.com (person sam), as qa" in answered


def test_a_logged_resume_names_the_person() -> None:
    logged = {"kind": "run-resumed", "runId": "r", "by": ADA, "at": AT, "early": False}
    assert "resumed by ada@personal.dev (person ada)" in render_logged_pause(logged)


def test_a_logged_answer_names_the_person() -> None:
    # Spec: status-and-logs, "A question's answer in the logs": an agent's mid-step ask's answer,
    # among its run's events.
    sam = {**ADA, "id": "sam@example.com", "person": {"kind": "person", "handle": "sam"}}
    logged = {
        "kind": "run-answered",
        "runId": "r",
        "by": sam,
        "at": AT,
        "role": "qa",
        "answer": {"type": "text", "value": "yes"},
        "reason": "tested",
        "holder": True,
        "recommended": False,
    }
    said = render_logged_pause(logged)
    assert f"answered yes by sam@example.com (person sam), as qa, at {AT}: tested" in said
    assert "by bob@example.com (no person), as qa" in render_logged_pause({**logged, "by": BOB})


def test_a_tool_runs_resume_names_the_person() -> None:
    pause = {
        "pausedAt": AT,
        "cue": {"kind": "time", "until": AT},
        "resumed": {"by": ADA, "at": AT, "early": True, "reason": "the build is done"},
    }
    [_, resumed] = render_pause({"pause": pause})
    assert resumed == (
        f"  resumed by ada@personal.dev (person ada) at {AT}, cut short: the build is done"
    )
