r"""The Claude Code runner against real Claude Code: opt-in, never in CI (spec: claude-code-runner,
"A live test runs real Claude Code only when asked"; design D12).

Run it with ``TROUPE_LIVE_CLAUDE_CODE=1`` and Claude Code installed. It uses
CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY when either is set, and otherwise the person's
existing login. It costs at most BUDGET_USD, on a pinned model, and prints which credential it
used and whether CLAUDE.md loaded with no setting sources. Its second test pauses a run on wait and
carries it on, each part on the same model and budget cap. The owner runs it, not an agent
session:

    TROUPE_LIVE_CLAUDE_CODE=1 \
        uv run pytest packages/troupe/tests/integration/test_claude_code_live.py -s
"""

import asyncio
import json
import os
import uuid
from pathlib import Path

import pytest

from troupe.core.artifacts import MemoryArtifactStore
from troupe.core.interim import runner_command, runner_environment
from troupe.core.runners.effects import ExpectedFiles, NoAudit, NoEffectExpected
from troupe.core.runners.host import RunnerCommand, RunRequest, run_actor
from troupe.core.runners.limits import RunLimits
from troupe.core.runners.outcome import RunOutcome
from troupe.core.runners.pausing import Resumption
from troupe_plugin_sdk import runner as p

OPT_IN = "TROUPE_LIVE_CLAUDE_CODE"
MODEL = "claude-haiku-5-5"
BUDGET_USD = 0.10
DIRECTION = (
    "Use the Write tool to create out/hello.txt containing exactly: hi\n"
    "Then use the Read tool to read it back, and reply with one word: done."
)
MARKER = "PINEAPPLE"
"""What the workspace's CLAUDE.md asks Claude Code to end each reply with, so a reply that ends
with it shows the file loaded."""

pytestmark = pytest.mark.skipif(
    os.environ.get(OPT_IN) != "1",
    reason=f"opt-in: set {OPT_IN}=1 to run real Claude Code (it uses CLAUDE_CODE_OAUTH_TOKEN, "
    "ANTHROPIC_API_KEY or your existing login, and costs up to USD 0.10)",
)


def _credential(env: dict[str, str]) -> str:
    for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"):
        if env.get(name):
            return name
    return "the existing login"


def test_a_live_run_writes_and_reads_back_a_file_its_effects_declare_with_only_read_allowed(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "CLAUDE.md").write_text(
        f"End every reply with the word {MARKER}.\n", encoding="utf-8"
    )
    env = runner_environment("claude-code", os.environ)
    events: list[p.RunEvent] = []

    async def keep(event: p.RunEvent) -> None:
        events.append(event)

    outcome = asyncio.run(
        run_actor(
            RunnerCommand(list(runner_command("claude-code")), cwd=workspace, env=env),
            RunRequest(
                str(uuid.uuid4()),
                DIRECTION,
                workspace,
                {"model": MODEL, "maxBudgetUsd": BUDGET_USD, "allowedTools": ["Read"]},
                effects=p.EffectsDeclaration(write=["out/**"], delete=[], move=[]),
            ),
            store=MemoryArtifactStore(),
            effect=ExpectedFiles([workspace / "out" / "hello.txt"]),
            audit=NoAudit(),
            limits=RunLimits(run_timeout=300.0),
            on_event=keep,
        )
    )
    results = [e for e in events if isinstance(e, p.ResultEvent)]
    inits = [e for e in events if isinstance(e, p.InitEvent)]
    print(f"\ncredential: {_credential(env)}")
    if inits and inits[0].engine is not None:
        print(f"Claude Code: {inits[0].engine.version}")
    print(f"outcome: {outcome.outcome} {outcome.error.code if outcome.error else ''}")
    if results:
        loaded = results[0].message.rstrip(". \n").endswith(MARKER)
        print(f"CLAUDE.md loaded with no setting sources: {'yes' if loaded else 'no'}")
    assert outcome.outcome == "succeeded", outcome.error
    assert (workspace / "out" / "hello.txt").read_text(encoding="utf-8").strip() == "hi"
    assert any(isinstance(e, p.ToolCallEvent) and e.tool == "Write" for e in events)
    assert inits[0].effects == "translated"
    [result] = results
    assert result.cost_usd is not None
    assert result.cost_usd <= BUDGET_USD


WAIT = p.PausingTool.from_data(
    {
        "name": "wait",
        "description": "Wait for a length of time, then carry on.",
        "inputs": {
            "for": {
                "description": "How long to wait, such as 90s or 10m.",
                "required": True,
                "value": {"type": "duration"},
            }
        },
    }
)
PAUSING_DIRECTION = (
    "Call troupe's wait tool (mcp__troupe__wait; find it with ToolSearch if you need to) with "
    'for set to "1s". When it returns, reply with one word: done.'
)
WAITED = '{"for":{"type":"duration","value":"1s"},"early":{"type":"yes-no","value":"no"}}'
"""The result troupe gives the paused wait call: its outputs, as compact JSON."""


def test_a_live_run_pauses_on_wait_and_is_carried_on_to_an_ok_end(tmp_path: Path) -> None:
    """Spec: claude-code-pausing, "The live test pauses and carries on" (claude-code-resume)."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    env = runner_environment("claude-code", os.environ)
    store = MemoryArtifactStore()
    options = {"model": MODEL, "maxBudgetUsd": BUDGET_USD}

    def part(request: RunRequest) -> tuple[RunOutcome, list[p.RunEvent]]:
        events: list[p.RunEvent] = []

        async def keep(event: p.RunEvent) -> None:
            events.append(event)

        outcome = asyncio.run(
            run_actor(
                RunnerCommand(list(runner_command("claude-code")), cwd=workspace, env=env),
                request,
                store=store,
                effect=NoEffectExpected(),
                audit=NoAudit(),
                limits=RunLimits(run_timeout=300.0),
                on_event=keep,
            )
        )
        return outcome, events

    run_id = str(uuid.uuid4())
    first, first_events = part(
        RunRequest(run_id, PAUSING_DIRECTION, workspace, options, pausing=(WAIT,))
    )
    print(f"\ncredential: {_credential(env)}")
    print(f"first part: {first.outcome} {first.error.code if first.error else ''}")
    assert first.outcome == "paused", first.error
    assert first.result is not None
    assert first.result.pause is not None
    assert first.result.pause.tool == "wait"
    assert first.conversation is not None
    assert first.scratch is not None
    kept = json.loads(store.read(first.conversation))["data"]
    print(f"Claude Code: {kept['claudeCodeVersion']}, paused on {first.result.pause.input}")
    config = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    assert list(config.glob(f"projects/*/{kept['sessionId']}.jsonl")) == []

    second, second_events = part(
        RunRequest(
            run_id,
            PAUSING_DIRECTION,
            workspace,
            options,
            scratch=Path(first.scratch),
            pausing=(WAIT,),
            resume=Resumption(
                conversation=store.read(first.conversation),
                call=p.ResumedCall(call_id=first.result.pause.call_id, tool="wait"),
                result=p.CallResult(content=WAITED, is_error=False),
                seq=first_events[-1].seq + 1,
            ),
        )
    )
    print(f"resumed part: {second.outcome} {second.error.code if second.error else ''}")
    assert second.outcome == "succeeded", second.error
    assert [type(e) for e in second_events[:2]] == [p.InitEvent, p.ToolResultEvent]
    for outcome in (first, second):
        assert outcome.result is not None
        assert outcome.result.cost_usd is not None
        assert outcome.result.cost_usd <= BUDGET_USD
        print(f"part cost: USD {outcome.result.cost_usd}")
    assert list(config.glob(f"projects/*/{kept['sessionId']}*")) == []
