"""Resuming an actor's run paused mid-step in a flow, in process against a real git theatre: the
same run carries on in its own worktree, its changes cover the whole run, the flow goes on after
its gate, time paused isn't counted against its timeout, and resume refuses what it can't carry
on (spec: pauses, "Resume carries an agent's run on as the same run", "Time paused doesn't count
against a run's timeout", "A waiting run keeps its workspace and scratch directory", "A resumed
run's changes and audit cover the whole run", "Resume refuses what it can't carry on";
runner-resume design D10, D11; task 6.2)."""

import dataclasses
import hashlib
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import Recording, write
from runtesting import INIT, OK, Harness, committed
from troupe.core import defaults
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.runners.limit_layers import ResolvedLimits
from troupe.core.runs import parts
from troupe.core.runs.changes import discard
from troupe.core.runs.resume import resume
from troupe.core.workspaces import worktree_path
from troupe_vcs_git import GitAdapter

NOW = datetime(2026, 12, 5, 3, 22, tzinfo=UTC)
DUE = NOW + timedelta(minutes=10)
WAIT = {"tool": {"name": "wait", "input": {"for": "10m"}, "callId": "c7"}}


class _Clocked(Harness):
    """A harness whose sessions read ``now``, which a test moves on."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _resume(made: Harness, run: str, **asked: Any) -> m.ResumeResult:  # noqa: ANN401
    request = m.ResumeRequest.from_data({"run": run, **asked})
    result: m.ResumeResult = settle(made, resume, request)
    return result


def _paused_writer(
    repo: Repo,
    *,
    then: list[dict[str, Any]] | None = None,
    **fields: Any,  # noqa: ANN401
) -> _Clocked:
    """writer writes a.txt, waits ten minutes mid-step, then writes b.txt; reviewer, if a flow
    step follows, writes c.txt."""
    made = _Clocked(repo)
    _writer(made, **fields)
    actor(made, "reviewer", INIT, write("src/c.txt", "reviewed\n"), OK)
    flow(made, "review", [{"actor": "writer"}, *(then or [])])
    return made


def _writer(made: Harness, **fields: Any) -> None:  # noqa: ANN401
    actor(
        made,
        "writer",
        INIT,
        write("src/a.txt", "before\n"),
        WAIT,
        write("src/b.txt", "after\n"),
        OK,
        tools=["wait"],
        **fields,
    )


def _topics(made: Harness, stream: str) -> list[str]:
    return [topic for topic, _ in events(made, stream)]


def test_resume_carries_writer_on_in_its_own_worktree_and_its_changes_cover_both_parts(
    repo: Repo,
) -> None:
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    assert paused.state == "waiting"
    made.now = DUE
    _resume(made, paused.performance_id)
    topics = _topics(made, paused.run_id)
    assert topics.count("Run.Started") == 1
    assert topics.count("Run.WorktreeMade") == 1
    assert topics.index("Run.Resumed") < topics.index("Run.Ended")
    [ended] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Ended"]
    assert ended["outcome"]["outcome"] == "succeeded"
    # a.txt before the pause and b.txt after it, both in the theatre's committed files
    changes = ended["changes"]
    assert (changes["added"], changes["modified"], changes["deleted"]) == (0, 2, 0)


def test_the_flow_goes_on_after_the_resumed_step_s_gate(repo: Repo) -> None:
    made = _paused_writer(repo, then=[{"actor": "reviewer"}])
    paused = run_flow(made, "review")
    made.now = DUE
    result = _resume(made, paused.performance_id)
    writer, reviewer = runs_of(made, paused.performance_id)
    assert writer == paused.run_id
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == reviewer
    [started] = [state for topic, state in events(made, reviewer) if topic == "Run.Started"]
    assert started["workspace"]["builtOn"] == writer


def test_the_resumed_part_s_timeout_is_what_the_parts_before_it_left(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    [pause] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Paused"]
    before = pause["part"]["activeMs"]
    given: list[int] = []
    remaining = parts.remaining

    def recorded(limits: ResolvedLimits, active_ms: int) -> ResolvedLimits:
        given.append(active_ms)
        return remaining(limits, active_ms)

    monkeypatch.setattr(parts, "remaining", recorded)
    made.now = DUE
    _resume(made, paused.performance_id)
    assert given == [before]


def test_a_resumed_part_keeps_the_timeout_its_start_recorded_when_the_environment_changed(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec: run-limits, "The environment changed while a run waits" (run-limits design D8).
    # Resume plans with config as at the performance's start, so the environment is what can
    # differ by then: the run keeps the timeout its start recorded.
    made = _paused_writer(repo)
    made.env = {**made.env, "TROUPE_SETTING_RUN_TIMEOUT": "2h"}
    paused = run_flow(made, "review")
    [pause] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Paused"]
    ran = pause["part"]["activeMs"]
    made.env = {**made.env, "TROUPE_SETTING_RUN_TIMEOUT": "10m"}
    held: list[ResolvedLimits] = []
    remaining = parts.remaining

    def recorded(limits: ResolvedLimits, active_ms: int) -> ResolvedLimits:
        held.append(remaining(limits, active_ms))
        return held[-1]

    monkeypatch.setattr(parts, "remaining", recorded)
    made.now = DUE
    _resume(made, paused.performance_id)
    [limits] = held
    assert limits["run_timeout"].source == "env"
    assert limits["run_timeout"].value == pytest.approx(7200.0 - ran / 1000)


def test_a_ceiling_lowered_while_a_run_waits_caps_the_timeout_its_start_recorded_by_default(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec: run-limits, "A ceiling lowered while a run waits" (design D7, D8): the recorded
    # timeout no layer set takes the new ceiling, as a default does at any start.
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    [started] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Started"]
    [pause] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Paused"]
    recorded, ran = started["limits"]["run_timeout"], pause["part"]["activeMs"]
    assert recorded["source"] in {"default", "caller"}
    ceiling = int(recorded["value"]) // 2
    assert ceiling * 1000 > ran
    made.env = {**made.env, "TROUPE_POLICY_MAX_RUN_TIMEOUT": f"{ceiling}s"}
    held: list[ResolvedLimits] = []
    remaining = parts.remaining

    def kept(limits: ResolvedLimits, active_ms: int) -> ResolvedLimits:
        held.append(remaining(limits, active_ms))
        return held[-1]

    monkeypatch.setattr(parts, "remaining", kept)
    made.now = DUE
    _resume(made, paused.performance_id)
    [limits] = held
    assert limits["run_timeout"].source == "policy"
    assert limits["run_timeout"].set_by == "TROUPE_POLICY_MAX_RUN_TIMEOUT"
    assert limits["run_timeout"].value == pytest.approx(ceiling - ran / 1000)


def test_a_ceiling_lowered_while_a_run_waits_refuses_its_resume_beyond_a_value_set(
    repo: Repo,
) -> None:
    # Spec: run-limits, "A ceiling lowered while a run waits" (design D7, D8): the environment
    # set the timeout its start recorded, and a ceiling now below it refuses the resume before
    # anything is recorded, saying how to carry it on.
    made = _paused_writer(repo)
    made.env = {**made.env, "TROUPE_SETTING_RUN_TIMEOUT": "2h"}
    paused = run_flow(made, "review")
    made.env = {**made.env, "TROUPE_POLICY_MAX_RUN_TIMEOUT": "1h"}
    made.now = DUE
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "policy.limit-exceeded"
    assert refused.value.details["setting"] == "TROUPE_SETTING_RUN_TIMEOUT"
    assert refused.value.details["value"] == "2h"
    assert refused.value.details["ceiling"] == "1h"
    assert "its start recorded it" in refused.value.problem
    assert "TROUPE_POLICY_MAX_RUN_TIMEOUT" in refused.value.fix
    assert "discard the performance" in refused.value.fix
    assert _topics(made, paused.run_id)[-1] == "Run.Paused"


def test_resume_refuses_a_run_whose_tree_is_gone(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    monkeypatch.setattr(GitAdapter, "has_tree", lambda self, tree: False)
    made.now = DUE
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "run.cannot-carry-on"
    assert refused.value.details == {"run": paused.run_id, "missing": ["baseline"]}
    assert f"troupe discard {paused.performance_id[:8]}" in refused.value.fix
    assert _topics(made, paused.run_id)[-1] == "Run.Paused"


def test_resume_refuses_a_run_whose_worktree_is_gone(repo: Repo) -> None:
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    shutil.rmtree(worktree_path(repo.path, paused.run_id))
    made.now = DUE
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "run.cannot-carry-on"
    assert refused.value.details["missing"] == ["worktree"]
    assert _topics(made, paused.run_id)[-1] == "Run.Paused"


def test_a_scratch_directory_gone_while_it_waited_is_made_again_with_a_notice(
    repo: Repo,
) -> None:
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    [pause] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Paused"]
    scratch = Path(pause["scratch"])
    assert scratch.is_dir()  # kept while it waits
    shutil.rmtree(scratch)
    made.now = DUE
    _resume(made, paused.performance_id)
    noticed = [
        state["notice"]
        for topic, state in events(made, paused.run_id)
        if topic == "Run.Noticed" and state["notice"]["code"] == "run.scratch-lost"
    ]
    assert [notice["details"] for notice in noticed] == [{"scratch": str(scratch)}]
    assert not scratch.exists()  # removed once the run ended


def test_a_branch_made_while_writer_waited_isn_t_among_its_shared_changes(repo: Repo) -> None:
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    repo.git("branch", "made-while-waiting")
    made.now = DUE
    _resume(made, paused.performance_id)
    [ended] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Ended"]
    assert "made-while-waiting" not in str(ended["changes"].get("shared"))


class _ClockedRecording(_Clocked, Recording):
    """A clocked harness whose ``on_running`` runs at the first part's first event: before the
    pause, never in a part carried on."""


@pytest.mark.parametrize("wait", ["10m", "0s"], ids=["resumed-later", "due-at-once"])
def test_a_branch_made_before_writer_paused_is_among_its_shared_changes(
    repo: Repo, wait: str
) -> None:
    """writer makes a branch before its pause and changes nothing shared after it: the end's
    shared changes cover the whole run, the earlier part's with the last's (review of 6dbc3042)."""
    made = _ClockedRecording(repo)
    made.on_running = lambda: repo.git("branch", "made-before-the-pause")
    actor(
        made,
        "writer",
        INIT,
        write("src/a.txt", "before\n"),
        {"tool": {"name": "wait", "input": {"for": wait}, "callId": "c7"}},
        write("src/b.txt", "after\n"),
        OK,
        tools=["wait"],
    )
    flow(made, "review", [{"actor": "writer"}])
    ran = run_flow(made, "review")
    if wait != "0s":
        assert ran.state == "waiting"
        made.now = DUE
        _resume(made, ran.performance_id)
    history = events(made, ran.run_id)
    added = {"refs": [{"name": "refs/heads/made-before-the-pause", "change": "added"}]}
    [paused] = [state for topic, state in history if topic == "Run.Paused"]
    assert paused["part"]["shared"] == added
    [ended] = [state for topic, state in history if topic == "Run.Ended"]
    assert ended["changes"]["shared"] == added


def test_discarding_writer_while_it_waits_removes_its_worktree_and_scratch_directory(
    repo: Repo,
) -> None:
    made = _paused_writer(repo)
    paused = run_flow(made, "review")
    [pause] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Paused"]
    scratch = Path(pause["scratch"])
    worktree = worktree_path(repo.path, paused.run_id)
    assert scratch.is_dir()
    assert worktree.is_dir()
    settle(made, discard, m.DiscardRequest.from_data({"run": paused.performance_id}))
    assert not worktree.exists()
    assert not scratch.exists()
    [ended] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Ended"]
    assert ended["outcome"] == {"outcome": "cancelled"}


VERDICT = {"verdict": {"type": "text", "required": False}}


def _set_verdict(value: str) -> dict[str, Any]:
    return {"tool": {"name": "Output", "input": {"name": "verdict", "value": value}}}


def _verdict_writer(repo: Repo, *steps: dict[str, Any]) -> _Clocked:
    made = _Clocked(repo)
    actor(made, "writer", INIT, *steps, OK, tools=["wait"], outputs=VERDICT)
    flow(made, "review", [{"actor": "writer"}])
    return made


def _ended_result(made: Harness, run: str) -> dict[str, Any]:
    [ended] = [state for topic, state in events(made, run) if topic == "Run.Ended"]
    assert ended["outcome"]["outcome"] == "succeeded"
    result: dict[str, Any] = ended["outcome"]["result"]
    return result


def test_outputs_set_before_a_pause_aren_t_kept(repo: Repo) -> None:
    made = _verdict_writer(repo, _set_verdict("pass"), WAIT)
    paused = run_flow(made, "review")
    [pause] = [state for topic, state in events(made, paused.run_id) if topic == "Run.Paused"]
    assert "outputs" not in pause["part"]["result"]
    made.now = DUE
    _resume(made, paused.performance_id)
    assert "outputs" not in _ended_result(made, paused.run_id)


def test_outputs_set_after_the_resume_are_kept(repo: Repo) -> None:
    made = _verdict_writer(repo, _set_verdict("pass"), WAIT, _set_verdict("fail"))
    paused = run_flow(made, "review")
    made.now = DUE
    _resume(made, paused.performance_id)
    assert _ended_result(made, paused.run_id)["outputs"] == {
        "verdict": {"type": "text", "value": "fail"}
    }


@pytest.mark.parametrize("wait", ["10m", "0s"], ids=["resumed-later", "due-at-once"])
@pytest.mark.parametrize("path", ["src/a.txt", "src/new.txt"], ids=["changed", "made"])
def test_an_expected_file_written_before_the_pause_counts_at_the_end(
    repo: Repo, wait: str, path: str
) -> None:
    """writer expects ``path``, writes it before its pause and not after: the check is judged
    against the run's start, which its pause records (a file that didn't exist then left out),
    not the last part's (review of 4d7cbb0d)."""
    made = _Clocked(repo)
    actor(
        made,
        "writer",
        INIT,
        write(path, "before\n"),
        {"tool": {"name": "wait", "input": {"for": wait}, "callId": "c7"}},
        write("src/b.txt", "after\n"),
        OK,
        tools=["wait"],
        effectCheck={"kind": "files", "paths": [path]},
    )
    flow(made, "review", [{"actor": "writer"}])
    there = repo.path.joinpath(*path.split("/"))
    at_start = {path: hashlib.sha256(there.read_bytes()).hexdigest()} if there.exists() else {}
    ran = run_flow(made, "review")
    if wait != "0s":
        assert ran.state == "waiting"
        made.now = DUE
        _resume(made, ran.performance_id)
    history = events(made, ran.run_id)
    [paused] = [state for topic, state in history if topic == "Run.Paused"]
    assert paused["expected"] == at_start
    [ended] = [state for topic, state in history if topic == "Run.Ended"]
    assert ended["outcome"]["outcome"] == "succeeded", ended["outcome"]


def test_a_change_outside_the_effects_before_the_pause_is_in_the_end_s_audit_and_fails_it(
    repo: Repo,
) -> None:
    """In the theatre, each part's audit starts from its own start: writer's a.txt, written
    before its pause and outside its effects, is still named at its end, merged from the
    paused part's audit, and fails the run (runner-resume D10; review of 4d7cbb0d)."""
    made = _Clocked(repo)
    actor(
        made,
        "writer",
        INIT,
        write("src/a.txt", "outside\n"),
        WAIT,
        write("src/b.txt", "allowed\n"),
        OK,
        tools=["wait"],
        workspace="theatre",
        effects={"write": ["src/b.txt"]},
    )
    paused = run_flow(made, "writer")
    assert paused.state == "waiting"
    made.now = DUE
    _resume(made, paused.performance_id)
    history = events(made, paused.run_id)
    [pause] = [state for topic, state in history if topic == "Run.Paused"]
    assert [change["path"] for change in pause["part"]["audit"]["outside"]] == ["src/a.txt"]
    [ended] = [state for topic, state in history if topic == "Run.Ended"]
    outcome = ended["outcome"]
    assert [change["path"] for change in outcome["audit"]["outside"]] == ["src/a.txt"]
    # The last part's own audit found nothing, but the run as a whole wrote outside its effects:
    # it fails as a run in one part would.
    assert outcome["outcome"] == "failed"
    assert outcome["error"]["code"] == "effects.outside-declared"
    assert [change["path"] for change in outcome["error"]["details"]["changes"]] == ["src/a.txt"]


@pytest.mark.parametrize("then", [[], [{"actor": "reviewer"}]], ids=["last-step", "a-step-after"])
def test_rehearsing_a_resume_of_writer_names_the_step_it_carries_on_and_records_nothing(
    repo: Repo, then: list[dict[str, Any]]
) -> None:
    made = _paused_writer(repo, then=then)
    paused = run_flow(made, "review")
    made.now = DUE
    result = _resume(made, paused.performance_id, rehearse=True)
    assert result.rehearsed
    rehearsal = result.carried_on.rehearsal
    assert rehearsal is not None
    assert [step.actor for step in rehearsal.steps or []] == ["writer"] + [
        step["actor"] for step in then
    ]
    assert _topics(made, paused.run_id)[-1] == "Run.Paused"


def _failing_tool_call(store: Any) -> Any:  # noqa: ANN401
    """A store whose write of the agent's tool_call event fails, as a full disk would."""
    original = store.record_with_lineages

    def record(events: Any, lineage: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        for each in events:
            if type(each).__qualname__ == "Run.Reported" and each.event["type"] == "tool_call":
                raise TroupeError(
                    "artifact.write-failed", problem="No space left on device.", fix="Free some."
                )
        return original(events, lineage, **kwargs)

    store.record_with_lineages = record
    return store


def test_a_pause_whose_events_failed_to_record_says_it_has_no_end_and_keeps_no_scratch(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The agent's call isn't recorded, so neither is its pause, and Run.Ended can't hold a
    paused outcome: the error says the run has no end and how to settle it, and the scratch
    directory the paused part kept is removed (review of 4d7cbb0d)."""
    scratch_root = tmp_path / "scratch"
    scratch_root.mkdir()
    monkeypatch.setattr(defaults, "RUN_SCRATCH_ROOT", str(scratch_root))
    made = _Clocked(repo, store_wrapper=_failing_tool_call)
    actor(made, "writer", INIT, write("src/a.txt", "before\n"), WAIT, OK, tools=["wait"])
    flow(made, "review", [{"actor": "writer"}])
    with pytest.raises(TroupeError) as caught:
        run_flow(made, "review")
    error = caught.value
    assert error.code == "run.recording-failed"
    assert "neither the pause nor an end was recorded" in error.problem
    assert "Its end was recorded" not in error.problem
    run_id = error.details["run"]
    history = events(made, run_id)
    assert not [topic for topic, _ in history if topic in ("Run.Paused", "Run.Ended")]
    # A one-step flow's run is settled by itself: the decider's hint names it, once (#591;
    # flow-steps-map design D12).
    short = run_id[:8]
    assert f"Run {short} stopped: troupe discard {short} removes anything it left." in error.fix
    assert error.fix.count("troupe discard") == 1
    assert list(scratch_root.iterdir()) == []
