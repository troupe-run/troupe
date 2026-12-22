"""A flow's wait-for step, checked when it starts (spec: wait-for, "wait-for is checked when its
step starts", "What troupe sees is recorded by the source's system actor"; wait-for design D3,
D5, D7). The source is a fake: no test calls GitHub."""

from pathlib import Path
from typing import Any

import pytest

from resumetesting import Theatre, files_theatre, wait
from sourcetesting import FakeSource, failed
from troupe.core.client import messages as m
from troupe.core.runs import acting
from troupe.core.runs.queries import status

PR_12 = {"tool": "wait-for", "with": {"source": "github", "pr": 12, "transition": "merged"}}


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


@pytest.fixture
def github(theatre: Theatre) -> FakeSource:
    fake = FakeSource(lambda: theatre.now)
    theatre.sources = fake.checkers
    return fake


def _observed(theatre: Theatre, run: str) -> list[dict[str, Any]]:
    return [data for topic, data in theatre.events(run) if topic == "Run.Observed"]


def test_a_pr_already_merged_ends_the_step_at_once_and_the_next_step_starts(
    theatre: Theatre, github: FakeSource
) -> None:
    github.open(12)
    github.merge(12, by="ada", at="2026-12-11T08:31:00Z")
    theatre.flow("ship", [PR_12, wait(10)])
    stopped = theatre.perform("ship")
    assert (stopped.step, stopped.seq) == ("wait", 2)
    [first] = [u.run_id for u in theatre.sent if isinstance(u, m.Started) and u.seq == 1]
    assert theatre.topics(first) == ["Run.Started", "Run.Observed", "Run.Ended", "Run.Exited"]
    ended = theatre.event(first, "Run.Ended")
    assert ended["outcome"] == {"outcome": "succeeded"}
    assert ended["output"]["by"] == {"type": "text", "value": "ada"}
    assert theatre.event(first, "Run.Observed")["outcome"] == "reached"
    assert len(github.asked) == 1


def test_an_open_pr_pauses_the_step_on_an_event_cue(theatre: Theatre, github: FakeSource) -> None:
    github.open(12)
    theatre.flow("ship", [PR_12, wait(10)])
    paused = theatre.perform("ship")
    assert (paused.step, paused.seq) == ("wait-for", 1)
    topics = theatre.topics(paused.run_id)
    assert topics == ["Run.Started", "Run.Observed", "Run.Paused"]
    cue = theatre.event(paused.run_id, "Run.Paused")["cue"]
    assert cue == {
        "kind": "event",
        "source": "github",
        "subject": {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
        "transition": "merged",
    }


def test_the_observation_is_recorded_by_the_sources_system_actor_in_the_persons_command(
    theatre: Theatre, github: FakeSource
) -> None:
    github.open(12)
    theatre.flow("ship", [PR_12])
    paused = theatre.perform("ship")
    [observed] = _observed(theatre, paused.run_id)
    started = theatre.event(paused.run_id, "Run.Started")
    assert observed["_lineage"]["actor"] == {
        "kind": "system",
        "id": acting.source_actor("github").id,
    }
    assert observed["_lineage"]["actor"]["id"].startswith("github@")
    assert observed["_lineage"]["change"] == started["_lineage"]["change"]
    assert observed["_lineage"]["performance"] == paused.performance_id
    assert observed["outcome"] == "not-yet"
    assert observed["state"] == {"status": "open", "observedAt": "2026-12-11T09:00:00Z"}
    assert "event" not in observed


def test_a_source_that_cant_answer_pauses_unchecked_with_its_notice(
    theatre: Theatre, github: FakeSource
) -> None:
    github.failure = failed("source.timeout", "github didn't answer in 60s.", "Try again.")
    theatre.flow("ship", [PR_12])
    paused = theatre.perform("ship")
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Noticed", "Run.Paused"]
    assert theatre.notices() == ["wait-for.not-checked"]
    assert theatre.event(paused.run_id, "Run.Paused")["cue"]["subject"] == {
        "kind": "pull-request",
        "number": 12,
    }


def test_a_pr_that_isnt_there_fails_the_step_and_the_performance(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.flow("ship", [PR_12, wait(10)])
    ended = theatre.perform("ship")
    assert (ended.step, ended.seq) == ("wait-for", 1)
    assert theatre.topics(ended.run_id) == [
        "Run.Started",
        "Run.Noticed",
        "Run.Ended",
        "Run.Exited",
    ]
    assert theatre.event(ended.run_id, "Run.Ended")["outcome"] == {"outcome": "failed"}
    assert theatre.notices() == ["wait-for.no-such-pr"]


def test_status_shows_the_last_check_from_the_record_without_asking_the_source(
    theatre: Theatre, github: FakeSource
) -> None:
    github.open(12)
    theatre.flow("ship", [PR_12, wait(10)])
    theatre.perform("ship")
    asked = len(github.asked)
    result = theatre.call(status, m.StatusRequest(limit=5))
    [shown] = result.performances
    assert shown.state == "waiting"
    assert shown.cue.to_data() == {
        "step": "wait-for",
        "seq": 1,
        "tool": "wait-for",
        "kind": "event",
        "source": "github",
        "subject": {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
        "transition": "merged",
        "last": {"status": "open", "observedAt": "2026-12-11T09:00:00Z"},
    }
    assert len(github.asked) == asked


def test_status_says_nothing_answered_yet_when_no_check_has(
    theatre: Theatre, github: FakeSource
) -> None:
    github.failure = failed("source.timeout")
    theatre.flow("ship", [PR_12])
    theatre.perform("ship")
    [shown] = theatre.call(status, m.StatusRequest(limit=5)).performances
    assert "last" not in shown.cue.to_data()


def test_a_tool_runs_summary_lists_what_its_source_saw_in_order(
    theatre: Theatre, github: FakeSource
) -> None:
    from troupe.cli.render import render_run
    from troupe.core.runs.queries import logs

    github.open(12)
    theatre.flow("ship", [PR_12, wait(10)])
    paused = theatre.perform("ship")
    github.merge(12, by="ada", at="2026-12-11T08:31:00Z")
    theatre.resume(paused.run_id)
    result = theatre.call(logs, m.LogsRequest.from_data({"run": paused.run_id}))
    lines = render_run(result.to_data()["run"])
    start = lines.index("  observations:")
    actor = acting.source_actor("github").id
    assert [line.split(" ", 5)[-1] for line in lines[start + 1 : start + 3]] == [
        f"{actor} saw PR #12 in troupe-run/troupe open, not merged yet",
        f"{actor} saw PR #12 in troupe-run/troupe merged by ada at 2026-12-11T08:31:00Z",
    ]
    assert result.to_data()["log"] == []  # a tool's run has no events: its summary has them
