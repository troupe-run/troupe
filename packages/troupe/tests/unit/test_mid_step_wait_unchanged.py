"""wait and wait-until mid-step as they were before mid-step-ask (mid-step-ask design, "What must
stay the same", item 4): run start's pausing JSON for each, what the SDK tells a model about them,
and the error a malformed call gets. ``mid_step_wait_golden.json`` was captured on main at
0347da25; never regenerate it to follow a change."""

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from troupe.core import tools as core_tools
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import EventNumbering
from troupe_plugin_sdk.tools import Tools, ToolStep

GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).resolve().parents[1] / "mid_step_wait_golden.json").read_text(encoding="utf-8")
)
RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"


def _tools(root: Path) -> tuple[p.Pausing, Tools]:
    pausing = p.Pausing(
        tools=[core_tools.pausing_tool("wait"), core_tools.pausing_tool("wait-until")],
        conversation="/s/c.json",
    )
    clock = datetime(2026, 12, 7, 3, 32, tzinfo=UTC)
    return pausing, Tools(root, pausing=pausing, clock=lambda: clock)


def _ignore(event: object) -> None:
    raise AssertionError(f"an unexpected context event: {event}")


def test_run_starts_pausing_json_for_wait_and_wait_until_is_as_it_was() -> None:
    pausing, _ = _tools(Path(tempfile.gettempdir()))
    assert [tool.to_data() for tool in pausing.tools] == GOLDEN["pausing"]


def test_what_a_model_is_told_of_wait_and_wait_until_is_as_it_was(tmp_path: Path) -> None:
    _, tools = _tools(tmp_path)
    told = [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in tools.offered()
        if tools.pauses(t.name)
    ]
    assert told == GOLDEN["definitions"]


def test_a_malformed_wait_or_wait_until_gets_the_error_it_got(tmp_path: Path) -> None:
    _, tools = _tools(tmp_path)
    for name, arguments, error in GOLDEN["errors"]:
        numbering = EventNumbering(RUN, 65536, next_seq=1, send_context=_ignore)
        step = tools.call("c1", name, arguments, numbering)
        assert isinstance(step, ToolStep), (name, arguments)  # an error result, not a pause
        assert step.output == error, (name, arguments)
