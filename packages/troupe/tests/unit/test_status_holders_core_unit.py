"""Status, perform and answer saying who holds a waiting role, through core in this process: open
questions on a theatre with no version control, as test_resume_answer_unit.py performs them, and
open landing conflicts recorded as test_run_settling_unit.py records them (spec: status-and-logs,
"Status names the holders of each waiting item's role", "Status lists what's yours first, and
marks it", "Status --mine lists only what's yours"; status-holders design D2 to D4, D6).

The same through the CLI against a git theatre is in integration/test_status_holders.py."""

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest

import settletesting
from resumetesting import QUESTION, Theatre, files_theatre
from troupe.core.client import messages as m
from troupe.core.runs import holding
from troupe.core.runs.holding import Reader, carried_with_waits
from troupe.core.runs.perform import perform
from troupe.core.runs.queries import status

PEOPLE = {
    "sam": {"emails": ["sam@example.com"], "roles": ["qa"]},
    "ada": {"emails": ["ada@example.com"], "roles": ["director"]},
}


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    made = files_theatre(tmp_path, monkeypatch)
    made.configure(["roles", "qa"], {"description": "Checks behaviour before release"})
    made.configure(["people"], PEOPLE)
    return made


def _ask(to: str, *, limited: bool = False) -> dict[str, Any]:
    limit = {"timeout": "1h"} if limited else {}  # its deadline takes its timeout exit (D9)
    return {"tool": "ask", **limit, "with": {**QUESTION, "to": to}}


def _two_flows(theatre: Theatre) -> tuple[m.PerformResult, m.PerformResult]:
    """Flow release asks qa, which is sam's, then director; flow review asks director, which is
    Ada's, with a limit. Ada reads them."""
    theatre.flow("release", [_ask("qa"), _ask("director")])
    theatre.flow("review", [_ask("director", limited=True)])
    performed = [
        theatre.call(perform, m.PerformRequest(actor=name)) for name in ("release", "review")
    ]
    assert all(isinstance(result, m.PerformResult) for result in performed)
    return performed[0], performed[1]


def _status(theatre: Theatre, **asked: Any) -> m.StatusResult:  # noqa: ANN401
    result = theatre.call(status, m.StatusRequest.from_data(asked))
    assert isinstance(result, m.StatusResult)
    return result


def test_status_names_each_questions_holders_yours_first_and_who_you_are(
    theatre: Theatre,
) -> None:
    release, review = _two_flows(theatre)
    result = _status(theatre)
    assert result.you == "ada"
    assert [(q.performance, q.to, q.holders, q.yours) for q in result.questions] == [
        (review.run.performance_id, "director", ["ada"], True),  # type: ignore[union-attr]
        (release.run.performance_id, "qa", ["sam"], False),  # type: ignore[union-attr]
    ]
    assert result.questions[0].until is not None
    assert result.questions[0].overdue is False
    # An ask step's limit says where its timeout exit goes, here nowhere: it ends timed-out.
    assert result.questions[0].on_timeout is None
    assert result.questions[0].timeout_route is not None
    assert result.questions[0].timeout_route.to_data() == {"ends": "timed-out"}
    assert len(result.runs) == 2


def test_status_mine_lists_only_your_questions_and_no_runs(theatre: Theatre) -> None:
    _, review = _two_flows(theatre)
    result = _status(theatre, mine=True)
    assert [q.performance for q in result.questions] == [review.run.performance_id]  # type: ignore[union-attr]
    assert result.runs == []
    assert result.performances == []


def test_a_perform_stopping_at_a_question_is_given_its_roles_holders(theatre: Theatre) -> None:
    release, _ = _two_flows(theatre)
    assert release.waits is None  # core's perform leaves it to the client's dispatch
    decorated = asyncio.run(carried_with_waits(release, theatre.session()))
    assert isinstance(decorated, m.PerformResult)
    assert decorated.waits == m.Waits(role="qa", holders=["sam"], yours=False)
    assert decorated.you == "ada"
    assert decorated.run == release.run


def test_an_answer_carrying_on_to_another_question_gives_that_its_holders(
    theatre: Theatre,
) -> None:
    release, _ = _two_flows(theatre)
    # Ada answers qa's question, which is sam's, so they say they're answering anyway.
    answered = theatre.answer(
        release.run.performance_id,  # type: ignore[union-attr]
        value="yes",
        reason="ship it",
        override=True,
    )
    assert answered.carried_on.waits is None
    decorated = asyncio.run(carried_with_waits(answered, theatre.session()))
    assert isinstance(decorated, m.AnswerResult)
    assert decorated.carried_on.waits == m.Waits(role="director", holders=["ada"], yours=True)
    assert decorated.carried_on.you == "ada"
    assert decorated.carried_on.run == answered.carried_on.run
    assert (decorated.run, decorated.rehearsed) == (answered.run, answered.rehearsed)


# Open landing conflicts, recorded as the landing check records them, read as Ada with people
# configured: each for its role, so whose it is can differ (remove-gates design D3)


ADA_HOLDS_DIRECTOR = Reader({"people": PEOPLE}, "ada@example.com")


@pytest.fixture
def conflicts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settletesting.Theatre:
    monkeypatch.setattr(holding, "reader", lambda _: ADA_HOLDS_DIRECTOR)
    return settletesting.Theatre(tmp_path)


def _waiting(conflicts: settletesting.Theatre, role: str) -> str:
    run = conflicts.run()
    run.conflict_landing(["NOTES.md"], role)
    conflicts.record(run)
    time.sleep(0.01)  # each conflict recorded at its own millisecond, so newest first is one order
    return run.run_id


def test_status_lists_your_cues_first_then_the_others_each_newest_first(
    conflicts: settletesting.Theatre,
) -> None:
    older, director, newer = (_waiting(conflicts, role) for role in ("qa", "director", "qa"))
    result = conflicts.call(status, m.StatusRequest())
    assert [(c.run, c.role, c.holders, c.yours) for c in result.cues] == [
        (director, "director", ["ada"], True),
        (newer, "qa", ["sam"], False),
        (older, "qa", ["sam"], False),
    ]
    assert result.you == "ada"
    mine = conflicts.call(status, m.StatusRequest(mine=True))
    assert [c.run for c in mine.cues] == [director]
