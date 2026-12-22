"""An agent calling wait-for mid-step, in process against a real git theatre, its source a fake: a
transition already reached carries the agent on at once with what troupe saw; one not yet reached
pauses the run, recorded after what the source saw, and resume carries it on once troupe sees it; a
pull request that isn't there, or a source troupe doesn't know, is an error result the agent goes
on from; a source that can't answer leaves the run waiting, unchecked (spec: wait-for, "An agent
can call wait-for mid-step", "What troupe sees is recorded by the source's system actor"; wait-for
design D3, D5, D7, D9). No test calls GitHub."""

import dataclasses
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
from sourcetesting import FakeSource, failed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs import acting
from troupe.core.runs.resume import resume

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
"""20:00 in Sydney, where the harness's machine is."""
ADA = "human:ada@example.com"
SEEN = {"by": "ada", "transition": ["merged"], "repo": "troupe-run/troupe"}
"""What the agent's call is carried on with, once troupe sees PR 12 merged by ada."""


def waits_for(
    pr: int = 12,
    source: str = "github",
    call_id: str = "w1",
    **check: Any,  # noqa: ANN401
) -> dict[str, Any]:
    """A script's tool step calling wait-for, whose result it's carried on with must hold ``check``
    (``resumed``, or ``resumedError``)."""
    call = {"source": source, "pr": pr, "transition": "merged"}
    return {"tool": {"name": "wait-for", "input": call, "callId": call_id, **check}}


class _Sourced(Harness):
    """A harness whose sessions read ``now``, on a machine in Sydney, and ask ``github``."""

    now: datetime = NOW
    github: FakeSource

    def session(self) -> Session:
        return dataclasses.replace(
            super().session(),
            clock=lambda: self.now,
            zone=self._zone,
            sources=self.github.checkers,
        )

    def _zone(self, env: Mapping[str, str]) -> ZoneInfo:
        return ZoneInfo("Australia/Sydney")


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _writer(
    repo: Repo,
    *steps: dict[str, Any],
    theatre: Mapping[str, Any] | None = None,
    group: str = "questions",
    **fields: Any,  # noqa: ANN401
) -> _Sourced:
    """writer, offered wait-for, writes a.txt, plays ``steps``, writes b.txt and finishes;
    ``theatre``: the theatre's settings in ``group``; ``fields``: the actor's own."""
    made = _Sourced(repo)
    made.github = FakeSource(lambda: made.now)
    made.github.open(12)
    played = (write("src/a.txt", "before\n"), *steps, write("src/b.txt", "after\n"), OK)
    actor(made, "writer", INIT, *played, tools=["wait-for"], **fields)
    if theatre:
        store = git_service(made.repo, env={"TROUPE_ACTOR": ADA, **made.env})
        record_change(store, [(["theatre", group, key], value) for key, value in theatre.items()])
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


def _after(topics: list[str], first: str) -> list[str]:
    return topics[topics.index(first) :]


def _resume(made: Harness, run: str) -> m.ResumeResult:
    request = m.ResumeRequest.from_data({"run": run})
    result: m.ResumeResult = settle(made, resume, request)
    check(result.to_data(), "resume-result.schema.json")
    return result


def _ended(made: Harness, run: str) -> dict[str, Any]:
    [ended] = _all(made, run, "Run.Ended")
    return ended


# A transition already reached


def test_a_merge_already_seen_carries_the_agent_on_at_once_with_what_troupe_saw(
    repo: Repo,
) -> None:
    made = _writer(repo, waits_for(resumed=SEEN))
    made.github.merge(12, by="ada", at="2026-12-11T08:31:00Z")
    ran = run_flow(made, "release")
    assert ran.state != "waiting"
    assert _ended(made, ran.run_id)["outcome"]["outcome"] == "succeeded"
    assert _after(_topics(made, ran.run_id), "Run.Paused")[:3] == [
        "Run.Paused",
        "Run.Observed",
        "Run.Resumed",
    ]
    [paused] = _all(made, ran.run_id, "Run.Paused")
    assert paused["_lineage"]["actor"] == {"kind": "agent", "id": "writer", "source": "troupe"}
    assert paused["cue"] == {
        "kind": "event",
        "source": "github",
        "subject": {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
        "transition": "merged",
    }
    [observed] = _all(made, ran.run_id, "Run.Observed")
    assert observed["outcome"] == "reached"
    github = acting.source_actor("github").id
    assert observed["_lineage"]["actor"] == {"kind": "system", "id": github}
    [resumed] = _all(made, ran.run_id, "Run.Resumed")
    assert resumed["early"] is False
    assert resumed["_lineage"]["actor"] == acting.troupe_actor().to_data()
    assert len(made.github.asked) == 1


# Not yet reached: the run waits, and resume carries it on


def test_an_open_pr_pauses_the_agents_run_after_what_the_source_saw(repo: Repo) -> None:
    made = _writer(repo, waits_for(resumed=SEEN))
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    topics = _topics(made, paused.run_id)
    assert topics[-2:] == ["Run.Observed", "Run.Paused"]
    [observed] = _all(made, paused.run_id, "Run.Observed")
    assert observed["outcome"] == "not-yet"
    assert observed["state"]["status"] == "open"
    [sent] = [u for u in made.updates if u.get("kind") == "paused"]
    assert (sent["tool"], sent["actor"]) == ("wait-for", "writer")
    assert sent["last"]["status"] == "open"


def test_resume_while_still_open_is_refused_and_records_the_check(repo: Repo) -> None:
    made = _writer(repo, waits_for(resumed=SEEN))
    paused = run_flow(made, "release")
    made.now += timedelta(hours=1)
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.run_id)
    assert refused.value.code == "performance.still-waiting"
    assert [o["outcome"] for o in _all(made, paused.run_id, "Run.Observed")] == [
        "not-yet",
        "not-yet",
    ]
    assert _topics(made, paused.run_id)[-1] == "Run.Observed"


def test_resume_once_merged_carries_the_agent_on_with_what_troupe_saw(repo: Repo) -> None:
    made = _writer(repo, waits_for(resumed=SEEN))
    paused = run_flow(made, "release")
    made.now += timedelta(hours=2)
    made.github.merge(12, by="ada", at="2026-12-11T10:31:00Z")
    _resume(made, paused.run_id)
    assert _ended(made, paused.run_id)["outcome"]["outcome"] == "succeeded"
    after = _after(_topics(made, paused.run_id), "Run.Paused")
    assert after[:3] == ["Run.Paused", "Run.Observed", "Run.Resumed"]
    assert [o["outcome"] for o in _all(made, paused.run_id, "Run.Observed")] == [
        "not-yet",
        "reached",
    ]


def test_the_theatres_question_limits_dont_limit_an_agents_wait_for(repo: Repo) -> None:
    made = _writer(repo, waits_for(), theatre={"timeout": "1h", "onTimeout": "recommendation"})
    paused = run_flow(made, "release")
    [pause] = _all(made, paused.run_id, "Run.Paused")
    assert "limit" not in pause["cue"]


# The limit: the actor's waitFor, else the theatre's, else none (wait-for design D9)


def _limit(made: Harness, run: str) -> dict[str, Any] | None:
    [pause] = _all(made, run, "Run.Paused")
    limit: dict[str, Any] | None = pause["cue"].get("limit")
    return limit


def test_the_theatres_wait_for_limit_limits_an_agents_wait_for(repo: Repo) -> None:
    made = _writer(repo, waits_for(), theatre={"timeout": "1h"}, group="waitFor")
    paused = run_flow(made, "release")
    limit = _limit(made, paused.run_id)
    assert limit is not None
    assert (limit["timeout"], limit["timeoutSource"]) == (3600, "theatre")
    assert (limit["onTimeout"], limit["onTimeoutSource"]) == ("fail", "default")


def test_the_actors_wait_for_limit_wins_over_the_theatres(repo: Repo) -> None:
    made = _writer(
        repo,
        waits_for(),
        theatre={"timeout": "1h", "onTimeout": "fail"},
        group="waitFor",
        waitFor={"timeout": "2h"},
    )
    paused = run_flow(made, "release")
    limit = _limit(made, paused.run_id)
    assert limit is not None
    assert (limit["timeout"], limit["timeoutSource"]) == (7200, "actor")
    assert (limit["onTimeout"], limit["onTimeoutSource"]) == ("fail", "theatre")


def test_the_actors_never_is_no_limit_whatever_the_theatre_sets(repo: Repo) -> None:
    made = _writer(
        repo, waits_for(), theatre={"timeout": "1h"}, group="waitFor", waitFor={"timeout": "never"}
    )
    paused = run_flow(made, "release")
    assert _limit(made, paused.run_id) is None


def test_the_actors_question_limits_dont_limit_its_wait_for(repo: Repo) -> None:
    made = _writer(repo, waits_for(), questions={"timeout": "1h", "onTimeout": "fail"})
    paused = run_flow(made, "release")
    assert _limit(made, paused.run_id) is None


def test_resume_before_the_actors_deadline_is_still_waiting(repo: Repo) -> None:
    made = _writer(repo, waits_for(resumed=SEEN), waitFor={"timeout": "2h"})
    paused = run_flow(made, "release")
    made.now += timedelta(hours=1)
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.run_id)
    assert refused.value.code == "performance.still-waiting"


def test_resume_past_the_actors_deadline_fails_the_step_and_the_performance(repo: Repo) -> None:
    made = _writer(repo, waits_for(resumed=SEEN), waitFor={"timeout": "2h"})
    paused = run_flow(made, "release")
    made.now += timedelta(hours=2)
    _resume(made, paused.run_id)
    assert _ended(made, paused.run_id)["outcome"]["outcome"] == "failed"
    assert [o["outcome"] for o in _all(made, paused.run_id, "Run.Observed")] == [
        "not-yet",
        "not-yet",
    ]


def test_a_merge_seen_past_the_actors_deadline_still_carries_the_agent_on(repo: Repo) -> None:
    made = _writer(repo, waits_for(resumed=SEEN), waitFor={"timeout": "2h"})
    paused = run_flow(made, "release")
    made.now += timedelta(hours=3)
    made.github.merge(12, by="ada", at="2026-12-11T10:31:00Z")
    _resume(made, paused.run_id)
    assert _ended(made, paused.run_id)["outcome"]["outcome"] == "succeeded"


# Errors: an error result the agent goes on from, or a run that waits unchecked (design D7)


def test_a_pr_that_isnt_there_is_an_error_result_and_the_agent_goes_on(repo: Repo) -> None:
    made = _writer(repo, waits_for(99, resumedError="PR #99"))
    ran = run_flow(made, "release")
    assert ran.state != "waiting"
    assert _ended(made, ran.run_id)["outcome"]["outcome"] == "succeeded"
    after = _after(_topics(made, ran.run_id), "Run.Paused")
    assert after[:3] == ["Run.Paused", "Run.Noticed", "Run.Resumed"]
    assert "Run.Observed" not in after
    noticed = _one_notice(made, ran.run_id)
    assert noticed["notice"]["code"] == "wait-for.no-such-pr"
    [resumed] = _all(made, ran.run_id, "Run.Resumed")
    assert resumed["_lineage"]["actor"] == acting.troupe_actor().to_data()
    assert "PR #99" in resumed["_lineage"]["reason"]


def test_a_source_troupe_doesnt_know_is_an_error_result_naming_github(repo: Repo) -> None:
    made = _writer(repo, waits_for(source="gitlab", resumedError="it knows: github"))
    ran = run_flow(made, "release")
    assert ran.state != "waiting"
    assert _ended(made, ran.run_id)["outcome"]["outcome"] == "succeeded"
    noticed = _one_notice(made, ran.run_id)
    assert noticed["notice"]["details"]["error"] == "source.unknown"


def test_an_error_result_the_script_doesnt_expect_fails_the_run(repo: Repo) -> None:
    made = _writer(repo, waits_for(99, resumed=SEEN))
    ran = run_flow(made, "release")
    assert _ended(made, ran.run_id)["outcome"]["outcome"] == "failed"


def test_a_source_that_cant_answer_leaves_the_run_waiting_unchecked(repo: Repo) -> None:
    made = _writer(repo, waits_for(resumed=SEEN))
    made.github.failure = failed("source.timeout", "GitHub didn't answer.", "Try again.")
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    assert "Run.Observed" not in _topics(made, paused.run_id)
    codes = [n["notice"]["code"] for n in _all(made, paused.run_id, "Run.Noticed")]
    assert codes == ["wait-for.not-checked"]
    [sent] = [u for u in made.updates if u.get("kind") == "paused"]
    assert "last" not in sent


def test_status_shows_the_agents_wait_and_its_last_check_without_asking_the_source(
    repo: Repo,
) -> None:
    from troupe.core.runs.queries import status

    made = _writer(repo, waits_for(resumed=SEEN))
    run_flow(made, "release")
    asked = len(made.github.asked)
    result = settle(made, status, m.StatusRequest.from_data({}))
    check(result.to_data(), "status-result.schema.json")
    [performance] = result.to_data()["performances"]
    cue = performance["cue"]
    assert (cue["kind"], cue["actor"], cue["tool"]) == ("event", "writer", "wait-for")
    assert cue["last"]["status"] == "open"
    assert len(made.github.asked) == asked


def test_logs_show_each_observation_in_order_among_the_runs_events(repo: Repo) -> None:
    from troupe.cli.render import render_log_entry
    from troupe.core.runs.queries import logs

    made = _writer(repo, waits_for(resumed=SEEN))
    paused = run_flow(made, "release")
    made.now += timedelta(hours=1)
    with pytest.raises(TroupeError):
        _resume(made, paused.run_id)
    made.now += timedelta(hours=1)
    made.github.merge(12, by="ada", at="2026-12-11T10:31:00Z")
    _resume(made, paused.run_id)
    result = settle(made, logs, m.LogsRequest.from_data({"run": paused.run_id}))
    check(result.to_data(), "logs-result.schema.json")
    entries = [entry for entry in result.to_data()["log"] if entry["kind"] != "event"]
    kinds = [entry["kind"] for entry in entries]
    # A wrong list names each entry, so a stray notice says which it was (#860).
    assert kinds == [
        "run-observed",
        "run-paused",
        "run-observed",
        "run-observed",
        "run-resumed",
    ], entries
    lines = [render_log_entry(entry) for entry in result.to_data()["log"]]
    github = acting.source_actor("github").id
    said = [line[line.index(github) :] for line in lines if github in line]
    assert said == [
        f"{github} saw PR #12 in troupe-run/troupe open, not merged yet",
        f"{github} saw PR #12 in troupe-run/troupe open, not merged yet",
        f"{github} saw PR #12 in troupe-run/troupe merged by ada at 2026-12-11T10:31:00Z",
    ]
    [pause_line] = [line for line in lines if "paused on wait-for w1" in line]
    assert pause_line.endswith("paused on wait-for w1: waiting for PR #12 to merge")


# A later call's last check is its own, never an earlier call's


def test_a_second_wait_for_unchecked_shows_no_last_check_and_resume_asks_without_one(
    repo: Repo,
) -> None:
    from troupe.core.runs.queries import status
    from troupe.core.sources.observe import CheckFailed

    made = _writer(repo, waits_for(resumed=SEEN), waits_for(13, call_id="w2"))
    made.github.merge(12, by="ada", at="2026-12-11T08:31:00Z")
    answer = made.github.answer

    def unanswered_for_13(asked: Any) -> Any:  # noqa: ANN401
        if asked.number == 13:
            return CheckFailed.of(failed("source.timeout", "GitHub didn't answer.", "Try again."))
        return answer(asked)

    made.github.answer = unanswered_for_13  # type: ignore[method-assign]
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    [_, second] = _all(made, paused.run_id, "Run.Paused")
    assert second["cue"]["subject"]["number"] == 13
    [performance] = settle(made, status, m.StatusRequest.from_data({})).to_data()["performances"]
    assert performance["cue"]["subject"]["number"] == 13
    assert "last" not in performance["cue"]  # PR 12's merge isn't PR 13's check
    with pytest.raises(TroupeError):
        _resume(made, paused.run_id)
    assert made.github.asked[-1].number == 13
    assert made.github.asked[-1].last is None
