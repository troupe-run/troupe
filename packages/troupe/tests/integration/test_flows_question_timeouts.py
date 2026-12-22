"""An ask step's time limit, in process against a real git theatre: the limit recorded when it's
asked, with no onTimeout, resume refused before the deadline, and after it the step exiting
timeout, which ends the performance timed-out unrouted, or goes where the step routes it, a late
answer winning, and each rehearsed (spec: question-limits, "A question records its limit when it's
asked", "Each limit setting resolves through the layers on its own", "Resume before a question's
deadline is refused", "After the deadline, resume can fail the step", "An answer given after the
deadline still wins", "Resume after a deadline can be rehearsed"; pauses, "A paused run records its
pause and its resume"; question-timeouts design D4, D6, D7, D8; step-exits design D9). An agent's
mid-step question, which can take the recommendation, is in test_flows_mid_step_ask.py."""

import dataclasses
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import actor, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs.answer import answer
from troupe.core.runs.queries import status
from troupe.core.runs.resume import resume
from troupe.core.workspaces import worktree_path

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
DEADLINE = "2026-12-11T21:00:00+11:00"
"""An hour after NOW, in Sydney, where the harness's machine is."""
QUESTION: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
    "recommendation": {"answer": "yes", "rationale": "the tests pass"},
}
LIMITED: dict[str, Any] = {"tool": "ask", "timeout": "1h", "with": QUESTION}
"""An ask step with a limit, whose timeout exit is unrouted."""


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


def _asked(
    repo: Repo, ask: dict[str, Any], *, theatre: Mapping[str, Any] | None = None
) -> tuple[_Clocked, str, str]:
    """writer, then ``ask``, then reviewer, and chaser, which only ``ask``'s exits can route to,
    performed with the theatre's ``questions`` set to ``theatre``: waiting on the question."""
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    if "chaser" in str(ask.get("next")):
        actor(made, "chaser", INIT, write("src/c.txt", "chased\n"), OK)
    if theatre is not None:
        store = git_service(made.repo, env={"TROUPE_ACTOR": "human:ada@example.com", **made.env})
        record_change(
            store, [(["theatre", "questions", key], value) for key, value in theatre.items()]
        )
        flush(made.repo.path, read_config(store).config, {})
        made.repo.commit_all("theatre")
    steps = [{"actor": "writer"}, ask, {"actor": "reviewer"}]
    if "chaser" in str(ask.get("next")):
        steps.append({"actor": "chaser"})
    flow(made, "review", steps)
    last = run_flow(made, "review")
    return made, last.performance_id, last.run_id


# Requirement: A question records its limit when it's asked


def test_the_ask_records_its_limit_from_the_steps_settings_with_no_on_timeout(repo: Repo) -> None:
    made, _, ask = _asked(repo, LIMITED)
    limit = _event(made, ask, "Run.Paused")["cue"]["question"]["limit"]
    assert limit == {"timeout": 3600, "timeoutSource": "step", "until": DEADLINE}


# Requirement: Each limit setting resolves through the layers on its own


def test_the_theatres_limit_applies_but_its_on_timeout_doesnt_the_timeout_exit_is_taken(
    repo: Repo,
) -> None:
    ask = {"tool": "ask", "with": QUESTION}
    theatre = {"timeout": "1h", "onTimeout": "recommendation"}
    made, performance, run = _asked(repo, ask, theatre=theatre)
    limit = _event(made, run, "Run.Paused")["cue"]["question"]["limit"]
    assert limit == {"timeout": 3600, "timeoutSource": "theatre", "until": DEADLINE}
    made.now = NOW + timedelta(hours=1)
    _resume(made, performance)
    assert "Run.Answered" not in _topics(made, run)
    assert _exited(made, run) == {"exit": "timeout"}
    assert _event(made, performance, "Performance.Ended")["outcome"] == "timed-out"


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


def test_status_carries_the_deadline_and_where_the_timeout_goes_before_it(repo: Repo) -> None:
    made, _, _ = _asked(repo, {**LIMITED, "next": {"done": "reviewer", "timeout": "discard"}})
    made.now = NOW + timedelta(minutes=59, seconds=59)
    [question] = _questions(made)
    assert (question.until, question.on_timeout, question.overdue) == (DEADLINE, None, False)
    assert question.timeout_route == m.Route(end="discard")


def test_status_says_overdue_from_the_deadline_on(repo: Repo) -> None:
    made, _, _ = _asked(repo, LIMITED)
    made.now = NOW + timedelta(hours=1)
    [question] = _questions(made)
    assert (question.until, question.overdue) == (DEADLINE, True)
    assert question.timeout_route == m.Route(ends="timed-out")


def test_status_carries_no_limit_for_a_question_without_one(repo: Repo) -> None:
    made, _, _ = _asked(repo, {"tool": "ask", "with": QUESTION})
    [question] = _questions(made)
    assert (question.until, question.on_timeout, question.overdue) == (None, None, None)
    assert question.timeout_route is None


# Requirement: Resume before a question's deadline is refused


def test_resume_before_the_deadline_is_refused_naming_it_and_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(repo, LIMITED)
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
    made, performance, ask = _asked(repo, LIMITED)
    with pytest.raises(TroupeError) as refused:
        _resume(made, performance, now=True, reason="in a hurry")
    assert refused.value.code == "performance.asking"
    assert "--now doesn't cut a question short" in refused.value.problem
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


# Requirement: After the deadline, resume can fail the step


def test_after_the_deadline_resume_exits_timeout_ends_timed_out_and_leaves_the_work_unsettled(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo, LIMITED)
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
    assert len(_timed_out_sent(made)) == 1
    assert _event(made, ask, "Run.Ended")["outcome"] == {"outcome": "failed"}
    # spec: question-limits, "An ask that times out"; troupe chose the exit (step-exits D4)
    assert _exited(made, ask) == {"exit": "timeout"}
    assert _event(made, ask, "Run.Exited")["_lineage"]["actor"]["kind"] == "system"
    assert _event(made, performance, "Performance.Ended")["outcome"] == "timed-out"
    assert "Run.ChangesAccepted" not in _topics(made, writer)
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == ask
    from troupe.core.runs.changes import accept

    settle(made, accept, m.AcceptRequest.from_data({"run": performance}))
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


def test_after_a_timed_out_performance_discard_throws_the_work_away(repo: Repo) -> None:
    from troupe.core.runs.changes import discard

    made, performance, _ = _asked(repo, LIMITED)
    made.now = NOW + timedelta(days=1)
    _resume(made, performance)
    settle(made, discard, m.DiscardRequest.from_data({"run": performance}))
    writer, _ = runs_of(made, performance)
    assert _topics(made, writer)[-1] == "Run.ChangesDiscarded"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"


def test_a_timeout_routed_to_discard_ends_rejected_and_removes_the_worktrees(repo: Repo) -> None:
    made, performance, ask = _asked(
        repo, {**LIMITED, "next": {"done": "reviewer", "timeout": "discard"}}
    )
    writer, _ = runs_of(made, performance)
    assert worktree_path(repo.path, writer).is_dir()
    made.now = NOW + timedelta(days=1)
    _resume(made, performance)
    assert _exited(made, ask) == {"exit": "timeout"}
    assert _event(made, performance, "Performance.Ended")["outcome"] == "rejected"
    assert not worktree_path(repo.path, writer).exists()
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"


def test_a_timeout_routed_on_starts_the_step_it_names_and_not_the_others(repo: Repo) -> None:
    made, performance, ask = _asked(
        repo, {**LIMITED, "next": {"done": "reviewer", "timeout": "chaser"}}
    )
    made.now = NOW + timedelta(days=1)
    _resume(made, performance)
    _, _, chaser = runs_of(made, performance)
    started = _event(made, chaser, "Run.Started")
    assert started["step"] == "chaser"
    assert started["came_from"] == {"run": ask, "exit": "timeout"}
    assert (repo.path / "src" / "c.txt").read_text(encoding="utf-8") == "chased\n"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") != "reviewed\n"
    assert _event(made, performance, "Performance.Ended")["outcome"] == "completed"


def test_answering_a_question_that_timed_out_is_refused_not_asking(repo: Repo) -> None:
    made, performance, _ = _asked(repo, LIMITED)
    made.now = NOW + timedelta(days=1)
    _resume(made, performance)
    request = m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "late"})
    with pytest.raises(TroupeError) as refused:
        settle(made, answer, request)
    assert refused.value.code == "performance.not-asking"


# Requirement: An answer given after the deadline still wins


def test_an_answer_after_the_deadline_before_any_resume_is_recorded_as_the_persons(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo, LIMITED)
    made.now = NOW + timedelta(days=1)
    request = m.AnswerRequest.from_data(
        {"run": performance, "value": "no", "reason": "sorry, late"}
    )
    settle(made, answer, request)
    answered = _event(made, ask, "Run.Answered")
    assert answered["answer"] == {"type": "yes-no", "value": "no"}
    assert answered["_lineage"]["actor"]["kind"] == "human"
    assert _event(made, ask, "Run.Ended")["outcome"] == {"outcome": "succeeded"}
    assert _exited(made, ask) == {"exit": "done"}


# Requirement: Resume after a deadline can be rehearsed


def _timed_out_sent(made: Harness) -> list[str]:
    return [
        str(u["notice"]["problem"])
        for u in made.updates
        if u.get("kind") == "notice" and u["notice"]["code"] == "question.timed-out"
    ]


def test_rehearsing_an_unrouted_timeout_records_nothing_and_the_question_stays_open(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo, LIMITED)
    made.now = NOW + timedelta(days=1)
    result = _resume(made, performance, rehearse=True)
    assert result.rehearsed is True
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]
    [said] = _timed_out_sent(made)
    assert "the performance ends timed-out" in said


def test_rehearsing_a_timeout_routed_to_discard_says_so_and_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(
        repo, {**LIMITED, "next": {"done": "reviewer", "timeout": "discard"}}
    )
    made.now = NOW + timedelta(days=1)
    result = _resume(made, performance, rehearse=True)
    assert result.rehearsed is True
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]
    [said] = _timed_out_sent(made)
    assert "which discards the performance's work" in said


def test_rehearsing_a_timeout_routed_on_shows_the_step_it_reaches(repo: Repo) -> None:
    made, performance, ask = _asked(
        repo, {**LIMITED, "next": {"done": "reviewer", "timeout": "chaser"}}
    )
    made.now = NOW + timedelta(days=1)
    result = _resume(made, performance, rehearse=True)
    assert result.carried_on.rehearsal is not None
    rehearsal = result.carried_on.rehearsal
    assert rehearsal.steps is not None
    assert [step.step_id for step in rehearsal.steps] == ["chaser"]
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]
