"""Capture the pausing fixtures, pause-on-wait and resume-after-wait, for the Claude Code runner
(claude-code-resume task 9.1). Not run in CI; capture_claude.py's usage says how they're captured,
and runs this module for their names. It's a separate file so each one stays readable in one go.
"""

import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, override

from capture_claude import (
    BUDGET_USD,
    MODEL,
    PAUSING,
    Scrubber,
    _Compaction,
    _json_object,
    _tool_call,
)

WAIT_TOOL: dict[str, Any] = {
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
"""troupe's wait, in the mid-step form run/start's pausing gives it."""

WAIT_INPUT: dict[str, object] = {"for": "1s"}
WAIT_RESULT = '{"waited":"1s"}'
"""The result troupe gives the paused call when the run carries on."""

SEARCH_ID = "toolu_capture_search"
WAIT_ID = "toolu_capture_wait"
PAUSING_DIRECTION = "Wait for one second with troupe's wait tool, then reply with one word: done."


def _tool_results(body: dict[str, Any]) -> dict[str, Any]:
    """Each tool_result in a request's messages, by its tool_use_id: the last one wins."""
    found: dict[str, Any] = {}
    for message in body.get("messages") or []:
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                found[str(block.get("tool_use_id"))] = block.get("content")
    return found


def _result_text(content: Any) -> str:  # noqa: ANN401 - a tool_result's content, as sent
    """A tool_result's content as text: a string, or its text blocks joined."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(block.get("text", "")) for block in content if isinstance(block, dict))
    return json.dumps(content)


class _Pausing(_Compaction):
    """A stand-in for api.anthropic.com for a run that pauses on troupe's wait: it searches for
    the tool when Claude Code offers ToolSearch and the search has no result yet, then calls wait,
    and once the wait call has a result answers with a final text. It keeps each wait result it
    sees, so the capture can check the resumed part gave the model troupe's result."""

    waited: list[str]

    @override
    def do_POST(self) -> None:
        self.requests.append(self.path)
        body = (
            _json_object(self.rfile.read(int(self.headers.get("content-length") or 0)).decode())
            or {}
        )
        model = str(body.get("model", MODEL))
        stream = body.get("stream") is not False
        if "count_tokens" in self.path or not stream:
            self._answer(model, "ok", stream)
            return
        tools = {
            str(tool.get("name")) for tool in body.get("tools") or [] if isinstance(tool, dict)
        }
        results = _tool_results(body)
        if WAIT_ID in results:
            self.waited.append(_result_text(results[WAIT_ID]))
            self._answer(model, "done", stream)
            return
        if "ToolSearch" in tools and SEARCH_ID not in results:
            call = (
                SEARCH_ID,
                "ToolSearch",
                {"query": "select:mcp__troupe__wait", "max_results": 1},
            )
        else:
            call = (WAIT_ID, "mcp__troupe__wait", WAIT_INPUT)
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for name, payload in _tool_call(model, *call, input_tokens=2000):
            self.wfile.write(f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode())
        self.wfile.flush()


def _pausing_api() -> tuple[http.server.ThreadingHTTPServer, list[str], list[str]]:
    requests: list[str] = []
    waited: list[str] = []
    handler = type(
        "_Waiting",
        (_Pausing,),
        {"requests": requests, "ordinary": [], "compactions": [], "refusals": [], "waited": waited},
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, requests, waited


def _records(lines: list[tuple[int, str]]) -> list[dict[str, Any]]:
    return [record for _, line in lines if (record := _json_object(line)) is not None]


def pausing_refusal(
    part: str, records: list[dict[str, Any]], deferred: bool, waited: list[str]
) -> str | None:
    """Why a pausing capture mustn't be written, or None when it may: the first part has to end
    with a deferred wait call (stop_reason tool_deferred) and no answer; the resumed part has to
    end without an error, after the stand-in API got troupe's result as the wait call's result."""
    results = [record for record in records if record.get("type") == "result"]
    if len(results) != 1:
        return (
            "capture: refusing to write the pausing fixtures: the "
            f"{part} part sent {len(results)} results, not 1."
        )
    result = results[0]
    if deferred:
        use = result.get("deferred_tool_use") or {}
        if result.get("stop_reason") != "tool_deferred" or use.get("name") != "mcp__troupe__wait":
            return (
                "capture: refusing to write the pausing fixtures: the first part didn't pause on "
                f"wait (stop_reason {result.get('stop_reason')!r}, deferred_tool_use {use!r})."
            )
        return None
    if result.get("is_error") is not False or result.get("stop_reason") == "tool_deferred":
        return (
            "capture: refusing to write the pausing fixtures: the resumed part didn't finish "
            f"(is_error {result.get('is_error')!r}, stop_reason {result.get('stop_reason')!r})."
        )
    if waited != [WAIT_RESULT]:
        return (
            "capture: refusing to write the pausing fixtures: the model got "
            f"{waited!r} as the wait call's result, not [{WAIT_RESULT!r}]."
        )
    return None


def _pausing_part(
    workspace: Path,
    private: Path,
    run_scratch: Path,
    session_id: str,
    resumed: Any = None,  # noqa: ANN401
) -> tuple[list[str], bytes, dict[str, str]]:
    """The command line, standard input and environment the runner gives one part of a pausing
    run: the first part with ``resumed`` None, or the part carrying on ``resumed``, a
    (session path, PauseRecord) pair."""
    from troupe_plugin_sdk import runner as p
    from troupe_plugin_sdk.declaration import Declaration
    from troupe_plugin_sdk.effects import Effects
    from troupe_runner_claude_code.command import Pausable, build
    from troupe_runner_claude_code.effects_server import Resumed, write_config
    from troupe_runner_claude_code.options import parse_options
    from troupe_runner_claude_code.permissions import ClaudeCodePermissions

    options = parse_options({"model": MODEL, "maxBudgetUsd": float(BUDGET_USD)})
    declaration = Declaration(Effects(write=(), delete=(), move=()), workspace, run_scratch)
    rules = ClaudeCodePermissions(options).translate(declaration, pausing=True)
    pausing = p.Pausing.from_data(
        {"tools": [WAIT_TOOL], "conversation": str(private / "conversation.json")}
    )
    config = private / "effects.json"
    write_config(
        config,
        run_id="00000000-0000-4000-8000-000000000000",
        declaration=declaration,
        tools=rules.mcp_tools,
        event_max_bytes=65536,
        pausing=pausing,
        resumed=None
        if resumed is None
        else Resumed("wait", resumed[1].input, p.CallResult(content=WAIT_RESULT, is_error=False)),
        notes_file=private / "notes.jsonl",
    )
    server = [sys.executable, "-m", "troupe_runner_claude_code.effects_server", str(config)]
    pausable = Pausable(
        pausing,
        session_id,
        sys.executable,
        None if resumed is None else resumed[0],
        None if resumed is None else resumed[1].call_id,
    )
    claude = shutil.which("claude")
    if claude is None:
        sys.exit("capture: claude isn't on PATH. Fix: install Claude Code.")
    launch = build(
        Path(claude),
        options,
        PAUSING_DIRECTION,
        None,
        private,
        {},
        rules,
        server,
        pausable=pausable,
    )
    return launch.argv, launch.stdin, launch.env


def _run(
    argv: list[str], stdin: bytes, env: dict[str, str], cwd: Path
) -> tuple[list[tuple[int, str]], int]:
    """Run Claude Code as the runner does, keeping each stdout line with its time from the start."""
    started = time.monotonic()
    lines: list[tuple[int, str]] = []
    process = subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    if process.stdout is None or process.stdin is None:
        sys.exit("capture: claude's input and output weren't piped")
    process.stdin.write(stdin.decode("utf-8"))
    process.stdin.close()
    for raw in process.stdout:
        lines.append((round((time.monotonic() - started) * 1000), raw.rstrip("\n")))
    return lines, process.wait()


def capture_pausing(out: Path) -> None:
    """Capture pause-on-wait and resume-after-wait, next to each other in ``out``'s parent: one
    run through the runner's command and hook that pauses on wait, then the part that carries on
    its session with troupe's result. No credential: a local stand-in API answers."""
    from troupe_runner_claude_code.command import PAUSE_FILE
    from troupe_runner_claude_code.pause_hook import read_pause
    from troupe_runner_claude_code.session import Carried, restore, session_lines

    claude = shutil.which("claude")
    if claude is None:
        sys.exit("capture: claude isn't on PATH. Fix: install Claude Code.")
    version = subprocess.run(
        [claude, "--version"], capture_output=True, text=True, check=True
    ).stdout.split()[0]
    scratch = Path(tempfile.mkdtemp(prefix="troupe-capture-"))
    workspace, home, run_scratch = scratch / "workspace", scratch / "home", scratch / "run-scratch"
    first, second = scratch / "private-first", scratch / "private-resumed"
    for directory in (workspace, home, run_scratch, first, second):
        directory.mkdir()
    server, requests, waited = _pausing_api()
    port = server.server_address[1]
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "CLAUDE_CONFIG_DIR": str(home / ".claude"),
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}",
        "ANTHROPIC_API_KEY": "sk-troupe-capture-deliberately-invalid",
        "CLAUDE_CODE_MAX_RETRIES": "0",
    }
    session_id = str(uuid.uuid4())

    def launched(
        part: tuple[list[str], bytes, dict[str, str]],
    ) -> tuple[list[str], bytes, dict[str, str]]:
        argv, stdin, extra = part
        return argv, stdin, {**env, **{k: v for k, v in extra.items() if k not in ("HOME", "PATH")}}

    def give_up(refusal: str) -> None:
        server.shutdown()
        shutil.rmtree(scratch, ignore_errors=True)
        sys.exit(refusal)

    argv1, stdin1, env1 = launched(_pausing_part(workspace, first, run_scratch, session_id))
    lines1, exit1 = _run(argv1, stdin1, env1, workspace)
    record = read_pause(first / PAUSE_FILE)
    refusal = pausing_refusal("first", _records(lines1), True, [])
    if refusal is None and (record is None or record.tool != "wait"):
        refusal = f"capture: refusing to write the pausing fixtures: the hook recorded {record!r}."
    if refusal is not None or record is None:
        give_up(refusal or "capture: no pause record")
        return
    transcript = Path(record.transcript_path)
    if transcript.name != f"{session_id}.jsonl" or home not in transcript.parents:
        give_up(
            f"capture: refusing to write the pausing fixtures: the session file {transcript} "
            f"isn't session {session_id} under the capture's own config directory."
        )
    carried = Carried(
        session_id,
        version,
        0.0,
        {"callId": record.call_id, "tool": "wait", "input": dict(record.input)},
        session_lines(transcript),
    )
    restored = restore(second / "session", carried)
    argv2, stdin2, env2 = launched(
        _pausing_part(workspace, second, run_scratch, session_id, (restored, record))
    )
    lines2, exit2 = _run(argv2, stdin2, env2, workspace)
    server.shutdown()
    refusal = pausing_refusal("resumed", _records(lines2), False, list(waited))
    if refusal is not None:
        give_up(refusal)

    user_home = str(Path.home())
    replacements = {
        str(first): "/private",
        str(first.resolve()): "/private",
        str(second): "/private",
        str(second.resolve()): "/private",
        str(run_scratch): "/scratch",
        str(run_scratch.resolve()): "/scratch",
        str(workspace): "/workspace",
        str(workspace.resolve()): "/workspace",
        str(home): "~",
        str(home.resolve()): "~",
        user_home: "~",
        os.environ.get("USER", "nobody-at-all"): "user",
        f"127.0.0.1:{port}": "127.0.0.1:8080",
    }
    scrub = Scrubber(replacements)  # one scrubber: both fixtures name the same session
    parent = out.parent
    for fixture, lines, argv, exit_code in (
        ("pause-on-wait", lines1, argv1, exit1),
        ("resume-after-wait", lines2, argv2, exit2),
    ):
        directory = parent / fixture
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "recording.jsonl").open("w", encoding="utf-8") as recording:
            for at_ms, line in lines:
                recording.write(
                    json.dumps({"transcript": scrub(line), "atMs": at_ms}, ensure_ascii=False)
                    + "\n"
                )
        shown = [scrub(part) for part in argv]
        shown[0] = "claude"
        provenance = {
            "fixture": fixture,
            "claudeCodeVersion": version,
            "date": datetime.now(UTC).date().isoformat(),
            "command": shown,
            "environment": [
                *sorted(name for name in env if "KEY" not in name),
                "ANTHROPIC_API_KEY (deliberately invalid)",
            ],
            "credential": "none: a local stand-in API, which ignored the invalid key, searched for "
            "troupe's wait with ToolSearch, called it, and answered 'done' once the call had a "
            f"result; it took {len(requests)} requests over both parts, and the model got "
            f"{WAIT_RESULT} as the wait call's result",
            "pausing": "the first part ran with --session-id and the runner's PreToolUse hook, "
            "which deferred the wait call; the second ran with --resume on that session, copied "
            "out of the capture's own config directory as the runner keeps it, and the runner's "
            "MCP server answered the call with troupe's result",
            "exitCode": exit_code,
            "terminatedWith": None,
            "scrubbing": scrub.describe(),
        }
        (directory / "provenance.json").write_text(
            json.dumps(provenance, indent=2) + "\n", encoding="utf-8"
        )
        print(f"capture: {len(lines)} lines, exit {exit_code} -> {directory}")
    shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in PAUSING:
        sys.exit(f"usage: python capture_pausing.py {{{' | '.join(PAUSING)}}} <output directory>")
    capture_pausing(Path(sys.argv[2]))
