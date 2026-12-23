"""A performance an older troupe recorded reads as history, and only discard settles it (spec:
performances, "A performance recorded by an older troupe reads as history, and only discard
settles it"; flow-steps-map design D8, remove-gates design D10). Its records are written as troupe
before 0.8.0 wrote them: a list of steps with no start, and a run's step a number with no seq; or
as troupe wrote them before remove-gates: steps by id, with approvers and gate events."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from gitrepo import Repo
from protocol_guard import unchecked
from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE, Harness, committed, outcome
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import changes
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir
from troupe.core.runs.performance import Performance
from troupe.core.workspaces import worktree_path

CONFIG = "sha256:" + "b" * 64
DIRECTION = "sha256:" + "a" * 64


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _old(made: Harness, *, ended: bool, worktree: bool = False) -> tuple[str, str]:
    """A one-actor performance as troupe before 0.8.0 recorded it: its start, its run's start
    and end, and, when ``ended``, its end."""
    performance, run_id = str(uuid4()), str(uuid4())
    begun = Performance(
        performance_id=performance,
        performed={"kind": "actor", "name": "tester"},
        steps=[{"actor": "tester"}],
        direction=DIRECTION,
        config=[CONFIG],
        inputs={},
    )
    workspace: dict[str, Any] = {"kind": "theatre"}
    if worktree:
        path = worktree_path(made.repo.path, run_id)
        path.mkdir(parents=True)
        workspace = {
            "kind": "worktree",
            "path": path.relative_to(made.repo.path).as_posix(),
            "base": "0" * 40,
            "dirty": False,
        }
    run = Run(
        run_id=run_id,
        actor="tester",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction=DIRECTION,
        config=[CONFIG],
        workspace=workspace,
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step=1,
        approvers={"value": ["troupe", "director"], "source": "default"} if worktree else None,
    )
    run.end(outcome("failed"), None)
    events = [*begun.collect_events(), *run.collect_events()]
    if ended:
        begun.end("failed")
        events += begun.collect_events()
    store = made.backends().event_store(made.session())
    with unchecked():
        store.command(via="cli", performance=performance).record(events)
    # Performed in this clone: its run's lease holds the pid perform wrote, which makes it home.
    lease = lease_dir(made.repo.path, run_id)
    lease.mkdir(parents=True)
    (lease / PERFORM_PID_FILE).write_bytes(b"1\nended\n")
    return performance, run_id


def _recorded(made: Harness, *streams: str) -> list[tuple[str, int]]:
    """Each event of ``streams``, by id and version, in the order recorded."""
    store = made.backends().event_store(made.session())
    return [(event.id, event.version) for s in streams for event in store.history(UUID(s))]


def _call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def test_an_ended_old_performance_is_listed_as_recorded_and_marked(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _old(made, ended=True)
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.outcome == "failed"
    assert not listed.settle
    logs = made.logs(run=performance)
    [notice] = [n for n in logs.notices if n.code == "performance.older-record"]
    assert "recorded by an older troupe" in notice.problem
    assert "troupe discard" not in notice.fix
    assert logs.run.run_id == run_id


def test_an_open_old_performance_is_refused_to_accept_and_named_for_discard(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _old(made, ended=False)
    recorded = _recorded(made, performance, run_id)
    request = m.AcceptRequest.from_data({"run": performance})
    with pytest.raises(TroupeError) as caught:
        _call(made, changes.accept, request)
    assert caught.value.code == "performance.recorded-before"
    assert _recorded(made, performance, run_id) == recorded
    assert caught.value.fix.startswith(f"troupe discard {performance[:8]}")
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.settle == ["discard"]
    [notice] = [
        n for n in made.logs(run=performance).notices if n.code == "performance.older-record"
    ]
    assert f"troupe discard {performance[:8]}" in notice.fix


def test_discarding_an_open_old_performance_ends_it_in_this_troupes_shape(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _old(made, ended=False, worktree=True)
    store = made.backends().event_store(made.session())
    before = {event.id for stream in (performance, run_id) for event in store.history(UUID(stream))}
    request = m.DiscardRequest.from_data({"run": performance})
    _call(made, changes.discard, request)
    assert not worktree_path(repo.path, run_id).exists()
    # What discard wrote is this troupe's shape: the protocol guard checks every event recorded
    # outside unchecked() against today's schema, and none of it is a start in the old shape.
    store = made.backends().event_store(made.session())
    written = [
        event.topic.rsplit(":", 1)[-1]
        for stream in (performance, run_id)
        for event in store.history(UUID(stream))
        if event.id not in before
    ]
    assert sorted(written) == ["Performance.Ended", "Run.ChangesDiscarded"]
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.outcome is not None
    assert not listed.settle
    # It reads as history still: the start it holds is in the older shape.
    assert listed.recorded_before is True


# Records from before remove-gates: today's step names and seq, with approvers and gate events.

PATCH = "diff --git a/NOTES.md b/NOTES.md\nnew file mode 100644\n"


def _gated(
    made: Harness, *, ended: bool, gate: str, approvers: bool = True, visits: bool = True
) -> tuple[str, str]:
    """A one-step performance of ``lead`` as troupe recorded it before remove-gates: its run's
    start with the step's approvers (unless not ``approvers``), its end with changes, and then
    ``gate``: ``waiting`` (a cue for director, open), ``approved`` (director kept the work, and
    the performance ended completed), ``passed`` (troupe's gate passed it), ``rejected``
    (director threw the work away), or ``none`` (no gate event, so the run's start's approvers
    are all that tells it from today's shape). Not ``visits``: its start records no visit limit,
    as troupe before step-loops wrote it."""
    performance, run_id = str(uuid4()), str(uuid4())
    begun = Performance(
        performance_id=performance,
        performed={"kind": "actor", "name": "lead"},
        start="lead",
        steps={
            "lead": {
                "performer": "lead",
                "exits": {"done": {"lands": True}},
                **({"visits": {"limit": 10, "source": "default"}} if visits else {}),
            }
        },
        direction=DIRECTION,
        config=[CONFIG],
        inputs={},
    )
    path = worktree_path(made.repo.path, run_id)
    path.mkdir(parents=True)
    workspace = {
        "kind": "worktree",
        "path": path.relative_to(made.repo.path).as_posix(),
        "base": "0" * 40,
        "dirty": False,
    }
    run = Run(
        run_id=run_id,
        actor="lead",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction=DIRECTION,
        config=[CONFIG],
        workspace=workspace,
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step="lead",
        seq=1,
        approvers={"value": ["director"], "source": "actor"} if approvers else None,
    )
    diff = made.backends().artifact_store(made.session()).put(PATCH.encode())
    captured = {"diff": diff, "added": 1, "modified": 0, "deleted": 0, "leftOut": 0}
    run.end(outcome("succeeded"), None, captured)
    if gate == "passed":
        run._gate_passed(approver="troupe", to="end", reason="no approvers", files=[])
    elif gate != "none":
        run._cue_raised(role="director", brief={"actor": "lead", "outcome": "succeeded"})
    if gate == "approved":
        run._changes_approved(role="director")
    if gate == "rejected":
        run._changes_rejected(role="director", holder=True)
    events = [*begun.collect_events(), *run.collect_events()]
    if ended:
        begun.end("completed")
        events += begun.collect_events()
    store = made.backends().event_store(made.session())
    with unchecked():
        store.command(via="cli", performance=performance).record(events)
    lease = lease_dir(made.repo.path, run_id)
    lease.mkdir(parents=True)
    (lease / PERFORM_PID_FILE).write_bytes(b"1\nended\n")
    return performance, run_id


def test_an_ended_performance_that_passed_a_gate_logs_its_cue_and_approval(repo: Repo) -> None:
    made = Harness(repo)
    performance, _ = _gated(made, ended=True, gate="approved")
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.outcome == "completed"
    assert not listed.settle
    logged = [
        entry.notice.problem
        for entry in made.logs(run=performance).log
        if isinstance(entry, m.LoggedNotice) and entry.notice.code == "performance.older-record"
    ]
    assert len(logged) == 2
    assert logged[0] == "Recorded by an older troupe: its gate waited for director."
    assert logged[1].startswith("Recorded by an older troupe: approved by ")
    assert logged[1].endswith(" as director.")


def test_an_open_performance_waiting_at_an_old_gate_is_refused_to_accept(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _gated(made, ended=False, gate="waiting")
    recorded = _recorded(made, performance, run_id)
    request = m.AcceptRequest.from_data({"run": performance})
    with pytest.raises(TroupeError) as caught:
        _call(made, changes.accept, request)
    assert caught.value.code == "performance.recorded-before"
    assert caught.value.fix.startswith(f"troupe discard {performance[:8]}")
    assert _recorded(made, performance, run_id) == recorded
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.settle == ["discard"]


def test_an_open_performance_whose_start_records_approvers_is_old(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _gated(made, ended=False, gate="none")
    # Its steps are named by id, with seq, and it holds no gate event: only its run's start's
    # approvers make it old.
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    with pytest.raises(TroupeError) as caught:
        _call(made, changes.accept, m.AcceptRequest.from_data({"run": run_id}))
    assert caught.value.code == "performance.recorded-before"


@pytest.mark.parametrize("gate", ["waiting", "approved", "passed", "rejected"])
def test_a_run_holding_a_gate_event_and_no_approvers_is_old(repo: Repo, gate: str) -> None:
    # The gate event alone marks it: its run's start records no approvers, and its steps are
    # named by id, with seq.
    made = Harness(repo)
    performance, run_id = _gated(made, ended=False, gate=gate, approvers=False)
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    with pytest.raises(TroupeError) as caught:
        _call(made, changes.accept, m.AcceptRequest.from_data({"run": run_id}))
    assert caught.value.code == "performance.recorded-before"


def test_discarding_a_performance_waiting_at_an_old_gate_ends_it_in_this_troupes_shape(
    repo: Repo,
) -> None:
    made = Harness(repo)
    performance, run_id = _gated(made, ended=False, gate="waiting")
    store = made.backends().event_store(made.session())
    before = {event.id for stream in (performance, run_id) for event in store.history(UUID(stream))}
    _call(made, changes.discard, m.DiscardRequest.from_data({"run": performance}))
    assert not worktree_path(repo.path, run_id).exists()
    store = made.backends().event_store(made.session())
    written = [
        event.topic.rsplit(":", 1)[-1]
        for stream in (performance, run_id)
        for event in store.history(UUID(stream))
        if event.id not in before
    ]
    assert sorted(written) == ["Performance.Ended", "Run.ChangesDiscarded"]
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.outcome == "rejected"
    assert not listed.settle
    assert listed.recorded_before is True


def test_no_module_but_the_old_record_readers_names_a_gate_topic() -> None:
    """The gates' topics are decoded only by the aggregate's replay and the runs projection's
    old reader, and never recorded (remove-gates design D10)."""
    src = Path(__file__).parents[2] / "src" / "troupe"
    names = ("GatePassed", "CueRaised", "ChangesApproved", "ChangesRejected")
    readers = {"core/runs/aggregate.py", "core/runs/projections.py", "core/runs/queries.py"}
    naming = sorted(
        path.relative_to(src).as_posix()
        for path in src.rglob("*.py")
        if any(name in path.read_text(encoding="utf-8") for name in names)
        or "OLD_TOPICS" in path.read_text(encoding="utf-8")
    )
    assert set(naming) <= readers, naming


# Records from before step-loops: a start whose steps record no visit limit (step-loops D9)


def test_an_open_performance_whose_start_records_no_visit_limits_is_old(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _gated(made, ended=False, gate="none", approvers=False, visits=False)
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.settle == ["discard"]
    with pytest.raises(TroupeError) as caught:
        _call(made, changes.accept, m.AcceptRequest.from_data({"run": run_id}))
    assert caught.value.code == "performance.recorded-before"
    assert caught.value.fix.startswith(f"troupe discard {performance[:8]}")


def test_an_ended_performance_with_no_visit_limits_reads_as_history(repo: Repo) -> None:
    made = Harness(repo)
    performance, _ = _gated(made, ended=True, gate="none", approvers=False, visits=False)
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.outcome == "completed"
    assert not listed.settle


def test_a_start_with_visit_limits_and_no_gate_is_todays(repo: Repo) -> None:
    made = Harness(repo)
    performance, _ = _gated(made, ended=True, gate="none", approvers=False)
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert not listed.recorded_before


ASK_INPUTS = {
    "headline": {
        "shape": "https://troupe.run/protocol/question.schema.json#/$defs/headline",
        "data": "Ship it?",
    },
    "synopsis": {
        "shape": "https://troupe.run/protocol/question.schema.json#/$defs/synopsis",
        "data": "See the diff.",
    },
    "answer": {
        "shape": "https://troupe.run/protocol/value.schema.json#/$defs/declaration",
        "data": {"type": "yes-no"},
    },
}
QUESTION = {
    "headline": "Ship it?",
    "synopsis": "See the diff.",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}


def _waiting(made: Harness, tool: str, *, visits: bool = False) -> tuple[str, str]:
    """A one-step flow, open and waiting at its tool step, as troupe recorded it before
    step-loops: its start's step records no visit limit. ``tool``: ``wait``, paused until a time
    already past, or ``ask``, waiting for director's answer. With ``visits``, as this troupe
    records it."""
    performance, run_id = str(uuid4()), str(uuid4())
    begun = Performance(
        performance_id=performance,
        performed={"kind": "flow", "name": "post"},
        start=tool,
        steps={
            tool: {
                "tool": tool,
                "exits": {"done": {"lands": True}},
                **({"visits": {"limit": 10, "source": "default"}} if visits else {}),
            }
        },
        direction=DIRECTION,
        config=[CONFIG],
        inputs={},
    )
    inputs = {"for": {"type": "duration", "value": 60}} if tool == "wait" else ASK_INPUTS
    run = Run(
        run_id=run_id, config=[CONFIG], step=tool, seq=1, tool={"name": tool, "inputs": inputs}
    )
    if tool == "wait":
        run.pause({"kind": "time", "until": "2026-01-01T00:00:00+00:00"})
    else:
        run.pause({"kind": "answer", "question": QUESTION})
    store = made.backends().event_store(made.session())
    with unchecked():
        store.command(via="cli", performance=performance).record(
            [*begun.collect_events(), *run.collect_events()]
        )
    lease = lease_dir(made.repo.path, run_id)
    lease.mkdir(parents=True)
    (lease / PERFORM_PID_FILE).write_bytes(b"1\nended\n")
    return performance, run_id


def test_an_open_performance_with_no_visit_limits_is_refused_to_resume(repo: Repo) -> None:
    from troupe.core.runs.resume import resume

    made = Harness(repo)
    performance, run_id = _waiting(made, "wait")
    recorded = _recorded(made, performance, run_id)
    request = m.ResumeRequest.from_data({"run": performance, "reason": "carry on"})
    with pytest.raises(TroupeError) as caught:
        _call(made, resume, request)
    assert caught.value.code == "performance.recorded-before"
    assert caught.value.fix.startswith(f"troupe discard {performance[:8]}")
    assert _recorded(made, performance, run_id) == recorded


def test_an_open_performance_with_no_visit_limits_is_refused_an_answer(repo: Repo) -> None:
    from troupe.core.runs.answer import answer

    made = Harness(repo)
    performance, run_id = _waiting(made, "ask")
    recorded = _recorded(made, performance, run_id)
    request = m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "ship"})
    with pytest.raises(TroupeError) as caught:
        _call(made, answer, request)
    assert caught.value.code == "performance.recorded-before"
    assert _recorded(made, performance, run_id) == recorded


@pytest.mark.parametrize("tool", ["wait", "ask"])
def test_the_same_performance_with_visit_limits_gets_past_the_old_record_check(
    repo: Repo, tool: str
) -> None:
    """The control: with its visit limits recorded, it isn't old, and carrying it on goes on
    to read its config, which these hand-made records don't hold."""
    from troupe.core.runs.answer import answer
    from troupe.core.runs.resume import resume

    made = Harness(repo)
    performance, _ = _waiting(made, tool, visits=True)
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert not listed.recorded_before
    handler, request = (
        (resume, m.ResumeRequest.from_data({"run": performance, "reason": "on"}))
        if tool == "wait"
        else (
            answer,
            m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "ok"}),
        )
    )
    with pytest.raises(TroupeError) as caught:
        _call(made, handler, request)
    assert caught.value.code != "performance.recorded-before"
    assert CONFIG in caught.value.problem
