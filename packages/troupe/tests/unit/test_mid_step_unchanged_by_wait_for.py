"""Mid-step tools as they were before wait-for (wait-for design, "What must stay the same", item 2):
ask's pausing JSON and what a model is told of it, the error a malformed ask gets, and what an
already-due mid-step wait records and carries on with. wait's and wait-until's pausing JSON and
errors are held by test_mid_step_wait_unchanged.py. ``fixtures/mid-step-unchanged.json`` was
captured on main at 13625393 by ``captured()`` below; never regenerate it to follow a change. Only
ask's to and its description changed since, by hand, when questions went to any declared role
(questions-to-roles design D3): ask lists the roles, here director alone; and the role's
description when gates went (remove-gates design D1): troupe is no longer an approver."""

import json
import tempfile
import zoneinfo
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from instants import in_utc
from troupe.core import roles
from troupe.core import tools as core_tools
from troupe.core.runners.limit_layers import as_resolved
from troupe.core.runners.outcome import Ending, Outcome, RunOutcome
from troupe.core.runs import parts
from troupe.core.tools import running
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import EventNumbering
from troupe_plugin_sdk.tools import Tools, ToolStep

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mid-step-unchanged.json"
RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"
CLOCK = datetime(2026, 12, 7, 3, 32, tzinfo=UTC)
SYDNEY = zoneinfo.ZoneInfo("Australia/Sydney")
MALFORMED_ASKS: list[dict[str, Any]] = [
    {"headline": "Ship it?", "answer": {"type": "yes-no"}},
    {"headline": "Ship it?", "answer": {"type": "yes-no"}, "recommendation": {"answer": "maybe"}},
    {"answer": {"type": "yes-no"}, "recommendation": {"answer": "yes", "rationale": "green"}},
    {
        "headline": "Ship it?",
        "answer": {"type": "yes-no"},
        "recommendation": {"answer": "yes", "rationale": "green"},
        "timeout": "1h",
    },
    {
        "headline": "Ship it?",
        "answer": {"type": "boolean"},
        "recommendation": {"answer": "yes", "rationale": "green"},
    },
]


def _ignore(event: object) -> None:
    raise AssertionError(f"an unexpected context event: {event}")


def _ask_tools(root: Path) -> tuple[p.Pausing, Tools]:
    ask = core_tools.pausing_tool("ask", tuple(roles.declared({}).values()))
    pausing = p.Pausing(tools=[ask], conversation="/s/c.json")
    return pausing, Tools(root, zone="Australia/Sydney", pausing=pausing, clock=lambda: CLOCK)


def _already_due() -> dict[str, Any]:
    """An already-due mid-step wait (``0s``): its cue, the input it records, whether it's due,
    and the call result the next part starts from."""
    result = p.ResultEvent.from_data(
        {
            "type": "result",
            "runId": RUN,
            "seq": 4,
            "status": "paused",
            "message": "paused on wait",
            "pause": {"callId": "c7", "tool": "wait", "input": {"for": "0s"}},
        }
    )
    outcome = RunOutcome(
        run_id=RUN,
        outcome=Outcome.PAUSED,
        error=None,
        result=result,
        exit_code=0,
        ending=Ending.EXITED,
        transcript=None,
        transcript_format=None,
        stderr="sha256:" + "1" * 64,
        limits=as_resolved(None),
        conversation="sha256:" + "c" * 64,
        scratch="/scratch/troupe-test",
        active_ms=120,
    )
    context = running.ToolContext(CLOCK, lambda: SYDNEY, None, RUN)
    paused = parts.mid_step_pause(outcome, context, worktree=None, shared=None)
    assert isinstance(paused, parts.MidStepPause)
    resumed = parts.resumption(paused, outcome, b"conversation")
    return {
        "cue": paused.cue,
        "call": paused.mid_step["call"],
        "due": paused.due,
        "result": resumed.result.to_data(),
        "call_resumed": resumed.call.to_data(),
        "seq": resumed.seq,
    }


def captured() -> dict[str, Any]:
    root = Path(tempfile.mkdtemp())
    pausing, tools = _ask_tools(root)
    errors = []
    for arguments in MALFORMED_ASKS:
        numbering = EventNumbering(RUN, 65536, next_seq=1, send_context=_ignore)
        step = tools.call("c1", "ask", arguments, numbering)
        assert isinstance(step, ToolStep), arguments  # an error result, not a pause
        errors.append([arguments, step.output])
    told = [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in tools.offered()
        if tools.pauses(t.name)
    ]
    held: dict[str, Any] = in_utc(
        {
            "pausing": [tool.to_data() for tool in pausing.tools],
            "definitions": told,
            "errors": errors,
            "alreadyDue": _already_due(),
        }
    )
    return held


def test_ask_mid_step_and_an_already_due_wait_are_as_they_were() -> None:
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert json.loads(json.dumps(captured())) == expected
