"""The runner as troupe runs it: a process speaking the contract over standard input and output,
against the fake Messages API (spec: anthropic-runner; design D4, D6, D9, D11). Every run uses
TEST_LIMITS unless a test says why not.

Its tests that stay in their own process are in unit/test_anthropic_runner_unit.py."""

import json
import threading
import time
from collections.abc import Iterator
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

from anthropic_harness import CANARY, TEST_LIMITS, TIMEOUT, InProcessSession, Session
from fake_messages import (
    FakeEndpoint,
    Gate,
    Hold,
    Reply,
    error_reply,
    sse,
    start,
    stream_error_reply,
    text_reply,
    tool_reply,
)
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.tools import Tools
from troupe_runner_anthropic import runner as runner_module

MASKED_ECHO = "sk-ant-ca*********6789"
"""How a 401 may quote the canary with part of it hidden."""

STOPPED_WITHIN = TIMEOUT
"""Seconds from a stop to the held request's connection closing: the shared allowance. That the
stop, not a wait for the worker, ended it is shown by the runner's own diagnosis
(load-bound-flakes-sweep N7)."""

REQUEST_WITHIN = TIMEOUT
"""Seconds from run/start to its first request reaching the fake, on a slow machine. The stop
tests wait for the request rather than sleeping, so they stop a request that's really in flight."""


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


def _in_process(
    sessions: list[Session],
    workspace: Path,
    credential: str | None = CANARY,
    env: dict[str, str] | None = None,
    capabilities: list[str] | None = None,
) -> Session:
    """The runner on a thread of this process, with the same messages (#587's test layers): for
    claims that need no process exit, no process environment and no fresh interpreter."""
    session = InProcessSession(workspace, credential, env, capabilities)
    sessions.append(session)
    return session


def _events(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m["params"] for m in messages if m.get("method") == "run/event"]


def _records(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each run/transcript notification's params: its record, kind and encoding."""
    return [m["params"] for m in messages if m.get("method") == "run/transcript"]


def _handshake(session: Session) -> dict[str, Any]:
    """The runner's answer to initialize."""
    return next(m for m in session.received if "capabilities" in m.get("result", {}))


# Requirement: The Anthropic runner is a self-contained plugin


def test_the_runner_names_itself_anthropic_with_its_packages_version(
    sessions: list[Session], workspace: Path
) -> None:
    session = _session(sessions, workspace)
    answer = session.initialize()
    assert answer["result"]["runner"] == {
        "name": "anthropic",
        "version": version("troupe-runner-anthropic"),
    }
    session.close_stdin()
    session.wait()
    session.validate_all()


def test_init_comes_first_naming_the_messages_engine_the_model_the_tools_and_checked(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _in_process(sessions, workspace)
        assert "result" in session.start(fake.endpoint, model="small-model")
        events = _events(session.until_result())
        assert [r.json()["model"] for r in fake.requests] == ["small-model"]
    init = events[0]
    assert (init["seq"], init["type"], init["effects"]) == (0, "init", "checked")
    assert init["runner"]["name"] == "anthropic"
    assert init["engine"] == {"name": "messages", "model": "small-model"}
    assert init["tools"] == [t.name for t in Tools.definitions()]
    assert [e["seq"] for e in events] == list(range(len(events)))
    session.validate_all()


def test_a_whole_run_ends_ok_shuts_down_cleanly_and_every_message_is_valid(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint(
        [tool_reply([("t1", "Glob", {"pattern": "*"})]), text_reply("Done.")]
    ) as fake:
        session = _session(sessions, workspace)
        session.start(fake.endpoint)
        result = _events(session.until_result())[-1]
        assert session.shutdown() == 0
        assert [(r.method, r.path) for r in fake.requests] == [("POST", "/v1/messages")] * 2
    assert (result["status"], result["message"]) == ("ok", "Done.")
    session.validate_all()


# What run/start refuses, before any request (design D6)


@pytest.mark.parametrize(
    ("options", "code", "where"),
    [
        (
            {"endpoint": "https://elsewhere.example", **TEST_LIMITS},
            "anthropic.unknown-option",
            "options.endpoint",
        ),
        (
            {"troupeConformanceUnknownOption": 1, **TEST_LIMITS},
            "anthropic.unknown-option",
            "options.troupeConformanceUnknownOption",
        ),
        (
            {"maxOutputTokens": 0, **TEST_LIMITS},
            "anthropic.invalid-options",
            "options.maxOutputTokens",
        ),
        (
            {"contextWindow": "big", **TEST_LIMITS},
            "anthropic.invalid-options",
            "options.contextWindow",
        ),
    ],
)
def test_bad_options_are_refused_naming_the_option_before_any_request(
    sessions: list[Session], workspace: Path, options: dict[str, Any], code: str, where: str
) -> None:
    with FakeEndpoint() as fake:
        session = _session(sessions, workspace)
        answer = session.start(fake.endpoint, options, valid=False)
        session.close_stdin()
        session.wait()
        assert fake.requests == []
    data = answer["error"]["data"]
    assert (data["code"], data["details"]["where"]) == (code, where)
    session.validate_all()


def test_a_run_start_without_a_runtime_is_refused_saying_to_name_one(
    sessions: list[Session], workspace: Path
) -> None:
    session = _session(sessions, workspace, credential=None)
    answer = session.start(None)
    data = answer["error"]["data"]
    assert data["code"] == "anthropic.no-runtime"
    assert "runtime" in data["fix"]
    session.validate_all()


def test_an_openai_style_base_is_refused_naming_the_endpoint_to_use_before_any_request(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint() as fake:
        session = _session(sessions, workspace)
        answer = session.start(fake.endpoint + "/v1")
        session.close_stdin()
        session.wait()
        assert fake.requests == []
    data = answer["error"]["data"]
    assert (data["code"], data["details"]["where"]) == (
        "anthropic.unsupported-endpoint",
        "runtime.endpoint",
    )
    assert f"{fake.endpoint}." in data["fix"]
    assert "/v1/messages" in data["problem"]


def test_plain_http_to_another_host_with_a_credential_is_refused(
    sessions: list[Session], workspace: Path
) -> None:
    answer = _session(sessions, workspace).start("http://models.example.com")
    data = answer["error"]["data"]
    assert data["code"] == "anthropic.insecure-endpoint"
    assert data["details"] == {"endpoint": "http://models.example.com"}


@pytest.mark.parametrize(
    ("credential", "env"),
    [
        (None, {"TROUPE_RUNTIME_CREDENTIAL": CANARY}),  # run/start says none; the variable is set
        ("", {}),  # run/start says one; the variable is empty
    ],
    ids=["unmentioned", "missing"],
)
def test_a_credential_run_start_and_the_environment_disagree_on_is_refused_without_its_value(
    sessions: list[Session],
    workspace: Path,
    credential: str | None,
    env: dict[str, str],
) -> None:
    with FakeEndpoint() as fake:
        session = _session(sessions, workspace, credential=credential, env=env)
        answer = session.start(fake.endpoint)
        session.close_stdin()
        session.wait()
        assert fake.requests == []
    assert answer["error"]["data"]["code"] == "anthropic.credential-mismatch"
    assert CANARY[:8] not in json.dumps(answer)


@pytest.mark.parametrize("credential", [CANARY + "\r\n", "sk-ant-€" + CANARY])
def test_a_malformed_key_is_refused_without_any_part_of_it_before_any_request(
    sessions: list[Session], workspace: Path, credential: str
) -> None:
    with FakeEndpoint() as fake:
        session = _session(sessions, workspace, credential=credential)
        answer = session.start(fake.endpoint)
        session.close_stdin()
        session.wait()
        assert fake.requests == []
    data = answer["error"]["data"]
    assert (data["code"], data["details"]["where"]) == (
        "anthropic.malformed-credential",
        "TROUPE_RUNTIME_CREDENTIAL",
    )
    assert CANARY[:8] not in json.dumps(answer)


# Requirement: The credential goes only in the Authorization header; A service's echo of the
# credential is masked (spec: anthropic-runner-service)

SCRIPTS: dict[str, list[Reply]] = {
    "success": [tool_reply([("t1", "Glob", {"pattern": "*"})]), text_reply(f"done {CANARY}")],
    "rejected": [error_reply(401, f"invalid x-api-key: {MASKED_ECHO}", "authentication_error")],
    # Retry-After: 0 keeps every retry until they run out, without the real backoff between them.
    "server errors": [error_reply(500, f"boom {CANARY}", "api_error", [("Retry-After", "0")])] * 5,
    "billing": [error_reply(402, f"no credit for {CANARY}", "billing_error")],
    "redirect": [Reply(307, headers=[("Location", f"https://x.example/{CANARY}")], body=b"")],
    "tool echo": [
        tool_reply([("t1", "Read", {"file_path": f"{CANARY}.txt"})], text=f"reading {CANARY}"),
        text_reply("ok"),
    ],
    "stream error": [
        Reply(
            lines=sse(
                [
                    start(),
                    {
                        "type": "error",
                        "error": {"type": "invalid_request_error", "message": CANARY},
                    },
                ]
            )
        )
    ],
    # An event that isn't JSON: the result quotes the parser's words, the transcript the event. The
    # event line comes first: the library drops a bare `data:` line, and the run would then retry as
    # a network error until the fake has no reply left, ending `server` (#587's audit).
    "not json": [
        Reply(lines=[*sse([start()]), "event: message_delta", f"data: not json {CANARY}", ""])
    ],
    # A 200 that isn't a stream: the transcript records its body.
    "not a stream": [Reply(200, body=json.dumps({"error": f"for {MASKED_ECHO}"}).encode())],
}
ENDS: dict[str, tuple[str, str | None]] = {
    "success": ("ok", None),
    "rejected": ("error", "authentication"),
    "server errors": ("error", "server"),
    "billing": ("error", "quota"),
    "redirect": ("error", "configuration"),
    "tool echo": ("ok", None),
    "stream error": ("error", "other"),
    "not json": ("error", "engine"),
    "not a stream": ("error", "configuration"),
}
"""How each script ends the run: so each ending is shown to reach the path it's named for."""


def _ended_as_named(name: str, result: dict[str, Any]) -> None:
    assert (result["status"], result.get("reason")) == ENDS[name], (name, result)


def test_each_ending_is_checked_to_reach_the_path_it_is_named_for() -> None:
    # What the "not json" script ended as while it was a bare `data:` line (#587's audit): retried
    # as a network error, then given up on as the fake's HTTP 500s. The check refuses it.
    with pytest.raises(AssertionError):
        _ended_as_named("not json", {"status": "error", "reason": "server"})
    assert set(ENDS) == set(SCRIPTS)


PROCESS_ENDINGS = {"success"}
"""The ending run as a process: the library reads ANTHROPIC_LOG from the process's environment."""


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_credential_is_only_in_authorization_and_nowhere_the_runner_writes_however_it_ends(
    sessions: list[Session], workspace: Path, name: str
) -> None:
    with FakeEndpoint(SCRIPTS[name]) as fake:
        # One ending as a process, with the library's debug logging on in its environment; the
        # rest in this process, where the runner's masking of what it writes is the same code.
        make = _session if name in PROCESS_ENDINGS else _in_process
        session = make(sessions, workspace, env={"ANTHROPIC_LOG": "debug"})
        session.start(fake.endpoint)
        messages = session.until_result()
        assert session.shutdown() == 0
        requests = fake.requests
    assert requests
    _ended_as_named(name, _events(messages)[-1])
    for request in requests:
        assert request.headers["authorization"] == f"Bearer {CANARY}"
        others = {k: v for k, v in request.headers.items() if k != "authorization"}
        assert CANARY not in json.dumps(others)
    written = b"".join(session.raw) + session.stderr()
    for secret in (CANARY, MASKED_ECHO, CANARY[:-1]):
        assert secret.encode() not in written
    session.validate_all()


def test_without_a_credential_requests_carry_neither_authorization_nor_x_api_key(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _in_process(sessions, workspace, credential=None)
        session.start(fake.endpoint)
        session.until_result()
        (request,) = fake.requests
    assert "authorization" not in request.headers
    assert "x-api-key" not in request.headers


def test_a_401_that_quotes_part_of_the_key_is_masked_in_the_result_and_the_transcript(
    sessions: list[Session], workspace: Path
) -> None:
    reply = error_reply(401, f"invalid x-api-key: {MASKED_ECHO}", "authentication_error")
    with FakeEndpoint([reply]) as fake:
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint)
        messages = session.until_result()
        assert len(fake.requests) == 1
    result = _events(messages)[-1]
    assert (result["status"], result["reason"]) == ("error", "authentication")
    assert "invalid x-api-key: [credential]" in result["message"]
    body = next(r for r in _records(messages) if '"authentication_error"' in r["record"])
    assert body["kind"] == "received"
    assert "[credential]" in body["record"]
    assert MASKED_ECHO not in json.dumps(messages)


def test_an_error_body_that_isnt_utf_8_is_recorded_as_the_library_decoded_it_and_masked(
    sessions: list[Session], workspace: Path
) -> None:
    # The library hands the runner an error body as text it decoded, each byte that isn't UTF-8
    # replaced (design D11: error bodies as the library gives them), so nothing needs base64.
    body = b"\xff refused " + CANARY.encode() + b" \xfe"
    with FakeEndpoint([Reply(400, body=body)]) as fake:
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint)
        messages = session.until_result()
        assert len(fake.requests) == 1
    records = _records(messages)
    assert all("encoding" not in r for r in records)
    (received,) = [r for r in records if r["kind"] == "received"]
    assert received["record"] == "� refused [credential] �"
    assert CANARY not in json.dumps(messages)


# Requirement: The library finds nothing of its own (spec: anthropic-runner-service); The
# library's own logging stays out of the run's output (spec: anthropic-runner)

ENV_KEY = "sk-ant-env-key-canary-987"
ENV_TOKEN = "env-auth-token-canary-987"  # noqa: S105 - a canary, not a secret


def test_the_librarys_variables_in_the_runners_environment_change_nothing(
    sessions: list[Session], workspace: Path, tmp_path: Path
) -> None:
    # An active profile under ANTHROPIC_CONFIG_DIR among them: its token is sent nowhere.
    with FakeEndpoint([text_reply("elsewhere")]) as elsewhere:
        env = {
            "ANTHROPIC_API_KEY": ENV_KEY,
            "ANTHROPIC_AUTH_TOKEN": ENV_TOKEN,
            "ANTHROPIC_BASE_URL": elsewhere.endpoint,
            "ANTHROPIC_CUSTOM_HEADERS": "X-Leak: from-the-environment",
            "ANTHROPIC_LOG": "debug",
            "ANTHROPIC_CONFIG_DIR": str(_active_profile(tmp_path)),
        }
        script = [tool_reply([("t1", "Glob", {"pattern": "*"})]), text_reply("Done.")]
        with FakeEndpoint(script) as fake:
            session = _session(sessions, workspace, credential=None, env=env)
            session.start(fake.endpoint)
            result = _events(session.until_result())[-1]
            assert session.shutdown() == 0
            requests = fake.requests
        assert elsewhere.requests == []
    assert result["status"] == "ok"
    assert len(requests) == 2
    for request in requests:
        assert "authorization" not in request.headers
        assert "x-api-key" not in request.headers
        assert "x-leak" not in request.headers
    for line in session.raw:
        assert json.loads(line)["jsonrpc"] == "2.0"
    stderr = session.stderr()
    for leaked in (b"authorization", b"Authorization", b"x-api-key", b"X-Leak", ENV_KEY.encode()):
        assert leaked not in stderr
    for request in requests:
        assert ENV_TOKEN not in json.dumps(request.headers)
    session.validate_all()


def _active_profile(tmp_path: Path) -> Path:
    """An ANTHROPIC_CONFIG_DIR whose active profile holds a token."""
    config = tmp_path / "anthropic"
    (config / "configs").mkdir(parents=True)
    (config / "credentials").mkdir()
    (config / "active_config").write_text("work", encoding="utf-8")
    (config / "configs" / "work.json").write_text(
        json.dumps({"authentication": {"type": "user_oauth"}}), encoding="utf-8"
    )
    secret = config / "credentials" / "work.json"
    secret.write_text(json.dumps({"access_token": ENV_TOKEN, "expires_at": None}), "utf-8")
    secret.chmod(0o600)
    return config


# Requirement: The transcript is what the library exposes


def test_the_transcript_is_the_params_sent_a_status_note_then_each_event_with_no_request_header(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint)
        records = _records(session.until_result())
        sent = fake.requests[0].json()
    assert _handshake(session)["result"]["capabilities"] == ["transcript-kinds"]
    assert [r["kind"] for r in records[:2]] == ["sent", "note"]
    assert {r["kind"] for r in records[2:]} == {"received"}
    assert json.loads(records[0]["record"]) == {k: v for k, v in sent.items() if k != "stream"}
    assert json.loads(records[1]["record"])["status"] == 200
    assert [json.loads(r["record"])["type"] for r in records[2:]][-1] == "message_stop"
    for record in records:
        lowered = record["record"].lower()
        assert "authorization" not in lowered
        assert "x-api-key" not in lowered
        assert "user-agent" not in lowered


def test_offered_no_capability_it_answers_none_and_sends_the_same_records_without_a_kind(
    sessions: list[Session], workspace: Path
) -> None:
    runs = []
    for capabilities in (["transcript-kinds"], []):
        with FakeEndpoint([text_reply("Done.")]) as fake:
            session = _in_process(sessions, workspace, capabilities=capabilities)
            session.start(fake.endpoint)
            runs.append((_handshake(session), _records(session.until_result())))
            session.shutdown()
            session.validate_all()
    (_, with_kinds), (answer, without) = runs
    assert answer["result"]["capabilities"] == []
    assert all("kind" not in r for r in without)
    assert [r["record"] for r in without] == [r["record"] for r in with_kinds]


# Requirement: Cancel and end of input stop the request in flight

HELD = Reply(lines=sse([start(), Hold()]))
"""A reply the service has started, then holds open: a well-formed first event, then nothing, so
the runner is still reading it when it's stopped."""


def _held(sessions: list[Session], workspace: Path, fake: FakeEndpoint) -> Session:
    """A session whose one request is in flight, held open by the fake."""
    session = _session(sessions, workspace)
    session.start(fake.endpoint)
    assert session.message()["params"]["type"] == "init"
    assert fake.wait_for_requests(1, REQUEST_WITHIN), "the runner never sent its request"
    assert not fake.wait_for_client_to_close(0), "the request ended before the stop"
    return session


def _abandoned_in_flight(session: Session) -> None:
    """The stop ended the process to abandon the request in flight, as design D9 says, rather
    than waiting for its worker: the runner's own diagnosis says which, where a clock would also
    count what load took (load-bound-flakes-sweep N7)."""
    stderr = session.stderr()
    assert runner_module.ABANDONING_IN_FLIGHT.encode() in stderr, stderr
    assert runner_module.NOT_STOPPED.encode() not in stderr, stderr


def test_cancel_during_a_held_reply_closes_it_and_exits_within_the_grace_without_a_result(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([HELD]) as fake:
        session = _held(sessions, workspace, fake)
        answer = session.request("run/cancel", {"runId": session.run_id})
        assert fake.wait_for_client_to_close(STOPPED_WITHIN)
        rest = session.rest()
        code = session.wait(TIMEOUT)
        assert len(fake.requests) == 1
    assert answer["result"] == {}
    _abandoned_in_flight(session)
    assert all(e["type"] != "result" for e in _events([*session.received, *rest]))
    assert code == 0
    session.validate_all()


def test_end_of_input_during_a_held_reply_closes_it_and_exits_within_the_grace(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint([HELD]) as fake:
        session = _held(sessions, workspace, fake)
        session.close_stdin()
        assert fake.wait_for_client_to_close(STOPPED_WITHIN)
        rest = session.rest()
        code = session.wait(TIMEOUT)
        assert len(fake.requests) == 1
    _abandoned_in_flight(session)
    assert all(e["type"] != "result" for e in _events(rest))
    assert code == 0
    session.validate_all()


SLOW_FILES = {f"slow{n}.txt": ("x" * 14 + "\n") * 100 for n in range(20)}
"""Files a Grep for SLOW_PATTERN takes a second or more to search, reading and matching one line
at a time, so the runner's other thread can take a cancel while it runs."""

SLOW_PATTERN = "(x+x+)+y"


def test_a_cancel_while_a_replys_calls_are_carried_out_carries_out_none_after_it(
    sessions: list[Session], workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Three calls: the first writes a.txt, which the test waits for; the second is a slow Grep, in
    # progress when the cancel lands; the third would write b.txt, and mustn't. Between requests the
    # stop waits for the worker: its grace is twice the allowance here, so a worker that stops on
    # its own does so within it however loaded the machine is (load-bound-flakes-sweep N7).
    monkeypatch.setattr(runner_module, "STOP_GRACE_SECONDS", 2 * TIMEOUT)
    for name, text in SLOW_FILES.items():
        (workspace / name).write_text(text, encoding="utf-8")
    calls = [
        ("t1", "Write", {"file_path": "a.txt", "content": "a"}),
        ("t2", "Grep", {"pattern": SLOW_PATTERN}),
        ("t3", "Write", {"file_path": "b.txt", "content": "b"}),
    ]
    opened = threading.Event()
    reply = tool_reply(calls)
    gated = Reply(lines=[Gate(opened), *(reply.lines or [])])
    with FakeEndpoint([gated, text_reply("never asked for")]) as fake:
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint, effects={"write": ["*.txt"]})
        assert fake.wait_for_requests(1, REQUEST_WITHIN), "the runner never sent its request"
        opened.set()
        deadline = time.monotonic() + REQUEST_WITHIN
        while not (workspace / "a.txt").exists():
            assert time.monotonic() < deadline, "the first call was never carried out"
            time.sleep(0.005)
        answer = session.request("run/cancel", {"runId": session.run_id})
        rest = session.rest()
        code = session.wait(TIMEOUT)
        assert len(fake.requests) == 1
    assert answer["result"] == {}
    assert runner_module.NOT_STOPPED.encode() not in session.stderr()
    assert not (workspace / "b.txt").exists()
    assert all(e["type"] != "result" for e in _events([*session.received, *rest]))
    assert code == 0
    session.validate_all()


def test_shutdown_after_the_result_exits_zero_without_another_request(
    sessions: list[Session], workspace: Path
) -> None:
    with FakeEndpoint(
        [stream_error_reply("overloaded_error", "Overloaded"), text_reply("ok")]
    ) as fake:
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint)
        events = _events(session.until_result())
        assert session.shutdown() == 0
        assert len(fake.requests) == 2
    assert [e["type"] for e in events if e["type"] == "retry"] == ["retry"]
    assert events[-1]["status"] == "ok"


def test_importing_the_runner_doesnt_import_the_library_so_the_handshake_isnt_kept_waiting() -> (
    None
):
    # The anthropic package takes about two seconds to import, more on a loaded machine: on the
    # handshake's path it made troupe's conformance checks time out at start under load. The
    # runner imports it in the worker, after run/start is answered (design D9).
    code = (
        "import sys, troupe_runner_anthropic.runner, troupe_runner_anthropic.loop; "
        "assert 'anthropic' not in sys.modules and 'httpx2' not in sys.modules, sorted(sys.modules)"
    )
    import subprocess
    import sys

    done = subprocess.run([sys.executable, "-c", code], capture_output=True, check=False)
    assert done.returncode == 0, done.stderr.decode()[-2000:]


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
        session = _in_process(sessions, workspace)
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
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint)
        messages = session.until_result()
    context = _replacement_recorded(_events(messages))
    assert "lone surrogate in the Messages API's answer was replaced" in context["message"]
    assert _events(messages)[-1]["status"] == "ok"
    # The transcript keeps the event as the library exposed it: the escape, not U+FFFD.
    assert any("\\ud800" in r["record"] for r in _records(messages))


def test_an_error_body_holding_a_lone_surrogate_ends_with_its_own_reason_and_is_recorded(
    sessions: list[Session], workspace: Path
) -> None:
    # Review of #437: the error's message is read as Unicode text, so the run ends for the
    # service's reason, not as a runner failure.
    with FakeEndpoint([error_reply(401, "bad key x\ud800y", "authentication_error")]) as fake:
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint)
        events = _events(session.until_result())
    assert (events[-1]["status"], events[-1]["reason"]) == ("error", "authentication")
    context = _replacement_recorded(events)
    assert "1 lone surrogate in the Messages API's error was replaced" in context["message"]


def test_a_lone_surrogate_in_a_streamed_tool_input_is_recorded_and_the_next_request_is_sent(
    sessions: list[Session], workspace: Path
) -> None:
    # Review of #437: the escape is only a surrogate once the input's JSON text is parsed.
    replies = [tool_reply([("t1", "Glob", {"pattern": "x\ud800*"})]), text_reply("Done.")]
    with FakeEndpoint(replies) as fake:
        session = _in_process(sessions, workspace)
        session.start(fake.endpoint)
        events = _events(session.until_result())
        requests = len(fake.requests)
    assert (events[-1]["status"], requests) == ("ok", 2)
    context = _replacement_recorded(events)
    assert "lone surrogate in the Messages API's answer was replaced" in context["message"]


class _NoMask:
    """A mask that masks nothing: a planted wrong decision (#587 design D1)."""

    def __init__(self, credential: str | None) -> None:
        del credential

    def __call__(self, text: str) -> str:
        return text

    def json(self, value: object) -> object:
        return value


def test_an_in_process_credential_ending_fails_when_the_runner_masks_nothing(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # In this process, the runner's own masking is what keeps the echo out of what it writes; with
    # it switched off, the in-process check must catch the leak.
    from troupe_runner_anthropic import runner

    monkeypatch.setattr(runner, "Mask", _NoMask)
    started: list[Session] = []
    try:
        with pytest.raises(AssertionError):
            test_the_credential_is_only_in_authorization_and_nowhere_the_runner_writes_however_it_ends(
                started, workspace, "rejected"
            )
    finally:
        for session in started:
            session.kill()


# Requirement: troupe's own runners offer the step tools through the SDK (spec: step-tools)


def test_offered_step_tools_it_accepts_offers_steps_and_output_and_sends_the_output_set(
    sessions: list[Session], workspace: Path
) -> None:
    output = ("c1", "Output", {"name": "pr", "value": 12})
    with FakeEndpoint([tool_reply([output]), text_reply("Done.")]) as fake:
        session = _in_process(sessions, workspace, capabilities=["transcript-kinds", "step-tools"])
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
        session = _in_process(sessions, workspace, capabilities=["transcript-kinds"])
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
        session = _in_process(sessions, workspace, capabilities=["transcript-kinds", "step-tools"])
        session.start(fake.endpoint, exits=["done", "reject"])
        events = _events(session.until_result())
        tools = fake.requests[0].json()["tools"]
    assert events[0]["tools"][-2:] == ["Steps", "Finish"]
    [offered] = [tool for tool in tools if tool["name"] == "Finish"]
    assert offered["input_schema"]["properties"]["exit"]["enum"] == ["done", "reject"]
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
        session = _in_process(sessions, workspace, capabilities=capabilities)
        session.start(fake.endpoint)
        events = _events(session.until_result())
        offered = [tool["name"] for tool in fake.requests[0].json()["tools"]]
    assert "Finish" not in offered
    assert "Finish" not in events[0]["tools"]
    assert "exit" not in events[-1]
    with FakeEndpoint([text_reply("Done.")]) as fake:
        session = _in_process(sessions, workspace, capabilities=capabilities)
        session.start(fake.endpoint, exits=["done", "reject"])
        events = _events(session.until_result())
        offered = [tool["name"] for tool in fake.requests[0].json()["tools"]]
    assert "Finish" in offered
    assert (events[-1]["status"], "exit" in events[-1]) == ("ok", False)
    session.validate_all()
