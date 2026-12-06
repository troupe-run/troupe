"""The ask tool's start (spec: questions, "Asking pauses the performance on its question", "A
question goes to a role through config's layers"; questions design D5, D7)."""

import zoneinfo
from datetime import UTC, datetime
from typing import Any

import pytest

from troupe.core import schemas, tools
from troupe.core.tools import ask, cues, running
from troupe_plugin_sdk import values

PERFORMANCE = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f"
NOW = values.Recording(datetime(2026, 12, 11, 9, 0, tzinfo=UTC), zoneinfo.ZoneInfo("UTC"))
SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}
NOTICE = "https://troupe.run/protocol/notice.schema.json"


def _start(with_: dict[str, Any], theatre_to: str | None = None) -> object:
    inputs = tools.inputs("ask", with_, NOW.now, lambda: NOW.zone)
    return running.start(
        "ask", inputs, cues.ToolContext(NOW.now, lambda: NOW.zone, theatre_to, PERFORMANCE)
    )


def _asked(with_: dict[str, Any], theatre_to: str | None = None) -> dict[str, Any]:
    started = _start(with_, theatre_to)
    assert isinstance(started, cues.Pause)
    assert isinstance(started.cue, cues.AnswerCue)
    return started.cue.question.to_data()


def test_an_ask_pauses_on_its_question_and_never_ends_at_once() -> None:
    asked = _asked(SHIP)
    assert asked["headline"] == SHIP["headline"]
    assert asked["answer"] == {"type": "yes-no"}


@pytest.mark.parametrize(
    ("step", "theatre", "source"),
    [
        (None, None, "default"),
        (None, "director", "theatre"),
        ("director", "director", "step"),
        ("director", None, "step"),
    ],
)
def test_the_role_comes_from_the_step_then_the_theatre_then_the_default(
    step: str | None, theatre: str | None, source: str
) -> None:
    with_ = {**SHIP, "to": step} if step else SHIP
    asked = _asked(with_, theatre)
    assert (asked["to"], asked["toSource"]) == ("director", source)


def test_a_reference_to_the_diff_is_recorded_naming_the_asking_performance() -> None:
    asked = _asked({**SHIP, "detail": [{"ref": "diff"}, {"path": "src/cli.py"}]})
    assert asked["detail"] == [{"ref": "diff", "performance": PERFORMANCE}, {"path": "src/cli.py"}]


def test_the_recommendation_is_recorded_typed() -> None:
    asked = _asked({**SHIP, "recommendation": {"answer": "yes", "rationale": "tests pass"}})
    assert asked["recommendation"]["answer"] == {"type": "yes-no", "value": "yes"}


def test_a_recommendation_that_no_longer_fits_fails_with_a_notice_naming_field_and_bounds() -> None:
    with_ = {
        **SHIP,
        "answer": {"type": "date", "min": "today"},
        "recommendation": {"answer": "2026-12-10", "rationale": "before the freeze"},
    }
    started = _start(with_)
    assert isinstance(started, cues.Failed)
    notice = started.notice
    assert notice.code == ask.NO_LONGER_FITS
    assert notice.details["field"] == "recommendation.answer"
    assert "2026-12-11" in notice.details["valid"]
    assert "2026-12-10" not in f"{notice.problem} {notice.fix} {notice.details}"
    assert list(schemas.validator(NOTICE).iter_errors(notice.to_data())) == []


def test_an_ask_whose_inputs_arent_shaped_is_a_fault() -> None:
    with pytest.raises(TypeError, match="shaped"):
        ask.question_of({"headline": values.TextValue("Ship it?")})
