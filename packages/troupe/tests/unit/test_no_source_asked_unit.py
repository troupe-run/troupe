"""Commands that never ask a signal source (wait-for design, "What must stay the same", item 7):
a wait resumed, a question answered or timed out, and status and logs of each. The theatre's
checker fails the test if a source is asked, as every resume test's does by default
(``resumetesting.Theatre.sources``); this test names the property so it can't be lost with a
default."""

from datetime import timedelta
from pathlib import Path

import pytest

from resumetesting import Theatre, ask, files_theatre, wait
from sourcetesting import raising
from troupe.core.client import messages as m
from troupe.core.runs.queries import logs, status


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    made = files_theatre(tmp_path, monkeypatch)
    made.sources = raising
    return made


def _shown(theatre: Theatre, performance: str) -> None:
    theatre.call(status, m.StatusRequest(limit=5))
    theatre.call(logs, m.LogsRequest(run=performance))


def test_a_wait_resumed_and_shown_asks_no_source(theatre: Theatre) -> None:
    theatre.flow("waits", [wait(10), wait(5)])
    performance = theatre.perform("waits").performance_id
    _shown(theatre, performance)
    theatre.resume(performance, now=True, reason="go on")
    theatre.now += timedelta(minutes=10)
    theatre.resume(performance)
    _shown(theatre, performance)


def test_a_question_answered_or_timed_out_and_shown_asks_no_source(theatre: Theatre) -> None:
    # The second's deadline takes its timeout exit on to the third, whose own ends the
    # performance (step-exits design D9).
    routed = {"done": "ask-3", "timeout": "ask-3"}
    theatre.flow("asks", [ask(), ask(limited=True, next=routed), ask(limited=True)])
    performance = theatre.perform("asks").performance_id
    _shown(theatre, performance)
    theatre.answer(performance, value="yes", reason="fine")
    theatre.now += timedelta(hours=2)
    theatre.resume(performance)
    theatre.now += timedelta(hours=2)
    theatre.resume(performance)
    _shown(theatre, performance)
