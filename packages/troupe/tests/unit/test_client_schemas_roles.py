"""A role's step in the client protocol's schemas: its start names its agent and the role, and the
exit it took names them together (spec: client-protocol; agent-roles design D5)."""

from typing import Any

import pytest

from client_schemas import is_valid

RUN_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"

ROLE_STARTED: dict[str, Any] = {
    "kind": "started",
    "runId": RUN_ID,
    "performanceId": RUN_ID,
    "step": "review",
    "seq": 2,
    "visit": 1,
    "steps": 2,
    "actor": "claude-editor",
    "role": "editor",
}
"""A role's step starting: its agent and the role it holds (agent-roles design D5)."""


def test_a_role_steps_start_names_its_agent_and_role() -> None:
    assert is_valid(ROLE_STARTED, "perform-update.schema.json")


def test_a_tool_steps_start_names_no_role() -> None:
    started = {k: v for k, v in ROLE_STARTED.items() if k not in {"actor", "role"}}
    assert not is_valid({**started, "tool": "wait", "role": "editor"}, "perform-update.schema.json")


@pytest.mark.parametrize(
    ("taken", "valid"),
    [
        pytest.param(
            {"exit": "approve", "reason": "reads well", "by": "claude-editor", "role": "editor"},
            True,
            id="its agent took it, as the role",
        ),
        pytest.param({"exit": "timeout"}, True, id="troupe took it"),
        pytest.param({"exit": "approve", "by": "claude-editor"}, False, id="an agent with no role"),
        pytest.param({"exit": "approve", "role": "editor"}, False, id="a role with no agent"),
    ],
)
def test_an_exit_taken_names_its_agent_and_role_together(
    taken: dict[str, Any], valid: bool
) -> None:
    assert is_valid(taken, "exit-taken.schema.json") is valid
