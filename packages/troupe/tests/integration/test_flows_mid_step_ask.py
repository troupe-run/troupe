"""An agent asking a question mid-step, in process against a real git theatre: the run pauses on
an answer cue, with its role and limit from the call's, the actor's and the theatre's layers; an
answer carries the same run on with the answer as the call's result; after the deadline, resume
takes the recommendation or fails the step; discard ends it cancelled; a malformed call costs the
agent a turn, not the run (spec: agent-questions, "An agent can ask a question mid-step", "Answering
an agent's question carries the agent on", "After the deadline, an agent's question takes its
recommendation", "After the deadline, an agent's question can fail its step"; pauses; mid-step-ask
design D5 to D9, D11)."""

import dataclasses
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import actor, events, flow, run_flow, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core import gates
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal, Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs import changes
from troupe.core.runs.answer import answer
from troupe.core.runs.changes import discard
from troupe.core.runs.resume import resume
from troupe.core.workspaces import worktree_path

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
"""20:00 in Sydney, where the harness's machine is."""
QUESTION: dict[str, Any] = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "nobody passes it"},
}
ADA = "human:ada@example.com"


def asks(
    question: Mapping[str, Any] = QUESTION,
    call: str = "q1",
    **check: Any,  # noqa: ANN401
) -> dict[str, Any]:
    """A script's tool step calling ask with ``question``, whose result it's carried on with must
    hold ``check`` (answer, by, role or reason)."""
    # As JSON text: a script's input object takes only text, numbers and true or false.
    step: dict[str, Any] = {"name": "ask", "input": json.dumps(question), "callId": call}
    if check:
        step["resumed"] = check
    return {"tool": step}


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


def _writer(
    repo: Repo,
    *steps: dict[str, Any],
    theatre: Mapping[str, Any] | None = None,
    **fields: Any,  # noqa: ANN401
) -> _Clocked:
    """writer, offered ask, writes a.txt, asks whether to keep the v1 flag, then writes b.txt;
    ``steps`` in place of all that when given; ``theatre``: the theatre's questions settings."""
    made = _Clocked(repo)
    played = steps or (write("src/a.txt", "before\n"), asks(), write("src/b.txt", "after\n"), OK)
    actor(made, "writer", INIT, *played, tools=["ask"], **fields)
    if theatre:
        store = git_service(made.repo, env={"TROUPE_ACTOR": ADA, **made.env})
        record_change(
            store, [(["theatre", "questions", key], value) for key, value in theatre.items()]
        )
        flush(made.repo.path, read_config(store).config, {})
    flow(made, "release", [{"actor": "writer"}])
    return made


def _topics(made: Harness, stream: str) -> list[str]:
    return [topic for topic, _ in events(made, stream)]


def _all(made: Harness, stream: str, topic: str) -> list[dict[str, Any]]:
    return [state for name, state in events(made, stream) if name == topic]


def _one_notice(made: Harness, stream: str) -> dict[str, Any]:
    """The one Run.Noticed on ``stream``. A wrong count names every notice's code and problem,
    so a failure says which notice came (#914, #820)."""
    noticed = _all(made, stream, "Run.Noticed")
    got = [(state["notice"]["code"], state["notice"]["problem"]) for state in noticed]
    assert len(noticed) == 1, f"expected one notice, got {got}"
    return noticed[0]


def _answer(made: Harness, run: str, **asked: Any) -> m.AnswerResult:  # noqa: ANN401
    data = {"run": run, "reason": "nobody uses it", **asked}
    check(data, "answer-request.schema.json")
    result: m.AnswerResult = settle(made, answer, m.AnswerRequest.from_data(data))
    check(result.to_data(), "answer-result.schema.json")
    return result


def _resume(made: Harness, run: str, **asked: Any) -> m.ResumeResult:  # noqa: ANN401
    request = m.ResumeRequest.from_data({"run": run, **asked})
    result: m.ResumeResult = settle(made, resume, request)
    check(result.to_data(), "resume-result.schema.json")
    return result


def _question(made: Harness, run: str) -> dict[str, Any]:
    [pause] = _all(made, run, "Run.Paused")
    question: dict[str, Any] = pause["cue"]["question"]
    return question


def _performance_end(made: Harness, performance: str) -> str:
    [ended] = _all(made, performance, "Performance.Ended")
    return str(ended["outcome"])


# Requirement: An agent can ask a question mid-step (agent-questions)


def test_an_agents_question_pauses_its_run_on_an_answer_cue_recorded_by_the_agent(
    repo: Repo,
) -> None:
    made = _writer(repo)
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    [pause] = _all(made, paused.run_id, "Run.Paused")
    assert pause["cue"]["kind"] == "answer"
    assert pause["call"]["tool"] == "ask"
    assert pause["lineage"]["actor"] == {"kind": "agent", "id": "writer", "source": "troupe"}
    question = pause["cue"]["question"]
    assert question["headline"] == QUESTION["headline"]
    assert question["recommendation"] == {
        "answer": {"type": "choice", "value": ["drop"]},
        "rationale": "nobody passes it",
    }
    assert (question["to"], question["toSource"]) == ("director", "default")
    assert "limit" not in question


@pytest.mark.parametrize(
    ("question", "fields", "theatre", "source"),
    [
        ({**QUESTION, "to": "director"}, {"questions": {"to": "director"}}, None, "call"),
        (QUESTION, {"questions": {"to": "director"}}, {"to": "director"}, "actor"),
        (QUESTION, {}, {"to": "director"}, "theatre"),
    ],
    ids=["the call's", "the actor's", "the theatre's"],
)
def test_the_role_comes_from_the_nearest_layer_that_names_one(
    repo: Repo,
    question: dict[str, Any],
    fields: dict[str, Any],
    theatre: dict[str, Any] | None,
    source: str,
) -> None:
    made = _writer(repo, asks(question), OK, theatre=theatre, **fields)
    paused = run_flow(made, "release")
    asked = _question(made, paused.run_id)
    assert (asked["to"], asked["toSource"]) == ("director", source)


def test_the_actors_limit_wins_over_the_theatres_each_setting_on_its_own(repo: Repo) -> None:
    made = _writer(
        repo,
        asks(),
        OK,
        questions={"timeout": "2d"},
        theatre={"timeout": "1h", "onTimeout": "recommendation"},
    )
    paused = run_flow(made, "release")
    assert _question(made, paused.run_id)["limit"] == {
        "timeout": 2 * 86400,
        "timeoutSource": "actor",
        "until": "2026-12-13T20:00:00+11:00",
        "onTimeout": "recommendation",
        "onTimeoutSource": "theatre",
    }


def test_an_actors_never_means_no_limit_whatever_the_theatre_sets(repo: Repo) -> None:
    made = _writer(repo, asks(), OK, questions={"timeout": "never"}, theatre={"timeout": "1h"})
    paused = run_flow(made, "release")
    assert "limit" not in _question(made, paused.run_id)


def test_the_theatre_set_while_the_question_waits_doesnt_change_it(repo: Repo) -> None:
    made = _writer(repo)
    paused = run_flow(made, "release")
    store = git_service(made.repo, env={"TROUPE_ACTOR": ADA, **made.env})
    record_change(store, [(["theatre", "questions", "timeout"], "1m")])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("theatre")
    made.now = NOW + timedelta(hours=1)
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "performance.asking"


# Requirement: Answering an agent's question carries the agent on (agent-questions)


def test_answering_carries_the_same_run_on_with_the_answer_as_the_calls_result(
    repo: Repo,
) -> None:
    made = _writer(
        repo,
        write("src/a.txt", "before\n"),
        asks(answer=["drop"], by=ADA, role="director", reason="nobody uses it"),
        write("src/b.txt", "after\n"),
        OK,
    )
    paused = run_flow(made, "release")
    made.now = NOW + timedelta(days=2)
    result = _answer(made, paused.performance_id, value="drop")
    assert result.run == paused.run_id
    topics = _topics(made, paused.run_id)
    assert topics.count("Run.Started") == 1
    assert topics.count("Run.WorktreeMade") == 1
    assert topics.index("Run.Answered") < topics.index("Run.Ended")
    assert "Run.Resumed" not in topics
    [answered] = _all(made, paused.run_id, "Run.Answered")
    assert answered["answer"] == {"type": "choice", "value": ["drop"]}
    assert answered["lineage"]["actor"]["id"] == "ada@example.com"
    [ended] = _all(made, paused.run_id, "Run.Ended")
    # The script's resumed check passed: the run would have ended with an error result otherwise.
    assert ended["outcome"]["outcome"] == "succeeded"
    changes = ended["changes"]
    assert (changes["added"], changes["modified"], changes["deleted"]) == (0, 2, 0)


def test_an_agent_can_ask_twice_and_each_answer_carries_it_on(repo: Repo) -> None:
    second = {**QUESTION, "headline": "Keep the v2 flag or drop it?"}
    made = _writer(
        repo,
        asks(answer=["drop"]),
        asks(second, "q2", answer=["keep"]),
        OK,
    )
    paused = run_flow(made, "release")
    _answer(made, paused.performance_id, value="drop")
    _answer(made, paused.performance_id, value="keep", reason="v2 is still read")
    assert _topics(made, paused.run_id).count("Run.Paused") == 2
    assert _topics(made, paused.run_id).count("Run.Answered") == 2
    [ended] = _all(made, paused.run_id, "Run.Ended")
    assert ended["outcome"]["outcome"] == "succeeded"


def test_a_second_answer_to_an_answered_question_is_refused(repo: Repo) -> None:
    made = _writer(repo)
    paused = run_flow(made, "release")
    _answer(made, paused.performance_id, value="drop")
    with pytest.raises(TroupeError) as refused:
        _answer(made, paused.performance_id, value="keep")
    assert refused.value.code == "performance.not-asking"


def test_rehearsing_an_answer_records_nothing(repo: Repo) -> None:
    made = _writer(repo)
    paused = run_flow(made, "release")
    before = _topics(made, paused.run_id)
    _answer(made, paused.performance_id, value="drop", rehearse=True)
    assert _topics(made, paused.run_id) == before


def test_ctrl_c_before_the_answer_is_recorded_leaves_the_agents_question_open(repo: Repo) -> None:
    made = _writer(repo)
    paused = run_flow(made, "release")
    before = _topics(made, paused.run_id)
    made.cancel = CancelSignal()  # perform's own is bound to its closed loop
    made.cancel.request()
    result = _answer(made, paused.performance_id, value="drop")
    assert result.carried_on.run is not None
    assert result.carried_on.run.state == "waiting"
    assert _topics(made, paused.run_id) == before


# Requirement: After the deadline, an agent's question takes its recommendation, or fails its step


def test_after_the_deadline_resume_takes_the_recommendation_and_carries_the_agent_on(
    repo: Repo,
) -> None:
    by = f"system:{gates.troupe_actor().id}"
    made = _writer(
        repo,
        asks(
            answer=["drop"],
            by=by,
            role="director",
            reason="no answer by 2026-12-11 21:00+11:00; took the recommendation",
        ),
        OK,
        questions={"timeout": "1h", "onTimeout": "recommendation"},
    )
    paused = run_flow(made, "release")
    made.now = NOW + timedelta(hours=1)
    _resume(made, paused.performance_id, reason="the hour is up")
    [answered] = _all(made, paused.run_id, "Run.Answered")
    assert answered["recommended"] is True
    assert answered["lineage"]["actor"]["kind"] == "system"
    [ended] = _all(made, paused.run_id, "Run.Ended")
    assert ended["outcome"]["outcome"] == "succeeded"
    # The agent's run records its exit only as it ends, not when troupe answers (step-exits D4).
    topics = _topics(made, paused.run_id)
    assert topics.index("Run.Answered") < topics.index("Run.Ended") < topics.index("Run.Exited")
    [exited] = _all(made, paused.run_id, "Run.Exited")
    assert exited["exit"] == "done"
    assert _performance_end(made, paused.performance_id) == "completed"


def test_after_the_deadline_a_failing_limit_fails_the_step_and_removes_the_scratch(
    repo: Repo,
) -> None:
    made = _writer(repo, write("src/a.txt", "before\n"), asks(), OK, questions={"timeout": "1h"})
    paused = run_flow(made, "release")
    [pause] = _all(made, paused.run_id, "Run.Paused")
    scratch = Path(pause["scratch"])
    assert scratch.is_dir()
    made.now = NOW + timedelta(hours=1)
    _resume(made, paused.performance_id, reason="the hour is up")
    topics = _topics(made, paused.run_id)
    assert topics.index("Run.Noticed") < topics.index("Run.Ended")
    noticed = _one_notice(made, paused.run_id)
    assert noticed["notice"]["code"] == "question.timed-out"
    assert "question writer asked at step writer" in noticed["notice"]["problem"]
    [ended] = _all(made, paused.run_id, "Run.Ended")
    assert ended["outcome"] == {"outcome": "failed"}
    # Its work is captured, so it waits for accept or discard (#740 review).
    assert "diff" in ended["changes"]
    assert "error" not in ended["changes"]
    [exited] = _all(made, paused.run_id, "Run.Exited")
    assert exited["exit"] == "timeout"
    # Its timeout exit is unrouted, so the performance ends timed-out (#897).
    assert _performance_end(made, paused.performance_id) == "timed-out"
    assert not scratch.exists()
    assert worktree_path(repo.path, paused.run_id).is_dir()


def _failed_by_its_limit(repo: Repo) -> tuple[_Clocked, m.RunSummary]:
    """writer writes a.txt, then asks with a 1h limit that fails the step; resumed after it."""
    made = _writer(
        repo,
        write("src/a.txt", "before\n"),
        asks(),
        OK,
        questions={"timeout": "1h", "onTimeout": "fail"},
    )
    paused = run_flow(made, "release")
    made.now = NOW + timedelta(hours=1)
    _resume(made, paused.performance_id, reason="the hour is up")
    return made, paused


def test_after_the_deadline_a_recommendation_that_has_passed_exits_timeout_and_times_out(
    repo: Repo,
) -> None:
    # spec: question-limits, "A date recommendation that has passed". The scripted runner checks
    # the recommendation with the real clock, so it's tomorrow; troupe asks at NOW, when it fits,
    # and resumes three days after the real today, when it no longer does.
    tomorrow = (datetime.now(ZoneInfo("Australia/Sydney")) + timedelta(days=1)).date()
    question = {
        **QUESTION,
        "answer": {"type": "date", "min": "today"},
        "recommendation": {"answer": tomorrow.isoformat(), "rationale": "soonest"},
    }
    made = _writer(
        repo,
        write("src/a.txt", "before\n"),
        asks(question),
        OK,
        questions={"timeout": "1h", "onTimeout": "recommendation"},
    )
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    made.now = datetime.now(UTC) + timedelta(days=3)
    _resume(made, paused.performance_id)
    assert _all(made, paused.run_id, "Run.Answered") == []
    noticed = _one_notice(made, paused.run_id)
    assert noticed["notice"]["code"] == "question.timed-out"
    assert "the recommendation " in noticed["notice"]["problem"]
    [exited] = _all(made, paused.run_id, "Run.Exited")
    assert exited["exit"] == "timeout"
    assert _performance_end(made, paused.performance_id) == "timed-out"


def test_the_work_a_failing_limit_left_can_be_accepted(repo: Repo) -> None:
    # The notice's fix names accept, so accept keeps the work (#740 review).
    made, paused = _failed_by_its_limit(repo)
    noticed = _one_notice(made, paused.run_id)
    assert f"troupe accept {paused.performance_id[:8]}" in noticed["notice"]["fix"]
    settle(made, changes.accept, m.AcceptRequest.from_data({"run": paused.performance_id}))
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "before\n"
    assert "Run.ChangesAccepted" in _topics(made, paused.run_id)
    assert not worktree_path(repo.path, paused.run_id).exists()


def test_the_work_a_failing_limit_left_can_be_discarded(repo: Repo) -> None:
    made, paused = _failed_by_its_limit(repo)
    settle(made, changes.discard, m.DiscardRequest.from_data({"run": paused.performance_id}))
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert "Run.ChangesDiscarded" in _topics(made, paused.run_id)
    assert not worktree_path(repo.path, paused.run_id).exists()


def test_resume_before_the_deadline_is_refused(repo: Repo) -> None:
    made = _writer(repo, asks(), OK, questions={"timeout": "1h"})
    paused = run_flow(made, "release")
    made.now = NOW + timedelta(minutes=59)
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id, now=True, reason="impatient")
    assert refused.value.code == "performance.asking"


# Requirement: Discard while an agent's question waits (pauses)


def test_discarding_while_an_agents_question_waits_ends_it_cancelled_and_removes_its_scratch(
    repo: Repo,
) -> None:
    made = _writer(repo)
    paused = run_flow(made, "release")
    [pause] = _all(made, paused.run_id, "Run.Paused")
    scratch = Path(pause["scratch"])
    settle(made, discard, m.DiscardRequest.from_data({"run": paused.performance_id}))
    assert not scratch.exists()
    assert not worktree_path(repo.path, paused.run_id).exists()
    [ended] = _all(made, paused.run_id, "Run.Ended")
    assert ended["outcome"] == {"outcome": "cancelled"}


# Requirement: A malformed question from an agent is an error result (agent-questions)


def test_a_malformed_call_is_an_error_result_and_the_fixed_one_pauses_once(repo: Repo) -> None:
    malformed = {key: value for key, value in QUESTION.items() if key != "recommendation"}
    made = _writer(
        repo,
        {
            "tool": {
                "name": "ask",
                "input": json.dumps({**malformed, "timeout": "1h"}),
                "isError": True,
            }
        },
        asks(),
        OK,
    )
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    results = [
        state["event"]
        for state in _all(made, paused.run_id, "Run.Reported")
        if state["event"]["type"] == "tool_result"
    ]
    [refused] = results
    assert refused["isError"] is True
    said = refused["outputSummary"]
    assert "recommendation is required" in said
    assert "ask doesn't take timeout" in said
    assert _topics(made, paused.run_id).count("Run.Paused") == 1


# Requirement: A recommendation that stops fitting as it's recorded fails the run (pauses)


@pytest.mark.timing_sensitive(issue=820)
def test_a_recommendation_that_stops_fitting_between_the_runners_check_and_troupes_fails_the_run(
    repo: Repo,
) -> None:
    # The scripted runner checks with the real clock; troupe records with the harness's, three
    # days on, as if the day changed between the two. Tomorrow fits from today on at the runner
    # whenever the test runs.
    tomorrow = (datetime.now(ZoneInfo("Australia/Sydney")) + timedelta(days=1)).date()
    question = {
        **QUESTION,
        "answer": {"type": "date", "min": "today"},
        "recommendation": {"answer": tomorrow.isoformat(), "rationale": "soonest"},
    }
    made = _writer(repo, write("src/a.txt", "before\n"), asks(question), OK)
    made.now = datetime.now(UTC) + timedelta(days=3)
    result = run_flow(made, "release")
    assert result.state == "ended"
    topics = _topics(made, result.run_id)
    assert "Run.Paused" not in topics
    noticed = _one_notice(made, result.run_id)
    notice = noticed["notice"]
    assert notice["code"] == "question.no-longer-fits"
    assert notice["details"]["field"] == "recommendation.answer"
    assert tomorrow.isoformat() not in json.dumps(notice)
    [ended] = _all(made, result.run_id, "Run.Ended")
    assert ended["outcome"]["outcome"] == "failed"
    assert ended["outcome"]["error"]["code"] == "question.no-longer-fits"
    assert "result" not in ended["outcome"]
    assert _performance_end(made, result.performance_id) == "failed"


# Requirement: an actor offered ask needs a machine whose zone can be named (mid-step-ask D4)


def test_an_actor_offered_ask_on_a_machine_whose_zone_cant_be_named_is_refused_before_starting(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK, tools=["ask"])
    made.env = {**made.env, "TZ": "Mars/Olympus"}
    with pytest.raises(TroupeError) as refused:
        run_flow(made, "writer")
    assert refused.value.code == "environment.zone-unknown"
    assert [u for u in made.updates if u.get("kind") == "started"] == []
