"""troupe's landing check, and settling a landing that conflicts, in process against a real git
theatre through the client protocol (spec: landing-check, lineage; remove-gates design D2, D3, D5,
D6). The decisions, case by case, are unit/test_flow_decider_unit.py's; the order of the
aggregate's events is unit/test_run_aggregate.py's."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from configrecording import record_change
from core_allowance import WITHIN
from flowtesting import actor, flow, run_flow, runs_of
from gitrepo import Repo
from run_workspaces_shared import Recording, configured, write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs import acting, landing
from troupe.core.runs.changes import accept, discard
from troupe.core.runs.queries import status
from troupe.core.workspaces import worktree_path

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
CHILD = TESTS_ROOT / "settle_child.py"
EVERYWHERE = {"write": ["**"]}
SAM = {"TROUPE_ACTOR": "human:sam@example.com", **ALLOW}
PEOPLE = {
    "ada": {"emails": ["ada@example.com"], "roles": ["director"]},
    "sam": {"emails": ["sam@example.com"], "roles": []},
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def changing(made: Harness) -> m.RunSummary:
    """A worktree run that changes src/a.txt from one to two."""
    asked = configured(made, INIT, write("src/a.txt", "two\n"), OK, effects=EVERYWHERE)
    return made.perform(asked).run


def conflicting(repo: Repo) -> tuple[Recording, m.RunSummary]:
    """A run that changes src/a.txt while the person edits it too, so its diff won't apply."""
    made = Recording(repo)
    made.on_running = lambda: (repo.path / "src" / "a.txt").write_bytes(b"mine\n")
    return made, changing(made)


def restore(repo: Repo) -> None:
    # Bytes, as committed: write_text writes CRLF on Windows, which wouldn't undo the conflict.
    (repo.path / "src" / "a.txt").write_bytes(b"one\n")


def history(made: Harness, run_id: str) -> list[tuple[str, dict[str, Any]]]:
    store = made.backends().event_store(made.session())
    return [
        (event.topic.split(":")[1], {**json.loads(event.state), "_lineage": event.lineage})
        for event in store.history(UUID(run_id))
    ]


def call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def summary(made: Harness, run_id: str) -> m.RunSummary:
    result = call(made, status, m.StatusRequest(run=run_id))
    assert isinstance(result, m.StatusResult)
    [run] = result.runs
    return run


def performance_end(made: Harness, performance: str) -> str | None:
    *_, (topic, end) = history(made, performance)
    return end["outcome"] if topic == "Performance.Ended" else None


def _people(repo: Repo) -> None:
    store = git_service(repo, env={**ADA, **ALLOW})
    record_change(store, [(["people", handle], p) for handle, p in PEOPLE.items()])
    flush(repo.path, read_config(store).config, {})


# Requirement: A flow that lands applies its whole work, all or nothing
# Requirement: A clean landing is recorded as troupe's own
# Requirement: The landing's approvals end with troupe's outcome


def test_a_clean_landing_applies_the_work_as_troupes_own_and_ends_the_performance_completed(
    repo: Repo,
) -> None:
    made = Harness(repo)
    run = changing(made)
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    assert not worktree_path(repo.path, run.run_id).exists()
    assert run.changes is not None
    assert run.changes.state == "accepted"
    recorded = history(made, run.run_id)
    assert "Run.LandingConflicted" not in [topic for topic, _ in recorded]
    [accepted] = [event for topic, event in recorded if topic == "Run.ChangesAccepted"]
    assert accepted["files"] == ["src/a.txt"]
    assert "role" not in accepted
    assert "holder" not in accepted
    lineage = accepted["_lineage"]
    troupe = {"kind": "system", "id": acting.troupe_actor().id}
    assert lineage["actor"] == troupe
    assert lineage["via"] == "cli"
    # The path's exit, then troupe's own entry (step-exits design D12; remove-gates design D6).
    [exited, approval] = lineage["approvals"]
    assert (exited["exit"], exited["actor"]["kind"]) == ("done", "agent")
    assert approval["actor"] == troupe
    assert approval["role"] == "troupe"
    assert approval["landing"] == {"outcome": "clean"}
    assert "holder" not in approval
    [started] = [event for topic, event in recorded if topic == "Run.Started"]
    assert lineage["change"] == started["_lineage"]["change"]
    assert performance_end(made, run.performance_id) == "completed"
    assert call(made, status, m.StatusRequest()).cues == []
    # Folded back from the store, the run reads troupe's clean landing (remove-gates design D2).
    landed = summary(made, run.run_id).landing
    assert landed is not None
    assert landed.to_data() == {"outcome": "clean", "at": accepted["_lineage"]["at"]}


def test_a_run_that_changed_nothing_lands_nothing_and_ends_completed(repo: Repo) -> None:
    made = Harness(repo)
    asked = configured(made, INIT, OK, effects=EVERYWHERE)
    run = made.perform(asked).run
    assert run.changes is not None
    assert run.changes.state == "none"
    topics = [topic for topic, _ in history(made, run.run_id)]
    assert "Run.ChangesAccepted" not in topics
    assert "Run.LandingConflicted" not in topics
    assert performance_end(made, run.performance_id) == "completed"


# Requirement: A conflicting landing is recorded as the open cue
# Requirement: Status lists a landing conflict first, with its fix


def test_a_conflicting_landing_changes_nothing_and_waits_for_director(repo: Repo) -> None:
    made, run = conflicting(repo)
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "mine\n"
    assert worktree_path(repo.path, run.run_id).exists()
    [conflict] = [e for t, e in history(made, run.run_id) if t == "Run.LandingConflicted"]
    assert (conflict["files"], conflict["role"]) == (["src/a.txt"], "director")
    assert conflict["_lineage"]["actor"]["kind"] == "system"
    assert conflict["_lineage"]["approvals"] == []
    assert run.changes is not None
    assert run.changes.state == "conflicted"
    assert run.changes.conflict is not None
    assert run.changes.conflict.files == ["src/a.txt"]
    assert run.changes.worktree == f".troupe/local/worktrees/{run.run_id}"
    assert performance_end(made, run.performance_id) is None
    [cue] = call(made, status, m.StatusRequest()).cues
    assert (cue.performance, cue.run, cue.role, cue.files) == (
        run.performance_id,
        run.run_id,
        "director",
        ["src/a.txt"],
    )


# Requirement: Accept settles a conflicted landing once it applies


def test_accepting_while_it_still_conflicts_is_refused_and_records_nothing(repo: Repo) -> None:
    made, run = conflicting(repo)
    before = history(made, run.run_id)
    with pytest.raises(TroupeError) as refused:
        call(made, accept, m.AcceptRequest(run=run.performance_id))
    assert refused.value.code == "run.changes-conflict"
    assert "src/a.txt" in str(refused.value.details)
    assert history(made, run.run_id) == before
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "mine\n"
    assert worktree_path(repo.path, run.run_id).exists()
    assert len(call(made, status, m.StatusRequest()).cues) == 1


@pytest.mark.parametrize("named", ["performance", "run"])
def test_accepting_after_restoring_the_file_lands_the_work_with_troupes_conflict_entry(
    repo: Repo, named: str
) -> None:
    made, run = conflicting(repo)
    restore(repo)
    ref = run.performance_id if named == "performance" else run.run_id
    result = call(made, accept, m.AcceptRequest(run=ref[:8], reason="fixed"))
    assert result.files == ["src/a.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    assert not worktree_path(repo.path, run.run_id).exists()
    [*_, (topic, accepted)] = history(made, run.run_id)
    assert topic == "Run.ChangesAccepted"
    # No people configured: ada holds director, as everyone does (spec: people).
    assert (accepted["role"], accepted["holder"]) == ("director", True)
    lineage = accepted["_lineage"]
    assert lineage["actor"] == {"kind": "human", "id": "ada@example.com", "source": "env"}
    assert lineage["reason"] == "fixed"
    # The path's exit first, as at a clean landing (step-exits design D12).
    [exited, approval] = lineage["approvals"]
    assert exited["exit"] == "done"
    assert approval["actor"] == {"kind": "system", "id": acting.troupe_actor().id}
    assert approval["role"] == "troupe"
    assert approval["landing"] == {"outcome": "conflict", "files": ["src/a.txt"]}
    after = summary(made, run.run_id)
    assert after.changes is not None
    assert after.changes.state == "accepted"
    assert performance_end(made, run.performance_id) == "completed"
    assert call(made, status, m.StatusRequest()).cues == []


# Requirement: Discard settles a conflicted landing


def test_discarding_a_conflict_removes_the_worktree_and_ends_the_performance_rejected(
    repo: Repo,
) -> None:
    made, run = conflicting(repo)
    result = call(made, discard, m.DiscardRequest(run=run.performance_id, reason="not now"))
    assert result.worktree == f".troupe/local/worktrees/{run.run_id}"
    assert not worktree_path(repo.path, run.run_id).exists()
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "mine\n"
    [*_, (topic, discarded)] = history(made, run.run_id)
    assert topic == "Run.ChangesDiscarded"
    assert (discarded["role"], discarded["holder"]) == ("director", True)
    assert discarded["_lineage"]["reason"] == "not now"
    assert discarded["_lineage"]["approvals"] == []
    after = summary(made, run.run_id)
    assert after.changes is not None
    assert after.changes.state == "discarded"
    assert performance_end(made, run.performance_id) == "rejected"


# Requirement: Anyone may settle a landing conflict, recorded for director


@pytest.mark.parametrize("command", ["accept", "discard"])
def test_someone_who_doesnt_hold_director_settles_a_conflict_recorded_not_held(
    repo: Repo, command: str
) -> None:
    _people(repo)
    repo.commit_all("people")
    made, run = conflicting(repo)
    restore(repo)
    sam = Harness(repo, env=SAM)
    if command == "accept":
        call(sam, accept, m.AcceptRequest(run=run.performance_id))
    else:
        call(sam, discard, m.DiscardRequest(run=run.performance_id))
    [*_, (_, settled)] = history(made, run.run_id)
    assert (settled["role"], settled["holder"]) == ("director", False)
    actor = settled["_lineage"]["actor"]
    assert (actor["id"], actor["person"]) == (
        "sam@example.com",
        {"kind": "person", "handle": "sam"},
    )


def test_an_agent_settles_a_conflict_recorded_not_held_and_the_performance_completes(
    repo: Repo,
) -> None:
    # spec: landing-check, "An agent settles it": nothing refuses an agent's accept (owner,
    # 2026-12-24, on #908's review; remove-gates design D5).
    _people(repo)
    repo.commit_all("people")
    made, run = conflicting(repo)
    restore(repo)
    bot = Harness(repo, env={"TROUPE_ACTOR": "agent:bot", **ALLOW})
    result = call(bot, accept, m.AcceptRequest(run=run.performance_id))
    assert result.files == ["src/a.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    [*_, (topic, accepted)] = history(made, run.run_id)
    assert topic == "Run.ChangesAccepted"
    assert (accepted["role"], accepted["holder"]) == ("director", False)
    actor = accepted["_lineage"]["actor"]
    assert (actor["kind"], actor["id"]) == ("agent", "bot")
    assert performance_end(made, run.performance_id) == "completed"


def test_a_holder_settles_a_conflict_recorded_as_one(repo: Repo) -> None:
    _people(repo)
    repo.commit_all("people")
    made, run = conflicting(repo)
    call(made, discard, m.DiscardRequest(run=run.performance_id))
    [*_, (_, discarded)] = history(made, run.run_id)
    assert (discarded["role"], discarded["holder"]) == ("director", True)
    assert discarded["_lineage"]["actor"]["person"] == {"kind": "person", "handle": "ada"}


def test_an_ordinary_accept_of_pending_work_records_no_role_or_approval(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # perform stopped before troupe's landing check: the work is pending, settled by accept.
    def stopped(*_: Any) -> None:  # noqa: ANN401
        raise KeyboardInterrupt

    monkeypatch.setattr(landing, "land", stopped)
    made = Harness(repo)
    with pytest.raises(KeyboardInterrupt):
        changing(made)
    monkeypatch.undo()
    [run_id] = [p.name for p in (repo.path / ".troupe" / "local" / "worktrees").iterdir()]
    assert summary(made, run_id).changes.state == "pending"  # type: ignore[union-attr]
    call(made, accept, m.AcceptRequest(run=run_id))
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    [*_, (topic, accepted)] = history(made, run_id)
    assert topic == "Run.ChangesAccepted"
    assert "role" not in accepted
    assert "holder" not in accepted
    assert accepted["_lineage"]["approvals"] == []


# Requirement: Settling a conflicted landing can be rehearsed


def test_rehearsing_an_accept_that_would_apply_changes_nothing(repo: Repo) -> None:
    made, run = conflicting(repo)
    restore(repo)
    before = history(made, run.run_id)
    result = call(made, accept, m.AcceptRequest(run=run.performance_id, rehearse=True))
    assert result.rehearsed is True
    assert result.files == ["src/a.txt"]
    assert history(made, run.run_id) == before
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert worktree_path(repo.path, run.run_id).exists()


def test_rehearsing_an_accept_that_still_conflicts_is_refused(repo: Repo) -> None:
    made, run = conflicting(repo)
    before = history(made, run.run_id)
    with pytest.raises(TroupeError) as refused:
        call(made, accept, m.AcceptRequest(run=run.performance_id, rehearse=True))
    assert refused.value.code == "run.changes-conflict"
    assert history(made, run.run_id) == before


def test_rehearsing_a_discard_names_the_worktree_and_changes_nothing(repo: Repo) -> None:
    made, run = conflicting(repo)
    before = history(made, run.run_id)
    result = call(made, discard, m.DiscardRequest(run=run.performance_id, rehearse=True))
    assert result.rehearsed is True
    assert result.worktree == f".troupe/local/worktrees/{run.run_id}"
    assert history(made, run.run_id) == before
    assert worktree_path(repo.path, run.run_id).exists()


# Requirement: A conflict is settled once


def test_two_accepts_at_once_land_the_work_once_and_refuse_the_other(repo: Repo) -> None:
    made, run = conflicting(repo)
    restore(repo)
    env = json.dumps({**repo.env, **ADA, **ALLOW})
    children = [
        subprocess.Popen(
            [sys.executable, str(CHILD), str(repo.path), env, "accept", run.performance_id],
            stdout=subprocess.PIPE,
            env={**repo.env, **ADA, **ALLOW},
        )
        for _ in range(2)
    ]
    outputs = sorted(
        child.communicate(timeout=4 * WITHIN)[0].decode().strip() for child in children
    )
    assert outputs[0] == "OK"
    # The other finds it settled, or still being settled under its claim.
    assert outputs[1] in ("run.changes-settled", "performance.running")
    topics = [topic for topic, _ in history(made, run.run_id)]
    assert topics.count("Run.ChangesAccepted") == 1


# Requirement: A flow that lands applies its whole work, all or nothing (a property over flows)

LANDING_EXAMPLES = int(os.environ.get("LANDING_EXAMPLES", "8"))


@settings(
    max_examples=LANDING_EXAMPLES,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(steps=st.integers(1, 4), conflicting=st.booleans())
@example(steps=1, conflicting=True)
@example(steps=3, conflicting=True)
def test_a_flow_reaching_its_landing_lands_all_of_its_work_or_none_of_it(
    steps: int, *, conflicting: bool
) -> None:
    # Each step adds its own file, and the first changes src/a.txt too; when ``conflicting``,
    # the person edits src/a.txt while the last step runs, so the landing can't apply.
    with tempfile.TemporaryDirectory(prefix="landing-") as root:
        repo = committed(Path(root))
        made = Recording(repo)
        names = [f"step{n}" for n in range(1, steps + 1)]
        for n, name in enumerate(names, start=1):
            first = (write("src/a.txt", "from step 1\n"),) if n == 1 else ()
            actor(made, name, INIT, *first, write(f"src/{name}.txt", f"{name}\n"), OK)
        flow(made, "steps", [{"actor": name} for name in names])
        count = {"n": 0}

        def edit() -> None:
            count["n"] += 1
            if conflicting and count["n"] == steps:  # while the last step runs
                (repo.path / "src" / "a.txt").write_bytes(b"mine\n")

        made.on_running = edit
        last = run_flow(made, "steps")
        runs = runs_of(made, last.performance_id)
        assert len(runs) == steps
        assert last.changes is not None
        conflicts = [
            event
            for run_id in runs
            for topic, event in history(made, run_id)
            if topic == "Run.LandingConflicted"
        ]
        added = [(repo.path / "src" / f"{name}.txt").exists() for name in names]
        if conflicting:
            assert last.changes.state == "conflicted"
            assert [event["files"] for event in conflicts] == [["src/a.txt"]]
            assert added == [False] * steps
            assert (repo.path / "src" / "a.txt").read_bytes() == b"mine\n"
            assert worktree_path(repo.path, last.run_id).exists()
            assert performance_end(made, last.performance_id) is None
        else:
            assert last.changes.state == "accepted"
            assert conflicts == []
            assert added == [True] * steps
            assert (repo.path / "src" / "a.txt").read_bytes() == b"from step 1\n"
            assert performance_end(made, last.performance_id) == "completed"
            for run_id in runs:
                assert not worktree_path(repo.path, run_id).exists()
