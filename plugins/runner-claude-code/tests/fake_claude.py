"""A stand-in for ``claude`` that the tests put first on the runner's PATH (design D12).

It records what it was given, then writes native lines as Claude Code would. Standard library
only, so core's tests can install it by path too. Set in its environment (the runner passes its
own environment on):

- ``FAKE_CLAUDE_RECORD``: where to write, as JSON, its argv, standard input, working directory,
  environment, pid, and what the files named by ``--append-system-prompt-file`` and ``--settings``
  hold. The pid is written first, before standard input is read, so a test can
  find the process while it runs.
- ``FAKE_CLAUDE_FIXTURE``: a fixture's ``recording.jsonl``, whose native lines it writes, or a
  ``.txt`` file whose lines it writes as they are. With ``--session-id`` (a pausing fixture's
  first part) it also writes them to its session file under ``CLAUDE_CONFIG_DIR``, and runs the
  PreToolUse hooks for a result's ``deferred_tool_use`` before writing that result.
- ``FAKE_CLAUDE_STDERR``: text to write to standard error.
- ``FAKE_CLAUDE_WAIT_MS``: how long to wait before writing its lines, so a cancel can arrive
  mid-run.
- ``FAKE_CLAUDE_WRITE``: ``path=content``, a file to write under its working directory, as an
  agent's tool would.
- ``FAKE_CLAUDE_MCP_CALLS``: a JSON list of ``[tool, arguments]`` calls to make, in order, to
  troupe's MCP server, which it starts from ``--mcp-config`` as Claude Code would, before writing
  its lines. Each call's result goes in the record, as ``mcpResults``.
- ``FAKE_CLAUDE_HANG``: ``1`` to wait, after writing its lines, until it is stopped.
- ``FAKE_CLAUDE_EXIT``: the exit code, 0 by default.
- ``FAKE_CLAUDE_VERSION``: what ``claude --version`` prints, ``2.1.336 (Claude Code)`` by default.
  ``claude --version`` records nothing and writes no lines.
- ``FAKE_CLAUDE_VERSION_WAIT_MS``: how long ``claude --version`` waits before answering.
- ``FAKE_CLAUDE_DEFER``: a JSON ``[tool, arguments]`` pausing call to make, as Claude Code does
  with the runner's pause hook (claude-code-resume design D12). Its first part (``--session-id``)
  writes ``init``, the call, runs each matching PreToolUse hook from ``--settings`` with the real
  input shape, and writes its session file at the ``transcript_path`` it gives the hook, under
  ``CLAUDE_CONFIG_DIR``. On ``defer`` it ends with a ``tool_deferred`` result; with no decision it
  calls troupe's MCP server and ends; on ``deny`` it ends with the call refused. With
  ``--resume <path>`` it reads that session, refusing a missing or empty one as Claude Code does,
  runs the hook for the deferred call again, calls the server, appends to the session, and writes
  the resumed lines. ``FAKE_CLAUDE_DEFER_AGAIN``, a JSON ``[tool, arguments]``, makes the resumed
  part pause again on that call. ``FAKE_CLAUDE_COST`` is each part's cost (0.01 by default);
  the result's total includes the earlier parts', as Claude Code's does. A run that keeps no
  session (no ``--session-id`` or ``--resume``: it was offered no pausing tool) ignores it.

It exits 143 on SIGTERM without writing anything more, as the real CLI does.
"""

import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def install(bin_dir: Path, settings: Mapping[str, str] | None = None) -> Path:
    """Put a ``claude`` that runs this stand-in in ``bin_dir``, and return it: an executable
    script on POSIX, which execs Python so the pid is Claude Code's, and ``claude.cmd`` on
    Windows. ``settings`` (``FAKE_CLAUDE_*`` variables) are set by the shim itself, for runs whose
    environment troupe chooses, such as perform's."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).resolve()
    settings = settings or {}
    if sys.platform == "win32":
        shim = bin_dir / "claude.cmd"
        lines = [f'@set "{name}={value}"' for name, value in settings.items()]
        # The base interpreter, not the venv's python.exe, a launcher that runs the real one as a
        # child in a job of its own: the recorded pid is then Claude Code's stand-in itself.
        lines.append(f'@"{getattr(sys, "_base_executable", sys.executable)}" "{here}" %*')
        shim.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    else:
        shim = bin_dir / "claude"
        lines = [
            "#!/bin/sh",
            *(f"export {name}={shlex.quote(value)}" for name, value in settings.items()),
        ]
        lines.append(f'exec "{sys.executable}" "{here}" "$@"')
        shim.write_text("\n".join(lines) + "\n", encoding="utf-8")
        shim.chmod(0o755)
    return shim


def _write_record(path: str, record: dict[str, object]) -> None:
    """Replace the record at once, so a test never reads half of it."""
    partial = Path(f"{path}.partial")
    partial.write_text(json.dumps(record), encoding="utf-8")
    for _ in range(200):
        try:
            os.replace(partial, path)
            return
        except PermissionError:  # Windows: a test is reading the record at this moment
            time.sleep(0.01)
    os.replace(partial, path)


def _lines(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".txt":
        return text.splitlines()
    entries = [json.loads(line) for line in text.splitlines()]
    return [entry["transcript"] for entry in entries if "transcript" in entry]


def _named_files(argv: list[str]) -> dict[str, str]:
    """What the files the runner names on the command line hold, by flag, read while it runs."""
    files: dict[str, str] = {}
    for flag in ("--append-system-prompt-file", "--settings"):
        if flag in argv:
            files[flag] = Path(argv[argv.index(flag) + 1]).read_text(encoding="utf-8")
    return files


def _mcp_calls(argv: list[str], calls: list[list[object]]) -> list[Any]:
    """Start the server ``--mcp-config`` names, initialize it, make ``calls`` and return each
    call's result."""
    config = json.loads(Path(argv[argv.index("--mcp-config") + 1]).read_text(encoding="utf-8"))
    server = config["mcpServers"]["troupe"]
    messages = [
        {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        *(
            {
                "jsonrpc": "2.0",
                "id": index,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
            for index, (name, arguments) in enumerate(calls, start=1)
        ),
    ]
    sent = "".join(json.dumps(message) + "\n" for message in messages).encode("utf-8")
    done = subprocess.run(
        [server["command"], *server["args"]], input=sent, capture_output=True, check=True
    )
    answers = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
    return [answer["result"] for answer in answers if answer.get("id") not in (None, 0)]


def _emit(record: Mapping[str, object]) -> None:
    sys.stdout.buffer.write(json.dumps(record).encode("utf-8") + b"\n")
    sys.stdout.flush()


def _hooks(argv: list[str], tool: str) -> list[dict[str, Any]]:
    """The PreToolUse hooks in ``--settings`` whose matcher matches ``tool``."""
    settings = json.loads(Path(argv[argv.index("--settings") + 1]).read_text(encoding="utf-8"))
    found = []
    for entry in settings.get("hooks", {}).get("PreToolUse", []):
        if re.search(entry["matcher"], tool):
            found.extend(entry["hooks"])
    return found


def _decide(
    argv: list[str], tool: str, arguments: object, call_id: str, transcript: Path, sid: str
) -> str:
    """Run the matching hooks as Claude Code does, in exec form: the decision, or ``none``."""
    hook_input = {
        "session_id": sid,
        "transcript_path": str(transcript),
        "cwd": os.getcwd(),
        "prompt_id": "eddee0d6-2f0b-4619-a7ab-2a332bd23d3b",
        "permission_mode": "dontAsk",
        "effort": {"level": "medium"},
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": arguments,
        "tool_use_id": call_id,
        "mcp_server": {"name": "troupe", "source": "dynamic"},
    }
    decision = "none"
    for hook in _hooks(argv, tool):
        done = subprocess.run(
            [hook["command"], *hook.get("args", [])],
            input=json.dumps(hook_input).encode("utf-8"),
            capture_output=True,
            check=False,
        )
        if done.returncode != 0 or not done.stdout.strip():
            continue
        said = json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"]
        rank = {"deny": 0, "defer": 1, "ask": 2, "allow": 3, "none": 4}
        decision = min(decision, said, key=rank.__getitem__)
    return decision


def _session_path(sid: str) -> Path:
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    slug = "".join(c if c.isalnum() else "-" for c in os.getcwd())
    return config / "projects" / slug / f"{sid}.jsonl"


def _append(path: Path, *records: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as file:
        for record in records:
            file.write(json.dumps(record).encode("utf-8") + b"\n")


def _init() -> dict[str, object]:
    return {
        "type": "system",
        "subtype": "init",
        "tools": ["Read", "mcp__troupe__wait", "mcp__troupe__wait-until"],
        "model": "claude-stand-in",
        "claude_code_version": os.environ.get("FAKE_CLAUDE_VERSION", "2.1.336").split()[0],
    }


def _result(total: float, deferred: dict[str, object] | None = None) -> dict[str, object]:
    record: dict[str, object] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "num_turns": 1,
        "duration_ms": 5,
        "result": "" if deferred else "done",
        "stop_reason": "tool_deferred" if deferred else "end_turn",
        "total_cost_usd": round(total, 10),
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }
    if deferred:
        record["deferred_tool_use"] = deferred
    return record


def _call_and_end(
    argv: list[str], path: Path, sid: str, total: float, tool: str, arguments: object, call_id: str
) -> None:
    """Make one call through the hook: defer ends the part; otherwise the server answers it."""
    use = {"type": "tool_use", "id": call_id, "name": tool, "input": arguments}
    assistant = {"type": "assistant", "message": {"model": "claude-stand-in", "content": [use]}}
    _append(path, assistant)
    _emit(assistant)
    decision = _decide(argv, tool, arguments, call_id, path, sid)
    if decision == "defer":
        _append(path, {"type": "cost", "total": total})
        _emit(_result(total, {"id": call_id, "name": tool, "input": arguments}))
        return
    if decision == "deny":
        content: object = "denied by a hook"
        is_error = True
    else:
        [answer] = _mcp_calls(argv, [[tool.removeprefix("mcp__troupe__"), arguments]])
        content, is_error = answer["content"], answer.get("isError", False)
    user = {
        "type": "user",
        "message": {
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "content": content,
                    "is_error": is_error,
                }
            ]
        },
    }
    _append(path, user, {"type": "cost", "total": total})
    _emit(user)
    _emit(_result(total))


def _defer_mode(argv: list[str], direction: str) -> None:
    cost = float(os.environ.get("FAKE_CLAUDE_COST", "0.01"))
    if "--resume" in argv:
        path = Path(argv[argv.index("--resume") + 1])
        if not path.is_file() or not path.read_bytes().strip():
            sys.stderr.write(f"No conversation found to resume: {path}\n")
            sys.exit(1)
        records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        sid = path.stem
        carried = max((r["total"] for r in records if r.get("type") == "cost"), default=0.0)
        last = [
            block
            for r in records
            if r.get("type") == "assistant"
            for block in r["message"]["content"]
            if block.get("type") == "tool_use"
        ][-1]
        _emit({"type": "command_lifecycle", "state": "started"})
        decision = _decide(argv, last["name"], last["input"], last["id"], path, sid)
        if decision == "none":
            [answer] = _mcp_calls(
                argv, [[last["name"].removeprefix("mcp__troupe__"), last["input"]]]
            )
            content, is_error = answer["content"], answer.get("isError", False)
        else:
            content, is_error = f"the hook said {decision}", True
        user = {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": last["id"],
                        "content": content,
                        "is_error": is_error,
                    }
                ]
            },
        }
        _append(path, user)
        _emit(user)
        _emit(_init())
        total = carried + cost
        if again := os.environ.get("FAKE_CLAUDE_DEFER_AGAIN"):
            tool, arguments = json.loads(again)
            _call_and_end(argv, path, sid, total, f"mcp__troupe__{tool}", arguments, "toolu_again")
            return
        text = content[0]["text"] if isinstance(content, list) else str(content)
        assistant = {
            "type": "assistant",
            "message": {
                "model": "claude-stand-in",
                "content": [{"type": "text", "text": f"carried on after {text}"}],
            },
        }
        _append(path, assistant, {"type": "cost", "total": total})
        _emit(assistant)
        _emit(_result(total))
        return
    sid = argv[argv.index("--session-id") + 1] if "--session-id" in argv else "no-session"
    path = _session_path(sid)
    tool, arguments = json.loads(os.environ["FAKE_CLAUDE_DEFER"])
    _emit(_init())
    _append(path, {"type": "user", "message": {"content": direction}})
    _call_and_end(argv, path, sid, cost, f"mcp__troupe__{tool}", arguments, "toolu_wait")


def _replay(argv: list[str], lines: list[str], keeps_session: bool) -> None:
    """Write a fixture's native lines. A part that keeps a session (a pausing fixture's) writes
    them to its session file as well, and runs the PreToolUse hooks for a result's
    ``deferred_tool_use`` before writing that result, as Claude Code did when it was captured."""
    out = sys.stdout.buffer
    sid = argv[argv.index("--session-id") + 1] if "--session-id" in argv else None
    path = None if sid is None else _session_path(sid)
    for line in lines:
        record = json.loads(line) if keeps_session and line.startswith("{") else None
        if path is not None and sid is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as file:
                file.write(line.encode("utf-8") + b"\n")
            if isinstance(record, dict) and (use := record.get("deferred_tool_use")):
                _decide(argv, use["name"], use["input"], use["id"], path, sid)
        out.write(line.encode("utf-8") + b"\n")
        out.flush()


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: os._exit(143))
    if sys.argv[1:] == ["--version"]:
        time.sleep(int(os.environ.get("FAKE_CLAUDE_VERSION_WAIT_MS", "0")) / 1000)
        print(os.environ.get("FAKE_CLAUDE_VERSION", "2.1.336 (Claude Code)"))
        return
    record_path = os.environ.get("FAKE_CLAUDE_RECORD")
    record: dict[str, object] = {"pid": os.getpid()}
    if record_path:
        _write_record(record_path, record)
    stdin = sys.stdin.buffer.read()
    record.update(
        {
            "argv": sys.argv[1:],
            "stdin": stdin.decode("utf-8", errors="replace"),
            "cwd": os.getcwd(),
            "env": dict(os.environ),
            "files": _named_files(sys.argv[1:]),
        }
    )
    if record_path:
        _write_record(record_path, record)
    if stderr := os.environ.get("FAKE_CLAUDE_STDERR"):
        sys.stderr.buffer.write(stderr.encode("utf-8"))  # bytes, so Windows adds no \r
        sys.stderr.flush()
    if write := os.environ.get("FAKE_CLAUDE_WRITE"):
        relative, _, content = write.partition("=")
        target = Path.cwd() / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    keeps_session = "--session-id" in sys.argv or "--resume" in sys.argv
    if os.environ.get("FAKE_CLAUDE_DEFER") and keeps_session:
        if os.environ.get("FAKE_CLAUDE_HANG") == "1":  # its session is written; then it hangs
            sid = sys.argv[sys.argv.index("--session-id") + 1]
            _append(_session_path(sid), {"type": "user", "message": {"content": "hi"}})
            _emit(_init())
            while True:
                time.sleep(0.05)
        _defer_mode(sys.argv[1:], stdin.decode("utf-8", errors="replace"))
        sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))
    if calls := os.environ.get("FAKE_CLAUDE_MCP_CALLS"):
        record["mcpResults"] = _mcp_calls(sys.argv[1:], json.loads(calls))
        if record_path:
            _write_record(record_path, record)
    time.sleep(int(os.environ.get("FAKE_CLAUDE_WAIT_MS", "0")) / 1000)
    if fixture := os.environ.get("FAKE_CLAUDE_FIXTURE"):
        _replay(sys.argv[1:], _lines(Path(fixture)), keeps_session)
    if os.environ.get("FAKE_CLAUDE_HANG") == "1":
        while True:
            time.sleep(0.05)
    sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))


if __name__ == "__main__":
    main()
