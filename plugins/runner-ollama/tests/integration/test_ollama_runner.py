"""The Ollama runner as troupe sees it: a process speaking the runner contract, against the fake
Ollama (spec: ollama-runner, runner-protocol; local-model-runner design D3, D4, D16).

Every test checks every message either side sent against the contract, with the runner's schemas
bound.

Its tests that stay in their own process are in unit/test_ollama_runner_unit.py."""

import json
import math
import socket
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from fake_ollama import (
    Answer,
    FakeOllama,
    Line,
    Settings,
    calls,
    done,
    final,
    message,
    serving,
    tool_call,
)
from ollama_harness import TIMEOUT, InProcessSession, Session, runtime
from troupe_plugin_sdk import runner as p
from troupe_runner_ollama import runner as runner_module
from troupe_runner_ollama.defaults import (
    DEFAULT_CONTEXT_LENGTH,
    PREFLIGHT_TIMEOUT_SECONDS,
)

TOOLS: dict[str, Any] = {"capabilities": ["completion", "tools"]}
"""/api/show's answer for a model that can call tools."""

CLOSE_SEEN_WITHIN = TIMEOUT
"""Seconds from the runner's stop to the fake seeing its connection close: the shared allowance
(load-bound-flakes-sweep N8). The fake looks every POLL_SECONDS; the rest is room for a loaded
machine. When it ran out on CI (#301, #353), there had been no connection to close: the test
cancelled before the request was made."""

LINE_POLL_SECONDS = 0.01
"""How often a test looks at what the runner has written so far."""


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    path = tmp_path / "workspace"
    path.mkdir()
    return path


@pytest.fixture
def in_process(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """A session whose runner runs in this process, its stop grace twice the allowance: a stop
    that ends on its own does so well within it however loaded the machine is, and one that waits
    the grace out still fails (load-bound-flakes-sweep N8). The subprocess path is covered by
    test_end_of_input_while_a_request_waits_closes_it_and_the_runner_exits."""
    monkeypatch.setattr(runner_module, "STOP_GRACE_SECONDS", 2 * TIMEOUT)
    running = InProcessSession(workspace)
    try:
        yield running
    finally:
        running.kill()
        running.validate_all()


@pytest.fixture
def session(workspace: Path) -> Iterator[Session]:
    running = Session(workspace)
    try:
        yield running
    finally:
        running.kill()
        running.validate_all()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def _wait_for_the_request(fake: FakeOllama) -> None:
    """Return once the runner has sent its chat request; fail naming it within the allowance."""
    deadline = time.monotonic() + TIMEOUT
    while not fake.chats():
        assert time.monotonic() < deadline, f"the runner never sent its request within {TIMEOUT} s"
        time.sleep(0.02)


def _run(fake: FakeOllama, model: str = "fake", **options: Any) -> dict[str, Any]:  # noqa: ANN401
    """Session.start's keywords for a run on ``fake``: its runtime, and ``options``."""
    return {"options": options, "runtime": runtime(fake.url, model)}


def _events(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m["params"] for m in messages if m.get("method") == "run/event"]


def _received(message: dict[str, Any]) -> bool:
    """Whether ``message`` is a transcript record of something the runner received from Ollama."""
    return message.get("method") == "run/transcript" and message["params"].get("kind") == "received"


def _error(response: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = response["error"]["data"]
    return data


# Requirement: The runner identifies itself as ollama; the handshake


def test_initialize_names_the_runner_and_version_0(session: Session) -> None:
    answer = session.initialize()
    assert answer["result"]["protocolVersion"] == 0
    assert answer["result"]["runner"]["name"] == "ollama"


# Requirement: The Ollama runner uses transcript kinds


def _transcript(capabilities: list[str], workspace: Path) -> tuple[list[str], list[dict[str, Any]]]:
    """The capabilities the runner accepted, and its transcript records' params, for a run with one
    tool call, offered ``capabilities``."""
    session = Session(workspace, capabilities=capabilities)
    try:
        with serving([calls(tool_call("Glob", {"pattern": "*"})), final("done")]) as fake:
            session.start(**_run(fake))
            messages = session.until_result()
        accepted = next(m for m in session.received if "capabilities" in m.get("result", {}))
        session.validate_all()
    finally:
        session.kill()
    records = [m["params"] for m in messages if m.get("method") == "run/transcript"]
    return accepted["result"]["capabilities"], records


def _scrubbed(record: str, workspace: Path) -> str:
    """``record`` with ``<workspace>`` for the run's workspace path. A record is JSON text, so the
    path is there JSON-escaped: on Windows its backslashes are doubled."""
    return record.replace(json.dumps(str(workspace))[1:-1], "<workspace>")


def test_offered_transcript_kinds_it_accepts_and_every_record_has_a_kind(workspace: Path) -> None:
    accepted, records = _transcript(["transcript-kinds"], workspace)
    assert accepted == ["transcript-kinds"]
    assert {r["kind"] for r in records} == {"sent", "received"}
    assert records[0]["kind"] == "sent"


def test_offered_no_capability_it_sends_the_same_records_without_a_kind(
    workspace: Path, tmp_path: Path
) -> None:
    _, with_kinds = _transcript(["transcript-kinds"], workspace)
    # A backslash in the name makes the path need escaping on every OS, as a Windows path does.
    other = tmp_path / ("other" if sys.platform == "win32" else "oth\\er")
    other.mkdir()
    accepted, without = _transcript([], other)
    assert accepted == []
    assert all("kind" not in r for r in without)
    assert [_scrubbed(r["record"], other) for r in without] == [
        _scrubbed(r["record"], workspace) for r in with_kinds
    ]


def test_an_unsupported_protocol_version_is_refused_naming_the_supported_ones(
    session: Session,
) -> None:
    data = _error(session.initialize([7]))
    assert data["code"] == "runner.unsupported-version"
    assert data["details"] == {"supportedVersions": [0]}


def test_a_whole_run_is_init_events_and_one_result_then_shutdown(session: Session) -> None:
    with serving([final("All done.")]) as fake:
        assert session.start(**_run(fake))["result"] == {"runId": session.run_id}
        events = _events(session.until_result())
        assert session.request("shutdown", {})["result"] == {}
        assert session.wait() == 0
    assert events[0]["type"] == "init"
    assert events[0]["engine"] == {"name": "ollama", "version": "0.12.6", "model": "fake"}
    assert [event["seq"] for event in events] == list(range(len(events)))
    assert events[-1]["type"] == "result"
    assert events[-1]["status"] == "ok"


def test_a_second_run_start_is_refused(session: Session) -> None:
    with serving([final("hi")]) as fake:
        session.start(**_run(fake))
        session.until_result()
        params = session.sent[-1]["params"]
        data = _error(session.request("run/start", params))
        assert data["code"] == "runner.already-started"


def _written(session: Session, marker: bytes, within: float) -> bool:
    """Whether the runner has written a line holding ``marker``, waiting up to ``within``
    seconds, without taking anything off the stream the test then reads."""
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if any(marker in line for line in list(session.raw)):
            return True
        time.sleep(LINE_POLL_SECONDS)
    return False


def test_a_result_written_before_a_requests_answer_is_still_read_by_until_result(
    session: Session,
) -> None:
    # The harness, not the runner (request-keeps-notifications design D1, #392).
    with serving([final("hi")]) as fake:
        session.start(**_run(fake))
        assert _written(session, b'"type":"result"', TIMEOUT), "the run never wrote its result"
        data = _error(session.request("run/start", session.sent[-1]["params"]))
        messages = session.until_result()
    assert data["code"] == "runner.already-started"
    assert messages[-1]["params"]["type"] == "result"


# Requirement: The runner's options are closed


def test_an_unknown_option_is_refused_and_no_run_starts(session: Session) -> None:
    with serving() as fake:
        response = session.start(**_run(fake, troupeConformanceUnknownOption=1), valid=False)
        assert _error(response)["code"] == "ollama.unknown-option"
        assert _error(response)["details"] == {"where": "options.troupeConformanceUnknownOption"}
        assert fake.requests == []


def test_no_options_start_a_run_with_the_runtimes_model(session: Session) -> None:
    with serving([final("hi")], settings=Settings(models={"qwen3:4b": TOOLS})) as fake:
        assert "result" in session.start(runtime=runtime(fake.url, "qwen3:4b"))
        events = _events(session.until_result())
        assert all(chat["model"] == "qwen3:4b" for chat in fake.chats())
    assert events[-1]["status"] == "ok"


# Requirement: The service comes from the run's runtime


def test_the_runtimes_endpoint_and_model_are_where_and_what_every_request_asks_for(
    session: Session,
) -> None:
    write = calls(tool_call("Write", {"file_path": "a.txt", "content": "x"}))
    with serving([write, final("done")], settings=Settings(models={"small": TOOLS})) as fake:
        session.start(runtime=runtime(fake.url, "small"), effects={"write": ["*"]})
        events = _events(session.until_result())
        assert len(fake.chats()) == 2
        assert all(chat["model"] == "small" for chat in fake.chats())
    assert events[0]["engine"]["model"] == "small"


def test_a_run_start_without_a_runtime_is_refused_and_sends_nothing(session: Session) -> None:
    with serving() as fake:
        data = _error(session.start())
        assert fake.requests == []
    assert data["code"] == "ollama.no-runtime"
    assert data["details"] == {"where": "runtime"}
    assert "actors.<name>.runtime" in data["fix"]


@pytest.mark.parametrize(
    ("key", "value"), [("model", "fake"), ("endpoint", "http://127.0.0.1:11434")]
)
def test_an_endpoint_or_model_in_the_options_is_refused_as_unknown(
    session: Session, key: str, value: str
) -> None:
    with serving() as fake:
        response = session.start({key: value}, runtime=runtime(fake.url), valid=False)
        assert fake.requests == []
    assert _error(response)["code"] == "ollama.unknown-option"
    assert _error(response)["details"] == {"where": f"options.{key}"}


@pytest.mark.parametrize(
    "endpoint",
    ["http://127.0.0.1:11434/v1", "http://127.0.0.1:99999", "http://a..b:11434"],
)
def test_a_runtime_endpoint_the_runner_cant_use_is_refused_and_it_keeps_serving(
    session: Session, endpoint: str
) -> None:
    data = _error(session.start(runtime=runtime(endpoint, name="ollama")))
    assert data["code"] == "ollama.invalid-runtime"
    assert data["details"] == {"where": "runtime.endpoint"}
    assert "runtimes.ollama.endpoint" in data["fix"]
    assert "TROUPE_RUNTIME_OLLAMA_ENDPOINT" in data["fix"]
    assert session.request("shutdown", {})["result"] == {}
    assert session.wait() == 0


def test_credentials_in_the_runtimes_endpoint_are_refused_by_the_contract(
    session: Session,
) -> None:
    # The contract's own pattern refuses user info, before the runner reads the runtime.
    data = _error(session.start(runtime=runtime("http://user:secret@127.0.0.1:11434"), valid=False))
    assert data["code"] == "runner.invalid-params"


# Requirement: A runtime with a credential is refused


def test_a_runtime_with_a_credential_is_refused_without_reading_it(workspace: Path) -> None:
    canary = "troupe-canary-0123456789"
    running = Session(workspace, {"TROUPE_RUNTIME_CREDENTIAL": canary})
    try:
        with serving() as fake:
            data = _error(running.start(runtime=runtime(fake.url, name="cloud", credential=True)))
            assert fake.requests == []
        assert data["code"] == "ollama.credential-unsupported"
        assert data["details"] == {"where": "runtime.credential"}
        assert "'cloud'" in data["problem"]
        running.close_stdin()
        running.wait()
        assert all(canary not in json.dumps(m) for m in running.received)
        assert canary.encode() not in running.stderr()
    finally:
        running.kill()
        running.validate_all()


# Requirement: The runner checks the engine before it acknowledges the run


def test_nothing_listening_is_unreachable_naming_the_endpoint_and_the_fix(session: Session) -> None:
    endpoint = f"http://127.0.0.1:{_free_port()}"
    data = _error(session.start(runtime=runtime(endpoint, name="lm-box")))
    assert data["code"] == "ollama.unreachable"
    assert data["details"] == {"endpoint": endpoint}
    assert "ollama serve" in data["fix"]
    assert "runtimes.lm-box.endpoint" in data["fix"]
    assert "TROUPE_RUNTIME_LM_BOX_ENDPOINT" in data["fix"]


def test_a_silent_ollama_is_unreachable_within_the_preflight_limit(session: Session) -> None:
    # The clock also counts the runner's start-up, so the time allowed beyond the limit is the
    # shared allowance (load-bound-flakes-sweep N18).
    with serving(settings=Settings(silent_preflight=True)) as fake:
        started = time.monotonic()
        data = _error(session.start(**_run(fake)))
        assert data["code"] == "ollama.unreachable"
        assert time.monotonic() - started < PREFLIGHT_TIMEOUT_SECONDS + TIMEOUT


def test_an_ollama_too_old_is_refused_naming_the_requirement(session: Session) -> None:
    with serving(settings=Settings(version="0.12.5")) as fake:
        data = _error(session.start(**_run(fake)))
    assert data["code"] == "runner.requirement-unmet"
    assert data["details"] == {"requirement": "ollama", "wanted": ">= 0.12.6", "found": "0.12.5"}
    assert "Upgrade Ollama" in data["fix"]


def test_a_version_the_runner_cant_read_is_refused_naming_what_ollama_reported(
    session: Session,
) -> None:
    with serving(settings=Settings(version="latest")) as fake:
        data = _error(session.start(**_run(fake)))
    assert data["code"] == "runner.requirement-unmet"
    assert data["details"]["found"] == "latest"


def test_a_model_that_isnt_pulled_is_refused_naming_ollama_pull(session: Session) -> None:
    with serving() as fake:
        data = _error(session.start(**_run(fake, model="qwen3:4b")))
    assert data["code"] == "ollama.model-not-found"
    assert data["details"] == {"endpoint": fake.url, "model": "qwen3:4b"}
    assert data["fix"] == "Pull it with: ollama pull qwen3:4b"


def test_a_model_that_cant_call_tools_is_refused_naming_its_capabilities(session: Session) -> None:
    settings = Settings(models={"plain": {"capabilities": ["completion"]}})
    with serving(settings=settings) as fake:
        data = _error(session.start(**_run(fake, model="plain")))
    assert data["code"] == "ollama.model-without-tools"
    assert data["details"] == {"model": "plain", "capabilities": ["completion"]}


def test_a_model_ollama_says_nothing_about_is_refused_saying_so(session: Session) -> None:
    settings = Settings(models={"old": {"details": {}}})
    with serving(settings=settings) as fake:
        data = _error(session.start(**_run(fake, model="old")))
    assert data["code"] == "ollama.model-without-tools"
    assert data["details"] == {"model": "old"}
    assert "didn't say" in data["problem"]


# Requirement: The runner always sets the context window


def test_without_context_length_the_window_is_the_default(session: Session) -> None:
    with serving([final("hi")]) as fake:
        session.start(**_run(fake))
        session.until_result()
    assert fake.chats()[0]["options"]["num_ctx"] == DEFAULT_CONTEXT_LENGTH


def test_a_model_with_a_smaller_maximum_gets_its_maximum(session: Session) -> None:
    small = {
        "capabilities": ["tools"],
        "model_info": {"general.architecture": "a", "a.context_length": 4096},
    }
    with serving([final("hi")], Settings(models={"small": small})) as fake:
        session.start(**_run(fake, model="small"))
        session.until_result()
    assert fake.chats()[0]["options"]["num_ctx"] == 4096


def test_a_context_length_the_model_cant_hold_is_refused_naming_the_maximum(
    session: Session,
) -> None:
    with serving() as fake:
        data = _error(session.start(**_run(fake, contextLength=50000)))
    assert data["code"] == "ollama.invalid-options"
    assert data["details"] == {"where": "options.contextLength"}
    assert "40960" in data["problem"]


# Stopping (design D3)


def test_cancel_while_an_answer_streams_closes_it_and_nothing_follows_the_answer(
    in_process: Session,
) -> None:
    session = in_process
    with serving([Answer([message("a"), Line(b"{}", delay=math.inf)])]) as fake:
        session.start(**_run(fake))
        # Until the answer's first line has come back, not just any transcript record: the runner
        # records its request as "sent" before making it, and a cancel landing between the two
        # rightly sends no request, which left the fake no connection to see closed (#301, #353).
        while not any(_received(m) for m in session.received[2:]):
            session.message()
        assert fake.chats(), "the answer streamed with no request"
        cancel = session.send("run/cancel", {"runId": session.run_id})
        after = session.rest()
        assert session.wait(TIMEOUT) == 0
        assert fake.closed_by_client.wait(CLOSE_SEEN_WITHIN)
    answered = next(i for i, m in enumerate(after) if m.get("id") == cancel)
    assert after[answered + 1 :] == []
    assert runner_module.NOT_STOPPED.encode() not in session.stderr()


def test_cancel_in_the_runners_own_process_closes_the_request_and_the_process_exits(
    session: Session,
) -> None:
    # The cancel tests above run in this process, to patch the stop grace: this one is the real
    # process, which must exit and close its request (load-bound-flakes-sweep N8). Its waits are
    # the allowance's.
    with serving([Answer([Line(b"{}", delay=math.inf)])]) as fake:
        session.start(**_run(fake))
        _wait_for_the_request(fake)
        session.send("run/cancel", {"runId": session.run_id})
        session.rest()
        assert session.wait(TIMEOUT) == 0
        assert fake.closed_by_client.wait(CLOSE_SEEN_WITHIN)


def test_end_of_input_while_a_request_waits_closes_it_and_the_runner_exits(
    session: Session,
) -> None:
    with serving([Answer([Line(b"{}", delay=math.inf)])]) as fake:
        session.start(**_run(fake))
        _wait_for_the_request(fake)
        session.close_stdin()
        session.rest()
        assert session.wait() == 0
        assert fake.closed_by_client.wait(CLOSE_SEEN_WITHIN)


def test_cancel_while_ollama_has_sent_nothing_stops_the_conversation_on_its_own(
    in_process: Session,
) -> None:
    # Ollama sends not even a status while it loads a model: the request in flight is closed, and
    # the conversation stops on its own, not abandoned when the grace runs out (ollama-library
    # design D4).
    session = in_process
    with serving([Answer(before_headers=True)]) as fake:
        session.start(**_run(fake))
        _wait_for_the_request(fake)
        session.send("run/cancel", {"runId": session.run_id})
        session.rest()
        assert session.wait(TIMEOUT) == 0
        assert fake.closed_by_client.wait(CLOSE_SEEN_WITHIN)
    assert runner_module.NOT_STOPPED.encode() not in session.stderr()


def test_the_runner_takes_nothing_from_its_environment(workspace: Path) -> None:
    # OLLAMA_HOST would move the endpoint if the runner read it; it's never read (design D10).
    with serving([final("hi")]) as fake:
        running = Session(workspace, {"OLLAMA_HOST": f"127.0.0.1:{_free_port()}"})
        try:
            running.start(runtime=runtime(fake.url))
            events = _events(running.until_result())
            assert events[-1]["status"] == "ok"
            assert len(fake.chats()) == 1
        finally:
            running.kill()
            running.validate_all()


def test_a_runner_started_with_proxy_and_netrc_variables_reaches_ollama_directly_without_a_login(
    workspace: Path, tmp_path: Path
) -> None:
    # Spec: ollama-runner, "Proxy and credential variables in the runner's environment". A proxy
    # that isn't there would refuse every request; a .netrc login would arrive as Basic auth
    # (ollama-library design D3).
    nowhere = f"http://127.0.0.1:{_free_port()}"
    netrc = tmp_path / "netrc"
    netrc.write_text("machine 127.0.0.1 login someone password canary-secret\n", encoding="utf-8")
    netrc.chmod(0o600)
    variables = {
        "HTTP_PROXY": nowhere,
        "HTTPS_PROXY": nowhere,
        "ALL_PROXY": nowhere,
        "http_proxy": nowhere,
        "all_proxy": nowhere,
        "NETRC": str(netrc),
    }
    with serving([final("hi")]) as fake:
        running = Session(workspace, variables)
        try:
            running.start(runtime=runtime(fake.url))
            events = _events(running.until_result())
            assert events[-1]["status"] == "ok"
            assert [r.path for r in fake.requests] == ["/api/version", "/api/show", "/api/chat"]
            for request in fake.requests:
                assert "authorization" not in request.headers
        finally:
            running.kill()
            running.validate_all()


def test_a_tool_call_runs_in_the_workspace_and_its_events_validate(
    session: Session, workspace: Path
) -> None:
    write = calls(tool_call("Write", {"file_path": "out/a.txt", "content": "hello"}))
    with serving([write, final("done")]) as fake:
        session.start(**_run(fake), effects={"write": ["out/**"]})
        events = _events(session.until_result())
    assert (workspace / "out" / "a.txt").read_text(encoding="utf-8") == "hello"
    assert [e["type"] for e in events] == ["init", "tool_call", "tool_result", "turn", "result"]


# Found by a review of the code (troupe-run/troupe#283), each failing before its fix.


def test_a_scratch_directory_that_isnt_there_is_refused_never_acknowledged(
    workspace: Path,
) -> None:
    running = Session(workspace)
    try:
        with serving([final("hi")]) as fake:
            running.initialize()
            params = {
                "runId": running.run_id,
                "direction": "d",
                "workspace": str(workspace),
                "options": {},
                "runtime": runtime(fake.url),
                "limits": {"eventMaxBytes": 65536},
                "effects": {"write": [], "delete": [], "move": []},
                "scratch": str(workspace.parent / "no-such-scratch"),
                "onContextFull": "fail",
            }
            data = _error(running.request("run/start", params))
            assert data["code"] == "runner.invalid-params"
            assert "scratch" in data["fix"]
            running.close_stdin()
            assert running.rest() == []
            assert running.wait() == 0
    finally:
        running.kill()
        running.validate_all()


@pytest.mark.parametrize("endpoint", ["http://[:]", "http://[1.2.3.4]:11434"])
def test_a_bracketed_endpoint_that_isnt_an_address_is_unreachable_not_a_crash(
    session: Session, endpoint: str
) -> None:
    data = _error(session.start(runtime=runtime(endpoint)))
    assert data["code"] == "ollama.unreachable"
    assert "isn't an address" in data["problem"]


AFTER_DEADLINE = 6.0
"""Seconds past the preflight deadline for the runner to refuse and the test to read it. Timed from
the first preflight request, not from starting the runner, so a slow start doesn't count (#354).
It must stay under the 8 s a second deadline would add (the version's delay), or the test could no
longer tell one shared deadline from two."""


@pytest.mark.timing_sensitive
def test_both_preflight_requests_share_one_deadline(session: Session) -> None:
    # The version comes late, then the model never: with a limit for each request the refusal
    # would take nearly twice the limit; with one deadline for both it takes the limit.
    late = PREFLIGHT_TIMEOUT_SECONDS * 0.8
    assert late > AFTER_DEADLINE  # else two deadlines would pass too
    slow = Settings(version_delay=late, silent_show=True)
    with serving(settings=slow) as fake:
        data = _error(session.start(**_run(fake)))
        refused = time.monotonic()
        first = min(request.at for request in fake.requests)
    assert data["code"] == "ollama.unreachable"
    took = refused - first
    assert took < PREFLIGHT_TIMEOUT_SECONDS + AFTER_DEADLINE, f"refused {took:.1f}s after preflight"


def test_a_protocol_version_of_false_isnt_version_0(session: Session) -> None:
    session.refused.add(1)  # the contract's schema refuses it too
    data = _error(session.initialize([False]))
    assert data["code"] == "runner.unsupported-version"


def test_a_lone_surrogate_from_ollama_leaves_no_gap_in_the_events(session: Session) -> None:
    # json.loads turns the \ud800 escape into a lone surrogate, which can't be UTF-8.
    answer = Answer(
        [b'{"message":{"role":"assistant","content":"x\\ud800y"},"done":false}', done()]
    )
    with serving([answer]) as fake:
        session.start(**_run(fake))
        events = _events(session.until_result())
    assert [event["seq"] for event in events] == list(range(len(events)))
    assert events[-1]["status"] == "ok"


@pytest.mark.parametrize(
    "answer",
    [
        Answer(status=400, body=b'{"error": "bad input x\\ud800y"}'),
        Answer(
            [
                b'{"message":{"role":"assistant","content":"x\\ud800y","thinking":"t\\udfff"},'
                b'"done":false}',
                done(),
            ]
        ),
    ],
    ids=["error body", "content and thinking"],
)
def test_no_message_the_runner_writes_holds_a_lone_surrogate(
    session: Session, answer: Answer
) -> None:
    # The contract's strings are Unicode text, and the host refuses a lone surrogate (#311,
    # host-robustness design D3), so none of Ollama's \ud800 escapes may reach the runner's lines.
    with serving([answer]) as fake:
        session.start(**_run(fake))
        messages = session.until_result()
    assert messages[-1]["params"]["type"] == "result"
    assert [p.lone_surrogate(message) for message in messages] == [None] * len(messages)


# Requirement: A second initialize is refused (host-robustness design D4, #356)

SECOND_INITIALIZE = {
    "protocolVersions": [0],
    "host": {"name": "test", "version": "1"},
    "capabilities": [],
}
"""A second initialize offering no capabilities, after one that offered transcript-kinds."""


def test_a_second_initialize_mid_run_is_refused_and_every_record_keeps_its_kind(
    session: Session,
) -> None:
    with serving([calls(tool_call("Glob", {"pattern": "*"})), final("done")]) as fake:
        session.start(**_run(fake))
        second = session.request("initialize", SECOND_INITIALIZE)
        messages = session.until_result()
    assert _error(second)["code"] == "runner.already-initialized"
    records = [m["params"] for m in messages if m.get("method") == "run/transcript"]
    assert records
    assert all("kind" in record for record in records)
    assert messages[-1]["params"]["status"] == "ok"


# Requirement: A message's strings are Unicode text: each replacement is recorded
# (host-robustness design D3b)


def _replacement_recorded(events: list[dict[str, Any]]) -> dict[str, Any]:
    """The context event that records a lone surrogate replaced with U+FFFD: just before the first
    event holding U+FFFD, kind other, by runner; ``seq`` gapless; no lone surrogate anywhere
    (host-robustness design D3b)."""
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert all(p.lone_surrogate(e) is None for e in events)
    first = next(i for i, e in enumerate(events) if "\ufffd" in json.dumps(e, ensure_ascii=False))
    context = events[first - 1]
    assert (context["type"], context["kind"], context["by"]) == ("context", "other", "runner")
    assert "wasn't Unicode" in context["message"]
    assert "replaced with U+FFFD" in context["message"]
    return context


@pytest.mark.parametrize(
    ("answer", "where"),
    [
        (
            Answer(status=400, body=b'{"error": "bad input x\\ud800y"}'),
            "the result event's message",
        ),
        (
            Answer(
                [b'{"message":{"role":"assistant","content":"x\\ud800y"},"done":false}', done()]
            ),
            "Ollama's answer",
        ),
    ],
    ids=["error body", "answer"],
)
def test_a_lone_surrogate_from_ollama_is_recorded_in_a_context_event(
    session: Session, answer: Answer, where: str
) -> None:
    with serving([answer]) as fake:
        session.start(**_run(fake))
        events = _events(session.until_result())
    context = _replacement_recorded(events)
    assert f"1 lone surrogate in {where} was replaced" in context["message"]


def test_offered_step_tools_it_accepts_them_beside_transcript_kinds(workspace: Path) -> None:
    accepted, _ = _transcript(["transcript-kinds", "step-tools"], workspace)
    assert accepted == ["transcript-kinds", "step-tools"]
