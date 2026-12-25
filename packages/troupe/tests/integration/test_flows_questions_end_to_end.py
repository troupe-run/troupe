"""A flow that asks, end to end through troupe's own command line, each command its own process:
perform asks and exits 4, status lists the question first, question shows it whole, and answer
records the answer by its type and carries the flow on, its next step told the answer; each way an
answer is read or refused (spec: questions, "Troupe question shows the whole brief", "Troupe
answer records an answer checked against its type", "Status lists open questions first", "Logs
show the question and its answer"; questions tasks 7.3 to 7.5)."""

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE
from core_allowance import WITHIN
from flowtesting import actor, direction_of, flow
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed

HEADLINE = "Ship the writer's change to reviewers?"
SHIP: dict[str, Any] = {
    "headline": HEADLINE,
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _troupe(
    repo: Repo, *argv: str, tz: str = "Australia/Sydney"
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*TROUPE, *argv],
        cwd=repo.path,
        env={**os.environ, **ADA, **ALLOW, "TZ": tz},
        capture_output=True,
        text=True,
        timeout=6 * WITHIN,
        check=False,
    )


def _asking(repo: Repo, question: dict[str, Any]) -> str:
    """A flow of one ask step, performed: its performance's short id, waiting on the answer."""
    made = Harness(repo)
    flow(made, "decide", [{"tool": "ask", "with": question}])
    performed = _troupe(repo, "perform", "decide")
    assert performed.returncode == 4, performed.stderr
    return performed.stdout.split()[1].rstrip(":")[:8]


def _answered(repo: Repo, short: str) -> dict[str, Any]:
    """The ask run's answer, as status reports it."""
    shown = json.loads(_troupe(repo, "status", short, "--json").stdout)
    [ask] = [run for run in shown["runs"] if run.get("tool", {}).get("name") == "ask"]
    answered: dict[str, Any] = ask["pause"]["answered"]
    return answered


def _still_asks(repo: Repo, short: str) -> bool:
    return _troupe(repo, "question", short).returncode == 0


# The issue's flow (tasks 7.5)


def test_a_flow_asks_status_lists_it_question_shows_it_and_answer_carries_it_on(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(made, "review", [{"tool": "ask", "with": SHIP}, {"actor": "reviewer"}])

    performed = _troupe(repo, "perform", "review")
    assert performed.returncode == 4, performed.stderr
    assert "troupe: step ask: waiting for an answer from director." in performed.stderr
    performance = performed.stdout.split()[1].rstrip(":")
    short = performance[:8]

    status = _troupe(repo, "status")
    assert status.returncode == 0, status.stderr
    assert status.stdout.splitlines()[0] == f'{short}  review  step ask asks director: "{HEADLINE}"'

    shown = _troupe(repo, "question", short)
    assert shown.returncode == 0, shown.stderr
    lines = shown.stdout.splitlines()
    assert lines[0] == HEADLINE
    assert "Answer: yes or no" in lines
    assert "For: director (default)" in lines
    assert any(line.startswith("Asked by: flow review, step ask, at ") for line in lines)
    assert f"  troupe answer {short} <value> --reason TEXT" in lines

    answered = _troupe(repo, "answer", short, "yes", "--reason", "looks fine")
    assert answered.returncode == 0, answered.stderr
    assert "troupe: step reviewer: run " in answered.stderr
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    told = direction_of(
        made, json.loads(_troupe(repo, "status", short, "--json").stdout)["runs"][0]["runId"]
    )
    assert "Answered yes by human:" in told
    assert ", as director: looks fine." in told

    logs = _troupe(repo, "logs", short)
    assert logs.returncode == 0, logs.stderr
    asked_at = logs.stdout.index(f'asked director: "{HEADLINE}"')
    answer_at = logs.stdout.index("answered yes by ")
    assert asked_at < answer_at
    answer_line = logs.stdout[answer_at:].splitlines()[0]
    assert answer_line.startswith("answered yes by ada@example.com, as director, at ")
    assert answer_line.endswith(": looks fine")
    assert _troupe(repo, "status").stdout.splitlines()[0] != (
        f'{short}  review  step ask asks director: "{HEADLINE}"'
    )


def test_a_recommendation_that_no_longer_fits_makes_perform_exit_1(repo: Repo) -> None:
    # Set in UTC, where today's date fits the bound, and asked in a zone whose date is already
    # another day, where it doesn't: whatever the hour, one of the two zones is a day off UTC.
    now = datetime.now(UTC)
    today = now.date().isoformat()
    if now.hour >= 12:
        bound, zone = "min", "Pacific/Kiritimati"  # UTC+14: already tomorrow there
    else:
        bound, zone = "max", "Etc/GMT+12"  # UTC-12: still yesterday there
    question = {
        **SHIP,
        "answer": {"type": "date", bound: "today"},
        "recommendation": {"answer": today, "rationale": "the release date"},
    }
    made = Harness(repo)
    flow(made, "decide", [{"tool": "ask", "with": question}])
    performed = _troupe(repo, "perform", "decide", tz=zone)
    assert performed.returncode == 1, performed.stderr
    assert "recommendation" in performed.stderr
    assert today not in performed.stderr
    assert "troupe: step ask failed: performance " in performed.stderr
    assert "unexpected error" not in performed.stderr


# Requirement: Troupe answer records an answer checked against its type


def test_a_yes_no_answered_records_the_person_their_reason_and_the_role(repo: Repo) -> None:
    short = _asking(repo, SHIP)
    ran = _troupe(repo, "answer", short, "yes", "--reason", "looks fine")
    assert ran.returncode == 0, ran.stderr
    answered = _answered(repo, short)
    assert answered["answer"] == {"type": "yes-no", "value": "yes"}
    assert (answered["by"]["id"], answered["role"]) == (
        ADA["TROUPE_ACTOR"].split(":", 1)[1],
        "director",
    )
    assert (answered["reason"], answered["recommended"]) == ("looks fine", False)


def test_not_yes_or_no_is_refused_naming_both_and_records_nothing(repo: Repo) -> None:
    short = _asking(repo, SHIP)
    ran = _troupe(repo, "answer", short, "y", "--reason", "ok")
    assert ran.returncode == 1
    assert "yes" in ran.stderr
    assert "no" in ran.stderr
    assert _still_asks(repo, short)


def test_not_an_option_is_refused_naming_the_options(repo: Repo) -> None:
    answer = {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]}
    short = _asking(repo, {**SHIP, "answer": answer})
    ran = _troupe(repo, "answer", short, "maybe", "--reason", "unsure")
    assert ran.returncode == 1
    assert "keep" in ran.stderr
    assert "drop" in ran.stderr
    assert _still_asks(repo, short)


def test_a_number_outside_its_range_is_refused_naming_the_range(repo: Repo) -> None:
    short = _asking(repo, {**SHIP, "answer": {"type": "number", "max": 10}})
    ran = _troupe(repo, "answer", short, "12", "--reason", "a dozen")
    assert ran.returncode == 1
    assert "10" in ran.stderr
    assert _still_asks(repo, short)


def test_several_choices_are_recorded_in_the_options_order(repo: Repo) -> None:
    options = [{"label": "Linux"}, {"label": "macOS"}, {"label": "Windows"}]
    answer = {"type": "choice", "options": options, "several": True}
    short = _asking(repo, {**SHIP, "answer": answer})
    ran = _troupe(
        repo, "answer", short, "--choice", "macOS", "--choice", "Linux", "--reason", "both CIs"
    )
    assert ran.returncode == 0, ran.stderr
    assert _answered(repo, short)["answer"] == {"type": "choice", "value": ["Linux", "macOS"]}


def test_something_else_records_the_free_text_in_place_of_an_option(repo: Repo) -> None:
    options = [{"label": "keep"}, {"label": "drop"}]
    short = _asking(
        repo, {**SHIP, "answer": {"type": "choice", "options": options, "other": "allowed"}}
    )
    ran = _troupe(repo, "answer", short, "--other", "wait for the release", "--reason", "freeze")
    assert ran.returncode == 0, ran.stderr
    assert _answered(repo, short)["answer"] == {"type": "choice", "other": "wait for the release"}


def test_something_else_where_its_not_allowed_is_refused_naming_the_options(repo: Repo) -> None:
    options = [{"label": "keep"}, {"label": "drop"}]
    short = _asking(repo, {**SHIP, "answer": {"type": "choice", "options": options}})
    ran = _troupe(repo, "answer", short, "--other", "later", "--reason", "freeze")
    assert ran.returncode == 1
    assert "keep" in ran.stderr
    assert _still_asks(repo, short)


def test_taking_the_recommendation_records_it_marked_so(repo: Repo) -> None:
    options = [{"label": "Keep"}, {"label": "Discard"}]
    question = {
        **SHIP,
        "answer": {"type": "choice", "options": options},
        "recommendation": {"answer": "Keep", "rationale": "the tests pass"},
    }
    short = _asking(repo, question)
    ran = _troupe(repo, "answer", short, "--recommended", "--reason", "agreed")
    assert ran.returncode == 0, ran.stderr
    answered = _answered(repo, short)
    assert answered["answer"] == {"type": "choice", "value": ["Keep"]}
    assert answered["recommended"] is True


def test_no_reason_is_a_usage_error_and_records_nothing(repo: Repo) -> None:
    short = _asking(repo, SHIP)
    ran = _troupe(repo, "answer", short, "yes")
    assert ran.returncode == 2
    assert "--reason" in ran.stderr
    assert _still_asks(repo, short)


def test_a_datetime_without_an_offset_takes_the_answering_machines_zone(repo: Repo) -> None:
    short = _asking(repo, {**SHIP, "answer": {"type": "datetime"}})
    ran = _troupe(repo, "answer", short, "2026-12-24T09:00", "--reason", "christmas eve")
    assert ran.returncode == 0, ran.stderr
    answer = _answered(repo, short)["answer"]
    assert answer == {"type": "datetime", "value": "2026-12-24T09:00:00+11:00"}


def test_no_zone_to_read_the_answer_in_is_refused_naming_tz(repo: Repo) -> None:
    short = _asking(repo, SHIP)
    ran = _troupe(repo, "answer", short, "yes", "--reason", "ok", tz="AEST-10AEDT")
    assert ran.returncode == 1
    assert "Set TZ to an IANA zone name" in ran.stderr
    assert _still_asks(repo, short)
