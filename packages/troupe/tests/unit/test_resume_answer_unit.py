"""A question answered, and its time limit taken by resume, through ``carry_on_paused`` in this
process, on a theatre with no version control (spec: question-limits, "After the deadline, resume
can take the recommendation", "After the deadline, resume can fail the step", "Resume after a
deadline can be rehearsed"; question-timeouts design D6, D7;
#694, unit-tests-runs-resume design D2).

The same against a git theatre, with actor steps either side of the question, is in
integration/test_flows_question_timeouts.py and test_flows_answer.py."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from resumetesting import NOW, Theatre, ask, files_theatre, wait
from troupe.core.client import messages as m
from troupe.core.runs.resume import resume

PERSON = {"kind": "human", "id": "ada@example.com", "source": "env"}
LATE = NOW + timedelta(hours=2)
FAILED = (
    'No answer by 2026-12-11 21:00+11:00, the deadline of the question step ask asked ("Ship the '
    "writer's change to reviewers?\"): its time limit fails the step, and the performance with it."
)


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


def _asking(theatre: Theatre, on_timeout: str | None, *after: dict[str, Any]) -> m.RunSummary:
    theatre.flow("asks", [ask(on_timeout), *after])
    return theatre.perform("asks")


# Requirement: troupe answer records who answered and carries the flow on


def test_an_answer_is_recorded_as_the_person_with_their_reason(theatre: Theatre) -> None:
    asked = _asking(theatre, None)
    result = theatre.answer(asked.performance_id, value="no", reason="not yet")
    assert (result.run, result.rehearsed) == (asked.run_id, False)
    answered = theatre.event(asked.run_id, "Run.Answered")
    assert answered["answer"] == {"type": "yes-no", "value": "no"}
    assert answered["recommended"] is False
    assert answered["_lineage"]["actor"] == PERSON
    assert answered["_lineage"]["reason"] == "not yet"
    ended = theatre.event(asked.run_id, "Run.Ended")
    assert ended["output"]["by"] == {"type": "text", "value": "human:ada@example.com"}
    assert ended["output"]["reason"] == {"type": "text", "value": "not yet"}
    carried = result.carried_on
    assert carried.performance is not None
    assert (carried.performance.state, carried.performance.outcome) == ("ended", "completed")


def test_an_answer_drives_the_steps_after_the_question(theatre: Theatre) -> None:
    asked = _asking(theatre, None, wait(5))
    carried = theatre.answer(asked.performance_id, value="yes", reason="ship it").carried_on
    assert carried.run is not None
    assert (carried.run.step, carried.run.seq, carried.run.state) == ("wait", 2, "waiting")


def test_a_rehearsed_answer_records_nothing(theatre: Theatre) -> None:
    asked = _asking(theatre, None, wait(5))
    result = theatre.answer(asked.performance_id, value="yes", reason="ship it", rehearse=True)
    assert result.rehearsed is True
    assert result.carried_on.rehearsal is not None
    assert result.carried_on.rehearsal.flow == "asks"
    assert theatre.topics(asked.run_id) == ["Run.Started", "Run.Paused"]


# Requirement: After the deadline, resume can take the recommendation


def test_resume_after_the_deadline_takes_the_recommendation_as_troupe(theatre: Theatre) -> None:
    asked = _asking(theatre, "recommendation", wait(5))
    theatre.now = LATE
    result = theatre.resume(asked.performance_id, reason="it's late")
    answered = theatre.event(asked.run_id, "Run.Answered")
    assert answered["answer"] == {"type": "yes-no", "value": "yes"}
    assert answered["recommended"] is True
    assert answered["_lineage"]["actor"]["kind"] == "system"
    assert answered["_lineage"]["reason"] == (
        "no answer by 2026-12-11 21:00+11:00; took the recommendation"
    )
    # The run's end, though, is the person's, with their reason, in the same change.
    ended = theatre.event(asked.run_id, "Run.Ended")
    assert ended["_lineage"]["actor"] == PERSON
    assert ended["_lineage"]["reason"] == "it's late"
    assert ended["_lineage"]["change"] == answered["_lineage"]["change"]
    assert result.carried_on.run is not None
    assert (
        result.carried_on.run.step,
        result.carried_on.run.seq,
        result.carried_on.run.state,
    ) == ("wait", 2, "waiting")


def test_resume_never_asks_who_answers_or_reads_config_for_it(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only an answer needs who gives it before it's decided (role-holders design D2): resume's
    # refusals keep their order, and it reads nothing it doesn't use.
    from troupe.core.runs import resume as resuming

    def answerer(_: object) -> None:
        raise AssertionError("resume looked up who answers")

    asked = _asking(theatre, "recommendation", wait(5))
    monkeypatch.setattr(resuming, "_answerer", answerer)
    theatre.now = LATE
    theatre.resume(asked.performance_id, reason="it's late")
    assert "Run.Answered" in theatre.topics(asked.run_id)


# Requirement: After the deadline, resume can fail the step


def test_resume_after_the_deadline_fails_the_step_and_the_performance(theatre: Theatre) -> None:
    asked = _asking(theatre, "fail", wait(5))
    theatre.now = LATE
    result = theatre.resume(asked.performance_id)
    assert theatre.notices() == ["question.timed-out"]
    [update] = [u for u in theatre.sent if isinstance(u, m.NoticeUpdate)]
    assert update.notice.problem == FAILED
    assert theatre.topics(asked.run_id)[-3:] == ["Run.Noticed", "Run.Ended", "Run.Exited"]
    assert theatre.event(asked.run_id, "Run.Ended")["outcome"] == {"outcome": "failed"}
    # A deadline that fails the step exits it timeout (flow-steps-map D3).
    assert theatre.event(asked.run_id, "Run.Exited")["exit"] == "timeout"
    carried = result.carried_on
    assert carried.run is not None
    assert (carried.run.run_id, carried.run.state, carried.run.outcome) == (
        asked.run_id,
        "ended",
        "failed",
    )
    assert carried.performance is not None
    assert (carried.performance.state, carried.performance.outcome) == ("ended", "failed")
    assert carried.performance.runs == [asked.run_id]


def test_a_rehearsed_resume_that_would_fail_the_step_says_so_and_records_nothing(
    theatre: Theatre,
) -> None:
    asked = _asking(theatre, "fail", wait(5))
    theatre.now = LATE
    result = theatre.resume(asked.performance_id, rehearse=True)
    assert result.rehearsed is True
    assert theatre.notices() == ["question.timed-out"]
    carried = result.carried_on
    assert carried.rehearsal is None
    assert carried.run is not None
    assert (carried.run.run_id, carried.run.state) == (asked.run_id, "waiting")
    assert carried.performance is not None
    assert carried.performance.state == "waiting"
    assert theatre.topics(asked.run_id) == ["Run.Started", "Run.Paused"]


def test_a_rehearsed_resume_that_would_take_the_recommendation_records_nothing(
    theatre: Theatre,
) -> None:
    asked = _asking(theatre, "recommendation", wait(5))
    theatre.now = LATE
    result = theatre.resume(asked.performance_id, rehearse=True)
    assert result.rehearsed is True
    assert theatre.notices() == []
    assert result.carried_on.rehearsal is not None
    assert theatre.topics(asked.run_id) == ["Run.Started", "Run.Paused"]


def test_resume_before_the_questions_deadline_is_refused_as_still_asking(theatre: Theatre) -> None:
    asked = _asking(theatre, "fail")
    error = theatre.refused(resume, m.ResumeRequest(run=asked.performance_id))
    assert error.code == "performance.asking"
    assert theatre.topics(asked.run_id) == ["Run.Started", "Run.Paused"]
