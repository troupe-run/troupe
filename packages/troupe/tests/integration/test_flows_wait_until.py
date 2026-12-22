"""wait-until in a flow, in process against a real git theatre with a fixed clock and zone: a time
of day pauses until its next occurrence in the machine's zone or the step's, a past timestamp
carries on and the next step is told it was already due, a machine whose zone can't be named is
refused only when a step needs it, and a pause resumes by its instant on a machine in another zone
(spec: tools, pauses; wait-until design D3, D4, D6, D8)."""

import dataclasses
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from client_schemas import check
from flowtesting import actor, direction_of, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.cli.render import render_performance_line
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.runs import queries
from troupe.core.runs.resume import resume
from troupe.platform.errors import ZoneUnknownError

NOW = datetime(2026, 12, 6, 3, 0, tzinfo=UTC)  # 14:00 in Sydney, 03:00 in London


class _Clocked(Harness):
    """A harness whose sessions read ``now`` and pin the machine's zone to ``tz`` (None: a
    machine whose zone can't be named), which a test moves on."""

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


def _review(repo: Repo, until: dict[str, str]) -> _Clocked:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(
        made,
        "review",
        [{"actor": "writer"}, {"tool": "wait-until", "with": until}, {"actor": "reviewer"}],
    )
    return made


def _paused(made: Harness, last: m.RunSummary) -> dict[str, Any]:
    assert last.state == "waiting"
    _, wait = runs_of(made, last.performance_id)
    [(_, started), (topic, paused)] = events(made, wait)
    assert topic == "Run.Paused"
    return {"inputs": started["tool"]["inputs"], "until": paused["cue"]["until"]}


# Requirement: A time of day is read in the step's zone, or the recording machine's;
# A time of day already passed today means the next one; A wait-until recorded


def test_a_time_of_day_passed_today_pauses_until_tomorrow_in_the_machines_zone(repo: Repo) -> None:
    made = _review(repo, {"until": "09:00"})
    last = run_flow(made, "review")
    paused = _paused(made, last)
    assert paused["until"] == "2026-12-07T09:00:00+11:00"
    assert paused["inputs"] == {
        "until": {"type": "time", "value": "09:00:00", "zone": "Australia/Sydney"}
    }


def test_a_time_of_day_in_a_named_zone_pauses_until_that_zones_time(repo: Repo) -> None:
    made = _review(repo, {"until": "09:00", "zone": "Europe/London"})
    paused = _paused(made, run_flow(made, "review"))
    assert paused["until"] == "2026-12-06T09:00:00+00:00"
    assert paused["inputs"] == {
        "until": {"type": "time", "value": "09:00:00", "zone": "Europe/London"},
        "zone": {"type": "zone", "value": "Europe/London"},
    }


def test_a_timestamp_ahead_pauses_until_it(repo: Repo) -> None:
    made = _review(repo, {"until": "2026-12-12T09:00+11:00"})
    assert _paused(made, run_flow(made, "review"))["until"] == "2026-12-12T09:00:00+11:00"


# Requirement: Status shows what a waiting performance waits for


def test_status_shows_a_wait_until_with_tomorrows_date(repo: Repo) -> None:
    made = _review(repo, {"until": "09:00"})
    last = run_flow(made, "review")
    store = made.backends().event_store(made.session())
    summary = queries.summarise_performance(store, last.performance_id, repo.path).to_data()
    cue = summary["cue"]
    assert (summary["state"], cue["tool"], cue["step"], cue["seq"]) == (
        "waiting",
        "wait-until",
        "wait-until",
        2,
    )
    check(summary, "status-result.schema.json#/$defs/performance")
    # Read at 10:00 on 6 December in Sydney: tomorrow's time is shown with its date.
    sydney = ZoneInfo("Australia/Sydney")
    line = render_performance_line(summary, datetime(2026, 12, 6, 10, tzinfo=sydney))
    assert line.endswith("step wait-until: waiting until 2026-12-07 09:00")


# Requirement: A timestamp already past carries on straight away


def test_a_past_timestamp_carries_on_and_the_next_step_is_told_it_was_already_due(
    repo: Repo,
) -> None:
    made = _review(repo, {"until": "2026-12-01T09:00Z"})
    last = run_flow(made, "review")
    _, wait, reviewer = runs_of(made, last.performance_id)
    assert last.run_id == reviewer
    assert [topic for topic, _ in events(made, wait)] == ["Run.Started", "Run.Ended", "Run.Exited"]
    told = direction_of(made, reviewer)
    assert "Step wait-until until 2026-12-01T09:00:00+00:00: succeeded." in told
    assert "Already due 2026-12-01T09:00:00+00:00 when it started; carried on " in told
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"


# wait-until design D8: the machine's zone is asked for only when a step needs it


def test_a_machine_whose_zone_cant_be_named_is_refused_before_anything_is_recorded(
    repo: Repo,
) -> None:
    made = _review(repo, {"until": "09:00"})
    made.tz = None
    with pytest.raises(TroupeError) as caught:
        run_flow(made, "review")
    assert caught.value.code == "environment.zone-unknown"
    assert not [u for u in made.updates if u.get("kind") == "started"]


def test_a_step_naming_its_zone_doesnt_need_the_machines(repo: Repo) -> None:
    made = _review(repo, {"until": "09:00", "zone": "Europe/London"})
    made.tz = None
    assert _paused(made, run_flow(made, "review"))["until"] == "2026-12-06T09:00:00+00:00"


def test_an_offset_timestamp_doesnt_need_the_machines_zone(repo: Repo) -> None:
    made = _review(repo, {"until": "2026-12-12T09:00Z"})
    made.tz = None
    assert _paused(made, run_flow(made, "review"))["until"] == "2026-12-12T09:00:00+00:00"


def test_a_wait_doesnt_need_the_machines_zone(repo: Repo) -> None:
    made = _Clocked(repo)
    made.tz = None
    flow(made, "pause", [{"tool": "wait", "with": {"for": "0s"}}])
    assert run_flow(made, "pause").state == "ended"


# Requirement: Resumed on a machine in another zone; Resume before it's due is refused


def _resume(made: Harness, run: str, **asked: Any) -> m.ResumeResult:  # noqa: ANN401
    request = m.ResumeRequest.from_data({"run": run, **asked})
    result: m.ResumeResult = settle(made, resume, request)
    return result


def test_a_pause_resumes_by_its_instant_on_a_machine_in_another_zone(repo: Repo) -> None:
    made = _review(repo, {"until": "09:00"})
    last = run_flow(made, "review")
    # Due 2026-12-07T09:00+11:00, which is 22:00 on 6 December in London.
    made.tz = "Europe/London"
    made.now = datetime(2026, 12, 6, 21, 59, tzinfo=UTC)
    with pytest.raises(TroupeError) as caught:
        _resume(made, last.performance_id)
    assert caught.value.code == "performance.not-due"
    made.now = datetime(2026, 12, 6, 22, 0, tzinfo=UTC)
    _resume(made, last.performance_id)
    _, wait, reviewer = runs_of(made, last.performance_id)
    *_, (resumed, _), (ended, end), (exited, _) = events(made, wait)
    assert (resumed, ended, exited) == ("Run.Resumed", "Run.Ended", "Run.Exited")
    assert end["output"]["due"] == {"type": "datetime", "value": "2026-12-07T09:00:00+11:00"}
    assert end["output"]["early"] == {"type": "yes-no", "value": "no"}
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    assert reviewer


def test_a_pause_resumes_on_a_machine_whose_zone_cant_be_named(repo: Repo) -> None:
    # The paused step and the steps before it have run: their inputs are recorded, so carrying
    # on never asks for the machine's zone again (wait-until design D8; #682 review).
    made = _review(repo, {"until": "09:00"})
    last = run_flow(made, "review")
    made.tz = None
    made.now = datetime(2026, 12, 6, 22, 0, tzinfo=UTC)
    _resume(made, last.performance_id)
    _, wait, reviewer = runs_of(made, last.performance_id)
    *_, (ended, _), (exited, _) = events(made, wait)
    assert (ended, exited) == ("Run.Ended", "Run.Exited")
    assert reviewer
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"


def test_a_later_wait_until_still_needs_the_machines_zone_when_the_flow_carries_on(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    flow(
        made,
        "twice",
        [
            {"tool": "wait-until", "with": {"until": "2026-12-12T09:00+11:00"}},
            {"tool": "wait-until", "with": {"until": "09:00"}},
        ],
    )
    last = run_flow(made, "twice")
    made.tz = None
    made.now = datetime(2026, 12, 11, 22, 0, tzinfo=UTC)
    with pytest.raises(TroupeError) as caught:
        _resume(made, last.performance_id)
    assert caught.value.code == "environment.zone-unknown"


def test_resume_now_cuts_a_wait_until_short(repo: Repo) -> None:
    made = _review(repo, {"until": "09:00"})
    last = run_flow(made, "review")
    made.now = NOW + timedelta(hours=1)
    _resume(made, last.performance_id, now=True, reason="the release is out")
    _, wait, _ = runs_of(made, last.performance_id)
    *_, (ended, end), (exited, _) = events(made, wait)
    assert (ended, exited) == ("Run.Ended", "Run.Exited")
    assert end["output"]["early"] == {"type": "yes-no", "value": "yes"}
