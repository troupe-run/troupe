"""A run that pauses mid-step and is carried on: what it starts from, where its runner keeps its
conversation, run/start's ``pausing`` and ``resume``, and the check on a paused result
(runner-resume design D4, D7, D10). The run host uses them; they hold no process state."""

import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from troupe.core import defaults, tools
from troupe_plugin_sdk import runner as p

CONVERSATION_FILE = "conversation.json"
"""Where in its state directory a runner writes its conversation when it pauses."""
RESUMED_FILE = "resumed.json"
"""Where in its state directory a carried-on run's runner reads the conversation it wrote before:
a file apart from the one it writes, so one it didn't write again can't pass for a new one."""


@dataclass(frozen=True)
class Resumption:
    """What a run carried on after a pause starts from: the conversation its runner wrote, as
    stored, the call it paused on, that call's result, and the seq its events carry on from
    (runner-resume design D4, D10)."""

    conversation: bytes = field(repr=False)
    call: p.ResumedCall
    result: p.CallResult
    seq: int


def make_state(root: Path | None = None) -> Path:
    """A new, empty state directory for one run offered pausing tools: where its runner writes
    its conversation, beside the scratch directories and outside the workspace (runner-resume
    design D7). 0700 on POSIX."""
    base = root if root is not None else defaults.run_scratch_root()
    return Path(tempfile.mkdtemp(prefix=defaults.RUN_STATE_PREFIX, dir=base))


def offers_ask(pausing: Sequence[p.PausingTool]) -> bool:
    """Whether ``ask`` is among the pausing tools a run is offered (mid-step-ask design D4)."""
    return any(tool.name == p.ASK for tool in pausing)


def start_fields(
    state: Path | None, pausing: Sequence[p.PausingTool], resume: Resumption | None
) -> tuple[p.Pausing | None, p.Resume | None]:
    """run/start's ``pausing`` and ``resume`` for a run whose state directory is ``state``: each
    None when the run offers no pausing tool, or isn't carried on."""
    if state is None:
        return None, None
    offered = (
        p.Pausing(tools=list(pausing), conversation=str(state / CONVERSATION_FILE))
        if pausing
        else None
    )
    carried = (
        None
        if resume is None
        else p.Resume(
            conversation=str(state / RESUMED_FILE),
            call=resume.call,
            result=resume.result,
            seq=resume.seq,
        )
    )
    return offered, carried


def pause_problem(
    pause: p.PauseCall, pausing: Sequence[p.PausingTool], calls: Mapping[str, str]
) -> str | None:
    """What's wrong with a paused result, or None: it names a call to a pausing tool run/start
    offered, made in this process (``calls``: each tool_call's id and its tool), with input that
    tool takes mid-step."""
    offered = [tool.name for tool in pausing]
    if not offered:
        return "it sent a paused result, though run/start offered it no pausing tool"
    if pause.tool not in offered:
        return (
            f"a paused result named {pause.tool!r}, which run/start's pausing didn't offer "
            f"({', '.join(offered)})"
        )
    called = calls.get(pause.call_id)
    if called is None:
        return (
            f"a paused result named call {pause.call_id!r}, which no tool_call of this process did"
        )
    if called != pause.tool:
        return (
            f"a paused result named call {pause.call_id!r} as {pause.tool!r}, but its tool_call "
            f"named {called!r}"
        )
    tool = next(tool for tool in pausing if tool.name == pause.tool)
    try:
        # An ask's to is checked against the roles run start offered (questions-to-roles D4).
        tools.mid_step_inputs(
            pause.tool, pause.input, roles=tool.roles() if tool.name == p.ASK else None
        )
    except ValueError as error:
        # A runner pauses only on a call it checked (runner-resume design D4).
        return f"a paused result's input for {pause.tool} isn't one it takes: {error}"
    return None
