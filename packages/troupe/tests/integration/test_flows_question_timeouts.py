"""A question's time limit, in process against a real git theatre: the limit recorded when it's
asked, resume refused before the deadline, and after it taking the recommendation as troupe or
failing the step, a late answer winning, and each rehearsed (spec: question-limits, "A question
records its limit when it's asked", "Resume before a question's deadline is refused", "After the
deadline, resume can take the recommendation", "After the deadline, resume can fail the step", "An
answer given after the deadline still wins", "Resume after a deadline can be rehearsed"; pauses, "A
paused run records its pause and its resume"; question-timeouts design D4, D6, D7, D8)."""

import dataclasses
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import actor, direction_of, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.client import session as client_session
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs.answer import answer
from troupe.core.runs.queries import status
from troupe.core.runs.resume import resume

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
DEADLINE = "2026-12-11T21:00:00+11:00"
"""An hour after NOW, in Sydney, where the harness's machine is."""
QUESTION: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
    "recommendation": {"answer": "yes", "rationale": "the tests pass"},
}
TAKES = {"tool": "ask", "timeout": "1h", "onTimeout": "recommendation", "with": QUESTION}
FAILS = {"tool": "ask", "timeout": "1h", "onTimeout": "fail", "with": QUESTION}


class _Clocked(Harness):
    """A harness whose sessions read ``now``, on a machine in Sydney."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now, zone=self._zone)

    def _zone(self, env: Mapping[str, str]) -> ZoneInfo:
        return ZoneInfo("Australia/Sydney")


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _topics(made: Harness, stream: str) -> list[str]:
    return [topic for topic, _ in events(made, stream)]


def _event(made: Harness, stream: str, topic: str) -> dict[str, Any]:
    [found] = [data for name, data in events(made, stream) if name == topic]
    return found


def _exited(made: Harness, run: str) -> dict[str, Any]:
    """The run's Run.Exited: its exit and, for failed, its reason (flow-steps-map design D4)."""
    found = _event(made, run, "Run.Exited")
    return {key: found[key] for key in ("exit", "reason") if key in found}


def _resume(made: Harness, run: str, **asked: Any) -> m.ResumeResult:  # noqa: ANN401
    request = m.ResumeRequest.from_data({"run": run, **asked})
    result: m.ResumeResult = settle(made, resume, request)
    check(result.to_data(), "resume-result.schema.json")
    return result


def _asked(repo: Repo, ask: dict[str, Any], **later: Any) -> tuple[_Clocked, str, str]:  # noqa: ANN401
    """writer, then ``ask``, then reviewer (with ``later``, its actor's other fields), performed:
    waiting on the question."""
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK, **later)
    flow(made, "review", [{"actor": "writer"}, ask, {"actor": "reviewer"}])
    last = run_flow(made, "review")
    return made, last.performance_id, last.run_id


# Requirement: A question records its limit when it's asked


def test_the_ask_records_its_limit_from_the_steps_settings(repo: Repo) -> None:
    made, _, ask = _asked(repo, TAKES)
    limit = _event(made, ask, "Run.Paused")["cue"]["question"]["limit"]
    assert limit == {
        "timeout": 3600,
        "timeoutSource": "step",
        "until": DEADLINE,
        "onTimeout": "recommendation",
        "onTimeoutSource": "step",
    }


def test_a_theatre_limit_set_while_the_flow_waits_doesnt_apply_to_its_question(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    wait = {"tool": "wait", "with": {"for": "1m"}}
    flow(made, "review", [wait, {"tool": "ask", "with": QUESTION}])
    last = run_flow(made, "review")
    store = git_service(made.repo, env={"TROUPE_ACTOR": "human:ada@example.com", **made.env})
    record_change(store, [(["theatre", "questions", "timeout"], "1h")])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("theatre")
    made.now = NOW + timedelta(minutes=2)
    _resume(made, last.performance_id)
    _, ask = runs_of(made, last.performance_id)
    assert "limit" not in _event(made, ask, "Run.Paused")["cue"]["question"]


# Requirement: Status's open question carries its limit (client-protocol)


def _questions(made: Harness) -> list[m.OpenQuestion]:
    result: m.StatusResult = settle(made, status, m.StatusRequest())
    check(result.to_data(), "status-result.schema.json")
    return result.questions


def test_status_carries_the_deadline_and_isnt_overdue_before_it(repo: Repo) -> None:
    made, _, _ = _asked(repo, FAILS)
    made.now = NOW + timedelta(minutes=59, seconds=59)
    [question] = _questions(made)
    assert (question.until, question.on_timeout, question.overdue) == (DEADLINE, "fail", False)


def test_status_says_overdue_from_the_deadline_on(repo: Repo) -> None:
    made, _, _ = _asked(repo, TAKES)
    made.now = NOW + timedelta(hours=1)
    [question] = _questions(made)
    assert (question.until, question.on_timeout, question.overdue) == (
        DEADLINE,
        "recommendation",
        True,
    )


def test_status_carries_no_limit_for_a_question_without_one(repo: Repo) -> None:
    made, _, _ = _asked(repo, {"tool": "ask", "with": QUESTION})
    [question] = _questions(made)
    assert (question.until, question.on_timeout, question.overdue) == (None, None, None)


# Requirement: Resume before a question's deadline is refused


def test_resume_before_the_deadline_is_refused_naming_it_and_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(repo, TAKES)
    made.now = NOW + timedelta(minutes=59)
    with pytest.raises(TroupeError) as refused:
        _resume(made, performance)
    assert refused.value.code == "performance.asking"
    assert "until its deadline, 2026-12-11 21:00+11:00" in refused.value.problem
    assert f"troupe answer {performance[:8]}" in refused.value.fix
    assert refused.value.details["until"] == DEADLINE
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


def test_resume_now_before_the_deadline_is_refused_saying_it_doesnt_cut_a_question_short(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo, TAKES)
    with pytest.raises(TroupeError) as refused:
        _resume(made, performance, now=True, reason="in a hurry")
    assert refused.value.code == "performance.asking"
    assert "--now doesn't cut a question short" in refused.value.problem
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


# Requirement: After the deadline, resume can take the recommendation


def test_after_the_deadline_resume_records_troupes_answer_and_carries_on(repo: Repo) -> None:
    made, performance, ask = _asked(repo, TAKES)
    made.now = NOW + timedelta(hours=1)
    result = _resume(made, performance, reason="checking in")
    assert result.run == ask
    _, _, reviewer = runs_of(made, performance)
    assert _topics(made, ask) == [
        "Run.Started",
        "Run.Paused",
        "Run.Answered",
        "Run.Ended",
        "Run.Exited",
    ]
    answered = _event(made, ask, "Run.Answered")
    assert answered["answer"] == {"type": "yes-no", "value": "yes"}
    assert answered["recommended"] is True
    assert "holder" not in answered  # troupe's says nothing about holding it (role-holders D5)
    lineage = answered["_lineage"]
    assert lineage["actor"]["kind"] == "system"
    assert lineage["reason"] == "no answer by 2026-12-11 21:00+11:00; took the recommendation"
    ended = _event(made, ask, "Run.Ended")
    assert ended["_lineage"]["actor"]["kind"] == "human"
    assert ended["_lineage"]["reason"] == "checking in"
    assert ended["output"]["by"]["value"].startswith("system:core@")
    # spec: question-limits, "Troupe takes the recommendation"
    assert _exited(made, ask) == {"exit": "done"}
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    assert "Run.Ended" in _topics(made, reviewer)
    assert _event(made, performance, "Performance.Ended")["outcome"] == "completed"


def test_the_next_step_is_told_troupe_answered(repo: Repo) -> None:
    # reviewer waits at director's gate, so its worktree, and the brief in it, stays.
    made, performance, _ = _asked(repo, TAKES, approvers=["director"])
    made.now = NOW + timedelta(hours=2)
    _resume(made, performance)
    _, _, reviewer = runs_of(made, performance)
    told = direction_of(made, reviewer)
    assert "Answered yes by system:core@" in told
    assert (", as director: no answer by 2026-12-11 21:00+11:00; took the recommendation.") in told


# Requirement: After the deadline, resume can fail the step


def test_after_the_deadline_resume_fails_the_step_and_leaves_the_work_unsettled(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo, FAILS)
    made.now = NOW + timedelta(days=1)
    result = _resume(made, performance)
    writer, ask_run = runs_of(made, performance)
    assert ask_run == ask
    assert _topics(made, ask) == [
        "Run.Started",
        "Run.Paused",
        "Run.Noticed",
        "Run.Ended",
        "Run.Exited",
    ]
    notice = _event(made, ask, "Run.Noticed")
    assert notice["notice"]["code"] == "question.timed-out"
    assert notice["notice"]["details"] == {"until": DEADLINE}
    assert notice["_lineage"]["actor"]["kind"] == "system"
    assert _timed_out_sent(made) == 1
    assert _event(made, ask, "Run.Ended")["outcome"] == {"outcome": "failed"}
    # spec: question-limits, "An ask that times out"
    assert _exited(made, ask) == {"exit": "timeout"}
    assert _event(made, performance, "Performance.Ended")["outcome"] == "failed"
    assert "Run.ChangesAccepted" not in _topics(made, writer)
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == ask
    from troupe.core.runs.changes import accept

    settle(made, accept, m.AcceptRequest.from_data({"run": performance}))
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


def test_after_a_timed_out_failure_discard_throws_the_work_away(repo: Repo) -> None:
    from troupe.core.runs.changes import discard

    made, performance, _ = _asked(repo, FAILS)
    made.now = NOW + timedelta(days=1)
    _resume(made, performance)
    settle(made, discard, m.DiscardRequest.from_data({"run": performance}))
    writer, _ = runs_of(made, performance)
    assert _topics(made, writer)[-1] == "Run.ChangesDiscarded"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"


def test_answering_a_question_that_timed_out_and_failed_is_refused_not_asking(
    repo: Repo,
) -> None:
    made, performance, _ = _asked(repo, FAILS)
    made.now = NOW + timedelta(days=1)
    _resume(made, performance)
    request = m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "late"})
    with pytest.raises(TroupeError) as refused:
        settle(made, answer, request)
    assert refused.value.code == "performance.not-asking"


def test_a_recommendation_that_no_longer_fits_after_the_deadline_fails_the_step(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Owner, 2026-12-08, on #709: as `troupe answer --recommended` would refuse it, resume
    # doesn't take it; the step fails as onTimeout: fail would, and the work waits.
    # Setting the flow checks the recommendation's `today` bound against the wall clock, so it's
    # held at NOW: the recommendation fits when the flow is set, whatever today is (#768).
    monkeypatch.setattr(client_session, "utc_now", lambda: NOW)
    dated = {
        **QUESTION,
        "answer": {"type": "date", "min": "today"},
        "recommendation": {"answer": "2026-12-12", "rationale": "before the freeze"},
    }
    ask = {"tool": "ask", "timeout": "1h", "onTimeout": "recommendation", "with": dated}
    made, performance, ask_run = _asked(repo, ask)
    made.now = NOW + timedelta(days=2)
    result = _resume(made, performance)
    assert _topics(made, ask_run) == [
        "Run.Started",
        "Run.Paused",
        "Run.Noticed",
        "Run.Ended",
        "Run.Exited",
    ]
    notice = _event(made, ask_run, "Run.Noticed")["notice"]
    assert notice["code"] == "question.timed-out"
    assert "the recommendation " in notice["problem"]
    assert _event(made, ask_run, "Run.Ended")["outcome"] == {"outcome": "failed"}
    assert _exited(made, ask_run) == {"exit": "timeout"}
    assert _event(made, performance, "Performance.Ended")["outcome"] == "failed"
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == ask_run


# Requirement: An answer given after the deadline still wins


def test_an_answer_after_the_deadline_before_any_resume_is_recorded_as_the_persons(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo, FAILS)
    made.now = NOW + timedelta(days=1)
    request = m.AnswerRequest.from_data(
        {"run": performance, "value": "no", "reason": "sorry, late"}
    )
    settle(made, answer, request)
    answered = _event(made, ask, "Run.Answered")
    assert answered["answer"] == {"type": "yes-no", "value": "no"}
    assert answered["_lineage"]["actor"]["kind"] == "human"
    assert _event(made, ask, "Run.Ended")["outcome"] == {"outcome": "succeeded"}


def test_answering_after_troupe_answered_is_refused_not_asking(repo: Repo) -> None:
    made, performance, _ = _asked(repo, TAKES, approvers=["director"])
    made.now = NOW + timedelta(hours=2)
    _resume(made, performance)
    request = m.AnswerRequest.from_data({"run": performance, "value": "no", "reason": "late"})
    with pytest.raises(TroupeError) as refused:
        settle(made, answer, request)
    assert refused.value.code == "performance.not-asking"


# Requirement: Resume after a deadline can be rehearsed


def test_rehearsing_a_failure_records_nothing_and_the_question_stays_open(repo: Repo) -> None:
    made, performance, ask = _asked(repo, FAILS)
    made.now = NOW + timedelta(days=1)
    result = _resume(made, performance, rehearse=True)
    assert result.rehearsed is True
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]
    assert _timed_out_sent(made) == 1


def _timed_out_sent(made: Harness) -> int:
    return sum(
        u.get("kind") == "notice" and u["notice"]["code"] == "question.timed-out"
        for u in made.updates
    )


def test_rehearsing_taking_the_recommendation_shows_the_rest_and_records_nothing(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo, TAKES)
    made.now = NOW + timedelta(days=1)
    result = _resume(made, performance, rehearse=True)
    assert result.rehearsed is True
    assert result.carried_on.rehearsal is not None
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]
