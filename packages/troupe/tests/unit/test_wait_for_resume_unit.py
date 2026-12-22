"""Resuming a performance paused on a wait-for (spec: wait-for, "Resume checks it once, and is
refused while it's still waiting", "A source that can't be checked leaves the step waiting",
"Discard while waiting asks no source"; spec: pauses, "--now on a wait-for"; wait-for design D3,
D5, D8). The source is a fake: no test calls GitHub."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from resumetesting import Theatre, files_theatre, wait
from sourcetesting import FakeSource, failed, raising
from troupe.core.client import messages as m
from troupe.core.runs.changes import discard as discard_command
from troupe.core.runs.queries import status
from troupe.core.runs.resume import resume as resume_command

PR_12 = {"tool": "wait-for", "with": {"source": "github", "pr": 12, "transition": "merged"}}


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


@pytest.fixture
def github(theatre: Theatre) -> FakeSource:
    fake = FakeSource(lambda: theatre.now)
    theatre.sources = fake.checkers
    fake.open(12)
    return fake


def _paused(theatre: Theatre, steps: list[dict[str, Any]] | None = None) -> m.RunSummary:
    theatre.flow("ship", steps or [PR_12, wait(10)])
    return theatre.perform("ship")


def _refused(theatre: Theatre, performance: str, **asked: Any) -> Any:  # noqa: ANN401
    return theatre.refused(resume_command, m.ResumeRequest.from_data({"run": performance, **asked}))


def test_a_resume_before_it_happens_records_the_check_and_is_refused(
    theatre: Theatre, github: FakeSource
) -> None:
    paused = _paused(theatre)
    theatre.now += timedelta(minutes=10)
    error = _refused(theatre, paused.performance_id)
    assert error.code == "performance.still-waiting"
    assert error.details == {
        "performance": paused.performance_id,
        "run": paused.run_id,
        "source": "github",
        "pr": 12,
        "repo": "troupe-run/troupe",
        "transition": "merged",
        "status": "open",
        "observedAt": "2026-12-11T09:10:00Z",
    }
    assert error.problem.endswith(": still waiting for PR #12 to merge (open, checked 09:10 UTC).")
    assert theatre.topics(paused.run_id) == [
        "Run.Started",
        "Run.Observed",
        "Run.Paused",
        "Run.Observed",
    ]
    assert github.asked[-1].last == {"status": "open", "observedAt": "2026-12-11T09:00:00Z"}
    [shown] = theatre.call(status, m.StatusRequest(limit=5)).performances
    assert shown.cue.last.observed_at == "2026-12-11T09:10:00Z"


def test_a_resume_once_it_happened_carries_the_flow_on_with_its_output(
    theatre: Theatre, github: FakeSource
) -> None:
    paused = _paused(theatre)
    github.merge(12, by="ada", at="2026-12-11T10:31:00Z")
    theatre.now += timedelta(hours=2)
    result = theatre.resume(paused.performance_id)
    assert result.run == paused.run_id
    assert theatre.topics(paused.run_id) == [
        "Run.Started",
        "Run.Observed",
        "Run.Paused",
        "Run.Observed",
        "Run.Resumed",
        "Run.Ended",
        "Run.Exited",
    ]
    ended = theatre.event(paused.run_id, "Run.Ended")
    assert ended["output"]["at"] == {"type": "datetime", "value": "2026-12-11T10:31:00+00:00"}
    # spec: wait-for, "Merged before the deadline"
    exited = theatre.event(paused.run_id, "Run.Exited")
    assert (exited["exit"], "reason" in exited) == ("done", False)
    assert theatre.event(paused.run_id, "Run.Resumed")["early"] is False
    assert result.carried_on.run is not None
    assert (result.carried_on.run.step, result.carried_on.run.seq) == ("wait", 2)
    assert len(github.asked) == 2


def test_now_is_refused_and_asks_no_source(theatre: Theatre, github: FakeSource) -> None:
    paused = _paused(theatre)
    asked = len(github.asked)
    error = _refused(theatre, paused.performance_id, now=True, reason="go")
    assert error.code == "performance.cannot-cut-short"
    assert len(github.asked) == asked
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Observed", "Run.Paused"]


def test_a_check_that_fails_at_resume_is_refused_with_its_error_and_records_nothing(
    theatre: Theatre, github: FakeSource
) -> None:
    paused = _paused(theatre)
    github.failure = failed("source.timeout", "github didn't answer in 60s.", "Try again.")
    error = _refused(theatre, paused.performance_id)
    assert error.code == "source.timeout"
    assert "troupe couldn't check it: github didn't answer in 60s." in error.problem
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Observed", "Run.Paused"]


def test_a_pr_gone_while_waiting_refuses_the_resume_and_it_still_waits(
    theatre: Theatre, github: FakeSource
) -> None:
    paused = _paused(theatre)
    del github.pulls[12]
    error = _refused(theatre, paused.performance_id)
    assert error.code == "source.refused"
    assert theatre.call(status, m.StatusRequest(limit=5)).performances[0].state == "waiting"


def test_a_rehearsed_resume_asks_and_records_nothing(theatre: Theatre, github: FakeSource) -> None:
    paused = _paused(theatre)
    github.merge(12, by="ada", at="2026-12-11T10:31:00Z")
    result = theatre.resume(paused.performance_id, rehearse=True)
    assert result.rehearsed
    assert len(github.asked) == 2
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Observed", "Run.Paused"]


def test_a_time_resume_after_a_wait_for_step_asks_no_source(
    theatre: Theatre, github: FakeSource
) -> None:
    github.merge(12, by="ada", at="2026-12-11T08:31:00Z")
    paused = _paused(theatre)  # step 1 already merged: step 2 waits 10 minutes
    asked = len(github.asked)
    theatre.now += timedelta(minutes=10)
    theatre.resume(paused.performance_id)
    assert len(github.asked) == asked


def test_discard_while_waiting_asks_no_source(theatre: Theatre, github: FakeSource) -> None:
    paused = _paused(theatre)
    theatre.sources = raising
    theatre.call(discard_command, m.DiscardRequest.from_data({"run": paused.performance_id}))
    ended = theatre.event(paused.run_id, "Run.Ended")
    assert ended["outcome"] == {"outcome": "cancelled"}
