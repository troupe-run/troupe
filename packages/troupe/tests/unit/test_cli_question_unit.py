"""``troupe question`` through the CLI against a stand-in core: the whole brief in the order a
person answering reads it, each answer type in words, and ``--json`` (spec: questions, "Troupe
question shows the whole brief"; question-limits, "Troupe question shows the limit"; questions
design D13;
question-timeouts design D9)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cli_core_stand_in import StandIn, stand_in
from troupe.cli.questions import answer_commands, question_lines
from troupe.core.client.messages import QuestionResult
from troupe.core.exit_codes import ExitCode

PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
RUN = "5e1c2a3b-0000-4000-8000-00000000000a"
SHORT = PERFORMANCE[:8]
ASKED = "2026-12-05T03:22:00.000Z"
NOW = datetime(2026, 12, 5, 4, 0, tzinfo=UTC)
SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags.",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
KEEP_OR_DISCARD: dict[str, Any] = {
    "type": "choice",
    "options": [
        {"label": "Keep", "consequence": "applied to your working tree"},
        {"label": "Discard", "consequence": "worktree removed"},
    ],
}


@pytest.fixture
def core(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StandIn:
    return stand_in(monkeypatch, tmp_path)


def _result(question: dict[str, Any]) -> dict[str, Any]:
    return {
        "question": question,
        "performance": PERFORMANCE,
        "run": RUN,
        "performed": {"kind": "flow", "name": "review"},
        "step": "confirm",
        "seq": 1,
        "steps": 2,
        "holders": [],
        "yours": True,
        "askedAt": ASKED,
    }


# Requirement: Troupe question shows the whole brief


def test_reading_a_question_shows_its_brief_who_asked_and_how_to_answer(core: StandIn) -> None:
    core.reply("question", QuestionResult.from_data(_result(SHIP)))
    ran = core.run("question", SHORT)
    assert ran.code == ExitCode.OK
    assert core.requests == [("question", {"run": SHORT})]
    out = ran.out
    assert out[0] == "Ship the writer's change to reviewers?"
    assert "writer changed the CLI's flags." in out
    assert "Answer: yes or no" in out
    assert "For: director (default)" in out
    asked = next(line for line in out if line.startswith("Asked by: "))
    assert asked.startswith("Asked by: flow review, step confirm, at ")
    assert f"  troupe answer {SHORT} <value> --reason TEXT" in out
    # In the order a person answering reads it.
    order = [
        "Ship the writer's change to reviewers?",
        "writer changed the CLI's flags.",
        "Answer: yes or no",
        "For: director (default)",
        asked,
        "Answer it:",
    ]
    assert [out.index(line) for line in order] == sorted(out.index(line) for line in order)


def test_a_choices_options_show_their_consequences_and_the_recommendation_its_rationale() -> None:
    question = {
        **SHIP,
        "answer": KEEP_OR_DISCARD,
        "recommendation": {
            "answer": {"type": "choice", "value": ["Keep"]},
            "rationale": "the tests pass",
        },
    }
    lines = question_lines(_result(question), NOW)
    assert "Answer: one of Keep, Discard" in lines
    assert "  Keep: applied to your working tree" in lines
    assert "  Discard: worktree removed" in lines
    assert "Recommended: Keep, because the tests pass" in lines
    assert f"  troupe answer {SHORT} --choice LABEL --reason TEXT" in lines
    assert f"  troupe answer {SHORT} --recommended --reason TEXT" in lines


def test_detail_shows_text_and_links_as_links_and_a_reference_as_its_command() -> None:
    detail = [
        {"text": "the flags moved"},
        {"url": "https://example.com/pr/1"},
        {"path": "src/cli.py"},
        {"ref": "diff", "performance": PERFORMANCE},
        {"ref": "performance", "performance": PERFORMANCE},
    ]
    lines = question_lines(_result({**SHIP, "detail": detail}), NOW)
    start = lines.index("Detail:")
    assert lines[start + 1 : start + 6] == [
        "  - the flags moved",
        "  - https://example.com/pr/1",
        "  - path: src/cli.py",
        f"  - its work so far: troupe diff {SHORT}",
        f"  - the performance: troupe status {SHORT}",
    ]


def test_a_yes_nos_consequences_are_shown_under_it() -> None:
    answer = {"type": "yes-no", "consequences": {"yes": "reviewer runs", "no": "it ends here"}}
    lines = question_lines(_result({**SHIP, "answer": answer}), NOW)
    at = lines.index("Answer: yes or no")
    assert lines[at + 1 : at + 3] == ["  yes: reviewer runs", "  no: it ends here"]


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (
            {"type": "number", "min": 1, "max": 10, "unit": "reviewers"},
            "a number, from 1 to 10, in reviewers",
        ),
        ({"type": "number", "precision": 0, "min": 0}, "a whole number, at least 0"),
        ({"type": "number", "precision": 2}, "a number with up to 2 decimal places"),
        ({"type": "text"}, "any text"),
        ({"type": "duration", "max": "2h"}, "a duration, such as 10m or 2h30m, at most 2h"),
        ({"type": "date", "min": "today"}, "a date, YYYY-MM-DD, at least today"),
        ({"type": "time", "zone": "Europe/London"}, "a time of day, HH:MM, in Europe/London"),
        ({"type": "time"}, "a time of day, HH:MM, in this machine's zone"),
        ({"type": "datetime"}, "a datetime, YYYY-MM-DDTHH:MM"),
        ({"type": "zone"}, "an IANA zone name, such as Europe/London"),
    ],
    ids=lambda value: value["type"] if isinstance(value, dict) else "",
)
def test_each_answer_type_is_said_in_words(answer: dict[str, Any], said: str) -> None:
    assert f"Answer: {said}" in question_lines(_result({**SHIP, "answer": answer}), NOW)


def test_several_labels_or_free_text_are_said_and_each_has_its_command() -> None:
    answer = {**KEEP_OR_DISCARD, "several": True, "other": "allowed"}
    lines = question_lines(_result({**SHIP, "answer": answer}), NOW)
    assert "Answer: one or more of Keep, Discard, or your own answer" in lines
    assert answer_commands(SHORT, {**SHIP, "answer": answer}) == [
        f"troupe answer {SHORT} --choice LABEL --reason TEXT",
        f"troupe answer {SHORT} --other TEXT --reason TEXT",
    ]


@pytest.mark.parametrize(
    ("source", "said"),
    [
        ("step", "the step's with.to"),
        ("theatre", "the theatre's questions.to"),
        ("default", "default"),
    ],
)
def test_who_its_for_says_where_the_role_came_from(source: str, said: str) -> None:
    lines = question_lines(_result({**SHIP, "toSource": source}), NOW)
    assert f"For: director ({said})" in lines


def test_as_json_it_prints_the_result(core: StandIn) -> None:
    core.reply("question", QuestionResult.from_data(_result(SHIP)))
    ran = core.run("question", SHORT, "--json")
    assert ran.code == ExitCode.OK
    assert json.loads(ran.stdout) == _result(SHIP)


# Requirement: Troupe question shows the limit (question-timeouts design D9)

SYDNEY_8 = datetime(2026, 12, 7, 8, 0, tzinfo=ZoneInfo("Australia/Sydney"))


def _limit(on_timeout: str) -> dict[str, Any]:
    return {
        "timeout": 7200,
        "timeoutSource": "step",
        "until": "2026-12-07T09:00:00+11:00",
        "onTimeout": on_timeout,
        "onTimeoutSource": "theatre",
    }


def test_a_question_with_a_limit_shows_its_deadline_and_what_resume_does_after() -> None:
    lines = question_lines(_result({**SHIP, "limit": _limit("recommendation")}), SYDNEY_8)
    asked = next(i for i, line in enumerate(lines) if line.startswith("Asked by: "))
    assert lines[asked + 1] == ("Time limit: 2h, until 09:00; then resume takes the recommendation")


def test_an_overdue_question_says_so_and_what_resume_does() -> None:
    later = SYDNEY_8 + timedelta(hours=2)
    lines = question_lines(_result({**SHIP, "limit": _limit("fail")}), later)
    assert "Overdue since 09:00: resume fails the step" in lines
    assert not any(line.startswith("Time limit: ") for line in lines)


def test_the_deadline_itself_counts_as_overdue() -> None:
    at = SYDNEY_8 + timedelta(hours=1)
    lines = question_lines(_result({**SHIP, "limit": _limit("fail")}), at)
    assert "Overdue since 09:00: resume fails the step" in lines


def test_a_question_with_no_limit_shows_no_limit_line() -> None:
    lines = question_lines(_result(SHIP), SYDNEY_8)
    assert not any(line.startswith(("Time limit: ", "Overdue since ")) for line in lines)


def test_question_json_carries_the_recorded_limit(core: StandIn) -> None:
    core.reply("question", QuestionResult.from_data(_result({**SHIP, "limit": _limit("fail")})))
    printed = json.loads("\n".join(core.run("question", SHORT, "--json").out))
    assert printed["question"]["limit"] == _limit("fail")


@pytest.mark.parametrize(
    ("recommended", "shown"),
    [
        ({"type": "choice", "value": ["Keep", "Discard"]}, "Keep, Discard"),
        ({"type": "choice", "other": "later"}, 'other: "later"'),
    ],
)
def test_a_recommendation_of_several_labels_or_other_text_reads_as_status_reads_it(
    recommended: dict[str, object], shown: str
) -> None:
    # A question records its recommendation typed (ask's start), which reads as every other
    # surface reads it (spec: tools, "A tool step's inputs read as given wherever they're shown").
    several = {**KEEP_OR_DISCARD, "several": True, "other": "allowed"}
    question = {
        **SHIP,
        "answer": several,
        "recommendation": {"answer": recommended, "rationale": "the tests pass"},
    }
    assert f"Recommended: {shown}, because the tests pass" in question_lines(_result(question), NOW)
