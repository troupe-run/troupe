"""Performing a flow that asks, in process against a real git theatre: the ask step's run pauses on
its question, the next step doesn't start, and a recommendation that no longer fits fails the step
and the performance (spec: questions, "Asking pauses the performance on its question"; questions
design D5, D13)."""

import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import actor, events, flow, run_flow, runs_of
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
TODAY = NOW.date()
"""Today, when the flow is set: ``set_today`` pins the clock setting a flow checks by to ``NOW``, so
the tests read no real clock and mean the same at every hour (troupe#731)."""
ASK: dict[str, Any] = {
    "tool": "ask",
    "with": {
        "headline": "Ship the writer's change to reviewers?",
        "synopsis": "writer changed the CLI's flags; see the diff.",
        "detail": [{"ref": "diff"}],
        "answer": {"type": "yes-no"},
        "recommendation": {"answer": "yes", "rationale": "the tests pass"},
    },
}


class _Clocked(Harness):
    """A harness whose sessions read ``now``, on a machine in UTC."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(
            super().session(), clock=lambda: self.now, zone=lambda env: ZoneInfo("UTC")
        )


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


@pytest.fixture
def set_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """Setting a flow checks an ask's ``today`` bound by ``session.utc_now``, looked up when it's
    called (``core/config/tool_steps.py``): pinned to ``NOW``, a run that crosses midnight UTC
    can't move "today" between import and the set (troupe#731)."""
    monkeypatch.setattr("troupe.core.client.session.utc_now", lambda: NOW)


def _review(repo: Repo, ask: dict[str, Any]) -> _Clocked:
    made = _Clocked(repo)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(made, "review", [ask, {"actor": "reviewer"}])
    return made


def test_performing_a_flow_that_asks_pauses_on_its_question_for_director(repo: Repo) -> None:
    made = _review(repo, ASK)
    last = run_flow(made, "review")
    assert runs_of(made, last.performance_id) == [last.run_id]  # reviewer didn't start
    assert [topic for topic, _ in events(made, last.run_id)] == ["Run.Started", "Run.Paused"]
    [(_, paused)] = [e for e in events(made, last.run_id) if e[0] == "Run.Paused"]
    question = paused["cue"]["question"]
    assert paused["cue"]["kind"] == "answer"
    assert question["headline"] == "Ship the writer's change to reviewers?"
    assert (question["to"], question["toSource"]) == ("director", "default")
    assert question["detail"] == [{"ref": "diff", "performance": last.performance_id}]
    assert question["recommendation"]["answer"] == {"type": "yes-no", "value": "yes"}
    data = last.to_data()
    assert data["state"] == "waiting"
    check(data, "run.schema.json#/$defs/summary")
    [update] = [u for u in made.updates if u.get("kind") == "paused"]
    assert update["cue"]["kind"] == "answer"
    assert update["tool"] == "ask"


def test_the_theatres_role_is_recorded_with_source_theatre(repo: Repo) -> None:
    made = _review(repo, ASK)
    store = git_service(made.repo, env={"TROUPE_ACTOR": "human:ada@example.com", **made.env})
    record_change(store, [(["theatre", "questions", "to"], "director")])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("theatre")
    last = run_flow(made, "review")
    [(_, paused)] = [e for e in events(made, last.run_id) if e[0] == "Run.Paused"]
    assert paused["cue"]["question"]["toSource"] == "theatre"


@pytest.mark.usefixtures("set_today")
def test_a_recommendation_that_no_longer_fits_fails_the_step_and_the_performance(
    repo: Repo,
) -> None:
    stale = {
        "tool": "ask",
        "with": {
            "headline": "Freeze on which day?",
            "synopsis": "the release needs a freeze date.",
            "answer": {"type": "date", "min": "today"},
            "recommendation": {"answer": TODAY.isoformat(), "rationale": "before the release"},
        },
    }
    made = _review(repo, stale)
    # The bound has moved past it: the flow was set today and asked tomorrow.
    made.now = NOW + timedelta(days=1)
    last = run_flow(made, "review")
    assert runs_of(made, last.performance_id) == [last.run_id]
    topics = [topic for topic, _ in events(made, last.run_id)]
    assert topics == ["Run.Started", "Run.Noticed", "Run.Ended", "Run.Exited"]
    [(_, noticed)] = [e for e in events(made, last.run_id) if e[0] == "Run.Noticed"]
    assert noticed["notice"]["code"] == "question.no-longer-fits"
    assert noticed["notice"]["details"]["field"] == "recommendation.answer"
    assert (TODAY + timedelta(days=1)).isoformat() in noticed["notice"]["details"]["valid"]
    assert TODAY.isoformat() not in str(noticed["notice"])
    [(_, ended)] = [e for e in events(made, last.run_id) if e[0] == "Run.Ended"]
    assert ended["outcome"] == {"outcome": "failed"}
    assert "output" not in ended
    [(_, over)] = [e for e in events(made, last.performance_id) if e[0] == "Performance.Ended"]
    assert over["outcome"] == "failed"
    assert any(
        u.get("kind") == "notice" and u["notice"]["code"] == "question.no-longer-fits"
        for u in made.updates
    )


@pytest.mark.usefixtures("set_today")
def test_a_stale_last_ask_after_an_actor_lands_nothing_and_leaves_the_work_unsettled(
    repo: Repo,
) -> None:
    # The writer's work goes on, to land at the flow's end, after the ask; the ask fails, so the
    # performance fails and the work waits for accept or discard instead (#687 review). perform
    # doesn't try to land it, and troupe's landing check refuses an ended performance too.
    stale = {
        "tool": "ask",
        "with": {
            **ASK["with"],
            "answer": {"type": "date", "min": "today"},
            "recommendation": {"answer": TODAY.isoformat(), "rationale": "before the release"},
        },
    }
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "review", [{"actor": "writer"}, stale])
    made.now = NOW + timedelta(days=1)
    last = run_flow(made, "review")
    writer, ask = runs_of(made, last.performance_id)
    assert [topic for topic, _ in events(made, ask)] == [
        "Run.Started",
        "Run.Noticed",
        "Run.Ended",
        "Run.Exited",
    ]
    assert "Run.ChangesAccepted" not in [topic for topic, _ in events(made, writer)]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    ended = [e for e in events(made, last.performance_id) if e[0] == "Performance.Ended"]
    assert [end["outcome"] for _, end in ended] == ["failed"]
