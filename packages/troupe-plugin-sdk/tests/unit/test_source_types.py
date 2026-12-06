"""The SDK's source contract types agree with the schemas in protocol/schemas/source/ (spec:
source-protocol, plugin-sdk; signal-sources design D1 to D3)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from source_schemas import is_valid, validate
from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.messages import Message, ProtocolError

NAME = st.text(st.characters(min_codepoint=0x21, max_codepoint=0x7E), min_size=1, max_size=20)
NAMED = st.fixed_dictionaries({"name": NAME, "version": NAME})
INSTANT = (
    st.datetimes()
    .map(lambda moment: moment.strftime("%Y-%m-%dT%H:%M:%SZ"))
    .filter(lambda text: len(text) == 20)
)
REASONS = st.lists(st.sampled_from(s.REASONS), min_size=1, unique=True)
NUMBER = st.integers(1, 10**6)
REPO = NAME.map(lambda name: f"owner/{name}")
STATE = st.fixed_dictionaries(
    {"status": st.sampled_from(s.STATUSES), "observedAt": INSTANT}, optional={"blockedBy": REASONS}
)
SUBJECT = st.one_of(
    st.fixed_dictionaries({"kind": st.just("pull-request"), "number": NUMBER, "repo": REPO}),
    st.fixed_dictionaries(
        {
            "kind": st.just("pull-request"),
            "number": NUMBER,
            "remote": st.just("git@github.com:o/r.git"),
        }
    ),
)
RESOLVED = st.fixed_dictionaries({"kind": st.just("pull-request"), "number": NUMBER, "repo": REPO})
ACTOR = st.fixed_dictionaries({"name": NAME})
EVENT = st.one_of(
    st.fixed_dictionaries(
        {"transition": st.sampled_from(["opened", "ready", "merged", "closed"]), "at": INSTANT},
        optional={"by": ACTOR},
    ),
    st.fixed_dictionaries(
        {"transition": st.just("blocked"), "reasons": REASONS}, optional={"by": ACTOR}
    ),
)

CASES: list[tuple[type[Message], str, st.SearchStrategy[Any]]] = [
    (
        s.InitializeParams,
        "initialize.schema.json#/properties/params",
        st.fixed_dictionaries(
            {
                "protocolVersions": st.lists(st.integers(0, 9), min_size=1, unique=True),
                "host": NAMED,
                "connection": st.fixed_dictionaries(
                    {
                        "endpoint": st.sampled_from(
                            ["https://api.github.com", "https://ghe.example.com/api/v3"]
                        ),
                        "credential": st.booleans(),
                    }
                ),
            }
        ),
    ),
    (
        s.InitializeResult,
        "initialize.schema.json#/$defs/result",
        st.fixed_dictionaries(
            {
                "protocolVersion": st.integers(0, 9),
                "source": NAMED,
                "transitions": st.lists(st.sampled_from(s.TRANSITIONS), min_size=1, unique=True),
            }
        ),
    ),
    (
        s.CheckParams,
        "check.schema.json#/properties/params",
        st.fixed_dictionaries(
            {"subject": SUBJECT, "transition": st.sampled_from(s.TRANSITIONS)},
            optional={"last": STATE},
        ),
    ),
    (
        s.CheckResult,
        "check.schema.json#/$defs/result",
        st.one_of(
            st.fixed_dictionaries(
                {"outcome": st.just("reached"), "subject": RESOLVED, "state": STATE, "event": EVENT}
            ),
            st.fixed_dictionaries(
                {"outcome": st.just("not-yet"), "subject": RESOLVED, "state": STATE}
            ),
        ),
    ),
]


@pytest.mark.parametrize(("cls", "ref", "strategy"), CASES, ids=[c.__name__ for c, _, _ in CASES])
@given(data=st.data())
def test_valid_source_messages_round_trip_and_validate(
    cls: type[Message], ref: str, strategy: st.SearchStrategy[Any], data: st.DataObject
) -> None:
    value = data.draw(strategy)
    validate(value, ref)
    assert cls.from_data(value).to_data() == value


REFUSED: list[tuple[type[Message], str, dict[str, Any], str]] = [
    (
        s.Subject,
        "shapes.schema.json#/$defs/subject",
        {"kind": "pull-request", "number": 12, "repo": "o/r", "remote": "git@github.com:o/r.git"},
        "exactly one of 'repo' and 'remote'",
    ),
    (
        s.Subject,
        "shapes.schema.json#/$defs/subject",
        {"kind": "pull-request", "number": 12},
        "exactly one of 'repo' and 'remote'",
    ),
    (s.Subject, "shapes.schema.json#/$defs/subject", {"number": 0, "repo": "o/r"}, "at least 1"),
    (
        s.Event,
        "shapes.schema.json#/$defs/event",
        {"transition": "blocked", "at": "2026-12-05T10:31:00Z", "reasons": ["conflict"]},
        "no 'at'",
    ),
    (s.Event, "shapes.schema.json#/$defs/event", {"transition": "blocked"}, "'reasons'"),
    (s.Event, "shapes.schema.json#/$defs/event", {"transition": "merged"}, "'at'"),
    (
        s.Event,
        "shapes.schema.json#/$defs/event",
        {"transition": "merged", "at": "2026-12-05T10:31:00Z", "reasons": ["conflict"]},
        "only a blocked event",
    ),
    (
        s.Event,
        "shapes.schema.json#/$defs/event",
        {"transition": "approved", "at": "2026-12-05T10:31:00Z"},
        "must be one of",
    ),
    (
        s.State,
        "shapes.schema.json#/$defs/state",
        {"status": "open", "observedAt": "2026-12-05T10:31:00+11:00"},
        "doesn't match",
    ),
    (
        s.State,
        "shapes.schema.json#/$defs/state",
        {"status": "open", "observedAt": "2026-12-05T10:31:00Z", "blockedBy": []},
        "at least 1",
    ),
    (
        s.CheckResult,
        "check.schema.json#/$defs/result",
        {
            "outcome": "not-yet",
            "subject": {"kind": "pull-request", "number": 1, "repo": "o/r"},
            "state": {"status": "open", "observedAt": "2026-12-05T10:31:00Z"},
            "event": {"transition": "opened", "at": "2026-12-05T10:31:00Z"},
        },
        "exactly when its outcome is 'reached'",
    ),
    (
        s.InitializeResult,
        "initialize.schema.json#/$defs/result",
        {
            "protocolVersion": 0,
            "source": {"name": "x", "version": "1"},
            "transitions": ["merged", "merged"],
        },
        "must not repeat",
    ),
]


@pytest.mark.parametrize(
    ("cls", "ref", "data", "named"),
    REFUSED,
    ids=[f"{c.__name__}-{i}" for i, (c, *_) in enumerate(REFUSED)],
)
def test_what_the_schema_refuses_fails_to_parse_naming_why(
    cls: type[Message], ref: str, data: dict[str, Any], named: str
) -> None:
    assert not is_valid(data, ref)
    with pytest.raises(ProtocolError, match=named):
        cls.from_data(data)


def test_a_connections_bad_endpoint_is_refused_without_repeating_it() -> None:
    with pytest.raises(ProtocolError) as raised:
        s.Connection.from_data({"endpoint": "https://user:hunter2@x/", "credential": False})
    assert "hunter2" not in str(raised.value)


def test_a_source_error_with_a_code_the_contract_lacks_is_a_bug() -> None:
    with pytest.raises(ValueError, match="isn't one of the source contract's codes"):
        s.SourceError("source.mine", "p", "f")


@pytest.mark.parametrize("code", sorted(s.ERROR_CODES))
def test_every_contract_code_makes_a_valid_error_response(code: str) -> None:
    known: dict[str, dict[str, object]] = {
        s.UNSUPPORTED_VERSION: {"supportedVersions": [0]},
        s.UNSUPPORTED_TRANSITION: {"transitions": ["merged"]},
        s.UNAVAILABLE: {"status": 502},
    }
    details = known.get(code)
    response = s.SourceError(code, "What went wrong.", "What to do.", details).response(7)
    validate(response, "error-response.schema.json")
    validate(response, "message.schema.json#/$defs/fromSource")


STATE_DATA = {"status": "open", "observedAt": "2026-12-05T10:31:00Z"}
RESOLVED_DATA = {"kind": "pull-request", "number": 1, "repo": "o/r"}
HOST_AND_CONNECTION = {
    "host": {"name": "troupe", "version": "0.6.0"},
    "connection": {"endpoint": "https://api.github.com", "credential": False},
}

EXACT: list[tuple[type[Message], dict[str, Any], str]] = [
    (
        s.Subject,
        {"number": 12, "repo": "o/r", "remote": "git@github.com:o/r.git"},
        "Subject: must have exactly one of 'repo' and 'remote'",
    ),
    (
        s.CheckParams,
        {"subject": {"number": 12}, "transition": "merged"},
        "CheckParams.subject: must have exactly one of 'repo' and 'remote'",
    ),
    (s.Event, {"transition": "blocked"}, "Event: a blocked event must list its 'reasons'"),
    (
        s.Event,
        {"transition": "blocked", "at": "2026-12-05T10:31:00Z", "reasons": ["conflict"]},
        "Event: a blocked event has no 'at': hosts don't say when",
    ),
    (s.Event, {"transition": "merged"}, "Event: a merged event must say when it happened ('at')"),
    (
        s.Event,
        {"transition": "merged", "at": "2026-12-05T10:31:00Z", "reasons": ["conflict"]},
        "Event: only a blocked event has 'reasons'",
    ),
    (
        s.InitializeParams,
        {"protocolVersions": [0, -1], **HOST_AND_CONNECTION},
        "InitializeParams: protocol versions start at 0",
    ),
    (
        s.CheckResult,
        {"outcome": "reached", "subject": RESOLVED_DATA, "state": STATE_DATA},
        "CheckResult: has an 'event' exactly when its outcome is 'reached'",
    ),
]


@pytest.mark.parametrize(
    ("cls", "data", "message"),
    EXACT,
    ids=[f"{c.__name__}-{i}" for i, (c, *_) in enumerate(EXACT)],
)
def test_a_rule_beyond_one_field_is_refused_with_its_place_and_exact_message(
    cls: type[Message], data: dict[str, Any], message: str
) -> None:
    with pytest.raises(ProtocolError) as raised:
        cls.from_data(data)
    assert str(raised.value) == message


def test_a_source_errors_text_is_its_problem() -> None:
    assert str(s.SourceError(s.UNAVAILABLE, "The host is down.", "Retry.")) == "The host is down."
