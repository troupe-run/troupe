"""A command that changes files or removes a worktree checks its record first (#553 review r12):
a record the store would refuse, because some of the performance's history is on another branch
or a chain parent isn't here, refuses before any effect, never after (spec: event-store, "Its
earlier events are on another branch", "A cherry-pick without a chain parent")."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from flowmaps import recorded
from run_workspaces_shared import configured, write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import gate
from troupe.core.runs.performance import Performance
from troupe.core.workspaces import worktree_path


def _call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def _waiting(tmp_path: Path) -> tuple[Harness, m.RunSummary]:
    """A run waiting for director at its gate, with its events committed on main."""
    made = Harness(committed(tmp_path))
    asked = configured(
        made,
        INIT,
        write("src/a.txt", "two\n"),
        OK,
        effects={"write": ["**"]},
        approvers=["director"],
    )
    run = made.perform(asked).run
    assert run.changes is not None
    assert run.changes.state == "waiting"
    made.repo.git("add", "-A", ".troupe/events")
    made.repo.git("commit", "-q", "-m", "events: waiting at the gate")
    return made, run


def _record_for(made: Harness, performance: str) -> None:
    """An event of ``performance``'s chain: another stream whose lineage names it."""
    store = made.backends().event_store(made.session())
    other = Performance(
        performance_id=str(uuid4()),
        performed={"kind": "actor", "name": "a"},
        **recorded([{"actor": "a"}]),
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        inputs={},
    )
    command = store.command(via="cli", actor=store.identify()).in_performance(performance)
    command.record(list(other.collect_events()))


def _target(made: Harness) -> bytes | None:
    path = made.repo.path / "src" / "a.txt"
    return path.read_bytes() if path.exists() else None


def test_approve_with_the_performance_ended_on_another_branch_changes_no_files(
    tmp_path: Path,
) -> None:
    made, run = _waiting(tmp_path)
    made.repo.git("switch", "-q", "-c", "feature")
    _call(made, gate.reject, m.RejectRequest.from_data({"run": run.run_id, "reason": "no"}))
    made.repo.git("switch", "-q", "main")  # feature's uncommitted segment comes along, hidden
    before = _target(made)
    with pytest.raises(TroupeError) as refused:
        _call(made, gate.approve, m.ApproveRequest.from_data({"run": run.performance_id}))
    assert refused.value.code == "events.history-not-here"
    assert refused.value.details["branch"] == "feature"
    assert _target(made) == before


def test_reject_with_the_performance_carried_on_on_another_branch_keeps_the_worktree(
    tmp_path: Path,
) -> None:
    made, run = _waiting(tmp_path)
    made.repo.git("switch", "-q", "-c", "feature")
    store = made.backends().event_store(made.session())
    performance = store.load(UUID(run.performance_id))
    assert isinstance(performance, Performance)
    performance.end("cancelled")
    command = store.command(via="cli", actor=store.identify()).in_performance(run.performance_id)
    command.record(list(performance.collect_events()))
    made.repo.git("switch", "-q", "main")
    where = worktree_path(made.repo.path, run.run_id)
    assert where.exists()
    with pytest.raises(TroupeError) as refused:
        _call(made, gate.reject, m.RejectRequest.from_data({"run": run.run_id, "reason": "no"}))
    assert refused.value.code == "events.history-not-here"
    assert where.exists()


def test_approve_after_a_cherry_pick_without_its_chain_parent_changes_no_files(
    tmp_path: Path,
) -> None:
    made, run = _waiting(tmp_path)
    made.repo.git("switch", "-q", "-c", "feature")
    _record_for(made, run.performance_id)
    made.repo.commit_all("one")
    _record_for(made, run.performance_id)
    made.repo.commit_all("two")
    second = made.repo.git("rev-parse", "HEAD").strip()
    made.repo.git("switch", "-q", "main")
    made.repo.git("cherry-pick", second)
    before = _target(made)
    with pytest.raises(TroupeError) as refused:
        _call(made, gate.approve, m.ApproveRequest.from_data({"run": run.performance_id}))
    assert refused.value.code == "events.missing-parent"
    assert _target(made) == before


# A rehearsal runs the same check (#553 review r13, R13-1; spec: cli, "A rehearsal SHALL run the
# command's checks", with the refusal's own code): never "would change" where the command refuses.


def _hidden_here(made: Harness, performance: str) -> None:
    """An event of ``performance``'s chain left uncommitted on feature, then back on main."""
    made.repo.git("switch", "-q", "-c", "feature")
    _record_for(made, performance)
    made.repo.git("switch", "-q", "main")


def _stopped_flow(tmp_path: Path) -> tuple[Harness, str, str]:
    from flowtesting import FAIL, actor, flow, run_flow

    made = Harness(committed(tmp_path))
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, write("src/b.txt", "half done\n"), FAIL)
    flow(made, "broken", [{"actor": "writer"}, {"actor": "breaker"}])
    stopped = run_flow(made, "broken")
    assert stopped.outcome == "failed"
    made.repo.git("add", "-A", ".troupe/events")
    made.repo.git("commit", "-q", "-m", "events: stopped")
    return made, stopped.performance_id, stopped.run_id


def _waiting_flow(tmp_path: Path) -> tuple[Harness, str, str]:
    from flowtesting import actor, flow, run_flow

    made = Harness(committed(tmp_path))
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK, approvers=["director"])
    actor(made, "tester", INIT, write("src/c.txt", "tested\n"), OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "tester"}])
    waiting = run_flow(made, "f")
    made.repo.git("add", "-A", ".troupe/events")
    made.repo.git("commit", "-q", "-m", "events: waiting")
    return made, waiting.performance_id, waiting.run_id


def _single(tmp_path: Path) -> tuple[Harness, str, str]:
    made, run = _waiting(tmp_path)
    return made, run.performance_id, run.run_id


def _approve(made: Harness, performance: str, run: str, rehearse: bool) -> Any:  # noqa: ANN401
    asked = {"run": performance, "rehearse": rehearse}
    return _call(made, gate.approve, m.ApproveRequest.from_data(asked))


def _reject(made: Harness, performance: str, run: str, rehearse: bool) -> Any:  # noqa: ANN401
    asked = {"run": run, "reason": "no", "rehearse": rehearse}
    return _call(made, gate.reject, m.RejectRequest.from_data(asked))


def _accept(made: Harness, performance: str, run: str, rehearse: bool) -> Any:  # noqa: ANN401
    from troupe.core.runs.changes import accept

    return _call(
        made, accept, m.AcceptRequest.from_data({"run": performance, "rehearse": rehearse})
    )


def _discard(made: Harness, performance: str, run: str, rehearse: bool) -> Any:  # noqa: ANN401
    from troupe.core.runs.changes import discard

    asked = {"run": performance, "rehearse": rehearse}
    return _call(made, discard, m.DiscardRequest.from_data(asked))


@pytest.mark.parametrize(
    ("setup", "command"),
    [
        pytest.param(_single, _approve, id="approve"),
        pytest.param(_single, _reject, id="reject"),
        pytest.param(_stopped_flow, _accept, id="accept"),
        pytest.param(_stopped_flow, _discard, id="discard"),
        pytest.param(_waiting_flow, _approve, id="carry-on approve"),
    ],
)
def test_a_rehearsal_is_refused_with_the_commands_own_code(
    tmp_path: Path,
    setup: Any,  # noqa: ANN401
    command: Any,  # noqa: ANN401
) -> None:
    made, performance, run = setup(tmp_path)
    _hidden_here(made, performance)
    before = (made.repo.git("status", "--porcelain", "-uall"), _target(made))
    with pytest.raises(TroupeError) as rehearsed:
        command(made, performance, run, True)
    assert (made.repo.git("status", "--porcelain", "-uall"), _target(made)) == before
    with pytest.raises(TroupeError) as refused:
        command(made, performance, run, False)
    assert rehearsed.value.code == refused.value.code == "events.history-not-here"


def test_status_names_no_command_the_store_would_refuse(tmp_path: Path) -> None:
    # #553 review r13: status's settle hint and its cue list ask the store's rules too.
    made, performance, _ = _stopped_flow(tmp_path)
    assert made.status().performances
    (summary,) = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert summary.settle
    _hidden_here(made, performance)
    (summary,) = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert not summary.settle


def test_status_lists_no_cue_the_store_would_refuse_to_answer(tmp_path: Path) -> None:
    made, performance, run = _single(tmp_path)
    assert [cue.run for cue in made.status().cues or []] == [run]
    _hidden_here(made, performance)
    assert not made.status().cues
