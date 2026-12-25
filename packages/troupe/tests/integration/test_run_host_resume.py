"""The run host's side of pausing mid-step: offering pausing tools, the paused result and its
checks, the conversation it stores, and a run carried on (spec: runner-protocol, actor-runners,
pauses; runner-resume design D4, D7, D9). Driven through the scripted runner, which accepts
resume."""

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from core_allowance import WITHIN
from run_host_shared import Ran, _code, _run
from troupe.core.artifacts import MemoryArtifactStore
from troupe.core.runners import host as host_module
from troupe.core.runners.effects import NoEffectExpected
from troupe.core.runners.host import RunnerCommand, RunRequest
from troupe.core.runners.limits import RunLimits
from troupe.core.runners.outcome import Ending, Outcome
from troupe.core.runners.pausing import Resumption
from troupe_plugin_sdk import runner as p

WAIT = p.PausingTool.from_data(
    {
        "name": "wait",
        "description": "Wait for a length of time, then carry on.",
        "inputs": {
            "for": {
                "description": "How long to wait.",
                "required": True,
                "value": {"type": "duration"},
            }
        },
    }
)
INIT = {"type": "init", "runner": {"name": "scripted", "version": "0.0.1"}, "tools": ["wait"]}
OK = {"type": "result", "status": "ok", "message": "done"}
WAIT_CALL: dict[str, Any] = {"name": "wait", "input": {"for": "15m"}, "callId": "c7"}
WAIT_STEP: dict[str, Any] = {"tool": WAIT_CALL}
TESTER = [
    {"event": INIT},
    WAIT_STEP,
    {"writeFile": {"path": "a.txt", "content": "after"}},
    {"event": OK},
]
CONTENT = json.dumps(
    {
        "for": {"type": "duration", "value": "15m"},
        "early": {"type": "yes-no", "value": "no"},
    },
    separators=(",", ":"),
)


def _root(tmp_path: Path) -> Path:
    """Where a test's scratch and state directories are made: beside its workspace, never in it."""
    root = tmp_path.parent / f"{tmp_path.name}-temporary"
    root.mkdir(exist_ok=True)
    return root


def _paused(tmp_path: Path, steps: list[dict[str, Any]] | None = None) -> tuple[Ran, Path]:
    """Run tester up to its wait, with its scratch directory made under ``tmp_path``."""
    root = _root(tmp_path)
    ran = _run(tmp_path, {"steps": steps or TESTER}, pausing=(WAIT,), scratch_root=root)
    return ran, root


def _resumption(ran: Ran, seq: int, content: str = CONTENT) -> Resumption:
    assert ran.outcome.conversation is not None
    return Resumption(
        conversation=ran.store.read(ran.outcome.conversation),
        call=p.ResumedCall(call_id="c7", tool="wait"),
        result=p.CallResult(content=content, is_error=False),
        seq=seq,
    )


# Requirement: A run offered pausing tools can pause, and is carried on as the same run


def test_a_runner_pausing_on_wait_ends_its_part_paused_with_its_conversation_stored(
    tmp_path: Path,
) -> None:
    ran, root = _paused(tmp_path)
    outcome = ran.outcome
    assert (outcome.outcome, outcome.error) == (Outcome.PAUSED, None)
    assert outcome.ending is Ending.EXITED
    assert outcome.exit_code == 0
    assert ran.types == ["init", "tool_call", "result"]
    assert outcome.result is not None
    assert outcome.result.status == "paused"
    assert outcome.result.pause == p.PauseCall(call_id="c7", tool="wait", input={"for": "15m"})
    assert outcome.conversation is not None
    assert json.loads(ran.store.read(outcome.conversation)) == {
        "runner": "scripted",
        "format": 1,
        "data": {"next": 2},
    }
    assert outcome.active_ms is not None
    assert outcome.active_ms >= 0
    assert not (tmp_path / "a.txt").exists()
    start = next(m for m in ran.sent if m.get("method") == "run/start")["params"]
    assert start["pausing"]["tools"] == [WAIT.to_data()]
    conversation = Path(start["pausing"]["conversation"])
    assert conversation.name == "conversation.json"
    assert conversation.parent.parent == root
    assert conversation.parent.name.startswith("troupe-state-")
    assert not conversation.parent.exists()  # the state directory is always removed
    assert outcome.scratch is not None
    assert Path(outcome.scratch).is_dir()  # the scratch directory is kept for the next part
    assert outcome.scratch == start["scratch"]


def test_a_paused_run_is_carried_on_from_its_conversation_with_the_calls_result(
    tmp_path: Path,
) -> None:
    ran, root = _paused(tmp_path)
    assert ran.outcome.scratch is not None
    scratch = Path(ran.outcome.scratch)
    resumed = _run(
        tmp_path,
        {"steps": TESTER},
        pausing=(WAIT,),
        resume=_resumption(ran, seq=3),
        scratch=scratch,
        scratch_root=root,
        run_id=ran.outcome.run_id,
    )
    assert (resumed.outcome.outcome, resumed.outcome.error) == (Outcome.SUCCEEDED, None)
    assert resumed.types == ["init", "tool_result", "result"]
    assert [event.seq for event in resumed.events] == [3, 4, 5]
    result = resumed.events[1]
    assert isinstance(result, p.ToolResultEvent)
    assert (result.call_id, result.is_error, result.output_summary) == ("c7", False, CONTENT)
    assert (tmp_path / "a.txt").read_text() == "after"
    start = next(m for m in resumed.sent if m.get("method") == "run/start")["params"]
    assert start["resume"]["call"] == {"callId": "c7", "tool": "wait"}
    assert start["resume"]["seq"] == 3
    assert Path(start["resume"]["conversation"]).name == "resumed.json"
    assert start["scratch"] == str(scratch)
    assert scratch.is_dir()  # the caller's scratch directory is the caller's to remove
    assert [path.name for path in root.iterdir()] == [scratch.name]  # no state directory left


def test_a_carried_on_run_that_sends_a_second_init_is_a_violation(tmp_path: Path) -> None:
    """Its init is at the seq resume names, and comes once: another, at the seq after it, breaks
    the contract (runner-resume design D4; review of 0f59566d)."""
    steps = [{"event": INIT}, WAIT_STEP, {"event": INIT}, {"hang": True}]
    ran, root = _paused(tmp_path, steps)
    assert ran.outcome.scratch is not None
    resumed = _run(
        tmp_path,
        {"onCancel": "ignore", "steps": steps},
        pausing=(WAIT,),
        resume=_resumption(ran, seq=3),
        scratch=Path(ran.outcome.scratch),
        scratch_root=root,
        run_id=ran.outcome.run_id,
    )
    assert (resumed.outcome.outcome, _code(resumed)) == (Outcome.CRASHED, "runner.protocol")
    assert resumed.outcome.error is not None
    assert "an init at seq 5: a run's init comes once, first, at seq 3" in (
        resumed.outcome.error.problem
    )


def test_a_run_carried_on_can_pause_again(tmp_path: Path) -> None:
    steps: list[dict[str, Any]] = [
        {"event": INIT},
        WAIT_STEP,
        {**WAIT_STEP, "tool": {**WAIT_CALL, "callId": "c9"}},
        {"event": OK},
    ]
    ran, root = _paused(tmp_path, steps)
    assert ran.outcome.scratch is not None
    again = _run(
        tmp_path,
        {"steps": steps},
        pausing=(WAIT,),
        resume=_resumption(ran, seq=3),
        scratch=Path(ran.outcome.scratch),
        scratch_root=root,
        run_id=ran.outcome.run_id,
    )
    assert again.outcome.outcome is Outcome.PAUSED
    assert again.types == ["init", "tool_result", "tool_call", "result"]
    assert again.outcome.result is not None
    assert again.outcome.result.pause == p.PauseCall(
        call_id="c9", tool="wait", input={"for": "15m"}
    )
    assert again.outcome.conversation is not None
    assert json.loads(again.store.read(again.outcome.conversation))["data"] == {"next": 3}


def test_a_resumed_check_the_result_doesnt_hold_fails_the_run_naming_the_output(
    tmp_path: Path,
) -> None:
    steps: list[dict[str, Any]] = [
        {"event": INIT},
        {"tool": {**WAIT_CALL, "resumed": {"early": "yes"}}},
        {"event": OK},
    ]
    ran, root = _paused(tmp_path, steps)
    assert ran.outcome.scratch is not None
    resumed = _run(
        tmp_path,
        {"steps": steps},
        pausing=(WAIT,),
        resume=_resumption(ran, seq=3),
        scratch=Path(ran.outcome.scratch),
        scratch_root=root,
        run_id=ran.outcome.run_id,
    )
    assert (resumed.outcome.outcome, _code(resumed)) == (Outcome.FAILED, "run.error-result")
    assert resumed.outcome.error is not None
    # The first tool step, as the pause numbers it, though it's the script's second step.
    assert "tool step 1:" in resumed.outcome.error.problem
    assert "early 'no'" in resumed.outcome.error.problem


def test_a_resumed_part_has_the_time_its_caller_gives_it(tmp_path: Path) -> None:
    ran, root = _paused(tmp_path, [{"event": INIT}, WAIT_STEP, {"hang": True}])
    assert ran.outcome.scratch is not None
    resumed = _run(
        tmp_path,
        {"steps": [{"event": INIT}, WAIT_STEP, {"hang": True}]},
        pausing=(WAIT,),
        resume=_resumption(ran, seq=3),
        scratch=Path(ran.outcome.scratch),
        scratch_root=root,
        run_id=ran.outcome.run_id,
        limits=RunLimits(run_timeout=0.5, cancel_grace=WITHIN, start_timeout=WITHIN),
    )
    assert (resumed.outcome.outcome, _code(resumed)) == (Outcome.TIMED_OUT, "run.timeout")
    assert resumed.types == ["init", "tool_result"]


# Requirement: Only a runner that accepted resume is offered pausing tools


def test_a_runner_that_doesnt_accept_resume_isnt_started_with_pausing_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(host_module, "OFFERED_CAPABILITIES", (p.TRANSCRIPT_KINDS_CAPABILITY,))
    root = _root(tmp_path)
    ran = _run(tmp_path, {"steps": TESTER}, pausing=(WAIT,), scratch_root=root)
    assert (ran.outcome.outcome, _code(ran)) == (Outcome.COULD_NOT_START, "runner.cannot-resume")
    assert ran.outcome.error is not None
    assert "'scripted' doesn't accept resume" in ran.outcome.error.problem
    assert "wait" in ran.outcome.error.problem
    assert ran.outcome.error.details == {"runner": "scripted"}
    assert "run/start" not in [m.get("method") for m in ran.sent]
    assert list(root.iterdir()) == []


def test_a_run_offered_no_pausing_tool_sends_no_pausing(tmp_path: Path) -> None:
    ran = _run(tmp_path, {"steps": [{"event": INIT}, {"event": OK}]})
    start = next(m for m in ran.sent if m.get("method") == "run/start")["params"]
    assert "pausing" not in start
    assert "resume" not in start
    initialize = next(m for m in ran.sent if m.get("method") == "initialize")["params"]
    assert p.RESUME_CAPABILITY in initialize["capabilities"]


# Requirement: Protocol violations end the run (a paused result)

PAUSE: dict[str, Any] = {"callId": "c7", "tool": "wait", "input": {"for": "15m"}}
PAUSED: dict[str, Any] = {
    "type": "result",
    "status": "paused",
    "message": "paused on wait",
    "pause": PAUSE,
}
CALL = {"type": "tool_call", "callId": "c7", "tool": "wait", "inputSummary": "{}"}


@pytest.mark.parametrize(
    ("steps", "pausing", "expected"),
    [
        ([{"event": INIT}, {"event": CALL}, {"event": PAUSED}], (), "offered it no pausing tool"),
        (
            [
                {"event": INIT},
                {"event": {**CALL, "tool": "later"}},
                {"event": {**PAUSED, "pause": {**PAUSE, "tool": "later"}}},
            ],
            (WAIT,),
            "'later', which run/start's pausing didn't offer (wait)",
        ),
        (
            [{"event": INIT}, {"event": PAUSED}],
            (WAIT,),
            "call 'c7', which no tool_call of this process did",
        ),
        (
            [{"event": INIT}, {"event": {**CALL, "tool": "Read"}}, {"event": PAUSED}],
            (WAIT,),
            "its tool_call named 'Read'",
        ),
        (
            [{"event": INIT}, {"event": CALL}, {"event": PAUSED}],
            (WAIT,),
            "without writing its conversation",
        ),
    ],
    ids=[
        "not offered",
        "a tool not offered",
        "a call never made",
        "a call to another tool",
        "no conversation",
    ],
)
def test_each_broken_pause_crashes_the_run_naming_it(
    tmp_path: Path,
    steps: list[dict[str, Any]],
    pausing: tuple[p.PausingTool, ...],
    expected: str,
) -> None:
    root = _root(tmp_path)
    ran = _run(tmp_path, {"onCancel": "ignore", "steps": steps}, pausing=pausing, scratch_root=root)
    assert (ran.outcome.outcome, _code(ran)) == (Outcome.CRASHED, "runner.protocol")
    assert ran.outcome.error is not None
    assert expected in ran.outcome.error.problem
    assert ran.outcome.conversation is None
    assert ran.outcome.scratch is None
    assert list(root.iterdir()) == []


# Requirement: The conversation is kept as the transcript is: masked


def test_the_stored_conversation_is_masked_for_the_runs_credential(tmp_path: Path) -> None:
    secret = "sk-very-secret-credential-123"  # noqa: S105 - a test credential
    request = RunRequest(str(uuid.uuid4()), "test", tmp_path, credential=secret, pausing=(WAIT,))
    run = host_module._Run(
        RunnerCommand(["unused"], cwd=tmp_path),
        request,
        MemoryArtifactStore(),
        NoEffectExpected(),
        RunLimits(),
        None,
        None,
        None,
        None,
    )
    run.state = tmp_path
    run.result = p.ResultEvent(
        run_id=request.run_id,
        seq=2,
        status="paused",
        message="paused",
        pause=p.PauseCall(call_id="c7", tool="wait", input={"for": "15m"}),
    )
    written = {"runner": "ollama", "format": 1, "data": {"messages": [f"the key is {secret}"]}}
    (tmp_path / "conversation.json").write_text(json.dumps(written), encoding="utf-8")
    store = MemoryArtifactStore()
    ref = host_module._stored_conversation(run, store, None)
    assert ref is not None
    stored = store.read(ref)
    assert secret.encode() not in stored
    assert json.loads(stored)["data"]["messages"] == ["the key is [credential]"]
