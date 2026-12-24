"""The runner as troupe runs it: a process speaking the contract over standard input and output,
against the fake endpoint (spec: openai-runner; design D5). Every run uses TEST_LIMITS unless a
test says why not (design D7).

Its tests that stay in their own process are in unit/test_openai_runner_unit.py."""

import base64
import json
import queue
import threading
from collections.abc import Iterator
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

from fake_endpoint import (
    FakeEndpoint,
    Gate,
    Hold,
    Reply,
    error_reply,
    event,
    response,
    sse,
    text_reply,
    tool_reply,
)
from openai_harness import (
    CANARY,
    TEST_LIMITS,
    TIMEOUT,
    Session,
)
from troupe_plugin_sdk import runner as p
from troupe_runner_openai import runner as runner_module

MASKED_ECHO = "sk-cana*********6789"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    path = tmp_path / "workspace"
    path.mkdir()
    return path


@pytest.fixture
def sessions() -> Iterator[list[Session]]:
    started: list[Session] = []
    yield started
    for session in started:
        session.kill()


def _session(
    sessions: list[Session],
    workspace: Path,
    credential: str | None = CANARY,
    env: dict[str, str] | None = None,
    capabilities: list[str] | None = None,
) -> Session:
    session = Session(workspace, credential, env, capabilities)
    sessions.append(session)
    return session


def _events(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m["params"] for m in messages if m.get("method") == "run/event"]


def _handshake(session: Session) -> dict[str, Any]:
    """The runner's answer to initialize."""
    return next(m for m in session.received if "capabilities" in m.get("result", {}))


def _records(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each run/transcript notification's params: its record, kind and encoding."""
    return [m["params"] for m in messages if m.get("method") == "run/transcript"]


# The handshake and init


def test_the_runner_names_itself_openai(sessions: list[Session], workspace: Path) -> None:
    answer = _session(sessions, workspace).initialize()
    assert answer["result"]["runner"] == {
        "name": "openai",
        "version": version("troupe-runner-openai"),
    }


def test_init_comes_first_naming_the_engine_the_model_the_tools_and_checked(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _session(sessions, workspace)
        assert "result" in session.start(fake.endpoint, model="fake-model")
        events = _events(session.until_result())
    init = events[0]
    assert (init["seq"], init["type"], init["effects"]) == (0, "init", "checked")
    assert init["engine"] == {"name": "responses", "model": "fake-model"}
    assert init["tools"] == ["Read", "Write", "Edit", "Glob", "Grep", "Delete", "Move"]
    assert [e["seq"] for e in events] == list(range(len(events)))


def test_a_whole_run_ends_ok_shuts_down_cleanly_and_every_message_is_valid(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint(
        [tool_reply([("c1", "Glob", {"pattern": "*"})]), text_reply("Done.")]
    ) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        result = _events(session.until_result())[-1]
        assert session.shutdown() == 0
    assert (result["status"], result["message"]) == ("ok", "Done.")
    session.validate_all()


# What run/start refuses, before any request


@pytest.mark.parametrize(
    ("options", "code"),
    [
        ({"endpoint": "https://elsewhere.example/v1", **TEST_LIMITS}, "openai.unknown-option"),
        ({"maxTurns": 0}, "openai.invalid-options"),
    ],
)
def test_bad_options_are_refused_before_any_request(
    sessions: list[Session], workspace: Path, options: dict[str, Any], code: str
) -> None:
    with FakeEndpoint() as fake:
        session = _session(sessions, workspace)
        answer = session.start(fake.endpoint, options, own_limits="refused before any request")
        assert fake.requests == []
    assert answer["error"]["data"]["code"] == code


def test_a_run_start_without_a_runtime_is_refused(sessions: list[Session], workspace: Path) -> None:
    answer = _session(sessions, workspace, credential=None).start(None)
    assert answer["error"]["data"]["code"] == "openai.no-runtime"


def test_plain_http_to_another_host_with_a_credential_is_refused(
    sessions: list[Session], workspace: Path
) -> None:
    answer = _session(sessions, workspace).start("http://models.example.com/v1")
    assert answer["error"]["data"]["code"] == "openai.insecure-endpoint"
    assert answer["error"]["data"]["details"] == {"endpoint": "http://models.example.com/v1"}


def test_a_credential_the_runtime_doesnt_mention_is_refused_without_its_value(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint() as fake:
        session = _session(
            sessions, workspace, credential=None, env={"TROUPE_RUNTIME_CREDENTIAL": CANARY}
        )
        answer = session.start(fake.endpoint)
        assert fake.requests == []
    assert answer["error"]["data"]["code"] == "openai.credential-mismatch"
    assert CANARY not in json.dumps(answer)


def test_a_key_read_with_its_line_ending_is_refused_without_any_part_of_it(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint() as fake:
        session = _session(sessions, workspace, credential=CANARY + "\r\n")
        answer = session.start(fake.endpoint)
        assert fake.requests == []
    assert answer["error"]["data"]["code"] == "openai.malformed-credential"
    assert CANARY[:8] not in json.dumps(answer)


def test_a_key_holding_a_character_outside_ascii_is_refused_before_any_request(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint() as fake:
        session = _session(sessions, workspace, credential="sk-test-€" + CANARY)
        answer = session.start(fake.endpoint)
        assert fake.requests == []
    assert answer["error"]["data"]["code"] == "openai.malformed-credential"
    assert CANARY[:8] not in json.dumps(answer)


def test_a_second_run_start_is_refused_and_the_first_run_goes_on(
    sessions: list[Session], workspace: Path
) -> None:
    # The first run's reply waits at a gate until the second run/start has been refused, so the
    # refusal lands while the first run's request is in flight on every run (#392; design D2).
    opened = threading.Event()
    with FakeEndpoint([text_reply("Done.", gate=Gate(opened))]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        assert fake.wait_for_requests(1, REQUEST_WITHIN), "the runner never sent its request"
        second = session.request("run/start", session.sent[-1]["params"])
        opened.set()
        try:
            result = _events(session.until_result())[-1]
        except queue.Empty:
            pytest.fail(f"the first run sent no result within {TIMEOUT:g} s")
    assert second["error"]["data"]["code"] == "runner.already-started"
    assert result["status"] == "ok"


# The credential and the transcript


def test_the_transcript_is_the_exchange_with_kinds_and_no_request_header(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        records = _records(session.until_result())
        answer = _handshake(session)
        assert json.loads(records[0]["record"]) == fake.requests[0].json()
    assert answer["result"]["capabilities"] == ["transcript-kinds"]
    assert [r["kind"] for r in records[:2]] == ["sent", "note"]
    assert {r["kind"] for r in records[2:]} == {"received"}
    assert all("authorization" not in json.dumps(r).lower() for r in records)


def test_offered_no_capability_it_sends_the_same_records_without_a_kind(
    sessions: list[Session], workspace: Path
) -> None:
    runs = []
    for capabilities in (["transcript-kinds"], []):
        with FakeEndpoint([text_reply("Done.")]) as fake:
            session = _session(sessions, workspace, capabilities=capabilities)
            session.start(fake.endpoint)
            runs.append((_handshake(session), _records(session.until_result())))
    (_, with_kinds), (answer, without) = runs
    assert answer["result"]["capabilities"] == []
    assert all("kind" not in r for r in without)
    assert [r["record"] for r in without] == [r["record"] for r in with_kinds]


def test_a_401_that_echoes_part_of_the_key_is_masked_in_the_result_and_transcript(
    sessions: list[Session], workspace: Path
) -> None:
    reply = error_reply(401, f"Incorrect API key provided: {MASKED_ECHO}.", code="invalid_api_key")
    with FakeEndpoint([reply]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        messages = session.until_result()
        assert fake.requests[0].headers["authorization"] == f"Bearer {CANARY}"
    result = _events(messages)[-1]
    assert result["status"] == "error"
    assert "Incorrect API key provided: [credential]." in result["message"]
    body = next(r for r in _records(messages) if r["record"].startswith('{"error"'))
    assert body["kind"] == "received"
    assert "[credential]" in body["record"]
    assert MASKED_ECHO not in json.dumps(messages)


def test_a_body_that_isnt_utf_8_is_sent_as_base64_with_the_credential_masked_first(
    sessions: list[Session], workspace: Path
) -> None:
    body = b"\xff refused " + CANARY.encode() + b" \xfe"
    with FakeEndpoint([Reply(400, body=body)]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        records = _records(session.until_result())
    [binary] = [r for r in records if r.get("encoding") == "base64"]
    assert binary["kind"] == "received"
    assert base64.b64decode(binary["record"]) == b"\xff refused [credential] \xfe"


SCRIPTS: dict[str, list[Reply]] = {
    "success": [tool_reply([("c1", "Glob", {"pattern": "*"})]), text_reply(f"done {CANARY}")],
    "rejected": [error_reply(401, f"Incorrect API key provided: {MASKED_ECHO}.")],
    # Retry-After: 0 keeps every retry until they run out, without the real backoff between them.
    "server errors": [error_reply(500, f"boom {CANARY}", headers=[("Retry-After", "0")])] * 5,
    "quota": [error_reply(429, f"quota for {CANARY}", code="insufficient_quota")],
    "redirect": [Reply(307, headers=[("Location", f"https://x.example/{CANARY}")])],
    "tool echo": [
        tool_reply([("c1", "Read", {"file_path": f"{CANARY}.txt"})]),
        text_reply("ok"),
    ],
    # A finished event that isn't JSON: the result quotes its start, so the canary is in it.
    "wrong shape": [Reply(lines=[f"data: not json {CANARY}", ""])],
    # A 200 that isn't a stream: the result quotes its body, and the transcript records it.
    "not a stream": [
        Reply(200, body=json.dumps({"error": {"message": f"for {MASKED_ECHO}"}}).encode())
    ],
}


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_credential_is_nowhere_in_what_the_runner_writes_however_the_run_ends(
    sessions: list[Session], workspace: Path, name: str
) -> None:
    with FakeEndpoint(SCRIPTS[name]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        session.until_result()
        session.shutdown()
        assert all(r.headers.get("authorization") == f"Bearer {CANARY}" for r in fake.requests)
    written = b"".join(session.raw) + session.stderr()
    for secret in (CANARY, MASKED_ECHO, CANARY[:-1]):
        assert secret.encode() not in written


# Stopping

HELD = Reply(
    lines=sse([event("response.created", response=response([], status="in_progress")), Hold()])
)
"""A response the service has started, then holds open: a well-formed first event, then nothing,
so the runner is still reading it when it's stopped."""

STOPPED_WITHIN = TIMEOUT
"""Seconds from a stop to the held request's connection closing: the shared allowance. That the
stop, not a wait for the worker, ended it is shown by the runner's own diagnosis
(load-bound-flakes-sweep N7)."""

REQUEST_WITHIN = TIMEOUT
"""Seconds from the runner's init to its first request reaching the fake, on a slow machine. The
stop tests wait for the request rather than sleeping, so they stop a request that's really in
flight however long it took to send (#359)."""


def _abandoned_in_flight(session: Session) -> None:
    """The stop ended the process to abandon the request in flight, as design D8 says, rather
    than waiting for its worker: the runner's own diagnosis says which, where a clock would also
    count what load took (load-bound-flakes-sweep N7)."""
    stderr = session.stderr()
    assert runner_module.ABANDONING_IN_FLIGHT.encode() in stderr, stderr
    assert runner_module.NOT_STOPPED.encode() not in stderr, stderr


def test_cancel_during_a_held_response_closes_it_and_exits_without_a_result(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([HELD]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        assert session.message()["params"]["type"] == "init"
        assert fake.wait_for_requests(1, REQUEST_WITHIN), "the runner never sent its request"
        assert len(fake.requests) == 1
        assert not fake.wait_for_client_to_close(0), "the request ended before the cancel"
        answer = session.request("run/cancel", {"runId": session.run_id})
        assert fake.wait_for_client_to_close(STOPPED_WITHIN)
        rest = session.rest()
        code = session.wait()
    assert answer["result"] == {}
    _abandoned_in_flight(session)
    assert all(e["type"] != "result" for e in _events(rest))
    assert code == 0
    session.validate_all()


def test_end_of_input_mid_run_stops_the_request_and_exits(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([HELD]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        session.message()
        assert fake.wait_for_requests(1, REQUEST_WITHIN), "the runner never sent its request"
        assert len(fake.requests) == 1
        assert not fake.wait_for_client_to_close(0), "the request ended before end of input"
        session.close_stdin()
        assert fake.wait_for_client_to_close(STOPPED_WITHIN)
        assert session.wait() == 0
    _abandoned_in_flight(session)


# Requirement: A second initialize is refused (host-robustness design D4, #356)

SECOND_INITIALIZE = {
    "protocolVersions": [0],
    "host": {"name": "test", "version": "1"},
    "capabilities": [],
}
"""A second initialize offering no capabilities, after one that offered transcript-kinds."""


def test_a_second_initialize_mid_run_is_refused_and_every_record_keeps_its_kind(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        second = session.request("initialize", SECOND_INITIALIZE)
        messages = session.until_result()
    assert second["error"]["data"]["code"] == "runner.already-initialized"
    records = _records(messages)
    assert records
    assert all("kind" in record for record in records)
    assert _events(messages)[-1]["status"] == "ok"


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


def test_a_lone_surrogate_in_streamed_text_is_recorded_in_a_context_event(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([text_reply("x\ud800y")]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        events = _events(session.until_result())
    context = _replacement_recorded(events)
    # The text comes twice: in its delta and in the final response.
    assert "2 lone surrogates in the Responses API's answer were replaced" in context["message"]
    assert events[-1]["status"] == "ok"


def test_an_error_body_holding_a_lone_surrogate_ends_with_its_own_reason_and_is_recorded(
    sessions: list[Session], workspace: Path
) -> None:
    # Review of #437: the error's message is read as Unicode text, so the run ends for the
    # service's reason, not as a runner failure.
    with FakeEndpoint([error_reply(401, "bad key x\ud800y")]) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        events = _events(session.until_result())
    assert (events[-1]["status"], events[-1]["reason"]) == ("error", "authentication")
    context = _replacement_recorded(events)
    assert "1 lone surrogate in the Responses API's error was replaced" in context["message"]


# Requirement: troupe's own runners offer the step tools through the SDK (spec: step-tools)


def test_offered_step_tools_it_accepts_offers_steps_and_output_and_sends_the_output_set(
    sessions: list[Session], workspace: Path
) -> None:
    output = ("c1", "Output", {"name": "pr", "value": 12})
    with FakeEndpoint([tool_reply([output]), text_reply("Done.")]) as fake:
        session = _session(sessions, workspace, capabilities=["transcript-kinds", "step-tools"])
        session.start(fake.endpoint, outputs={"pr": {"type": "number"}})
        events = _events(session.until_result())
        offered = [tool["name"] for tool in fake.requests[0].json()["tools"]]
    assert _handshake(session)["result"]["capabilities"] == ["transcript-kinds", "step-tools"]
    assert events[0]["tools"][-2:] == ["Steps", "Output"]
    assert offered[-2:] == ["Steps", "Output"]
    result = events[-1]
    assert (result["type"], result["status"]) == ("result", "ok")
    assert result["outputs"] == {"pr": {"type": "number", "value": 12}}
    session.validate_all()


def test_not_offered_step_tools_it_offers_neither_and_sends_no_outputs(
    sessions: list[Session], workspace: Path
) -> None:
    output = ("c1", "Output", {"name": "pr", "value": 12})
    with FakeEndpoint([tool_reply([output]), text_reply("Done.")]) as fake:
        session = _session(sessions, workspace, capabilities=["transcript-kinds"])
        session.start(fake.endpoint, outputs={"pr": {"type": "number"}})
        events = _events(session.until_result())
        offered = [tool["name"] for tool in fake.requests[0].json()["tools"]]
    assert "Steps" not in offered
    assert "Output" not in offered
    assert not {"Steps", "Output"} & set(events[0]["tools"])
    [refused] = [event for event in events if event["type"] == "tool_result"]
    assert refused["isError"] is True
    assert "outputs" not in events[-1]


# Requirement: an agent chooses its step's exit with Finish (step-exits design D3)


def test_offered_exits_it_offers_finish_and_sends_the_exit_chosen(
    sessions: list[Session], workspace: Path
) -> None:
    # step-exits design D3: with run/start's exits, Finish is offered, its exit one of them, and
    # the result carries the exit the model chose with it, and why.
    finish = ("c1", "Finish", {"exit": "reject", "reason": "The tests fail."})
    with FakeEndpoint([tool_reply([finish]), text_reply("Done.")]) as fake:
        session = _session(sessions, workspace, capabilities=["transcript-kinds", "step-tools"])
        session.start(fake.endpoint, exits=["done", "reject"])
        events = _events(session.until_result())
        tools = fake.requests[0].json()["tools"]
    assert events[0]["tools"][-2:] == ["Steps", "Finish"]
    [offered] = [tool for tool in tools if tool["name"] == "Finish"]
    assert offered["parameters"]["properties"]["exit"]["enum"] == ["done", "reject"]
    result = events[-1]
    assert (result["type"], result["status"]) == ("result", "ok")
    assert result["exit"] == {"exit": "reject", "reason": "The tests fail."}
    session.validate_all()


def test_without_exits_it_offers_no_finish_and_without_a_call_sends_no_exit(
    sessions: list[Session], workspace: Path
) -> None:
    # step-exits design D3: Finish only with run/start's exits; a run that never calls it sends
    # no exit, so troupe reads it as choosing none.
    capabilities = ["transcript-kinds", "step-tools"]
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _session(sessions, workspace, capabilities=capabilities)
        session.start(fake.endpoint)
        events = _events(session.until_result())
        offered = [tool["name"] for tool in fake.requests[0].json()["tools"]]
    assert "Finish" not in offered
    assert "Finish" not in events[0]["tools"]
    assert "exit" not in events[-1]
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _session(sessions, workspace, capabilities=capabilities)
        session.start(fake.endpoint, exits=["done", "reject"])
        events = _events(session.until_result())
        offered = [tool["name"] for tool in fake.requests[0].json()["tools"]]
    assert "Finish" in offered
    assert (events[-1]["status"], "exit" in events[-1]) == ("ok", False)
    session.validate_all()
