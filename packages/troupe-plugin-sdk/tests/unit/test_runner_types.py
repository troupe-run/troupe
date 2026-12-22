"""The SDK's runner contract types agree with the schemas in protocol/schemas/runner/ (spec:
runner-protocol, plugin-sdk; runner-contract design D11; runner-sdk design D3)."""

import json
import sys
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from runner_schemas import is_valid, validate
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.values import DateTime

RUN_IDS = st.uuids().map(str)
RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"
TEXT = st.text(max_size=30)
NAME = st.text(min_size=1, max_size=20)
NAMED = st.fixed_dictionaries({"name": NAME, "version": NAME})


def _with_optional(
    required: dict[str, st.SearchStrategy[Any]], optional: dict[str, st.SearchStrategy[Any]]
) -> st.SearchStrategy[dict[str, Any]]:
    return st.fixed_dictionaries(required, optional=optional)


def _event(
    type_: str,
    seq: st.SearchStrategy[int],
    required: dict[str, st.SearchStrategy[Any]] | None = None,
    optional: dict[str, st.SearchStrategy[Any]] | None = None,
) -> st.SearchStrategy[Any]:
    required, optional = required or {}, optional or {}
    return _with_optional(
        {"runId": RUN_IDS, "seq": seq, "type": st.just(type_), **required}, optional
    )


SEQ = st.integers(min_value=1, max_value=10**9)
RATE = st.floats(0, 100, allow_nan=False)
PRICES = _with_optional({"input": RATE, "output": RATE}, {"cacheRead": RATE, "cacheWrite": RATE})
COST = st.floats(0, 1000, allow_nan=False)
RESULT_FIELDS: dict[str, st.SearchStrategy[Any]] = {
    "turns": st.integers(0, 999),
    "durationMs": st.integers(0, 10**9),
    "usage": _with_optional(
        {},
        {
            key: st.integers(0, 10**9)
            for key in ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens")
        },
    ),
}


def _with_reason_when_failed(data: dict[str, Any]) -> st.SearchStrategy[Any]:
    """An error result always has a reason, and an ok result never does. An error result whose
    reason a retry can name may say it wasn't retried."""
    if data["status"] == "ok":
        return st.just(data)
    return st.sampled_from(p.FAILURE_REASONS).flatmap(
        lambda reason: (
            st.just({**data, "reason": reason})
            | (
                st.sampled_from(p.NOT_RETRIED).map(
                    lambda value: {**data, "reason": reason, "notRetried": value}
                )
                if reason in p.RETRY_REASONS
                else st.nothing()
            )
        )
    )


INPUT_NAMES = st.from_regex(r"\A[a-z][a-z0-9-]{0,10}\Z")
PAUSING_INPUT = st.fixed_dictionaries(
    {
        "description": NAME,
        "required": st.booleans(),
        "value": st.sampled_from(
            [
                {"type": "duration"},
                {"type": "datetime", "offset": "required"},
                {"type": "number", "precision": 0},
                [{"type": "time"}, {"type": "datetime"}],
            ]
        ),
    }
)
PAUSING = st.fixed_dictionaries(
    {
        "tools": st.lists(
            st.fixed_dictionaries(
                {
                    "name": st.sampled_from(["wait", "wait-until", "later"]),
                    "description": NAME,
                    "inputs": st.dictionaries(INPUT_NAMES, PAUSING_INPUT, max_size=2),
                }
            ),
            min_size=1,
            max_size=3,
            unique_by=lambda tool: str(tool["name"]),  # type: ignore[index]
        ),
        "conversation": NAME,
    }
)
RESUME = st.fixed_dictionaries(
    {
        "conversation": NAME,
        "call": st.fixed_dictionaries(
            {"callId": NAME, "tool": st.sampled_from(["wait", "wait-until"])}
        ),
        "result": st.fixed_dictionaries({"content": TEXT, "isError": st.booleans()}),
        "seq": SEQ,
    }
)
PAUSE = st.fixed_dictionaries(
    {
        "callId": NAME,
        "tool": st.sampled_from(["wait", "wait-until"]),
        "input": st.dictionaries(
            INPUT_NAMES,
            TEXT | st.integers(-(10**6), 10**6) | st.floats(-1e6, 1e6, allow_nan=False),
            max_size=2,
        ),
    }
)


# (type, schema reference, strategy for valid JSON data of that type)
CASES: list[tuple[type[p.Message], str, st.SearchStrategy[Any]]] = [
    (
        p.InitializeParams,
        "initialize.schema.json#/properties/params",
        st.fixed_dictionaries(
            {
                "protocolVersions": st.lists(st.integers(0, 9), min_size=1, unique=True),
                "host": NAMED,
                "capabilities": st.lists(st.sampled_from(p.CAPABILITIES), unique=True),
            }
        ),
    ),
    (
        p.InitializeResult,
        "initialize.schema.json#/$defs/result",
        st.fixed_dictionaries(
            {
                "protocolVersion": st.integers(0, 9),
                "runner": NAMED,
                "capabilities": st.lists(st.sampled_from(p.CAPABILITIES), unique=True),
            }
        ),
    ),
    (
        p.RunStartParams,
        "run-start.schema.json#/properties/params",
        st.fixed_dictionaries(
            {
                "runId": RUN_IDS,
                "direction": TEXT,
                "workspace": NAME,
                "options": st.fixed_dictionaries(
                    {"script": st.fixed_dictionaries({"steps": st.just([])})},
                    optional={"replayDelays": st.booleans()},
                ),
                "limits": st.fixed_dictionaries({"eventMaxBytes": st.integers(1, 10**9)}),
                "effects": st.fixed_dictionaries(
                    {
                        "write": st.lists(st.sampled_from(["out/**", "a.txt", "**"]), max_size=2),
                        "delete": st.lists(st.sampled_from(["drafts/*", "x?"]), max_size=2),
                        "move": st.lists(st.sampled_from(["docs/**/*.md"]), max_size=1),
                    }
                ),
                "scratch": NAME,
                "onContextFull": st.sampled_from(["fail", "compact"]),
            },
            optional={"pausing": PAUSING, "resume": RESUME},
        ),
    ),
    (p.Pausing, "run-start.schema.json#/$defs/pausing", PAUSING),
    (p.Resume, "run-start.schema.json#/$defs/resume", RESUME),
    (p.PauseCall, "run-event.schema.json#/$defs/pause", PAUSE),
    (
        p.RunStartRuntime,
        "run-start.schema.json#/$defs/runtime",
        _with_optional(
            {
                "name": st.sampled_from(["openai", "local-ai"]),
                "endpoint": st.sampled_from(["https://api.openai.com/v1", "http://127.0.0.1:1234"]),
                "model": NAME.filter(lambda s: s.isprintable()),
                "credential": st.booleans(),
            },
            {"price": PRICES, "engine": st.sampled_from(p.RUNTIME_ENGINES)},
        ),
    ),
    (
        p.RunStartResult,
        "run-start.schema.json#/$defs/result",
        st.fixed_dictionaries({"runId": RUN_IDS}),
    ),
    (
        p.RunCancelParams,
        "run-cancel.schema.json#/properties/params",
        st.fixed_dictionaries({"runId": RUN_IDS}),
    ),
    (p.Empty, "shutdown.schema.json#/$defs/result", st.just({})),
    (
        p.InitEvent,
        "run-event.schema.json#/$defs/init",
        _event(
            "init",
            st.just(0),
            required={
                "runner": NAMED,
                "effects": st.sampled_from(["checked", "translated"]),
                "tools": st.lists(NAME, max_size=3),
            },
            optional={
                "engine": _with_optional({"name": NAME}, {"version": NAME, "model": NAME}),
            },
        ),
    ),
    (
        p.TurnEvent,
        "run-event.schema.json#/$defs/turn",
        _event(
            "turn",
            SEQ,
            required={"role": st.sampled_from(["assistant", "user"]), "text": TEXT},
        ),
    ),
    (
        p.ToolCallEvent,
        "run-event.schema.json#/$defs/tool_call",
        _event(
            "tool_call",
            SEQ,
            required={"callId": NAME, "tool": NAME, "inputSummary": TEXT},
        ),
    ),
    (
        p.ToolResultEvent,
        "run-event.schema.json#/$defs/tool_result",
        _event(
            "tool_result",
            SEQ,
            required={
                "callId": NAME,
                "isError": st.booleans(),
                "outputSummary": TEXT,
                "outputBytes": st.integers(0, 10**12),
            },
        ),
    ),
    (
        p.RetryEvent,
        "run-event.schema.json#/$defs/retry",
        _event(
            "retry",
            SEQ,
            required={
                "attempt": st.integers(1, 99),
                "delayMs": st.integers(0, 10**6),
                "reason": st.sampled_from(
                    ["authentication", "rate-limit", "network", "server", "other"]
                ),
            },
            optional={"maxAttempts": st.integers(1, 99), "message": TEXT},
        ),
    ),
    (
        p.ContextEvent,
        "run-event.schema.json#/$defs/context",
        _event(
            "context",
            SEQ,
            required={
                "kind": st.sampled_from(["compacted", "truncated", "other"]),
                "by": st.sampled_from(["engine", "runner"]),
                "message": TEXT,
            },
            optional={
                "tokensBefore": st.integers(0, 10**7),
                "tokensAfter": st.integers(0, 10**7),
                "messagesBefore": st.integers(0, 10**4),
                "messagesAfter": st.integers(0, 10**4),
            },
        ),
    ),
    (
        p.LogEvent,
        "run-event.schema.json#/$defs/log",
        _event(
            "log",
            SEQ,
            required={
                "level": st.sampled_from(["debug", "info", "warning", "error"]),
                "message": TEXT,
            },
        ),
    ),
    (
        p.ServedModelEvent,
        "run-event.schema.json#/$defs/served_model",
        _event(
            "served_model",
            SEQ,
            required={"model": st.from_regex(p.MODEL_PATTERN)},
        ),
    ),
    (
        p.ResultEvent,
        "run-event.schema.json#/$defs/result",
        # A reported cost or an estimate, never both.
        _event(
            "result",
            SEQ,
            required={"status": st.sampled_from(["ok", "error"]), "message": TEXT},
            optional={**RESULT_FIELDS, "costUsd": COST},
        ).flatmap(_with_reason_when_failed)
        | _event(
            "result",
            SEQ,
            required={"status": st.sampled_from(["ok", "error"]), "message": TEXT},
            optional={**RESULT_FIELDS, "estimatedCostUsd": COST},
        ).flatmap(_with_reason_when_failed)
        | _event(
            "result",
            SEQ,
            required={"status": st.just("paused"), "message": TEXT, "pause": PAUSE},
            optional={**RESULT_FIELDS, "costUsd": COST},
        ),
    ),
    (
        p.OversizedEvent,
        "run-event.schema.json#/$defs/oversized",
        _event(
            "oversized",
            SEQ,
            required={
                "originalType": st.sampled_from(sorted(p.EVENT_TYPES)),
                "bytes": st.integers(1, 10**9),
                "ref": st.from_regex(r"\Asha256:[0-9a-f]{64}\Z"),
            },
        ),
    ),
    (
        p.TranscriptRecord,
        "run-transcript.schema.json#/properties/params",
        _with_optional(
            {"runId": RUN_IDS, "record": TEXT},
            {
                "encoding": st.sampled_from(["utf-8", "base64"]),
                "kind": st.sampled_from(p.TRANSCRIPT_KINDS),
            },
        ),
    ),
    (
        p.ErrorData,
        "errors.schema.json#/$defs/anyError",
        _with_optional(
            {
                "code": st.sampled_from(
                    [
                        "runner.invalid-params",
                        "runner.already-initialized",
                        "runner.already-started",
                    ]
                ),
                "problem": NAME,
                "fix": NAME,
            },
            {"path": NAME},
        )
        | _with_optional(
            {
                "code": st.just("runner.unsupported-version"),
                "problem": NAME,
                "fix": NAME,
                "details": st.fixed_dictionaries(
                    {"supportedVersions": st.lists(st.integers(0, 9), min_size=1, unique=True)}
                ),
            },
            {"path": NAME},
        )
        | _with_optional(
            {
                "code": st.just("runner.requirement-unmet"),
                "problem": NAME,
                "fix": NAME,
                "details": _with_optional(
                    {"requirement": NAME, "wanted": NAME}, {"found": st.text(max_size=8)}
                ),
            },
            {"path": NAME},
        )
        | st.fixed_dictionaries(
            {
                "code": st.sampled_from(["scripted.invalid-script", "scripted.unknown-option"]),
                "problem": NAME,
                "fix": NAME,
                "details": st.fixed_dictionaries({"where": NAME}),
            }
        ),
    ),
]


@pytest.mark.parametrize(("cls", "ref", "data"), CASES, ids=[case[0].__name__ for case in CASES])
@settings(max_examples=40, deadline=None)
@given(st.data())
def test_each_type_reads_and_writes_exactly_the_schemas_json(
    cls: type[p.Message], ref: str, data: st.SearchStrategy[Any], draw: st.DataObject
) -> None:
    raw = draw.draw(data)
    validate(raw, ref)  # the strategy produces only schema-valid data
    message = cls.from_data(raw)
    written = message.to_data()
    assert written == raw
    validate(written, ref)
    assert cls.from_data(json.loads(json.dumps(written))) == message


def test_every_runner_event_type_has_a_python_type() -> None:
    covered = {case[0].TYPE for case in CASES if issubclass(case[0], p.RunEvent)}
    assert covered == {*p.EVENT_TYPES, "oversized"}


# Strictness: what the schema refuses, from_data refuses too

INIT = {
    "runId": RUN,
    "seq": 0,
    "type": "init",
    "runner": {"name": "s", "version": "1"},
    "effects": "checked",
    "tools": [],
}

CONTEXT = {
    "runId": RUN,
    "seq": 1,
    "type": "context",
    "kind": "compacted",
    "by": "engine",
    "message": "m",
}

_RESULT: dict[str, Any] = {"runId": RUN, "seq": 3, "type": "result", "message": "paused on wait"}
_HEADLINE = "https://troupe.run/protocol/question.schema.json#/$defs/headline"
_PAUSE: dict[str, Any] = {"callId": "c7", "tool": "wait", "input": {"for": "15m"}}

REFUSED: list[tuple[str, type[p.Message], dict[str, Any], str]] = [
    ("unknown field", p.InitEvent, {**INIT, "colour": "red"}, "unknown field"),
    (
        "unknown field on tool_call",
        p.ToolCallEvent,
        {
            "runId": RUN,
            "seq": 1,
            "type": "tool_call",
            "callId": "c1",
            "tool": "Read",
            "inputSummary": "{}",
            "input": {},
        },
        "ToolCallEvent: unknown field\\(s\\) 'input'",
    ),
    (
        "native on init",
        p.InitEvent,
        {**INIT, "native": {"type": "system", "subtype": "init"}},
        "unknown field",
    ),
    (
        "unnamed usage counter",
        p.ResultEvent,
        {
            "runId": RUN,
            "seq": 1,
            "type": "result",
            "status": "ok",
            "message": "",
            "usage": {"reasoningTokens": 3},
        },
        "unknown field",
    ),
    ("missing field", p.InitEvent, {k: v for k, v in INIT.items() if k != "tools"}, "missing"),
    ("wrong type", p.InitEvent, {**INIT, "tools": "Write"}, "must be an array"),
    ("bad run id", p.InitEvent, {**INIT, "runId": "has space"}, "doesn't match"),
    ("uppercase uuid", p.InitEvent, {**INIT, "runId": RUN.upper()}, "doesn't match"),
    (
        "bool as int",
        p.RetryEvent,
        {"runId": RUN, "seq": 1, "type": "retry", "attempt": True, "delayMs": 0, "reason": "other"},
        "must be an integer",
    ),
    (
        "negative",
        p.ToolResultEvent,
        {
            "runId": RUN,
            "seq": 1,
            "type": "tool_result",
            "callId": "c",
            "isError": False,
            "outputSummary": "",
            "outputBytes": -1,
        },
        "at least 0",
    ),
    *(
        (
            f"exit name {why}",
            p.ResultEvent,
            {
                "runId": RUN,
                "seq": 1,
                "type": "result",
                "status": "ok",
                "message": "",
                "exit": {"exit": name, "reason": "the tests pass"},
            },
            "exit",
        )
        for why, name in [("with trailing junk", "keep!!"), ("too long", "k" * 65)]
    ),
    (
        "error result without a reason",
        p.ResultEvent,
        {"runId": RUN, "seq": 1, "type": "result", "status": "error", "message": ""},
        "ResultEvent: an error result needs a reason",
    ),
    (
        "ok result with a reason",
        p.ResultEvent,
        {
            "runId": RUN,
            "seq": 1,
            "type": "result",
            "status": "ok",
            "message": "",
            "reason": "budget",
        },
        "ResultEvent: an ok result has no reason",
    ),
    (
        "reason off the list",
        p.ResultEvent,
        {
            "runId": RUN,
            "seq": 1,
            "type": "result",
            "status": "error",
            "message": "",
            "reason": "timeout",
        },
        "one of",
    ),
    (
        "bad enum",
        p.ResultEvent,
        {"runId": RUN, "seq": 1, "type": "result", "status": "success", "message": ""},
        "one of",
    ),
    ("context kind of its own", p.ContextEvent, {**CONTEXT, "kind": "pruned"}, "one of"),
    ("context by off the list", p.ContextEvent, {**CONTEXT, "by": "host"}, "one of"),
    ("context unknown count", p.ContextEvent, {**CONTEXT, "turnsBefore": 3}, "unknown field"),
    ("context null count", p.ContextEvent, {**CONTEXT, "tokensAfter": None}, "tokensAfter"),
    (
        "context without message",
        p.ContextEvent,
        {k: v for k, v in CONTEXT.items() if k != "message"},
        "missing",
    ),
    ("wrong type field", p.TurnEvent, {**INIT, "type": "init"}, "type must be 'turn'"),
    (
        "both costs",
        p.ResultEvent,
        {
            "runId": RUN,
            "seq": 1,
            "type": "result",
            "status": "ok",
            "message": "",
            "costUsd": 0.4,
            "estimatedCostUsd": 0.4,
        },
        "never both",
    ),
    (
        "negative estimate",
        p.ResultEvent,
        {
            "runId": RUN,
            "seq": 1,
            "type": "result",
            "status": "ok",
            "message": "",
            "estimatedCostUsd": -1,
        },
        "at least 0",
    ),
    (
        "served model with a control character",
        p.ServedModelEvent,
        {"runId": RUN, "seq": 1, "type": "served_model", "model": "bad\nname"},
        "doesn't match",
    ),
    (
        "served model too long",
        p.ServedModelEvent,
        {"runId": RUN, "seq": 1, "type": "served_model", "model": "m" * 257},
        "doesn't match",
    ),
    (
        "served model empty",
        p.ServedModelEvent,
        {"runId": RUN, "seq": 1, "type": "served_model", "model": ""},
        "doesn't match",
    ),
    (
        "no versions",
        p.InitializeParams,
        {"protocolVersions": [], "host": {"name": "t", "version": "1"}, "capabilities": []},
        "at least 1",
    ),
    (
        "unknown capability offered",
        p.InitializeParams,
        {
            "protocolVersions": [0],
            "host": {"name": "t", "version": "1"},
            "capabilities": ["widgets"],
        },
        "capabilities",
    ),
    (
        "unknown capability answered",
        p.InitializeResult,
        {
            "protocolVersion": 0,
            "runner": {"name": "t", "version": "1"},
            "capabilities": ["widgets"],
        },
        "capabilities",
    ),
    (
        "unknown transcript kind",
        p.TranscriptRecord,
        {"runId": RUN, "record": "x", "kind": "request"},
        "kind",
    ),
    (
        "paused result with a reason",
        p.ResultEvent,
        {**_RESULT, "status": "paused", "pause": _PAUSE, "reason": "other"},
        "reason",
    ),
    (
        "paused result that wasn't retried",
        p.ResultEvent,
        {**_RESULT, "status": "paused", "pause": _PAUSE, "notRetried": "side-effect"},
        "notRetried",
    ),
    ("paused result without a pause", p.ResultEvent, {**_RESULT, "status": "paused"}, "pause"),
    (
        "ok result with a pause",
        p.ResultEvent,
        {**_RESULT, "status": "ok", "pause": _PAUSE},
        "pause",
    ),
    (
        "shaped pausing input without its schema",
        p.Pausing,
        {
            "tools": [
                {
                    "name": "ask",
                    "description": "Ask.",
                    "inputs": {
                        "headline": {
                            "description": "h",
                            "required": True,
                            "shape": _HEADLINE,
                        }
                    },
                }
            ],
            "conversation": "/state/c.json",
        },
        "schema",
    ),
    (
        "pausing input both typed and shaped",
        p.Pausing,
        {
            "tools": [
                {
                    "name": "ask",
                    "description": "Ask.",
                    "inputs": {
                        "headline": {
                            "description": "h",
                            "required": True,
                            "value": {"type": "text"},
                            "shape": _HEADLINE,
                            "schema": {"type": "string"},
                        }
                    },
                }
            ],
            "conversation": "/state/c.json",
        },
        "value",
    ),
    (
        "pause input with a name that isn't one",
        p.ResultEvent,
        {**_RESULT, "status": "paused", "pause": {**_PAUSE, "input": {"For": "15m"}}},
        "input",
    ),
    ("pausing with no tools", p.Pausing, {"tools": [], "conversation": "/c"}, "tools"),
    (
        "pausing tool with a shaped input",
        p.Pausing,
        {
            "tools": [
                {
                    "name": "wait",
                    "description": "Wait.",
                    "inputs": {"for": {"description": "x", "required": True, "shape": "a"}},
                }
            ],
            "conversation": "/c",
        },
        "shape",
    ),
    (
        "pausing tool whose input's type is malformed",
        p.Pausing,
        {
            "tools": [
                {
                    "name": "wait",
                    "description": "Wait.",
                    "inputs": {
                        "for": {"description": "x", "required": True, "value": {"type": "hours"}}
                    },
                }
            ],
            "conversation": "/c",
        },
        r"value\.type",
    ),
    (
        "pausing tool with an input name off the pattern",
        p.Pausing,
        {
            "tools": [
                {
                    "name": "wait",
                    "description": "Wait.",
                    "inputs": {
                        "For": {"description": "x", "required": True, "value": {"type": "duration"}}
                    },
                }
            ],
            "conversation": "/c",
        },
        "For",
    ),
    (
        "resume from seq 0",
        p.Resume,
        {
            "conversation": "/c",
            "call": {"callId": "c7", "tool": "wait"},
            "result": {"content": "{}", "isError": False},
            "seq": 0,
        },
        "seq",
    ),
]


@pytest.mark.parametrize(("_", "cls", "data", "match"), REFUSED, ids=[r[0] for r in REFUSED])
def test_from_data_refuses_what_the_schema_refuses(
    _: str, cls: type[p.Message], data: dict[str, Any], match: str
) -> None:
    ref = {
        p.InitEvent: "run-event.schema.json#/$defs/init",
        p.RetryEvent: "run-event.schema.json#/$defs/retry",
        p.ContextEvent: "run-event.schema.json#/$defs/context",
        p.ToolCallEvent: "run-event.schema.json#/$defs/tool_call",
        p.ToolResultEvent: "run-event.schema.json#/$defs/tool_result",
        p.ResultEvent: "run-event.schema.json#/$defs/result",
        p.ServedModelEvent: "run-event.schema.json#/$defs/served_model",
        p.TurnEvent: "run-event.schema.json#/$defs/turn",
        p.InitializeParams: "initialize.schema.json#/properties/params",
        p.InitializeResult: "initialize.schema.json#/$defs/result",
        p.TranscriptRecord: "run-transcript.schema.json#/properties/params",
        p.Pausing: "run-start.schema.json#/$defs/pausing",
        p.Resume: "run-start.schema.json#/$defs/resume",
    }[cls]
    assert not is_valid(data, ref)
    with pytest.raises(p.ProtocolError, match=match):
        cls.from_data(data)


def test_parse_event_dispatches_on_type_and_refuses_troupes_own_oversized_event() -> None:
    assert isinstance(p.parse_event(INIT), p.InitEvent)
    oversized = {
        "runId": RUN,
        "seq": 1,
        "type": "oversized",
        "originalType": "log",
        "bytes": 9,
        "ref": "sha256:" + "0" * 64,
    }
    with pytest.raises(p.ProtocolError, match="unknown event type 'oversized'"):
        p.parse_event(oversized)
    with pytest.raises(p.ProtocolError, match="unknown event type"):
        p.parse_event({"type": "thought"})


def test_parse_event_reads_a_context_event_with_only_the_counts_it_carries() -> None:
    event = p.parse_event({**CONTEXT, "tokensBefore": 41000})
    assert isinstance(event, p.ContextEvent)
    assert (event.kind, event.by, event.tokens_before, event.tokens_after) == (
        "compacted",
        "engine",
        41000,
        None,
    )
    assert event.to_data() == {**CONTEXT, "tokensBefore": 41000}


# Reading lines from a runner


def test_parse_line_sorts_notifications_and_responses() -> None:
    note = p.parse_line(b'{"jsonrpc":"2.0","method":"run/event","params":{"a":1}}\n')
    assert (note.method, note.params) == ("run/event", {"a": 1})
    ok = p.parse_line(b'{"jsonrpc":"2.0","id":3,"result":{}}')
    assert (ok.id, ok.result) == (3, {})
    error = p.parse_line(
        b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"m",'
        b'"data":{"code":"runner.parse","problem":"p","fix":"f"}}}'
    )
    assert error.error is not None
    assert error.error.data.code == "runner.parse"


@pytest.mark.parametrize(
    "line",
    [
        b"not json at all",
        b"\xff\xfe",
        b"[1, 2]",
        b'{"jsonrpc":"1.0","method":"x","params":{}}',
        b'{"jsonrpc":"2.0","id":1,"method":"run/start","params":{}}',
        b'{"jsonrpc":"2.0","id":true,"result":{}}',
        b'{"jsonrpc":"2.0","id":1,"result":[]}',
        b'{"jsonrpc":"2.0","id":1,"error":{"code":1,"message":"no data"}}',
    ],
)
def test_parse_line_refuses_anything_a_runner_may_not_send(line: bytes) -> None:
    with pytest.raises(p.ProtocolError):
        p.parse_line(line)


def test_messages_the_host_builds_validate_as_host_messages() -> None:
    sent = [
        p.request(1, "initialize", p.InitializeParams([0], p.Named("troupe", "0.0.1"), [])),
        p.request(
            2,
            "run/start",
            p.RunStartParams(
                RUN,
                "go",
                "/w",
                {"script": {"steps": []}},
                p.StartLimits(65536),
                p.READ_ONLY_DECLARATION,
                "/s",
                "fail",
            ),
        ),
        p.request(3, "run/cancel", p.RunCancelParams(RUN)),
        p.request(4, "shutdown", p.Empty()),
    ]
    for message in sent:
        validate(message, "message.schema.json#/$defs/fromHost")


# Ambiguous JSON is refused, never read with a guess (design D1a)


@pytest.mark.parametrize(
    "line",
    [
        b'{"jsonrpc":"2.0","method":"run/event","method":"run/transcript","params":{}}',
        b'{"jsonrpc":"2.0","method":"run/event","params":{"seq":1,"seq":2}}',
        b'{"jsonrpc":"2.0","method":"run/event","params":{"costUsd":NaN}}',
        b'{"jsonrpc":"2.0","method":"run/event","params":{"costUsd":Infinity}}',
        b'{"jsonrpc":"2.0","method":"run/event","params":{"costUsd":-Infinity}}',
    ],
    ids=["duplicate top-level key", "duplicate nested key", "NaN", "Infinity", "-Infinity"],
)
def test_parse_line_refuses_ambiguous_json(line: bytes) -> None:
    with pytest.raises(p.ProtocolError, match=r"ambiguous JSON|isn't a JSON number"):
        p.parse_line(line)


def test_parse_line_reads_a_message_ending_in_a_carriage_return_and_line_feed() -> None:
    note = p.parse_line(b'{"jsonrpc":"2.0","method":"run/event","params":{}}\r\n')
    assert note.method == "run/event"


# Requirement: Init says how the runner applies the effects (spec: runner-protocol;
# require-always-written-fields design D1): an init without it doesn't validate wherever troupe
# reads one, as a runner sends it and as troupe recorded it.


def test_a_runner_sent_init_without_effects_is_refused_naming_it() -> None:
    without = {key: value for key, value in INIT.items() if key != "effects"}
    with pytest.raises(p.ProtocolError, match="InitEvent: missing required field 'effects'"):
        p.parse_event(without)
    assert not is_valid(without, "run-event.schema.json#/$defs/event")


def test_a_recorded_init_without_effects_is_refused_as_a_host_event_naming_it() -> None:
    without = {key: value for key, value in INIT.items() if key != "effects"}
    with pytest.raises(p.ProtocolError, match="InitEvent: missing required field 'effects'"):
        p.InitEvent.from_data(without)
    assert not is_valid(without, "run-event.schema.json#/$defs/hostEvent")


# Requirement: The SDK's result type carries the reason


def test_a_runner_cant_build_an_error_result_without_a_reason() -> None:
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: an error result needs a reason"):
        p.ResultEvent(run_id=RUN, seq=1, status="error", message="401")


def test_a_runner_cant_build_an_ok_result_with_a_reason() -> None:
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: an ok result has no reason"):
        p.ResultEvent(run_id=RUN, seq=1, status="ok", message="done", reason="budget")


def test_the_host_parsing_an_error_result_without_a_reason_refuses_it_naming_reason() -> None:
    data = {"runId": RUN, "seq": 1, "type": "result", "status": "error", "message": "401"}
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: .*reason"):
        p.parse_event(data)


def test_an_error_result_with_a_reason_round_trips() -> None:
    event = p.ResultEvent(run_id=RUN, seq=1, status="error", message="401", reason="authentication")
    assert event.to_data()["reason"] == "authentication"
    assert p.parse_event(event.to_data()) == event


# Requirement: The SDK's result type carries notRetried


def test_a_runner_cant_build_an_ok_result_that_wasnt_retried() -> None:
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: an ok result has no notRetried"):
        p.ResultEvent(run_id=RUN, seq=1, status="ok", message="done", not_retried="side-effect")


@pytest.mark.parametrize("reason", [r for r in p.FAILURE_REASONS if r not in p.RETRY_REASONS])
def test_a_runner_cant_build_a_result_not_retried_beside_a_reason_no_retry_names(
    reason: p.FailureReason,
) -> None:
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: notRetried is only on .*" + reason):
        p.ResultEvent(
            run_id=RUN, seq=1, status="error", message="m", reason=reason, not_retried="side-effect"
        )


def test_the_host_parsing_not_retried_beside_a_reason_no_retry_names_refuses_it() -> None:
    data = {
        "runId": RUN,
        "seq": 1,
        "type": "result",
        "status": "error",
        "message": "spent",
        "reason": "budget",
        "notRetried": "side-effect",
    }
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: .*notRetried"):
        p.parse_event(data)


@pytest.mark.parametrize("reason", p.RETRY_REASONS)
def test_an_error_result_not_retried_round_trips(reason: p.RetryReason) -> None:
    event = p.ResultEvent(
        run_id=RUN, seq=1, status="error", message="lost", reason=reason, not_retried="side-effect"
    )
    assert event.to_data()["notRetried"] == "side-effect"
    assert p.parse_event(event.to_data()) == event


def test_an_error_result_without_not_retried_leaves_it_out() -> None:
    event = p.ResultEvent(run_id=RUN, seq=1, status="error", message="lost", reason="network")
    assert "notRetried" not in event.to_data()


# Requirement: The SDK never repeats a refused endpoint (runtime-checks design D8, #323)

ENDPOINT_CANARY = st.text(
    alphabet="ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789", min_size=12
)
REFUSED_ENDPOINTS = [
    "https://user:{}@example.com/v1",
    "https://{}@example.com/v1",
    "https://example.com/v1?key={}",
    "https://example.com/v1#{}",
    "http://example.com/{} x",
]


def _run_start(endpoint: str) -> dict[str, Any]:
    data = p.RunStartParams(
        run_id=RUN,
        direction="",
        workspace="/w",
        options={},
        limits=p.StartLimits(event_max_bytes=1000),
        effects=p.READ_ONLY_DECLARATION,
        scratch="/s",
        on_context_full="fail",
        runtime=p.RunStartRuntime(
            name="box", endpoint="https://example.com/v1", model="m", credential=False
        ),
    ).to_data()
    data["runtime"]["endpoint"] = endpoint
    return data


@given(st.sampled_from(REFUSED_ENDPOINTS), ENDPOINT_CANARY)
def test_a_refused_endpoint_is_named_but_none_of_its_value_is_repeated(
    shape: str, canary: str
) -> None:
    endpoint = shape.format(canary)
    with pytest.raises(p.ProtocolError) as raised:
        p.RunStartParams.from_data(_run_start(endpoint))
    message = str(raised.value)
    assert "runtime.endpoint" in message
    assert "user info" in message
    assert canary not in message
    assert "example.com" not in message


def test_another_pattern_checked_field_still_shows_its_value() -> None:
    with pytest.raises(p.ProtocolError, match="'has space'"):
        p.RunStartParams.from_data({**_run_start("https://example.com/v1"), "runId": "has space"})


# Requirement: Run start carries the run's runtime (in-process-runner design D5)


def test_an_in_process_runtime_has_no_endpoint_and_an_endpoint_null_is_refused() -> None:
    data = _run_start("https://example.com/v1")
    del data["runtime"]["endpoint"]
    assert is_valid(data, "run-start.schema.json#/properties/params", runner=None)
    assert p.RunStartParams.from_data(data).runtime == p.RunStartRuntime(
        name="box", model="m", credential=False
    )
    data["runtime"]["endpoint"] = None
    assert not is_valid(data, "run-start.schema.json#/properties/params", runner=None)
    with pytest.raises(p.ProtocolError, match=r"runtime\.endpoint"):
        p.RunStartParams.from_data(data)


# Requirement: The SDK parses the runtime's engine


def test_an_engine_in_run_start_is_parsed_and_its_absence_is_none() -> None:
    data = _run_start("https://example.com/v1")
    assert p.RunStartParams.from_data(data).runtime.engine is None  # type: ignore[union-attr]
    data["runtime"]["engine"] = "lm-studio"
    assert is_valid(data, "run-start.schema.json#/properties/params", runner=None)
    assert p.RunStartParams.from_data(data).runtime.engine == "lm-studio"  # type: ignore[union-attr]


def test_an_engine_the_protocol_doesnt_name_is_refused_naming_the_field_and_the_engines() -> None:
    data = _run_start("https://example.com/v1")
    data["runtime"]["engine"] = "vllm"
    assert not is_valid(data, "run-start.schema.json#/properties/params", runner=None)
    with pytest.raises(p.ProtocolError) as raised:
        p.RunStartParams.from_data(data)
    message = str(raised.value)
    assert "runtime.engine" in message
    for engine in p.RUNTIME_ENGINES:
        assert repr(engine) in message


# Requirement: A message's strings are Unicode text (host-robustness design D3)


@pytest.mark.parametrize(
    ("value", "where"),
    [
        ({"params": {"record": "a\ud800b"}}, ("params.record", "\ud800")),
        ({"params": {"items": ["ok", "x\udfff"]}}, ("params.items[1]", "\udfff")),
        ({"params": {"k\udc80": 1}}, ("params", "\udc80")),
        ("\ud800", ("the message", "\ud800")),
        ({"params": {"record": "a\U0001f600b", "n": 1}}, None),
    ],
    ids=["value", "list item", "key", "the message itself", "a surrogate pair is text"],
)
def test_lone_surrogate_names_where_the_first_one_is(
    value: object, where: tuple[str, str] | None
) -> None:
    assert p.lone_surrogate(value) == where


def test_unicode_text_replaces_each_lone_surrogate_with_the_replacement_character() -> None:
    value = {"k\udc80": ["a\ud800b", 1, None, "\U0001f600"]}
    assert p.unicode_text(value) == {"k�": ["a�b", 1, None, "\U0001f600"]}
    assert p.lone_surrogate(p.unicode_text(value)) is None


@given(st.text(), st.text())
def test_encode_line_writes_one_utf8_line_that_reads_back_as_text(key: str, text: str) -> None:
    line, replaced = p.encode_line({"jsonrpc": "2.0", "method": "run/event", "params": {key: text}})
    assert replaced == sum(1 for char in key + text if "\ud800" <= char <= "\udfff")
    assert line.endswith(b"\n")
    assert b"\n" not in line[:-1]
    message = json.loads(line.decode("utf-8"))
    assert p.lone_surrogate(message) is None
    assert message["params"] == p.unicode_text({key: text})


# Requirement: A second initialize is refused (host-robustness design D4)


def test_a_second_initialize_is_refused_with_the_contracts_code_naming_the_runner() -> None:
    problem, fix = p.already_initialized("Ollama")
    assert p.ALREADY_INITIALIZED == "runner.already-initialized"
    assert problem.startswith("The Ollama runner already answered initialize")
    assert "stands" in problem
    assert fix == "Send initialize once, as the first message to each runner process."


def test_replaced_note_names_the_runner_the_message_and_the_count() -> None:
    note = p.replaced_note("Ollama", {"jsonrpc": "2.0", "id": 7, "error": {}}, 1)
    assert note == (
        b"Ollama runner: the engine's text wasn't Unicode: 1 lone surrogate in the answer to "
        b"request 7 was written as U+FFFD\n"
    )


def test_the_unicode_text_walks_take_any_depth_json_loads_reads() -> None:
    # Walked without recursion (review of #437): deeper than Python's recursion limit.
    deep: object = "x\ud800"
    for _ in range(sys.getrecursionlimit() * 3):
        deep = [deep]
    value = {"params": {"input": deep}}
    clean, replaced = p.unicode_text_counted(value)
    assert replaced == 1
    where = p.lone_surrogate(value)
    assert where is not None
    assert where[0].startswith("params.input[0][0]")
    assert p.lone_surrogate(clean) is None
    assert p.surrogate_paths(value) == [where[0]]


def test_unicode_text_keeps_the_order_and_shape_of_what_it_cleans() -> None:
    value = {"b": [1, "x\ud800", {"z": None, "a\udfff": True}], "a": 2.5}
    clean, replaced = p.unicode_text_counted(value)
    assert replaced == 2
    assert clean == {"b": [1, "x�", {"z": None, "a�": True}], "a": 2.5}
    assert list(clean) == ["b", "a"]
    assert list(clean["b"][2]) == ["z", "a�"]


# Requirement: The SDK's types carry the resume contract


def test_a_runner_cant_build_a_paused_result_with_a_reason() -> None:
    pause = p.PauseCall(call_id="c7", tool="wait", input={"for": "15m"})
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: a paused result has no reason"):
        p.ResultEvent(
            run_id=RUN, seq=3, status="paused", message="paused", pause=pause, reason="other"
        )


def test_a_runner_cant_build_an_ok_result_with_a_pause() -> None:
    pause = p.PauseCall(call_id="c7", tool="wait", input={"for": "15m"})
    with pytest.raises(p.ProtocolError, match=r"ResultEvent: only a paused result has a pause"):
        p.ResultEvent(run_id=RUN, seq=3, status="ok", message="done", pause=pause)


def test_a_paused_result_round_trips_with_its_pause() -> None:
    event = p.ResultEvent(
        run_id=RUN,
        seq=3,
        status="paused",
        message="paused on wait",
        pause=p.PauseCall(call_id="c7", tool="wait", input={"for": "15m"}),
    )
    data = event.to_data()
    validate(data, "run-event.schema.json#/$defs/result")
    assert data["pause"] == {"callId": "c7", "tool": "wait", "input": {"for": "15m"}}
    assert p.parse_event(data) == event


def test_resume_is_a_capability_the_contract_defines() -> None:
    assert p.RESUME_CAPABILITY == "resume"
    assert p.RESUME_CAPABILITY in p.CAPABILITIES
    answer = p.InitializeResult(
        protocol_version=0,
        runner=p.Named(name="scripted", version="1"),
        capabilities=[p.TRANSCRIPT_KINDS_CAPABILITY, p.RESUME_CAPABILITY],
    )
    validate(answer.to_data(), "initialize.schema.json#/$defs/result")


def test_a_pausing_tools_inputs_are_read_as_declared_types() -> None:
    pausing = p.Pausing.from_data(
        {
            "tools": [
                {
                    "name": "wait-until",
                    "description": "Wait until a datetime.",
                    "inputs": {
                        "until": {
                            "description": "When.",
                            "required": True,
                            "value": {"type": "datetime", "offset": "required"},
                        }
                    },
                }
            ],
            "conversation": "/state/conversation.json",
        }
    )
    (declared,) = pausing.tools[0].inputs["until"].declared()
    assert declared.TYPE == "datetime"
    assert isinstance(declared, DateTime)
    assert declared.offset == "required"


def test_pausing_that_offers_one_tool_twice_is_refused_naming_it() -> None:
    tool = {
        "name": "wait",
        "description": "Wait.",
        "inputs": {"for": {"description": "x", "required": True, "value": {"type": "duration"}}},
    }
    with pytest.raises(p.ProtocolError, match=r"Pausing\.tools: offers wait more than once"):
        p.Pausing.from_data({"tools": [tool, tool], "conversation": "/c"})
