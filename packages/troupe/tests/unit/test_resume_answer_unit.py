"""A question answered, and its time limit taken by resume, through ``carry_on_paused`` in this
process, on a theatre with no version control (spec: question-limits, "After the deadline, resume
can fail the step", "Resume after a deadline can be rehearsed", "A question's deadline that fails
its step exits timeout"; questions, an ask step's choices as its exits; question-timeouts design
D6, D7; step-exits design D5, D9; #694, unit-tests-runs-resume design D2). An ask step's deadline
takes its timeout exit; taking the recommendation after it is an agent's mid-step question's, in
integration/test_flows_mid_step_ask.py.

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
    "writer's change to reviewers?\"): the step exits timeout, and the performance ends timed-out."
)


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


def _asking(
    theatre: Theatre,
    *after: dict[str, Any],
    limited: bool = False,
    **step: Any,  # noqa: ANN401
) -> m.RunSummary:
    theatre.flow("asks", [ask(limited=limited, **step), *after])
    return theatre.perform("asks")


# Requirement: troupe answer records who answered and carries the flow on


def test_an_answer_is_recorded_as_the_person_with_their_reason(theatre: Theatre) -> None:
    asked = _asking(theatre)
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
    asked = _asking(theatre, wait(5))
    carried = theatre.answer(asked.performance_id, value="yes", reason="ship it").carried_on
    assert carried.run is not None
    assert (carried.run.step, carried.run.seq, carried.run.state) == ("wait", 2, "waiting")


def test_a_rehearsed_answer_records_nothing(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5))
    result = theatre.answer(asked.performance_id, value="yes", reason="ship it", rehearse=True)
    assert result.rehearsed is True
    assert result.carried_on.rehearsal is not None
    assert result.carried_on.rehearsal.flow == "asks"
    assert theatre.topics(asked.run_id) == ["Run.Started", "Run.Paused"]


# Requirement (questions): an ask step's choices are its exits


def test_an_answer_takes_the_exit_it_chooses_with_its_reason(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5), next={"yes": "wait", "no": "discard"})
    carried = theatre.answer(asked.performance_id, value="no", reason="not yet").carried_on
    exited = theatre.event(asked.run_id, "Run.Exited")
    assert (exited["exit"], exited["reason"]) == ("no", "not yet")
    assert carried.performance is not None
    assert (carried.performance.state, carried.performance.outcome) == ("ended", "rejected")


def test_an_answer_goes_on_by_the_exit_it_chooses(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5), next={"yes": "wait", "no": "discard"})
    carried = theatre.answer(asked.performance_id, value="yes", reason="ship it").carried_on
    assert theatre.event(asked.run_id, "Run.Exited")["exit"] == "yes"
    assert carried.run is not None
    assert (carried.run.step, carried.run.seq, carried.run.state) == ("wait", 2, "waiting")


def test_an_answer_at_a_plain_next_exits_done_whatever_it_is(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5))
    theatre.answer(asked.performance_id, value="no", reason="not yet")
    assert theatre.event(asked.run_id, "Run.Exited")["exit"] == "done"


def test_resume_never_asks_who_answers_or_reads_config_for_it(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only an answer needs who gives it before it's decided (role-holders design D2): resume's
    # refusals keep their order, and it reads nothing it doesn't use. A deadline's resume, now
    # that a question's deadline exits timeout rather than taking a recommendation (#909 review).
    from troupe.core.runs import resume as resuming

    def answerer(_: object) -> None:
        raise AssertionError("resume looked up who answers")

    asked = _asking(theatre, wait(5), limited=True)
    monkeypatch.setattr(resuming, "_answerer", answerer)
    theatre.now = LATE
    theatre.resume(asked.performance_id)
    assert theatre.event(asked.run_id, "Run.Exited")["exit"] == "timeout"


# Requirement: After the deadline, resume can fail the step


def test_resume_after_the_deadline_fails_the_step_and_the_performance(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5), limited=True)
    theatre.now = LATE
    result = theatre.resume(asked.performance_id)
    assert theatre.notices() == ["question.timed-out"]
    [update] = [u for u in theatre.sent if isinstance(u, m.NoticeUpdate)]
    assert update.notice.problem == FAILED
    assert theatre.topics(asked.run_id)[-3:] == ["Run.Noticed", "Run.Ended", "Run.Exited"]
    assert theatre.event(asked.run_id, "Run.Ended")["outcome"] == {"outcome": "failed"}
    # A deadline that fails the step exits it timeout (step-exits D9), unrouted here.
    assert theatre.event(asked.run_id, "Run.Exited")["exit"] == "timeout"
    carried = result.carried_on
    assert carried.run is not None
    assert (carried.run.run_id, carried.run.state, carried.run.outcome) == (
        asked.run_id,
        "ended",
        "failed",
    )
    assert carried.performance is not None
    assert (carried.performance.state, carried.performance.outcome) == ("ended", "timed-out")
    assert carried.performance.runs == [asked.run_id]


def test_a_timeout_routed_on_starts_the_step_it_names(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5), limited=True, next={"done": "wait", "timeout": "wait"})
    theatre.now = LATE
    carried = theatre.resume(asked.performance_id).carried_on
    [update] = [u for u in theatre.sent if isinstance(u, m.NoticeUpdate)]
    assert update.notice.problem.endswith(": the step exits timeout, which goes on to step wait.")
    assert theatre.event(asked.run_id, "Run.Exited")["exit"] == "timeout"
    assert carried.run is not None
    assert (carried.run.step, carried.run.seq, carried.run.state) == ("wait", 2, "waiting")


def test_a_timeout_routed_to_discard_ends_the_performance_rejected(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5), limited=True, next={"done": "wait", "timeout": "discard"})
    theatre.now = LATE
    carried = theatre.resume(asked.performance_id).carried_on
    assert theatre.event(asked.run_id, "Run.Exited")["exit"] == "timeout"
    assert carried.performance is not None
    assert (carried.performance.state, carried.performance.outcome) == ("ended", "rejected")


# Requirement: Resume after a deadline can be rehearsed


def test_a_rehearsed_resume_that_would_fail_the_step_says_so_and_records_nothing(
    theatre: Theatre,
) -> None:
    asked = _asking(theatre, wait(5), limited=True)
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


def test_a_rehearsed_timeout_routed_on_shows_the_steps_it_reaches(theatre: Theatre) -> None:
    asked = _asking(theatre, wait(5), limited=True, next={"done": "wait", "timeout": "wait"})
    theatre.now = LATE
    result = theatre.resume(asked.performance_id, rehearse=True)
    assert theatre.notices() == ["question.timed-out"]
    rehearsal = result.carried_on.rehearsal
    assert rehearsal is not None
    assert rehearsal.steps is not None
    assert [step.step_id for step in rehearsal.steps] == ["wait"]
    assert theatre.topics(asked.run_id) == ["Run.Started", "Run.Paused"]


def test_resume_before_the_questions_deadline_is_refused_as_still_asking(theatre: Theatre) -> None:
    asked = _asking(theatre, limited=True)
    error = theatre.refused(resume, m.ResumeRequest(run=asked.performance_id))
    assert error.code == "performance.asking"
    assert theatre.topics(asked.run_id) == ["Run.Started", "Run.Paused"]
