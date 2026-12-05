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
