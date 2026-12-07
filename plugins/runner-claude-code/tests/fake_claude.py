"""A stand-in for ``claude`` that the tests put first on the runner's PATH (design D12).

It records what it was given, then writes native lines as Claude Code would. Standard library
only, so core's tests can install it by path too. Set in its environment (the runner passes its
own environment on):

- ``FAKE_CLAUDE_RECORD``: where to write, as JSON, its argv, standard input, working directory,
  environment, pid, and what the files named by ``--append-system-prompt-file`` and ``--settings``
  hold. The pid is written first, before standard input is read, so a test can
  find the process while it runs.
- ``FAKE_CLAUDE_FIXTURE``: a fixture's ``recording.jsonl``, whose native lines it writes, or a
  ``.txt`` file whose lines it writes as they are.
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

It exits 143 on SIGTERM without writing anything more, as the real CLI does.
"""

import json
import os
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path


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


def _mcp_calls(argv: list[str], calls: list[list[object]]) -> list[object]:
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


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: os._exit(143))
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
    if calls := os.environ.get("FAKE_CLAUDE_MCP_CALLS"):
        record["mcpResults"] = _mcp_calls(sys.argv[1:], json.loads(calls))
        if record_path:
            _write_record(record_path, record)
    time.sleep(int(os.environ.get("FAKE_CLAUDE_WAIT_MS", "0")) / 1000)
    if fixture := os.environ.get("FAKE_CLAUDE_FIXTURE"):
        out = sys.stdout.buffer
        for line in _lines(Path(fixture)):
            out.write(line.encode("utf-8") + b"\n")
            out.flush()
    if os.environ.get("FAKE_CLAUDE_HANG") == "1":
        while True:
            time.sleep(0.05)
    sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))


if __name__ == "__main__":
    main()
