"""Every perform records a performance: its start in the same batch as its run's, every event of
both naming it, and its end in the same batch as whatever settles it (spec: performances, lineage;
performances design D2 to D4)."""

import asyncio
import dataclasses
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from event_service_shared import recorded_lines
from flowmaps import recorded
from gitrepo import Repo
from run_workspaces_shared import Recording, configured, write
from runtesting import INIT, OK, Harness, committed, request, script, theatre, turn
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.events.port import BatchPlan
from troupe.core.runners.limits import RunLimits
from troupe.core.runs import landing
from troupe.core.runs.changes import accept, discard
from troupe.core.runs.perform import perform
from troupe.core.runs.performance import ENDED, STARTED
from troupe.core.runs.queries import read_runs
from troupe.core.workspaces import worktrees_dir

FAIL = {"event": {"type": "result", "status": "error", "reason": "other", "message": "no"}}
EVERYWHERE = {"write": ["**"]}


def performance_events(made: Harness, performance: str) -> list[tuple[str, dict[str, Any]]]:
    """The performance's stream: each event's topic and its line as recorded."""
    lines = {line["id"]: line for line in recorded_lines(made.repo.path)}
    store = made.backends().event_store(made.session())
    return [(event.topic, lines[event.id]) for event in store.history(UUID(performance))]


def run_lines(made: Harness, run_id: str) -> list[dict[str, Any]]:
    lines = {line["id"]: line for line in recorded_lines(made.repo.path)}
    store = made.backends().event_store(made.session())
    return [lines[event.id] for event in store.history(UUID(run_id))]


def call(made: Harness, handler: Any, request_: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request_, made.session(), made.send, backends=made.backends()))


def performed_in_worktree(made: Harness, *steps: dict[str, Any]) -> m.RunSummary:
    """A worktree run that may write anything: its work meets troupe's landing check."""
    return made.perform(configured(made, INIT, *steps, effects=EVERYWHERE)).run


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# Requirement: Every perform records a performance; A performance's start is recorded with its
# first run's start; A run's start names its step


def test_a_performs_performance_starts_in_its_runs_start_batch_naming_one_step(
    tmp_path: Path,
) -> None:
    made = Harness(theatre(tmp_path))
    run = made.perform(request(script(INIT, OK), direction="fix the tests")).run
    performance = run.performance_id
    [(topic, started), (_, ended)] = performance_events(made, performance)
    assert topic == STARTED
    [run_started, *_] = run_lines(made, run.run_id)
    assert started["batch"]["id"] == run_started["batch"]["id"]
    state = started["state"]
    assert state["performed"] == {"kind": "actor", "name": "tester"}
    assert {key: state[key] for key in ("start", "steps")} == recorded([{"actor": "tester"}])
    assert state["direction"] == run_started["state"]["direction"]
    assert state["config"] == run_started["state"]["config"]
    assert (run_started["state"]["step"], run_started["state"]["seq"]) == ("tester", 1)
    assert "came_from" not in run_started["state"]
    assert (run.step, run.seq) == ("tester", 1)
    assert ended["state"]["outcome"] == "completed"


def test_every_event_of_a_performance_and_its_run_names_the_performance(tmp_path: Path) -> None:
    made = Harness(theatre(tmp_path))
    run = made.perform(request(script(INIT, OK))).run
    lines = [line for _, line in performance_events(made, run.performance_id)]
    lines += run_lines(made, run.run_id)
    assert len(lines) >= 5
    assert {line["state"]["lineage"]["performance"] for line in lines} == {run.performance_id}


def test_a_worktree_steps_start_records_its_performer_alone(repo: Repo) -> None:
    # No approvers: gates are gone (remove-gates design D1).
    made = Harness(repo)
    run = performed_in_worktree(made, write("src/a.txt", "two\n"), OK)
    [(_, started), *_] = performance_events(made, run.performance_id)
    assert started["state"]["steps"] == recorded([{"actor": "tester"}])["steps"]


def _requiring_a_missing_event(store: EventStore) -> EventStore:
    """A store whose batch holding a performance's start names an event that isn't here as one it
    requires, as a config version dropped meanwhile would (abandoned-edits design D4)."""
    original = store.record_with_lineages

    def record(events: Any, lineages: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if any(type(event).__qualname__ == "Performance.Started" for event in events):
            kwargs["requires"] = [*kwargs.get("requires", ()), "sha256:" + "f" * 64]
        return original(events, lineages, **kwargs)

    store.record_with_lineages = record  # type: ignore[method-assign]
    return store


def test_a_start_that_cant_be_recorded_records_neither_the_performance_nor_the_run(
    tmp_path: Path,
) -> None:
    made = Harness(theatre(tmp_path), store_wrapper=_requiring_a_missing_event)
    with pytest.raises(TroupeError) as caught:
        made.perform(request(script(INIT, OK)))
    assert caught.value.code == "events.required-missing"
    topics = {line["topic"] for line in recorded_lines(made.repo.path)}
    assert not any(topic.startswith(("troupe.core.runs.",)) for topic in topics)


MISSING = "sha256:" + "f" * 64


def _refusing_a_start(store: EventStore) -> EventStore:
    """A store whose check of a batch that starts a performance refuses it, as a config version
    dropped since the sync would (#591): the check runs before any effect, and a rehearsal's
    check is the same."""
    original = store.check_record

    def check(plan: BatchPlan, lineages: Any) -> None:  # noqa: ANN401
        if plan.starts:
            plan = dataclasses.replace(plan, requires=(*plan.requires, MISSING))
        original(plan, lineages)

    store.check_record = check  # type: ignore[method-assign]
    return store


def _runs_recorded(made: Harness) -> bool:
    topics = {line["topic"] for line in recorded_lines(made.repo.path)}
    return any(topic.startswith("troupe.core.runs.") for topic in topics)


def test_a_start_the_store_would_refuse_is_refused_before_any_worktree_is_made(
    repo: Repo,
) -> None:
    made = Harness(repo, store_wrapper=_refusing_a_start)
    asked = configured(made, INIT, write("src/a.txt", "two\n"), OK, effects=EVERYWHERE)
    with pytest.raises(TroupeError) as caught:
        made.perform(asked)
    assert caught.value.code == "events.required-missing"
    assert caught.value.details["missing"] == [MISSING]
    assert not _runs_recorded(made)
    worktrees = worktrees_dir(repo.path)
    assert not worktrees.exists() or not any(worktrees.iterdir())


def test_a_rehearsal_the_store_would_refuse_is_refused_with_the_same_error(repo: Repo) -> None:
    made = Harness(repo, store_wrapper=_refusing_a_start)
    asked = configured(made, INIT, write("src/a.txt", "two\n"), OK, effects=EVERYWHERE)
    with pytest.raises(TroupeError) as caught:
        made.perform_result({**asked, "rehearse": True})
    assert caught.value.code == "events.required-missing"
    assert caught.value.details["missing"] == [MISSING]
    assert not _runs_recorded(made)


def test_a_rehearsed_perform_records_no_performance(tmp_path: Path) -> None:
    made = Harness(theatre(tmp_path))
    made.perform_result({**request(script(INIT, OK)), "rehearse": True})
    topics = {line["topic"] for line in recorded_lines(made.repo.path)}
    assert not any(topic.startswith("troupe.core.runs.") for topic in topics)


# Requirement: A performance ends once nothing more will happen in it


def _ends_with_the_runs_end(made: Harness, run: m.RunSummary, outcome: str) -> None:
    [*_, (topic, ended)] = performance_events(made, run.performance_id)
    assert topic == ENDED
    assert ended["state"]["outcome"] == outcome
    lines = run_lines(made, run.run_id)
    [run_end] = [line for line in lines if line["topic"].endswith("Run.Ended")]
    assert ended["batch"]["id"] == run_end["batch"]["id"]
    # The run's exit is recorded in its end's batch, last; a cancelled run takes none (D3).
    exited = [line for line in lines if line["topic"].endswith("Run.Exited")]
    if outcome == "cancelled":
        assert exited == []
        assert lines[-1] is run_end
    else:
        assert exited == [lines[-1]]
        assert exited[0]["batch"]["id"] == run_end["batch"]["id"]
    assert ended["state"]["lineage"]["actor"]["kind"] == "human"
    assert ended["state"]["lineage"]["approvals"] == []


def test_a_run_that_succeeds_without_changes_completes_its_performance_with_its_end(
    tmp_path: Path,
) -> None:
    made = Harness(theatre(tmp_path))
    run = made.perform(request(script(INIT, OK))).run
    _ends_with_the_runs_end(made, run, "completed")


def test_a_failed_run_fails_its_performance_with_its_end(tmp_path: Path) -> None:
    made = Harness(theatre(tmp_path))
    run = made.perform(request(script(INIT, FAIL))).run
    assert run.outcome == "failed"
    _ends_with_the_runs_end(made, run, "failed")


def test_a_cancelled_run_cancels_its_performance_with_its_end(tmp_path: Path) -> None:
    made = Harness(theatre(tmp_path))
    made.cancel.request()
    run = made.perform(request(script(INIT, {"hang": True}))).run
    assert run.outcome == "cancelled"
    _ends_with_the_runs_end(made, run, "cancelled")


def test_a_run_that_couldnt_start_fails_its_performance_with_its_end(tmp_path: Path) -> None:
    made = Harness(theatre(tmp_path), limits=RunLimits(start_timeout=0.001))
    run = made.perform(request(script(INIT, OK))).run
    assert run.outcome == "could-not-start"
    _ends_with_the_runs_end(made, run, "failed")


def test_work_troupe_keeps_completes_the_performance_with_the_acceptance(repo: Repo) -> None:
    made = Harness(repo)
    run = performed_in_worktree(made, write("src/a.txt", "two\n"), OK)
    [*_, (topic, ended)] = performance_events(made, run.performance_id)
    assert topic == ENDED
    assert ended["state"]["outcome"] == "completed"
    accepted = run_lines(made, run.run_id)[-1]
    assert accepted["topic"].endswith("Run.ChangesAccepted")
    assert ended["batch"]["id"] == accepted["batch"]["id"]
    # The run's exit done by its agent, then troupe's landing entry (spec: lineage, "The landing
    # lists every exit on its path"; remove-gates design D6).
    [exited, approval] = accepted["state"]["lineage"]["approvals"]
    assert (exited["step"], exited["visit"], exited["exit"]) == ("tester", 1, "done")
    assert exited["actor"]["kind"] == "agent"
    assert approval["role"] == "troupe"
    assert ended["state"]["lineage"]["approvals"] == []
    assert ended["state"]["lineage"]["performance"] == run.performance_id


def test_a_landing_that_conflicts_leaves_the_performance_without_an_end(repo: Repo) -> None:
    made = Recording(repo)
    made.on_running = lambda: (repo.path / "src" / "a.txt").write_bytes(b"mine\n")
    run = performed_in_worktree(made, write("src/a.txt", "two\n"), OK)
    assert (run.changes.state if run.changes else None) == "conflicted"
    assert [topic for topic, _ in performance_events(made, run.performance_id)] == [STARTED]


# Requirement: Settling a landing conflict ends the performance


def _conflicted(repo: Repo) -> tuple[Harness, m.RunSummary]:
    made = Recording(repo)
    made.on_running = lambda: (repo.path / "src" / "a.txt").write_bytes(b"mine\n")
    return made, performed_in_worktree(made, write("src/a.txt", "two\n"), OK)


def test_accepting_a_conflict_through_the_performance_completes_it_with_the_acceptance(
    repo: Repo,
) -> None:
    made, run = _conflicted(repo)
    (repo.path / "src" / "a.txt").write_bytes(b"one\n")  # as committed, so it applies
    request_ = m.AcceptRequest.from_data({"run": run.performance_id, "reason": "fine"})
    result = call(made, accept, request_)
    assert isinstance(result, m.AcceptResult)
    assert result.run == run.run_id
    [_, (topic, ended)] = performance_events(made, run.performance_id)
    assert topic == ENDED
    assert ended["state"]["outcome"] == "completed"
    accepted = run_lines(made, run.run_id)[-1]
    assert accepted["topic"].endswith("Run.ChangesAccepted")
    assert ended["batch"]["id"] == accepted["batch"]["id"]
    # The run's exit done by its agent, then troupe's landing entry (spec: lineage, "Approvals come
    # only from exits and the landing check"; step-exits design D12; remove-gates design D6).
    [exited, landed] = accepted["state"]["lineage"]["approvals"]
    assert (exited["step"], exited["visit"], exited["exit"]) == ("tester", 1, "done")
    assert exited["actor"]["kind"] == "agent"
    conflicted = {"outcome": "conflict", "files": ["src/a.txt"]}
    assert (landed["role"], landed["landing"]) == ("troupe", conflicted)
    assert ended["state"]["lineage"]["approvals"] == []
    for line in (accepted, ended):
        assert line["state"]["lineage"]["performance"] == run.performance_id
        assert line["state"]["lineage"]["actor"]["id"] == "ada@example.com"


def test_discarding_a_conflict_ends_the_performance_rejected_with_the_discard(repo: Repo) -> None:
    made, run = _conflicted(repo)
    call(made, discard, m.DiscardRequest.from_data({"run": run.performance_id, "reason": "no"}))
    [_, (topic, ended)] = performance_events(made, run.performance_id)
    assert topic == ENDED
    assert ended["state"]["outcome"] == "rejected"
    rejected = run_lines(made, run.run_id)[-1]
    assert rejected["topic"].endswith("Run.ChangesDiscarded")
    assert ended["batch"]["id"] == rejected["batch"]["id"]
    assert rejected["state"]["lineage"]["performance"] == run.performance_id


@pytest.mark.parametrize("settle", ["accept", "discard"])
def test_settling_a_failed_runs_changes_names_its_performance_and_records_nothing_in_it(
    repo: Repo, settle: str
) -> None:
    made = Harness(repo)
    run = performed_in_worktree(made, write("src/a.txt", "two\n"), FAIL)
    before = performance_events(made, run.performance_id)
    assert before[-1][1]["state"]["outcome"] == "failed"
    if settle == "accept":
        call(made, accept, m.AcceptRequest(run=run.run_id))
    else:
        call(made, discard, m.DiscardRequest(run=run.run_id))
    assert performance_events(made, run.performance_id) == before
    settled = run_lines(made, run.run_id)[-1]
    assert settled["topic"].endswith("Run.ChangesAccepted" if settle == "accept" else "Discarded")
    assert settled["state"]["lineage"]["performance"] == run.performance_id


# Requirement: Status reads runs from a projection (the limit counts performances)


def test_status_with_a_limit_of_two_lists_the_two_most_recent_performances(
    tmp_path: Path,
) -> None:
    made = Harness(theatre(tmp_path))
    runs = [made.perform(request(script(INIT, OK))).run for _ in range(3)]
    listed = made.status(limit=2).runs
    assert [(run.performance_id, run.run_id) for run in listed] == [
        (run.performance_id, run.run_id) for run in reversed(runs[1:])
    ]


# Requirement: Settling a run ends a performance its perform left open


def _left_open(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> tuple[Harness, m.RunSummary]:
    """A run whose perform stopped after its end and before troupe's landing check: its changes
    are pending, and its performance has no end."""
    monkeypatch.setattr(landing, "land", lambda *_, **__: None)
    made = Harness(repo)
    run = performed_in_worktree(made, write("src/a.txt", "two\n"), OK)
    assert (run.changes.state if run.changes else None) == "pending"
    assert [topic for topic, _ in performance_events(made, run.performance_id)] == [STARTED]
    return made, run


@pytest.mark.parametrize(("settle", "outcome"), [("accept", "completed"), ("discard", "rejected")])
def test_settling_a_run_whose_performance_was_left_open_ends_it_in_the_same_batch(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, settle: str, outcome: str
) -> None:
    made, run = _left_open(repo, monkeypatch)
    if settle == "accept":
        call(made, accept, m.AcceptRequest(run=run.performance_id))
    else:
        call(made, discard, m.DiscardRequest(run=run.performance_id))
    [_, (topic, ended)] = performance_events(made, run.performance_id)
    assert topic == ENDED
    assert ended["state"]["outcome"] == outcome
    settled = run_lines(made, run.run_id)[-1]
    assert ended["batch"]["id"] == settled["batch"]["id"]
    assert settled["state"]["lineage"]["approvals"] == []
    assert ended["state"]["lineage"]["approvals"] == []
    assert ended["state"]["lineage"]["performance"] == run.performance_id


# Requirement (event-store): Each performance's events form one chain; scenario: Its earlier
# events are on another branch, reached by perform holding its run across a switch there and
# back (#553 review r10, R10-1).


def test_a_perform_that_switches_there_and_back_records_nothing_past_the_hidden_events(
    tmp_path: Path,
) -> None:
    class Switching(Recording):
        def send(self, update: Any) -> None:  # noqa: ANN401
            super(Recording, self).send(update)
            data = update.to_data()
            if data.get("kind") != "event":
                return
            if data["seq"] == 0:
                self.repo.git("add", "-A", ".troupe/events")
                self.repo.git("commit", "-q", "-m", "events mid-run")
                self.repo.git("switch", "-q", "-c", "feature")
            elif data["seq"] == 1:
                self.repo.git("switch", "-q", "main")

    made = Switching(committed(tmp_path))
    asked = configured(made, INIT, turn("a"), turn("b"), turn("c"), turn("d"), OK)
    asked_perform = m.PerformRequest.from_data({"actor": asked["actor"]})
    with pytest.raises(TroupeError) as stopped:
        asyncio.run(perform(asked_perform, made.session(), made.send, backends=made.backends()))
    assert stopped.value.code == "run.recording-failed"
    assert "a segment of branch feature not committed on this one" in stopped.value.problem
    store = made.backends().event_store(made.session())
    runs = read_runs(store)
    for run_id in runs:
        store.load(UUID(run_id))  # no version gap was recorded: it loads
    for run_id in runs:
        with pytest.raises(TroupeError) as refused:
            asyncio.run(
                discard(
                    m.DiscardRequest.from_data({"run": run_id}),
                    made.session(),
                    made.send,
                    backends=made.backends(),
                )
            )
        assert refused.value.code == "events.history-not-here"
        assert refused.value.details["branch"] == "feature"
