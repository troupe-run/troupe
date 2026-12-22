"""Resuming a paused flow, in process against a real git theatre: refused before it's due, carried
on when due or cut short with a reason, a second wait, config edited while waiting, a Ctrl-C
before the resume is recorded, the landing at the flow's end and its conflict, and discard while
paused (spec: pauses; flows, "Waiting at the landing"; pause-and-resume design D8, D9, D13)."""

import dataclasses
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from client_schemas import check
from flowtesting import actor, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.cli.render import render_pause, render_performance_line
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal, Session
from troupe.core.errors import TroupeError
from troupe.core.runs import queries
from troupe.core.runs.backends import lease_dir
from troupe.core.runs.queries import claim_performance
from troupe.core.runs.resume import resume

NOW = datetime(2026, 12, 5, 3, 22, tzinfo=UTC)
DUE = NOW + timedelta(minutes=10)


class _Clocked(Harness):
    """A harness whose sessions read ``now``, which a test moves on."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _topics(made: Harness, stream: str) -> list[str]:
    return [topic for topic, _ in events(made, stream)]


def _resume(made: Harness, run: str, **asked: Any) -> m.ResumeResult:  # noqa: ANN401
    request = m.ResumeRequest.from_data({"run": run, **asked})
    result: m.ResumeResult = settle(made, resume, request)
    return result


def _paused_review(repo: Repo, *, then: list[dict[str, Any]] | None = None) -> _Clocked:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(
        made,
        "review",
        [{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}, *(then or [])],
    )
    return made


# Requirement: troupe resume is refused before it's due


def test_resume_before_its_due_is_refused_and_records_nothing(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    made.now = DUE - timedelta(minutes=1)
    with pytest.raises(TroupeError) as refused:
        _resume(made, last.performance_id)
    assert refused.value.code == "performance.not-due"
    assert "--now --reason" in refused.value.fix
    assert _topics(made, last.run_id) == ["Run.Started", "Run.Paused"]


# Requirement: troupe resume carries a paused performance on


def test_resume_when_due_runs_the_rest_and_the_work_lands(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    made.now = DUE
    result = _resume(made, last.performance_id[:8])
    assert result.run == last.run_id
    assert not result.rehearsed
    writer, wait, reviewer = runs_of(made, last.performance_id)
    assert _topics(made, wait) == [
        "Run.Started",
        "Run.Paused",
        "Run.Resumed",
        "Run.Ended",
        "Run.Exited",
    ]
    [(_, resumed)] = [e for e in events(made, wait) if e[0] == "Run.Resumed"]
    assert resumed["early"] is False
    [(_, ended)] = [e for e in events(made, wait) if e[0] == "Run.Ended"]
    assert ended["output"]["early"] == {"type": "yes-no", "value": "no"}
    [(_, started), *_] = events(made, reviewer)
    assert started["workspace"]["builtOn"] == writer
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    *_, (topic, end) = events(made, last.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "completed")
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == reviewer


def test_resume_now_cuts_it_short_recording_who_and_why(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    made.now = NOW + timedelta(minutes=3)
    _resume(made, last.performance_id, now=True, reason="the build is green")
    [(_, resumed)] = [e for e in events(made, last.run_id) if e[0] == "Run.Resumed"]
    assert resumed["early"] is True
    assert resumed["_lineage"]["reason"] == "the build is green"
    assert resumed["_lineage"]["actor"]["kind"] == "human"
    assert resumed["_lineage"]["via"] == "cli"


def test_a_second_wait_stops_it_again_and_a_second_resume_finishes(repo: Repo) -> None:
    made = _paused_review(
        repo, then=[{"tool": "wait", "with": {"for": "1h"}}, {"actor": "reviewer"}]
    )
    last = run_flow(made, "review")
    made.now = DUE
    first = _resume(made, last.performance_id)
    again = first.carried_on.run
    assert again is not None
    assert (again.state, again.step, again.seq) == ("waiting", "wait-2", 3)
    made.now = DUE + timedelta(hours=1)
    _resume(made, last.performance_id)
    assert len(runs_of(made, last.performance_id)) == 4
    *_, (topic, end) = events(made, last.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "completed")


def test_config_edited_while_waiting_doesnt_change_what_it_runs(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    flow(made, "review", [{"actor": "writer"}])
    made.now = DUE
    _resume(made, last.performance_id)
    assert len(runs_of(made, last.performance_id)) == 3
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"


def test_ctrl_c_before_the_resume_is_recorded_records_nothing(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    made.now = DUE
    made.cancel = CancelSignal()  # perform's own is bound to its closed loop
    made.cancel.request()
    result = _resume(made, last.performance_id)
    assert result.carried_on.run is not None
    assert result.carried_on.run.state == "waiting"
    assert _topics(made, last.run_id) == ["Run.Started", "Run.Paused"]


def test_rehearsing_a_resume_shows_the_rest_and_records_nothing(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    made.now = DUE
    result = _resume(made, last.performance_id, rehearse=True)
    assert result.rehearsed
    assert result.carried_on.rehearsal is not None
    assert result.carried_on.rehearsal.actor == "reviewer"
    assert _topics(made, last.run_id) == ["Run.Started", "Run.Paused"]


# Requirement: The landing is at the flow's end (D13)


def test_resuming_a_trailing_wait_lands_the_last_actor_steps_work(repo: Repo) -> None:
    made = _paused_review(repo)
    last = run_flow(made, "review")
    made.now = DUE
    _resume(made, last.performance_id)
    writer, _ = runs_of(made, last.performance_id)
    assert _topics(made, writer)[-1] == "Run.ChangesAccepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    *_, (topic, end) = events(made, last.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "completed")


def test_a_person_approving_the_landing_step_keeps_it_and_resume_lands_it(repo: Repo) -> None:
    # Person first at the landing step, a wait after it: approving records atEnd, the wait
    # pauses, and resume lands writer's work when the flow ends (D13; #676 review).
    from troupe.core.runs.carry_on import approve

    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK, approvers=["director"])
    flow(made, "review", [{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}])
    last = run_flow(made, "review")
    assert last.changes is not None
    assert last.changes.state == "waiting"
    settle(made, approve, m.ApproveRequest.from_data({"run": last.performance_id}))
    writer, wait = runs_of(made, last.performance_id)
    approved = dict(events(made, writer))["Run.ChangesApproved"]
    assert (approved["atEnd"], approved["role"]) == (True, "director")
    assert _topics(made, wait) == ["Run.Started", "Run.Paused"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"
    made.now = DUE
    _resume(made, last.performance_id)
    assert _topics(made, writer)[-1] == "Run.ChangesAccepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    *_, (topic, end) = events(made, last.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "completed")


def test_resuming_a_leading_wait_runs_the_actor_and_lands_its_work(repo: Repo) -> None:
    # The actor after a leading wait is built on nothing: its own diff is the work, and its gate
    # lands it (#676 review).
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "later", [{"tool": "wait", "with": {"for": "10m"}}, {"actor": "writer"}])
    last = run_flow(made, "later")
    made.now = DUE
    _resume(made, last.performance_id)
    _, writer = runs_of(made, last.performance_id)
    assert _topics(made, writer)[-1] == "Run.ChangesAccepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


def test_a_conflict_at_the_landing_passes_to_director_and_reject_ends_it(repo: Repo) -> None:
    made = _paused_review(repo)
    last = run_flow(made, "review")
    (repo.path / "src" / "a.txt").write_text("mine meanwhile\n", encoding="utf-8")
    made.now = DUE
    result = _resume(made, last.performance_id)
    writer, _ = runs_of(made, last.performance_id)
    topics = _topics(made, writer)
    assert topics[-2:] == ["Run.GatePassed", "Run.CueRaised"]
    assert result.carried_on.performance is not None
    assert result.carried_on.performance.state == "waiting"
    assert "Performance.Ended" not in _topics(made, last.performance_id)
    from troupe.core.runs.gate import reject

    settle(made, reject, m.RejectRequest.from_data({"run": last.performance_id}))
    assert _topics(made, writer)[-1] == "Run.ChangesRejected"
    *_, (topic, end) = events(made, last.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "rejected")
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "mine meanwhile\n"


# Requirement: Discarding a paused performance


def test_discard_while_paused_discards_the_work_cancels_the_wait_and_rejects(repo: Repo) -> None:
    from troupe.core.runs.changes import discard

    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    settle(made, discard, m.DiscardRequest.from_data({"run": last.performance_id}))
    writer, wait = runs_of(made, last.performance_id)
    assert _topics(made, writer)[-1] == "Run.ChangesDiscarded"
    [(_, ended)] = [e for e in events(made, wait) if e[0] == "Run.Ended"]
    assert ended["outcome"] == {"outcome": "cancelled"}
    assert "output" not in ended
    *_, (topic, end) = events(made, last.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "rejected")
    made.now = DUE
    with pytest.raises(TroupeError) as refused:
        _resume(made, last.performance_id)
    assert refused.value.code == "performance.not-paused"


# Requirement: Resume works only in the home, and not while the performance is driven


def test_resume_outside_its_home_is_refused_elsewhere(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    writer, _ = runs_of(made, last.performance_id)
    shutil.rmtree(lease_dir(repo.path, writer))  # step 1 ran in another clone
    made.now = DUE
    with pytest.raises(TroupeError) as refused:
        _resume(made, last.performance_id)
    assert refused.value.code == "performance.elsewhere"
    assert _topics(made, last.run_id) == ["Run.Started", "Run.Paused"]


def test_resume_while_the_performance_is_driven_is_refused_running(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    made.now = DUE
    with claim_performance(repo.path, last.performance_id), pytest.raises(TroupeError) as refused:
        _resume(made, last.performance_id)
    assert refused.value.code == "performance.running"
    assert _topics(made, last.run_id) == ["Run.Started", "Run.Paused"]


# Requirement: Status shows what a waiting performance waits for; Logs show the pause and the
# resume


def test_status_of_a_paused_flow_is_waiting_with_its_cue(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    store = made.backends().event_store(made.session())
    summary = queries.summarise_performance(store, last.performance_id, repo.path).to_data()
    assert summary["state"] == "waiting"
    assert (summary["step"], summary["seq"]) == ("wait", 2)
    assert (summary["cue"]["step"], summary["cue"]["seq"]) == ("wait", 2)
    assert summary["cue"]["tool"] == "wait"
    assert datetime.fromisoformat(summary["cue"]["until"]) == DUE
    check(summary, "status-result.schema.json#/$defs/performance")
    eleven = datetime.fromisoformat(summary["cue"]["until"]).tzinfo
    before = render_performance_line(summary, (DUE - timedelta(minutes=7)).astimezone(eleven))
    assert before.endswith("step wait: waiting until " + DUE.astimezone(eleven).strftime("%H:%M"))
    after = render_performance_line(summary, (DUE + timedelta(minutes=8)).astimezone(eleven))
    assert after.endswith("step wait: due since " + DUE.astimezone(eleven).strftime("%H:%M"))


def test_logs_of_a_wait_cut_short_show_the_pause_then_the_early_resume(repo: Repo) -> None:
    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    made.now = NOW + timedelta(minutes=3)
    _resume(made, last.performance_id, now=True, reason="the build is green")
    request = m.LogsRequest.from_data({"run": last.run_id})
    logged: m.LogsResult = settle(made, queries.logs, request)
    lines = render_pause(logged.run.to_data())
    assert lines[0].startswith("  paused at ")
    until = lines[0].rsplit("until ", 1)[1]
    assert datetime.fromisoformat(until) == DUE
    assert lines[1].startswith("  resumed by ada@example.com at ")
    assert lines[1].endswith(", cut short: the build is green")
    assert logged.run.state == "ended"


def test_accept_while_paused_is_refused_waiting_naming_resume_and_discard(repo: Repo) -> None:
    from troupe.core.runs.changes import accept

    made = _paused_review(repo, then=[{"actor": "reviewer"}])
    last = run_flow(made, "review")
    with pytest.raises(TroupeError) as refused:
        settle(made, accept, m.AcceptRequest.from_data({"run": last.performance_id}))
    assert refused.value.code == "performance.waiting"
    assert refused.value.details["run"] == last.run_id
    assert f"troupe resume {last.performance_id[:8]}" in refused.value.fix
    assert _topics(made, last.run_id) == ["Run.Started", "Run.Paused"]
