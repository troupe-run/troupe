"""The capture tool's stand-in Messages API, over a local socket: the compaction stand-in answers a
read, then the summary, then done, counting one compaction, and the reactive stand-in refuses the
second ordinary request and counts the refusal (spec: claude-code-runner; compaction-off design
D3; compaction-opt-in design D10), and the wait stand-in searches, calls wait, then answers.

Its tests that stay in their own process are in unit/test_claude_code_capture.py."""

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from claude_code_capture_shared import _pausing_tool, _tool
from claude_harness import TIMEOUT


@dataclass
class _Handling:
    """What one stand-in's request threads did: the errors they hit, kept instead of printed,
    and the threads themselves, so a test waits for its own and no other test's."""

    errors: list[object] = field(default_factory=list)
    threads: list[threading.Thread] = field(default_factory=list)


def _recording(server: Any) -> _Handling:  # noqa: ANN401 - the tool's server
    """Record ``server``'s request threads and the errors they hit."""
    handling = _Handling()
    server.handle_error = lambda _request, address: handling.errors.append(address)
    handle = server.process_request_thread

    def recorded(request: Any, address: Any) -> None:  # noqa: ANN401 - socketserver's own
        handling.threads.append(threading.current_thread())
        handle(request, address)

    server.process_request_thread = recorded
    return handling


def _all_handled(handling: _Handling) -> None:
    """Every request thread of this test's stand-in has ended, within the shared allowance, and
    none hit an error. A thread still writing to a connection the test closed prints its traceback
    during a later test, and that reads the tool's source there, which the read guard charges to
    that test (#403's merge queue run). Each thread started before the test had its answer, so
    it's recorded by then (load-bound-flakes-sweep R22)."""
    import time

    assert handling.threads, "no request thread was recorded"
    deadline = time.monotonic() + TIMEOUT
    for thread in handling.threads:
        thread.join(max(0.0, deadline - time.monotonic()))
        assert not thread.is_alive(), f"a stand-in request thread is still running: {thread.name}"
    assert handling.errors == []


def test_the_compaction_stand_in_answers_read_then_summary_then_done(tmp_path: Path) -> None:
    import http.client

    tool = _tool()
    server, requests, compactions, refusals = tool._compaction_api(
        990_000, tmp_path / "notes.txt", False
    )
    handling = _recording(server)
    port = server.server_address[1]

    def post(text: str) -> bytes:
        body = {"model": "m", "messages": [{"role": "user", "content": text}]}
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
        try:
            connection.request("POST", "/v1/messages", json.dumps(body).encode())
            return connection.getresponse().read()
        finally:
            connection.close()

    try:
        first = post("Read notes.txt")
        summary = post("Your task is to create a detailed summary of the conversation so far.")
        last = post("Continue.")
    finally:
        server.shutdown()
        server.server_close()
    _all_handled(handling)
    assert b'"name": "Read"' in first
    assert b'"input_tokens": 990000' in first
    assert json.dumps(tool.SUMMARY)[1:-1].encode() in summary
    assert b'"text": "done"' in last
    assert len(requests) == 3
    assert len(compactions) == 1
    assert refusals == []


def test_the_reactive_stand_in_refuses_the_second_ordinary_request_and_counts_it(
    tmp_path: Path,
) -> None:
    import http.client

    tool = _tool()
    server, _, _, refusals = tool._compaction_api(185_000, tmp_path / "notes.txt", True)
    handling = _recording(server)
    port = server.server_address[1]
    statuses = []
    try:
        for text in ("Read notes.txt", "Continue."):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
            body = {"model": "m", "messages": [{"role": "user", "content": text}]}
            connection.request("POST", "/v1/messages", json.dumps(body).encode())
            answer = connection.getresponse()
            # Read it all, so the stand-in finishes writing before the connection closes: a
            # handler left writing hits a broken pipe after the test, and its traceback reads
            # the tool's source during whatever test runs then.
            answer.read()
            statuses.append(answer.status)
            connection.close()
    finally:
        server.shutdown()
        server.server_close()
    _all_handled(handling)
    assert statuses == [200, 400]
    assert len(refusals) == 1


def test_the_wait_stand_in_searches_then_calls_wait_then_answers_once_wait_has_a_result() -> None:
    """The pausing fixtures' stand-in (claude-code-resume task 9.1): ToolSearch while it's offered
    and unanswered, then troupe's wait, then 'done', keeping the wait result it saw."""
    import http.client

    tool = _pausing_tool()
    server, requests, waited = tool._pausing_api()
    handling = _recording(server)
    port = server.server_address[1]
    search = {"type": "tool_result", "tool_use_id": tool.SEARCH_ID, "content": []}
    wait = {"type": "tool_result", "tool_use_id": tool.WAIT_ID, "content": tool.WAIT_RESULT}

    def post(*results: dict[str, object]) -> bytes:
        body = {
            "model": "m",
            "stream": True,
            "tools": [{"name": "ToolSearch"}, {"name": "mcp__troupe__wait"}],
            "messages": [
                {"role": "user", "content": "wait"},
                *({"role": "user", "content": [result]} for result in results),
            ],
        }
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
        try:
            connection.request("POST", "/v1/messages", json.dumps(body).encode())
            return connection.getresponse().read()
        finally:
            connection.close()

    try:
        first = post()
        second = post(search)
        last = post(search, wait)
    finally:
        server.shutdown()
        server.server_close()
    _all_handled(handling)
    assert b'"name": "ToolSearch"' in first
    assert b"select:mcp__troupe__wait" in first
    assert b'"name": "mcp__troupe__wait"' in second
    assert b'"text": "done"' in last
    assert len(requests) == 3
    assert waited == [tool.WAIT_RESULT]
