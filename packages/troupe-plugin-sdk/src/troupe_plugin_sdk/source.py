"""The signal source contract's messages as Python types, and a loop that serves it (spec:
source-protocol, plugin-sdk; signal-sources design D1 to D3, D6, D11).

A source watches an outside system and answers one question: has this subject reached this
transition yet? Core and every source plugin use these types, so the contract has one definition
in Python. The JSON Schemas in protocol/schemas/source/ are the source of truth (decision #7); the
tests check every type here against them.

``from_data`` is strict, like the schemas: an unknown field, a missing required field, a wrong type
or a value out of range raises ProtocolError. ``to_data`` leaves out optional fields that are
absent.

A source written in Python calls ``serve`` with its name, the transitions it can emit and its
check, and the loop does the rest of the contract: the handshake, the refusals, shutdown and end of
input.
"""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import IO, Any, Literal, get_args

from troupe_plugin_sdk.messages import Message, ProtocolError, fail, json_field
from troupe_plugin_sdk.runner import (
    ENDPOINT_ACCEPTED,
    ENDPOINT_PATTERN,
    JSONRPC_INVALID_PARAMS,
    JSONRPC_INVALID_REQUEST,
    JSONRPC_METHOD_NOT_FOUND,
    JSONRPC_PARSE_ERROR,
    JSONRPC_REFUSED,
    ErrorData,
    Named,
    loads_strict,
)

PROTOCOL_VERSION = 0
"""The source contract's version. Version 0 is the draft: it changes in place, with no
compatibility promise, until troupe commits to version 1 (spec: source-protocol)."""
PROTOCOL_VERSIONS: tuple[int, ...] = (PROTOCOL_VERSION,)
"""The versions a source built on this SDK speaks, and the ones troupe offers."""

CREDENTIAL_VARIABLE = "TROUPE_SOURCE_CREDENTIAL"
"""The one variable a source reads its credential from, when the handshake says there is one. The
value is never in a message (design D2)."""

INITIALIZE = "initialize"
CHECK = "source/check"
SHUTDOWN = "shutdown"
METHODS = (INITIALIZE, CHECK, SHUTDOWN)

Transition = Literal["opened", "ready", "blocked", "merged", "closed"]
"""What a pull request can reach (shapes.schema.json's ``transition``)."""
TRANSITIONS: tuple[Transition, ...] = get_args(Transition)
TimedTransition = Literal["opened", "ready", "merged", "closed"]
"""The transitions whose event says when it happened: every one but ``blocked``."""
Reason = Literal["conflict", "failing-check", "missing-review"]
"""Why the host says a pull request can't merge now (shapes.schema.json's ``reason``)."""
REASONS: tuple[Reason, ...] = get_args(Reason)
Status = Literal["draft", "open", "merged", "closed"]
"""A pull request's status as the source saw it."""
STATUSES: tuple[Status, ...] = get_args(Status)
Outcome = Literal["reached", "not-yet"]

INSTANT_PATTERN = re.compile(
    r"\A[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z\Z"
)
"""A moment in UTC, RFC 3339 with Z and whole seconds."""
TOKEN_PATTERN = re.compile(r"\A[^\s\x00-\x1f\x7f]{1,256}\Z")
"""A repository's or an account's name: no whitespace or control character, at most 256."""
REMOTE_PATTERN = re.compile(r"\A[^\s\x00-\x1f\x7f]{1,2048}\Z")


# The shared shapes


@dataclass(frozen=True)
class Actor(Message):
    """The account that did something, as the host names it."""

    name: str = json_field("name", pattern=TOKEN_PATTERN)


@dataclass(frozen=True)
class Subject(Message):
    """What a check asks about: a pull request by its number, in a repository named by ``repo`` or
    by the theatre's ``remote``, exactly one of the two."""

    number: int = json_field("number", minimum=1)
    kind: Literal["pull-request"] = json_field("kind", default="pull-request")
    repo: str | None = json_field("repo", default=None, pattern=TOKEN_PATTERN)
    remote: str | None = json_field("remote", default=None, pattern=REMOTE_PATTERN)

    def _check(self, where: str) -> None:
        if (self.repo is None) == (self.remote is None):
            raise fail(where, "must have exactly one of 'repo' and 'remote'")


@dataclass(frozen=True)
class ResolvedSubject(Message):
    """The subject as the source resolved it: always by repository."""

    number: int = json_field("number", minimum=1)
    repo: str = json_field("repo", pattern=TOKEN_PATTERN)
    kind: Literal["pull-request"] = json_field("kind", default="pull-request")


@dataclass(frozen=True)
class State(Message):
    """A pull request as the source saw it, and when."""

    status: Status = json_field("status")
    observed_at: str = json_field("observedAt", pattern=INSTANT_PATTERN)
    blocked_by: list[Reason] | None = json_field(
        "blockedBy", default=None, min_items=1, unique=True
    )


@dataclass(frozen=True)
class Event(Message):
    """A transition the subject reached. ``at`` is present for every transition but ``blocked``,
    which hosts don't time, and ``reasons`` exactly for ``blocked`` (design D3)."""

    transition: Transition = json_field("transition")
    at: str | None = json_field("at", default=None, pattern=INSTANT_PATTERN)
    by: Actor | None = json_field("by", default=None)
    reasons: list[Reason] | None = json_field("reasons", default=None, min_items=1, unique=True)

    def _check(self, where: str) -> None:
        if self.transition == "blocked":
            if self.reasons is None:
                raise fail(where, "a blocked event must list its 'reasons'")
            if self.at is not None:
                raise fail(where, "a blocked event has no 'at': hosts don't say when")
        else:
            if self.at is None:
                raise fail(where, f"a {self.transition} event must say when it happened ('at')")
            if self.reasons is not None:
                raise fail(where, "only a blocked event has 'reasons'")


# The handshake


@dataclass(frozen=True)
class Connection(Message):
    """The outside system the source talks to, as troupe resolved it. The credential's value is in
    the source's environment as TROUPE_SOURCE_CREDENTIAL when ``credential`` is true."""

    endpoint: str = json_field("endpoint", pattern=ENDPOINT_PATTERN, unquoted=ENDPOINT_ACCEPTED)
    credential: bool = json_field("credential")


@dataclass(frozen=True)
class InitializeParams(Message):
    protocol_versions: list[int] = json_field("protocolVersions", min_items=1, unique=True)
    host: Named = json_field("host")
    connection: Connection = json_field("connection")

    def _check(self, where: str) -> None:
        if any(version < 0 for version in self.protocol_versions):
            raise fail(where, "protocol versions start at 0")


@dataclass(frozen=True)
class InitializeResult(Message):
    protocol_version: int = json_field("protocolVersion", minimum=0)
    source: Named = json_field("source")
    transitions: list[Transition] = json_field("transitions", min_items=1, unique=True)


# The check


@dataclass(frozen=True)
class CheckParams(Message):
    subject: Subject = json_field("subject")
    transition: Transition = json_field("transition")
    last: State | None = json_field("last", default=None)
    """The state the source reported in its previous answer about the same subject; None on the
    first check."""


@dataclass(frozen=True)
class CheckResult(Message):
    """``reached``, with the event, or ``not-yet``; either way the resolved subject and the state
    the source saw."""

    outcome: Outcome = json_field("outcome")
    subject: ResolvedSubject = json_field("subject")
    state: State = json_field("state")
    event: Event | None = json_field("event", default=None)

    def _check(self, where: str) -> None:
        if (self.outcome == "reached") != (self.event is not None):
            raise fail(where, "has an 'event' exactly when its outcome is 'reached'")


def reached(subject: ResolvedSubject, state: State, event: Event) -> CheckResult:
    return CheckResult(outcome="reached", subject=subject, state=state, event=event)


def not_yet(subject: ResolvedSubject, state: State) -> CheckResult:
    return CheckResult(outcome="not-yet", subject=subject, state=state)


@dataclass(frozen=True)
class Empty(Message):
    """The empty params and result of ``shutdown``."""


# Errors

PARSE_ERROR = "source.parse-error"
INVALID_REQUEST = "source.invalid-request"
NOT_INITIALIZED = "source.not-initialized"
UNKNOWN_METHOD = "source.unknown-method"
INVALID_PARAMS = "source.invalid-params"
UNSUPPORTED_VERSION = "source.unsupported-version"
ALREADY_INITIALIZED = "source.already-initialized"
UNSUPPORTED_TRANSITION = "source.unsupported-transition"
SUBJECT_NOT_FOUND = "source.subject-not-found"
REPO_UNKNOWN = "source.repo-unknown"
CREDENTIAL_REFUSED = "source.credential-refused"
UNAVAILABLE = "source.unavailable"

ERROR_CODES: dict[str, int] = {
    PARSE_ERROR: JSONRPC_PARSE_ERROR,
    INVALID_REQUEST: JSONRPC_INVALID_REQUEST,
    NOT_INITIALIZED: JSONRPC_INVALID_REQUEST,
    UNKNOWN_METHOD: JSONRPC_METHOD_NOT_FOUND,
    INVALID_PARAMS: JSONRPC_INVALID_PARAMS,
    UNSUPPORTED_VERSION: JSONRPC_REFUSED,
    ALREADY_INITIALIZED: JSONRPC_REFUSED,
    UNSUPPORTED_TRANSITION: JSONRPC_REFUSED,
    SUBJECT_NOT_FOUND: JSONRPC_REFUSED,
    REPO_UNKNOWN: JSONRPC_REFUSED,
    CREDENTIAL_REFUSED: JSONRPC_REFUSED,
    UNAVAILABLE: JSONRPC_REFUSED,
}
"""Every code the contract defines, with its JSON-RPC error code (design D6). The list is closed:
a source has no codes of its own in version 0."""


class SourceError(Exception):
    """A request a source refuses: one of the contract's codes, with a problem, a fix and, for the
    codes that have them, details. ``serve`` answers it as an error response."""

    def __init__(
        self, code: str, problem: str, fix: str, details: Mapping[str, object] | None = None
    ) -> None:
        if code not in ERROR_CODES:
            msg = f"{code!r} isn't one of the source contract's codes"
            raise ValueError(msg)
        super().__init__(problem)
        self.code = code
        self.problem = problem
        self.fix = fix
        self.details = dict(details) if details is not None else None

    def data(self) -> ErrorData:
        return ErrorData(code=self.code, problem=self.problem, fix=self.fix, details=self.details)

    def response(self, id_: int | str | None) -> dict[str, Any]:
        """The error response to the request ``id_`` (None when it couldn't be read)."""
        return {
            "jsonrpc": "2.0",
            "id": id_,
            "error": {
                "code": ERROR_CODES[self.code],
                "message": self.problem,
                "data": self.data().to_data(),
            },
        }


def request(id_: int, method: str, params: Message) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params.to_data()}


def success(id_: int | str, result: Message) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "result": result.to_data()}


# Serving the contract

Check = Callable[[CheckParams, Connection, str | None], CheckResult]
"""A source's own work: the check, given the connection and its credential (None when there is
none). It raises SourceError for a request it refuses."""


@dataclass
class _Session:
    source: Named
    transitions: tuple[Transition, ...]
    check: Check
    environ: Mapping[str, str]
    connection: Connection | None = None
    credential: str | None = None


def serve(
    source: Named,
    transitions: tuple[Transition, ...],
    check: Check,
    *,
    stdin: IO[bytes],
    stdout: IO[bytes],
    environ: Mapping[str, str],
) -> None:
    """Serve the source contract on ``stdin`` and ``stdout`` until ``shutdown`` or end of input
    (spec: source-protocol; design D11). ``transitions`` are the ones the source can emit, at
    least one, each named once. ``check`` is called for each ``source/check`` whose transition is
    one of them, after the handshake."""
    if not transitions or len(set(transitions)) != len(transitions):
        msg = "a source names at least one transition, each once"
        raise ValueError(msg)
    session = _Session(source, transitions, check, environ)
    for line in stdin:
        if not line.strip():
            continue
        answer, done = _answer(session, line)
        # ensure_ascii=None is falsy too, so it writes the same bytes as False.
        stdout.write(json.dumps(answer, ensure_ascii=False).encode() + b"\n")  # pragma: no mutate
        stdout.flush()
        if done:
            return


def _answer(session: _Session, line: bytes) -> tuple[dict[str, Any], bool]:
    """The answer to one line, and whether the source should stop."""
    try:
        data = loads_strict(line)
    except ProtocolError as error:
        return SourceError(
            PARSE_ERROR,
            f"The request isn't JSON: {error}.",
            "Send one JSON-RPC 2.0 request per line.",
        ).response(None), False
    id_ = _request_id(data)
    try:
        request_id, method, params = _request(data)
        return _dispatch(session, request_id, method, params)
    except SourceError as error:
        return error.response(id_), False


def _request_id(data: object) -> int | str | None:
    if isinstance(data, dict):
        id_ = data.get("id")
        if isinstance(id_, int | str) and not isinstance(id_, bool):
            return id_
    return None


def _request(data: object) -> tuple[int | str, str, object]:
    id_ = _request_id(data)
    if (
        not isinstance(data, dict)
        or data.get("jsonrpc") != "2.0"
        or set(data) != {"jsonrpc", "id", "method", "params"}
        or id_ is None
        or not isinstance(data["method"], str)
    ):
        raise SourceError(
            INVALID_REQUEST,
            "The message isn't a JSON-RPC 2.0 request with an id, a method and params.",
            "Send a request: jsonrpc 2.0, an id, a method and its params.",
        )
    return id_, data["method"], data["params"]


def _params[M: Message](kind: type[M], method: str, params: object) -> M:
    try:
        return kind.from_data(params)
    except ProtocolError as error:
        raise SourceError(
            INVALID_PARAMS,
            f"The params of {method} aren't the contract's: {error}.",
            f"Send {method} with the params protocol/schemas/source/ defines.",
        ) from error


def _dispatch(
    session: _Session, id_: int | str, method: str, params: object
) -> tuple[dict[str, Any], bool]:
    if method not in METHODS:
        raise SourceError(
            UNKNOWN_METHOD,
            f"The source contract has no method {method!r}.",
            f"Send one of: {', '.join(METHODS)}.",
        )
    if method == INITIALIZE:
        return success(id_, _initialize(session, _params(InitializeParams, method, params))), False
    connection = session.connection
    if connection is None:
        raise SourceError(
            NOT_INITIALIZED,
            f"{method} came before initialize.",
            "Send initialize first, and wait for its answer.",
        )
    if method == SHUTDOWN:
        _params(Empty, method, params)
        return success(id_, Empty()), True
    params_ = _params(CheckParams, method, params)
    return success(id_, _check(session, connection, params_)), False


def _initialize(session: _Session, params: InitializeParams) -> InitializeResult:
    if session.connection is not None:
        raise SourceError(
            ALREADY_INITIALIZED,
            f"The {session.source.name} source already answered initialize; that handshake stands.",
            "Send initialize once, as the first message to each source process.",
        )
    common = [version for version in PROTOCOL_VERSIONS if version in params.protocol_versions]
    if not common:
        raise SourceError(
            UNSUPPORTED_VERSION,
            f"The {session.source.name} source speaks none of the offered protocol versions.",
            f"Offer one of: {', '.join(map(str, PROTOCOL_VERSIONS))}.",
            {"supportedVersions": list(PROTOCOL_VERSIONS)},
        )
    value = session.environ.get(CREDENTIAL_VARIABLE)
    if params.connection.credential != bool(value):
        said = "a" if params.connection.credential else "no"
        found = "set" if value else "not set"
        raise SourceError(
            INVALID_PARAMS,
            f"initialize says there's {said} credential, but {CREDENTIAL_VARIABLE} is {found}.",
            f"Set {CREDENTIAL_VARIABLE} exactly when the connection's credential is true.",
        )
    session.connection = params.connection
    session.credential = value or None
    return InitializeResult(
        protocol_version=max(common), source=session.source, transitions=list(session.transitions)
    )


def _check(session: _Session, connection: Connection, params: CheckParams) -> CheckResult:
    if params.transition not in session.transitions:
        raise SourceError(
            UNSUPPORTED_TRANSITION,
            f"The {session.source.name} source doesn't emit {params.transition!r}.",
            f"Ask about one of: {', '.join(session.transitions)}.",
            {"transitions": list(session.transitions)},
        )
    return session.check(params, connection, session.credential)
