"""What a run offered no pausing tools keeps doing, held to main's behaviour from before the
claude-code-resume change (design, "What must stay the same"). claude_code_golden.py recorded
golden/unchanged.json from main's code, and these tests compare the code as it is now with it.

- S1: the launch (argv, stdin, environment, settings.json, mcp.json, character.md) of each of 80
  generated run starts without pausing.
- S3: the handshake's answer for every capability offer without resume.
- S4: every fixture main had, byte for byte (new fixtures may be added).
- S5: the MCP server's tools/list without pausing.
- S8: the error codes main had, plus only those this change adds.
"""

import io
import json
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest

from claude_code_golden import (
    GOLDEN,
    SERVER_CONFIGS,
    cases,
    digest,
    error_codes,
    fixture_hashes,
    launch,
    tools_list,
)
from troupe_plugin_sdk import runner as p
from troupe_runner_claude_code.runner import Runner

ADDED_ERROR_CODES = {"claude-code.cannot-pause"}
"""The error codes this change adds (design D8); main's are the golden file's."""


def _golden() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return data


GOLDEN_DATA = _golden()


CASES = list(cases())


def test_there_is_a_golden_launch_for_each_generated_case() -> None:
    assert len(GOLDEN_DATA["launches"]) == len(CASES)


@pytest.mark.parametrize("index", range(len(CASES)))
def test_a_run_without_pausing_launches_claude_code_exactly_as_main_did(
    tmp_path: Path, index: int
) -> None:
    golden, case = GOLDEN_DATA["launches"][index], CASES[index]
    assert digest(case) == golden["caseSha256"], "the generated cases changed: restore cases()"
    now = launch(case, tmp_path)
    assert digest(now) == golden["launchSha256"], (
        f"case {index} launches differently from main. The case: {json.dumps(case)}. "
        f"Its launch now: {json.dumps(now)}. Run claude_code_golden.py on main's code to see "
        "main's."
    )


@pytest.mark.parametrize("index", range(len(CASES)))
def test_every_launch_without_pausing_runs_without_session_persistence(
    tmp_path: Path, index: int
) -> None:
    # Main's launches, which the digests hold these to, kept no session.
    argv = launch(CASES[index], tmp_path)["argv"]
    assert "--no-session-persistence" in argv
    assert "--session-id" not in argv
    assert "--resume" not in argv


@pytest.mark.parametrize(
    "entry", GOLDEN_DATA["toolsLists"], ids=lambda e: ",".join(e["config"]["tools"])
)
def test_the_servers_tools_without_pausing_are_mains(tmp_path: Path, entry: dict[str, Any]) -> None:
    assert entry["config"] in SERVER_CONFIGS
    assert tools_list(entry["config"], tmp_path) == entry["tools"]


def test_every_fixture_main_had_is_unchanged_byte_for_byte() -> None:
    now = fixture_hashes()
    changed = {
        name: digest for name, digest in GOLDEN_DATA["fixtures"].items() if now.get(name) != digest
    }
    assert changed == {}


def test_the_error_codes_are_mains_plus_only_those_this_change_adds() -> None:
    assert set(error_codes()) == set(GOLDEN_DATA["errorCodes"]) | ADDED_ERROR_CODES


OFFERS = [
    list(offer)
    for size in range(3)
    for offer in combinations([p.TRANSCRIPT_KINDS_CAPABILITY, p.STEP_TOOLS_CAPABILITY], size)
]


def _handshake(capabilities: list[str]) -> dict[str, Any]:
    stdout = io.BytesIO()
    runner = Runner(io.BytesIO(), stdout, io.BytesIO())
    params = {"protocolVersions": [0], "capabilities": capabilities}
    request = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": params}
    runner._handle(json.dumps(request).encode())
    answer: dict[str, Any] = json.loads(stdout.getvalue())
    return answer


@pytest.mark.parametrize("offer", OFFERS, ids=lambda offer: "+".join(offer) or "none")
def test_a_handshake_without_resume_is_answered_as_main_answered_it(offer: list[str]) -> None:
    result = _handshake(offer)["result"]
    taken = [p.STEP_TOOLS_CAPABILITY] if p.STEP_TOOLS_CAPABILITY in offer else []
    assert result == {
        "protocolVersion": 0,
        "runner": result["runner"],
        "capabilities": taken,
    }
    assert result["runner"]["name"] == "claude-code"
