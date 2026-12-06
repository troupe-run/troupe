"""The SDK's serving loop keeps the source contract for a source that writes only its check (spec:
source-protocol, plugin-sdk, "The source contract's types have one definition"; signal-sources
design D11)."""

import io
import json
from typing import Any

import pytest

from source_schemas import is_valid, validate, validate_exchange
from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.runner import Named

SOURCE = Named(name="test-source", version="1.0")
OBSERVED = "2026-12-05T10:42:00Z"
CONNECTION = {"endpoint": "https://api.example.com", "credential": False}


def _initialize(
    id_: int = 1, versions: list[int] | None = None, credential: bool = False
) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": id_,
        "method": "initialize",
        "params": {
            "protocolVersions": versions if versions is not None else [0],
            "host": {"name": "troupe", "version": "0.6.0"},
            "connection": {**CONNECTION, "credential": credential},
        },
    }


def _check(id_: int, transition: str = "merged", **subject: object) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": id_,
        "method": "source/check",
        "params": {
            "subject": {"kind": "pull-request", "number": 12, **(subject or {"repo": "o/r"})},
            "transition": transition,
        },
    }


SHUTDOWN = {"jsonrpc": "2.0", "id": 99, "method": "shutdown", "params": {}}


class Recorder:
    """A check that records what it was given and answers not yet, or raises ``error``."""

    def __init__(self, error: s.SourceError | None = None) -> None:
        self.calls: list[tuple[s.CheckParams, s.Connection, str | None]] = []
        self.error = error

    def __call__(
        self, params: s.CheckParams, connection: s.Connection, credential: str | None
    ) -> s.CheckResult:
        self.calls.append((params, connection, credential))
        if self.error is not None:
            raise self.error
        return s.not_yet(
            s.ResolvedSubject(number=params.subject.number, repo=params.subject.repo or "o/r"),
            s.State(status="open", observed_at=OBSERVED),
        )


def _serve(
    lines: list[object],
    check: s.Check | None = None,
    transitions: tuple[s.Transition, ...] = s.TRANSITIONS,
    environ: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    stdin = io.BytesIO(
        b"".join(
            (line if isinstance(line, bytes) else json.dumps(line).encode()) + b"\n"
            for line in lines
        )
    )
    stdout = io.BytesIO()
    s.serve(
        SOURCE,
        transitions,
        check or Recorder(),
        stdin=stdin,
        stdout=stdout,
        environ=environ or {},
    )
    answers = [json.loads(line) for line in stdout.getvalue().splitlines()]
    for answer in answers:
        validate(answer, "message.schema.json#/$defs/fromSource")
    sent = [line for line in lines if isinstance(line, dict)]
    if len(sent) == len(lines) and all(
        is_valid(line, "message.schema.json#/$defs/fromHost") for line in sent
    ):
        validate_exchange(sent, answers)
    return answers


def _code(answer: dict[str, Any]) -> str:
    code: str = answer["error"]["data"]["code"]
    return code


def test_the_handshake_names_the_version_the_source_and_its_transitions() -> None:
    [answer] = _serve([_initialize()], transitions=("merged", "closed"))
    assert answer["result"] == {
        "protocolVersion": 0,
        "source": {"name": "test-source", "version": "1.0"},
        "transitions": ["merged", "closed"],
    }


def test_no_version_in_common_names_the_versions_the_source_speaks() -> None:
    [answer] = _serve([_initialize(versions=[7])])
    assert _code(answer) == s.UNSUPPORTED_VERSION
    assert answer["error"]["data"]["details"] == {"supportedVersions": [0]}


def test_a_refused_handshake_isnt_one() -> None:
    answers = _serve([_initialize(versions=[7]), _initialize(2)])
    assert "result" in answers[1]


def test_a_check_before_the_handshake_is_refused() -> None:
    [answer] = _serve([_check(1)])
    assert _code(answer) == s.NOT_INITIALIZED
    assert answer["id"] == 1


def test_a_second_handshake_is_refused_and_the_first_stands() -> None:
    answers = _serve([_initialize(), _initialize(2), _check(3)])
    assert _code(answers[1]) == s.ALREADY_INITIALIZED
    assert answers[2]["result"]["outcome"] == "not-yet"


def test_an_unknown_method_is_refused() -> None:
    answers = _serve(
        [_initialize(), {"jsonrpc": "2.0", "id": 2, "method": "source/watch", "params": {}}]
    )
    assert _code(answers[1]) == s.UNKNOWN_METHOD
    validate(answers[1], "message.schema.json#/$defs/fromSource")


def test_an_unknown_transition_is_invalid_params() -> None:
    answers = _serve([_initialize(), _check(2, "approved")])
    assert _code(answers[1]) == s.INVALID_PARAMS


def test_both_repo_and_remote_is_invalid_params() -> None:
    answers = _serve([_initialize(), _check(2, repo="o/r", remote="git@github.com:o/r.git")])
    assert _code(answers[1]) == s.INVALID_PARAMS
    assert "exactly one of 'repo' and 'remote'" in answers[1]["error"]["data"]["problem"]


def test_a_transition_the_source_doesnt_emit_names_the_ones_it_does() -> None:
    recorder = Recorder()
    answers = _serve([_initialize(), _check(2, "ready")], check=recorder, transitions=("merged",))
    assert _code(answers[1]) == s.UNSUPPORTED_TRANSITION
    assert answers[1]["error"]["data"]["details"] == {"transitions": ["merged"]}
    assert recorder.calls == []


def test_a_check_is_answered_with_the_sources_result() -> None:
    recorder = Recorder()
    answers = _serve([_initialize(), _check(2)], check=recorder)
    assert answers[1]["result"] == {
        "outcome": "not-yet",
        "subject": {"kind": "pull-request", "number": 12, "repo": "o/r"},
        "state": {"status": "open", "observedAt": OBSERVED},
    }
    [(params, connection, credential)] = recorder.calls
    assert params.transition == "merged"
    assert connection.endpoint == CONNECTION["endpoint"]
    assert credential is None


def test_a_source_error_is_answered_as_an_error_response() -> None:
    error = s.SourceError(s.SUBJECT_NOT_FOUND, "There's no pull request 12 in o/r.", "Check it.")
    answers = _serve([_initialize(), _check(2)], check=Recorder(error))
    assert _code(answers[1]) == s.SUBJECT_NOT_FOUND
    assert answers[1]["error"]["code"] == -32000
    assert answers[1]["id"] == 2


def test_the_credential_comes_from_the_environment_when_the_handshake_says_so() -> None:
    recorder = Recorder()
    _serve(
        [_initialize(credential=True), _check(2)],
        check=recorder,
        environ={s.CREDENTIAL_VARIABLE: "token-value-1"},
    )
    assert recorder.calls[0][2] == "token-value-1"


@pytest.mark.parametrize(
    ("credential", "environ"),
    [(True, {}), (False, {s.CREDENTIAL_VARIABLE: "token-value-1"})],
)
def test_a_handshake_that_disagrees_with_the_environment_is_refused(
    credential: bool, environ: dict[str, str]
) -> None:
    [answer] = _serve([_initialize(credential=credential)], environ=environ)
    assert _code(answer) == s.INVALID_PARAMS
    assert "token-value-1" not in json.dumps(answer)


def test_shutdown_is_answered_and_ends_the_loop() -> None:
    answers = _serve([_initialize(), SHUTDOWN, _check(3)])
    assert answers[1] == {"jsonrpc": "2.0", "id": 99, "result": {}}
    assert len(answers) == 2


def test_the_loop_ends_at_end_of_input() -> None:
    assert len(_serve([_initialize()])) == 1


def test_a_line_that_isnt_json_is_a_parse_error_with_a_null_id() -> None:
    [answer] = _serve([b"{not json"])
    assert _code(answer) == s.PARSE_ERROR
    assert answer["id"] is None
    validate(answer, "message.schema.json#/$defs/fromSource")


def test_a_notification_is_an_invalid_request() -> None:
    [answer] = _serve([{"jsonrpc": "2.0", "method": "initialize", "params": {}}])
    assert _code(answer) == s.INVALID_REQUEST
    validate(answer, "message.schema.json#/$defs/fromSource")


@pytest.mark.parametrize("transitions", [(), ("merged", "merged")])
def test_a_source_must_name_each_transition_once(transitions: tuple[s.Transition, ...]) -> None:
    with pytest.raises(ValueError, match="at least one transition, each once"):
        _serve([], transitions=transitions)


def _error(answer: dict[str, Any]) -> tuple[str, str]:
    data = answer["error"]["data"]
    return data["problem"], data["fix"]


def test_a_source_that_names_no_transition_is_refused_with_the_exact_message() -> None:
    with pytest.raises(ValueError, match=r"\Aa source names at least one transition, each once\Z"):
        _serve([], transitions=())


def test_a_blank_line_is_skipped_and_the_lines_after_it_are_answered() -> None:
    answers = _serve([b"", b"   ", _initialize()])
    assert len(answers) == 1
    assert "result" in answers[0]


def test_an_answer_is_written_as_utf8_not_escaped() -> None:
    error = s.SourceError(s.SUBJECT_NOT_FOUND, "Pull request 12 isn't in “o/r”.", "Check it.")
    lines = [_initialize(), _check(2)]
    stdin = io.BytesIO(b"".join(json.dumps(line).encode() + b"\n" for line in lines))
    stdout = io.BytesIO()
    s.serve(SOURCE, s.TRANSITIONS, Recorder(error), stdin=stdin, stdout=stdout, environ={})
    last = stdout.getvalue().splitlines()[1]
    assert "Pull request 12 isn't in “o/r”.".encode() in last
    assert b"\\u" not in last


def test_a_parse_error_names_the_fix_and_the_loop_goes_on() -> None:
    answers = _serve([b"{not json", _initialize()])
    assert _error(answers[0])[1] == "Send one JSON-RPC 2.0 request per line."
    assert len(answers) == 2
    assert "result" in answers[1]


INVALID_REQUEST_PROBLEM = (
    "The message isn't a JSON-RPC 2.0 request with an id, a method and params."
)
INVALID_REQUEST_FIX = "Send a request: jsonrpc 2.0, an id, a method and its params."


@pytest.mark.parametrize(
    ("line", "id_"),
    [
        (b"[1]", None),
        ({**_initialize(), "jsonrpc": "1.0"}, 1),
        ({**_initialize(), "extra": True}, 1),
        ({**_initialize(), "id": None}, None),
        ({**_initialize(), "id": True}, None),
        ({**_initialize(), "id": 1.5}, None),
        ({**_initialize(), "method": 5}, 1),
    ],
    ids=[
        "array",
        "jsonrpc-1.0",
        "extra-field",
        "null-id",
        "boolean-id",
        "float-id",
        "number-method",
    ],
)
def test_a_message_that_isnt_a_request_is_an_invalid_request_with_the_exact_text(
    line: object, id_: int | None
) -> None:
    [answer] = _serve([line])
    assert _code(answer) == s.INVALID_REQUEST
    assert answer["id"] == id_
    assert _error(answer) == (INVALID_REQUEST_PROBLEM, INVALID_REQUEST_FIX)


def test_an_unknown_method_names_every_method_in_its_fix() -> None:
    [answer] = _serve([{"jsonrpc": "2.0", "id": 2, "method": "source/watch", "params": {}}])
    assert _error(answer)[1] == "Send one of: initialize, source/check, shutdown."


@pytest.mark.parametrize(
    ("before", "line", "method"),
    [
        ([], {**_initialize(), "params": {}}, "initialize"),
        ([_initialize()], {**SHUTDOWN, "params": {"now": True}}, "shutdown"),
        ([_initialize()], _check(2, "approved"), "source/check"),
    ],
)
def test_invalid_params_name_the_method(
    before: list[object], line: dict[str, Any], method: str
) -> None:
    answer = _serve([*before, line])[-1]
    assert _code(answer) == s.INVALID_PARAMS
    problem, fix = _error(answer)
    assert problem.startswith(f"The params of {method} aren't the contract's: ")
    assert fix == f"Send {method} with the params protocol/schemas/source/ defines."


def test_a_check_before_the_handshake_names_the_fix() -> None:
    [answer] = _serve([_check(1)])
    assert _error(answer) == (
        "source/check came before initialize.",
        "Send initialize first, and wait for its answer.",
    )


def test_a_check_doesnt_end_the_loop() -> None:
    answers = _serve([_initialize(), _check(2), _check(3)])
    assert [answer["id"] for answer in answers] == [1, 2, 3]
    assert answers[2]["result"]["outcome"] == "not-yet"


def test_a_second_handshake_names_the_fix() -> None:
    answers = _serve([_initialize(), _initialize(2)])
    assert _error(answers[1]) == (
        "The test-source source already answered initialize; that handshake stands.",
        "Send initialize once, as the first message to each source process.",
    )


def test_no_version_in_common_offers_every_version_the_source_speaks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(s, "PROTOCOL_VERSIONS", (0, 1))
    [answer] = _serve([_initialize(versions=[7])])
    assert _error(answer) == (
        "The test-source source speaks none of the offered protocol versions.",
        "Offer one of: 0, 1.",
    )


@pytest.mark.parametrize(
    ("credential", "environ", "problem"),
    [
        (
            True,
            {},
            "initialize says there's a credential, but TROUPE_SOURCE_CREDENTIAL is not set.",
        ),
        (
            False,
            {s.CREDENTIAL_VARIABLE: "token-value-1"},
            "initialize says there's no credential, but TROUPE_SOURCE_CREDENTIAL is set.",
        ),
    ],
)
def test_a_handshake_that_disagrees_with_the_environment_says_how(
    credential: bool, environ: dict[str, str], problem: str
) -> None:
    [answer] = _serve([_initialize(credential=credential)], environ=environ)
    assert _error(answer) == (
        problem,
        "Set TROUPE_SOURCE_CREDENTIAL exactly when the connection's credential is true.",
    )


def test_a_transition_the_source_doesnt_emit_names_each_one_it_does_in_the_fix() -> None:
    answers = _serve([_initialize(), _check(2, "ready")], transitions=("merged", "closed"))
    assert _error(answers[1]) == (
        "The test-source source doesn't emit 'ready'.",
        "Ask about one of: merged, closed.",
    )
