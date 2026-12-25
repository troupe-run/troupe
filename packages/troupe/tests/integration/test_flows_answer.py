"""Answering a flow's question, in process against a real git theatre: the answer and the ask's end
recorded in one batch, the rest of the flow run, the last step's landing, answered once (a second
answer, two at once), only by a person, only in the performance's home, rehearsed, and a Ctrl-C
before it's recorded (spec: questions, "Answering carries the performance on", "A question is
answered once, in its home, by its role's holder", "Answering can be rehearsed", "Ctrl-C before an
answer is recorded leaves the question open"; questions design D6, D9, D11)."""

import asyncio
import dataclasses
import json
import os
import shutil
import threading
import traceback
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from client_schemas import check
from core_allowance import WITHIN
from flowtesting import actor, direction_of, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal, Session
from troupe.core.errors import TroupeError
from troupe.core.runs.answer import answer
from troupe.core.runs.backends import lease_dir
from troupe.core.runs.queries import claim_performance
from troupe.platform import locks
from troupe.platform.errors import ZoneUnknownError
from troupe.platform.files import WaitCallback

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
ASK: dict[str, Any] = {
    "tool": "ask",
    "with": {
        "headline": "Ship the writer's change to reviewers?",
        "synopsis": "writer changed the CLI's flags; see the diff.",
        "answer": {"type": "yes-no"},
        "recommendation": {"answer": "yes", "rationale": "the tests pass"},
    },
}
VALUE = "https://troupe.run/protocol/value.schema.json#/$defs/value"


class _Clocked(Harness):
    """A harness whose sessions read ``now`` and pin the machine's zone to ``tz`` (None: a
    machine whose zone can't be named)."""

    now: datetime = NOW
    tz: str | None = "Australia/Sydney"

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now, zone=self._zone)

    def _zone(self, env: Mapping[str, str]) -> ZoneInfo:
        if self.tz is None:
            raise ZoneUnknownError("not-found")
        return ZoneInfo(self.tz)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _topics(made: Harness, stream: str) -> list[str]:
    return [topic for topic, _ in events(made, stream)]


def _answer(made: Harness, run: str, **asked: Any) -> m.AnswerResult:  # noqa: ANN401
    data = {"run": run, "reason": "looks fine", **asked}
    check(data, "answer-request.schema.json")
    result: m.AnswerResult = settle(made, answer, m.AnswerRequest.from_data(data))
    check(result.to_data(), "answer-result.schema.json")
    return result


def _review(repo: Repo, steps: list[dict[str, Any]]) -> _Clocked:
    """writer and reviewer, in a flow of ``steps``."""
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(made, "review", steps)
    return made


def _asked(repo: Repo) -> tuple[_Clocked, str, str]:
    """writer, then an ask, with reviewer to come: performed, waiting on the question."""
    made = _review(repo, [{"actor": "writer"}, ASK, {"actor": "reviewer"}])
    last = run_flow(made, "review")
    return made, last.performance_id, last.run_id


# Requirement: Answering carries the performance on


def test_an_answer_is_recorded_with_the_asks_end_and_the_rest_of_the_flow_runs(
    repo: Repo,
) -> None:
    made, performance, ask = _asked(repo)
    result = _answer(made, performance[:8], value="yes")
    assert (result.run, result.rehearsed) == (ask, False)
    writer, _, reviewer = runs_of(made, performance)
    assert _topics(made, ask) == [
        "Run.Started",
        "Run.Paused",
        "Run.Answered",
        "Run.Ended",
        "Run.Exited",
    ]
    [(_, answered)] = [e for e in events(made, ask) if e[0] == "Run.Answered"]
    yes = {"type": "yes-no", "value": "yes"}
    assert (answered["answer"], answered["role"], answered["recommended"]) == (
        yes,
        "director",
        False,
    )
    lineage = answered["_lineage"]
    assert (lineage["reason"], lineage["via"]) == ("looks fine", "cli")
    assert lineage["actor"]["kind"] == "human"
    [(_, ended)] = [e for e in events(made, ask) if e[0] == "Run.Ended"]
    assert ended["outcome"] == {"outcome": "succeeded"}
    assert ended["output"]["answer"] == {"shape": VALUE, "data": yes}
    assert ended["output"]["reason"] == {"type": "text", "value": "looks fine"}
    assert ended["output"]["by"] == {"type": "text", "value": "human:ada@example.com"}
    assert ended["output"]["role"] == {"type": "text", "value": "director"}
    [(_, started), *_] = events(made, reviewer)
    assert started["workspace"]["builtOn"] == writer
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    *_, (topic, end) = events(made, performance)
    assert (topic, end["outcome"]) == ("Performance.Ended", "completed")
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == reviewer


def test_the_next_step_is_told_the_answer_and_reads_the_question_and_output(
    repo: Repo,
) -> None:
    # The theatre's own edit to src/b.txt makes reviewer's landing conflict, so its worktree,
    # with the performance history this test reads from it, stays; a clean landing removes it.
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    last = run_flow(made, "review")
    (repo.path / "src" / "b.txt").write_text("mine\n", encoding="utf-8")
    _answer(made, last.performance_id, value="yes")
    ask, reviewer = runs_of(made, last.performance_id)
    assert events(made, reviewer)[-1][0] == "Run.LandingConflicted"
    told = direction_of(made, reviewer)
    assert (
        "The step before this one:\n"
        'Step ask director "Ship the writer\'s change to reviewers?": succeeded.\n'
        "It asked for yes-no, recommending yes (the tests pass).\n"
        "Answered yes by human:ada@example.com, as director: looks fine."
    ) in told
    assert "ask, succeeded: .troupe/performance/1-ask/" in told
    [(_, started), *_] = events(made, reviewer)
    history = repo.path / started["workspace"]["path"] / ".troupe" / "performance" / "1-ask"
    output = json.loads((history / "output.json").read_text(encoding="utf-8"))
    assert output["answer"] == {"shape": VALUE, "data": {"type": "yes-no", "value": "yes"}}
    assert output["reason"] == {"type": "text", "value": "looks fine"}
    assert output["role"] == {"type": "text", "value": "director"}
    question = json.loads((history / "question.json").read_text(encoding="utf-8"))
    [(_, paused)] = [e for e in events(made, ask) if e[0] == "Run.Paused"]
    assert question == paused["cue"]["question"]


def test_taking_the_recommendation_records_it_marked_so(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    _answer(made, performance, recommended=True, reason="agreed")
    [(_, answered)] = [e for e in events(made, ask) if e[0] == "Run.Answered"]
    assert answered["answer"] == {"type": "yes-no", "value": "yes"}
    assert answered["recommended"] is True


def test_answering_the_last_step_lands_the_work_kept_at_the_end(repo: Repo) -> None:
    made = _review(repo, [{"actor": "writer"}, ASK])
    last = run_flow(made, "review")
    result = _answer(made, last.performance_id, value="no")
    writer, ask = runs_of(made, last.performance_id)
    assert _topics(made, ask)[-2:] == ["Run.Ended", "Run.Exited"]
    assert _topics(made, writer)[-1] == "Run.ChangesAccepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    *_, (topic, end) = events(made, last.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "completed")
    assert result.carried_on.performance is not None


def test_a_value_the_type_doesnt_take_is_refused_and_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    with pytest.raises(TroupeError) as refused:
        _answer(made, performance, value="y")
    assert refused.value.code == "question.invalid-answer"
    assert "yes" in refused.value.details["valid"]
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


def test_an_answer_on_a_machine_whose_zone_cant_be_named_is_refused_naming_tz(repo: Repo) -> None:
    # Never read in UTC instead (owner, 2026-12-06).
    made, performance, ask = _asked(repo)
    made.tz = None
    with pytest.raises(TroupeError) as refused:
        _answer(made, performance, value="yes")
    assert refused.value.code == "environment.zone-unknown"
    assert refused.value.fix.startswith("Set TZ to an IANA zone name")
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


# Requirement: A question is answered once, in its home, by its role's holder


def test_a_second_answer_is_refused_not_asking_and_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    _answer(made, performance, value="yes")
    with pytest.raises(TroupeError) as refused:
        _answer(made, performance, value="no", reason="changed my mind")
    assert refused.value.code == "performance.not-asking"
    assert _topics(made, ask).count("Run.Answered") == 1


_Hold = Callable[..., AbstractContextManager[Path]]


class _LockTakes:
    """Every lock taken while recording, with its thread and the stack that took it. #780 saw the
    losing answer refused lock.already-held on Windows CI and couldn't reproduce it: the refusal
    named no lock. If it comes back, the failure names the lock and every stack that took it, so the
    lock two answers in one process both take is found (#780 stays open until it is)."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self.takes: list[tuple[str, str, str]] = []

    def around(self, hold: _Hold) -> _Hold:
        @contextmanager
        def recording(
            directory: str | os.PathLike[str],
            *,
            timeout: float,
            announce_after: float,
            on_wait: WaitCallback | None = None,
        ) -> Iterator[Path]:
            stack = "".join(traceback.format_stack(limit=30)[:-2])
            with hold(
                directory, timeout=timeout, announce_after=announce_after, on_wait=on_wait
            ) as lock_path:
                with self._guard:
                    self.takes.append(
                        (str(lock_path.absolute()), threading.current_thread().name, stack)
                    )
                yield lock_path

        return recording

    def explain(self, refused: TroupeError) -> str:
        if refused.code != "lock.already-held":
            return f"refused {refused.code}"
        with self._guard:
            takers = [
                f"-- taken on {name}:\n{stack}"
                for path, name, stack in self.takes
                if path == refused.path
            ]
        refusal = "".join(traceback.format_exception(refused))
        return "\n".join(
            [f"refused lock.already-held on {refused.path} (#780)", *takers, "-- refused:", refusal]
        )


@pytest.mark.timing_sensitive(issue=780)
def test_two_answers_at_once_record_one_and_refuse_the_other_not_asking(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made, performance, ask = _asked(repo)
    takes = _LockTakes()
    monkeypatch.setattr(locks, "hold", takes.around(locks.hold))
    start = threading.Barrier(2)
    outcomes: list[object] = []

    def answering(value: str) -> None:
        request = m.AnswerRequest.from_data({"run": performance, "value": value, "reason": "go"})
        start.wait()
        try:
            outcomes.append(
                asyncio.run(answer(request, made.session(), made.send, backends=made.backends()))
            )
        except TroupeError as error:
            outcomes.append(error)

    threads = [threading.Thread(target=answering, args=(value,)) for value in ("yes", "no")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=4 * WITHIN)
    [refused] = [o for o in outcomes if isinstance(o, TroupeError)]
    assert [type(o) for o in outcomes if not isinstance(o, TroupeError)] == [m.AnswerResult]
    assert refused.code == "performance.not-asking", takes.explain(refused)
    assert _topics(made, ask).count("Run.Answered") == 1


def test_an_answer_while_something_else_holds_the_still_asking_performance_is_running(
    repo: Repo,
) -> None:
    # The claim can't be taken, and the question is still open: the fresh decision allows it,
    # so it's performance.running, not the decider's refusal (questions D11).
    made, performance, ask = _asked(repo)
    with claim_performance(repo.path, performance), pytest.raises(TroupeError) as refused:
        _answer(made, performance, value="yes")
    assert refused.value.code == "performance.running"
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


def test_an_agent_answering_is_refused_and_the_question_stays_open(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    made.env = {**made.env, "TROUPE_ACTOR": "agent:bot"}
    with pytest.raises(TroupeError) as refused:
        _answer(made, performance, value="yes", reason="fine")
    assert refused.value.code == "question.not-a-holder"
    assert refused.value.details == {"role": "director", "kind": "agent"}
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


def test_answering_outside_its_home_is_refused_elsewhere(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    writer, _ = runs_of(made, performance)  # reviewer hasn't started
    shutil.rmtree(lease_dir(repo.path, writer))  # step 1 ran in another clone
    with pytest.raises(TroupeError) as refused:
        _answer(made, performance, value="yes")
    assert refused.value.code == "performance.elsewhere"
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


# Requirement: Answering can be rehearsed


def test_rehearsing_a_wrong_answer_is_refused_and_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    with pytest.raises(TroupeError) as refused:
        _answer(made, performance, value="maybe", reason="x", rehearse=True)
    assert refused.value.code == "question.invalid-answer"
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


def test_rehearsing_a_right_answer_shows_the_rest_and_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    result = _answer(made, performance, value="yes", reason="fine", rehearse=True)
    assert result.rehearsed
    assert result.carried_on.rehearsal is not None
    assert result.carried_on.rehearsal.actor == "reviewer"
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]


# Requirement: Ctrl-C before an answer is recorded leaves the question open


def test_ctrl_c_before_the_answer_is_recorded_records_nothing(repo: Repo) -> None:
    made, performance, ask = _asked(repo)
    made.cancel = CancelSignal()  # perform's own is bound to its closed loop
    made.cancel.request()
    result = _answer(made, performance, value="yes")
    assert result.carried_on.run is not None
    assert result.carried_on.run.state == "waiting"
    assert _topics(made, ask) == ["Run.Started", "Run.Paused"]
