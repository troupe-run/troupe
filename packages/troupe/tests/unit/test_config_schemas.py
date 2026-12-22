"""Config's schemas accept what they should, and its generated models accept exactly what the
schemas accept (spec: config; config-model design D2, D6, D11).

Its tests that start a process, open a socket or use a git theatre are in
integration/test_config_schemas_integration.py."""

import copy
import re
from typing import Any

import jsonschema
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from pydantic import ValidationError

from config_schemas_shared import generator
from event_schemas import HASH, LINEAGE, ULID
from protocol_schemas import PROTOCOL_BASE, SCRIPTED, validator_for
from runtesting import INIT, OK, script
from troupe.core.config.base import StrictModel
from troupe.core.config.models import (
    Actor,
    ActorRunLimits,
    ConfigChanged,
    Flow,
    Person,
    Role,
    Runtime,
    Source,
    Theatre,
)

ACTOR_URI = PROTOCOL_BASE + "config/actor.schema.json"
ACTOR = validator_for(ACTOR_URI, SCRIPTED)
RECORD = validator_for(PROTOCOL_BASE + "event-record.schema.json", SCRIPTED)

SCRIPT = script(INIT, OK)
ACTOR_FILE: dict[str, Any] = {
    "$schema": "https://troupe.run/protocol/0/config/actor.schema.json",
    "runner": "scripted",
    "options": SCRIPT,
    "expect": ["out/hello.txt"],
}

# Requirement: An actor is defined by its runner, options, effect check and character (the file)


def _changed(data: dict[str, Any], **changes: object) -> dict[str, Any]:
    result = copy.deepcopy(data)
    for key, value in changes.items():
        if value is ...:
            result.pop(key, None)
        else:
            result[key] = value
    return result


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(ACTOR_FILE, id="a whole actor file"),
        pytest.param(_changed(ACTOR_FILE, options=...), id="no options"),
        pytest.param(_changed(ACTOR_FILE, expect=[]), id="an explicit empty effect check"),
        pytest.param(_changed(ACTOR_FILE, **{"$schema": ...}), id="no schema key"),
    ],
)
def test_the_actor_schema_accepts(value: dict[str, Any]) -> None:
    ACTOR.validate(value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(_changed(ACTOR_FILE, runnr="scripted"), id="an unknown key"),
        pytest.param(_changed(ACTOR_FILE, expect=...), id="no effect check written"),
        pytest.param(_changed(ACTOR_FILE, runner=...), id="no runner"),
        pytest.param(_changed(ACTOR_FILE, expect=["/etc/passwd"]), id="an absolute path"),
        pytest.param(_changed(ACTOR_FILE, expect=["C:/x"]), id="a drive"),
        pytest.param(_changed(ACTOR_FILE, expect=["../elsewhere.txt"]), id="a path leaving it"),
        pytest.param(_changed(ACTOR_FILE, runner="Scripted"), id="a runner name that doesn't fit"),
        pytest.param(
            _changed(ACTOR_FILE, approvers=["director"]),
            id="approvers, which an actor no longer has: an approval is a flow's step",
        ),
        pytest.param(
            _changed(ACTOR_FILE, options={"script": SCRIPT["script"], "speed": 2}),
            id="an option the runner doesn't define",
        ),
        pytest.param(
            _changed(ACTOR_FILE, **{"$schema": "../local/schemas/config/other.schema.json"}),
            id="a schema path naming another kind",
        ),
    ],
)
def test_the_actor_schema_refuses(value: dict[str, Any]) -> None:
    assert not ACTOR.is_valid(value)


# Requirement: A runtime is a named service with an endpoint, a model and a credential reference

RUNTIME = validator_for(PROTOCOL_BASE + "config/runtime.schema.json")
RUNTIME_FILE: dict[str, Any] = {
    "$schema": "https://troupe.run/protocol/0/config/runtime.schema.json",
    "endpoint": "https://api.openai.com/v1",
    "model": "gpt-test",
    "credential": {"env": "OPENAI_API_KEY"},
}


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(RUNTIME_FILE, id="a whole runtime file"),
        pytest.param({}, id="nothing set, overriding nothing of a built-in"),
        pytest.param({"model": "gpt-test"}, id="only a model"),
        pytest.param({"endpoint": "http://127.0.0.1:11434"}, id="loopback with a port"),
        pytest.param({"endpoint": "http://[::1]:1234/v1"}, id="IPv6 loopback"),
        pytest.param({"endpoint": "https://example.com"}, id="no path"),
        pytest.param({"credential": {"env": "_MY_KEY_2"}}, id="a variable starting with _"),
        pytest.param({"credential": {"env": "TROUPEX"}}, id="TROUPE without its underscore"),
    ],
)
def test_the_runtime_schema_accepts(value: dict[str, Any]) -> None:
    RUNTIME.validate(value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param({"endpoint": "https://user:secret@example.com/v1"}, id="user info"),
        pytest.param({"endpoint": "https://example.com/v1?key=x"}, id="a query"),
        pytest.param({"endpoint": "https://example.com/v1#x"}, id="a fragment"),
        pytest.param({"endpoint": "ftp://example.com"}, id="ftp"),
        pytest.param({"endpoint": "localhost:11434"}, id="no scheme"),
        pytest.param({"endpoint": "https://"}, id="no host"),
        pytest.param({"endpoint": "https://example.com/a b"}, id="whitespace"),
        pytest.param({"endpoint": "https://example.com\n"}, id="a trailing newline"),
        pytest.param({"model": ""}, id="an empty model"),
        pytest.param({"model": "gpt\n"}, id="a model with a newline"),
        pytest.param({"credential": {"env": "MY KEY"}}, id="a variable with a space"),
        pytest.param({"credential": {"env": "1KEY"}}, id="a variable starting with a digit"),
        pytest.param({"credential": {"env": "OPENAI_API_KEY\n"}}, id="a trailing newline"),
        pytest.param({"credential": {"env": "TROUPE_RUNTIME_CREDENTIAL"}}, id="troupe's own"),
        pytest.param({"credential": {"env": "troupe_x"}}, id="troupe's own, in lower case"),
        pytest.param({"credential": {"value": "sk-x"}}, id="a credential's value"),
        pytest.param({"credential": {"env": "K", "value": "sk-x"}}, id="a value beside env"),
        pytest.param({"credential": {}}, id="a credential naming nothing"),
        pytest.param({"credential": "OPENAI_API_KEY"}, id="a credential that isn't a group"),
        pytest.param({"api": "openai"}, id="an unknown field"),
    ],
)
def test_the_runtime_schema_refuses(value: dict[str, Any]) -> None:
    assert not RUNTIME.is_valid(value)


# Requirement: A flow is a config kind of its own (spec: flows)

FLOW = validator_for(PROTOCOL_BASE + "config/flow.schema.json")


@pytest.mark.parametrize(
    "value",
    [
        pytest.param({"steps": {"writer": {"performer": "writer"}}}, id="one step"),
        pytest.param(
            {
                "$schema": "https://troupe.run/protocol/0/config/flow.schema.json",
                "start": "write",
                "steps": {
                    "write": {"performer": "writer", "next": "review"},
                    "review": {"performer": "reviewer", "direction": "review it", "next": "fix"},
                    "fix": {"performer": "writer", "timeout": "30m"},
                },
            },
            id="three steps, one actor twice, a direction and a timeout",
        ),
        pytest.param(
            {
                "start": "review",
                "steps": {
                    "review": {
                        "performer": "editor",
                        "next": {
                            "approve": "land",
                            "amend": "rewrite",
                            "reject": "discard",
                            "hold": "stop",
                            "failed": "rewrite",
                            "timeout": "discard",
                        },
                    },
                    "rewrite": {"performer": "writer"},
                },
            },
            id="named exits, the built-in ends, and failed and timeout routed",
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "next": "land"}}}, id="a next of land"
        ),
        pytest.param(
            {
                "start": "pause",
                "steps": {
                    "pause": {"tool": "wait", "next": {"done": "go", "failed": "stop"}},
                    "go": {"performer": "writer"},
                },
            },
            id="a tool step routing done and failed",
        ),
        pytest.param(
            {
                "steps": {
                    "confirm": {
                        "tool": "ask",
                        "timeout": "2d",
                        "with": {
                            "headline": "Keep it?",
                            "synopsis": "The writer's change.",
                            "answer": {
                                "type": "choice",
                                "options": [{"label": "keep"}, {"label": "throw-away"}],
                            },
                        },
                        "next": {"keep": "land", "throw-away": "discard", "timeout": "discard"},
                    }
                }
            },
            id="an ask step's choices as its exits",
        ),
    ],
)
def test_the_flow_schema_accepts(value: dict[str, Any]) -> None:
    FLOW.validate(value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param({}, id="no steps"),
        pytest.param({"steps": {}}, id="an empty step map"),
        pytest.param({"steps": [{"performer": "writer"}]}, id="a step list"),
        pytest.param({"steps": {"write": {}}}, id="a step with no performer"),
        pytest.param(
            {"steps": {"Write": {"performer": "writer"}}}, id="a step id that doesn't fit"
        ),
        pytest.param(
            {"steps": {"write": {"performer": "Writer"}}}, id="a performer name that doesn't fit"
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "direction": ""}}}, id="an empty direction"
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "next": "Review"}}},
            id="a next that doesn't fit",
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "next": ["review", "test"]}}},
            id="a list in next",
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "next": {}}}}, id="an empty map of exits"
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "next": {"approve": ""}}}},
            id="an exit routed to nothing",
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "next": {"approve": None}}}},
            id="an exit routed to null",
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "next": {"Approve": "land"}}}},
            id="an exit name that doesn't fit",
        ),
        pytest.param(
            {"steps": {"pause": {"tool": "wait", "next": {"over": "land"}}}},
            id="a wait with a named exit",
        ),
        pytest.param(
            {"steps": {"merged": {"tool": "wait-for", "onTimeout": "fail"}}},
            id="a wait-for's onTimeout",
        ),
        pytest.param(
            {
                "steps": {
                    "confirm": {
                        "tool": "ask",
                        "onTimeout": "recommendation",
                        "with": {
                            "headline": "Keep it?",
                            "synopsis": "The change.",
                            "answer": {"type": "yes-no"},
                        },
                    }
                }
            },
            id="an ask step's onTimeout",
        ),
        pytest.param({"steps": {"write": {"actor": "writer"}}}, id="a step naming an actor"),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "approvers": ["director"]}}},
            id="a step's approvers",
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "id": "write"}}}, id="a step's id"
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer", "runner": "scripted"}}},
            id="an unknown step field",
        ),
        pytest.param(
            {"steps": {"write": {"performer": "writer"}}, "parallel": True}, id="an unknown field"
        ),
    ],
)
def test_the_flow_schema_refuses(value: dict[str, Any]) -> None:
    assert not FLOW.is_valid(value)


def test_without_a_runner_bound_only_empty_options_validate() -> None:
    unbound = validator_for(ACTOR_URI)
    assert unbound.is_valid(_changed(ACTOR_FILE, options={}))
    assert not unbound.is_valid(ACTOR_FILE)


# Requirement: A change entry holds the path, the old value's hash and the new value


def _record(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "format": 2,
        "id": HASH,
        "stream": "6c1e2a3b-0000-5000-8000-000000000001",
        "stream_type": "uuid",
        "version": 2,
        "topic": "troupe.core.config.aggregate:Config.Changed",
        "parents": [HASH],
        "after": [],
        "state": {
            "lineage": LINEAGE,
            "timestamp": {"_type_": "datetime_iso", "_data_": "2026-10-21T03:04:05.678000+00:00"},
            **state,
        },
        "batch": {"id": ULID, "index": 0, "size": 1},
    }


CHANGE: dict[str, Any] = {
    "changes": [
        {"path": ["actors", "tester", "runner"], "before": HASH, "after": "claude-code"},
        {"path": ["actors", "tester", "expect"], "after": ["out/hello.txt"]},
        {"path": ["actors", "old"], "before": HASH},
        {"path": ["actors", "tester", "options", "script"], "after": [{"steps": []}]},
    ],
    "files": [{"path": "actors/tester.yaml", "hash": HASH}, {"path": "actors/old.yaml"}],
}


def _entry(**changes: object) -> dict[str, Any]:
    return {"changes": [_changed(CHANGE["changes"][0], **changes)], "files": []}


def test_a_config_change_record_validates_by_its_topic() -> None:
    RECORD.validate(_record(CHANGE))


@pytest.mark.parametrize(
    "state",
    [
        pytest.param(_entry(before=None), id="a null before"),
        pytest.param(_entry(after=None), id="a null after"),
        pytest.param(_entry(after={"model": "opus"}), id="an object after"),
        pytest.param(_entry(path=["actors", "", "runner"]), id="a path with an empty key"),
        pytest.param(_entry(path=[]), id="an empty path"),
        pytest.param(_entry(before="41ab"), id="a before that isn't a hash"),
        pytest.param(_entry(before=..., after=...), id="an entry that changes nothing"),
        pytest.param({"changes": [], "files": []}, id="no changes"),
        pytest.param(_entry(why="because"), id="an unknown entry field"),
        pytest.param({**CHANGE, "files": [{"path": "/etc/passwd"}]}, id="a file outside"),
    ],
)
def test_a_config_change_record_refuses(state: dict[str, Any]) -> None:
    assert not RECORD.is_valid(_record(state))


# Requirement: A rename is one entry naming the old name

RENAME: dict[str, Any] = {
    "path": ["actors", "qa"],
    "renamedFrom": ["actors", "tester"],
    "before": HASH,
}


def _rename(**changes: object) -> dict[str, Any]:
    return {"changes": [_changed(RENAME, **changes)], "files": []}


def test_a_rename_entry_validates_with_its_old_name_and_the_groups_hash() -> None:
    RECORD.validate(_record(_rename()))


@pytest.mark.parametrize(
    "state",
    [
        pytest.param(_rename(after="qa"), id="a rename with an after"),
        pytest.param(_rename(before=...), id="a rename without the group's hash"),
        pytest.param(_rename(renamedFrom=["actors"]), id="an old name without its kind"),
        pytest.param(_rename(renamedFrom=["actors", "tester", "x"]), id="an old name too deep"),
        pytest.param(_rename(renamedFrom=["actors", ""]), id="an empty old name"),
        pytest.param(_rename(path=["actors", "qa", "runner"]), id="a rename to a value path"),
    ],
)
def test_a_rename_entry_refuses(state: dict[str, Any]) -> None:
    assert not RECORD.is_valid(_record(state))


def test_a_config_change_held_as_opaque_bytes_is_refused() -> None:
    record = _record(CHANGE)
    del record["state"]
    record["state_b64"] = "e30="
    assert not RECORD.is_valid(record)


# Requirement: Config's types are generated from its schemas (types and schemas agree)

BUNDLE = generator.bundle()


def _bundled(name: str) -> jsonschema.Draft202012Validator:
    """The schema the generator was given for ``name``'s model, with its bundle's definitions."""
    schema = BUNDLE if name == "Actor" else {"$ref": f"#/$defs/{name}", "$defs": BUNDLE["$defs"]}
    return jsonschema.Draft202012Validator({**schema, "$defs": BUNDLE["$defs"]})


JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=8),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=5), inner),
    max_leaves=6,
)
NAMES = st.from_regex(re.compile(r"[a-z][a-z0-9-]{0,8}"), fullmatch=True)
PATHS = st.one_of(
    st.lists(st.from_regex(re.compile(r"[a-z0-9._-]{1,6}"), fullmatch=True), min_size=1, max_size=3)
    .map("/".join)
    .filter(lambda p: ".." not in p.split("/")),
    st.sampled_from(["/abs", "C:/x", "a\\b", "../x", "a/../b", "", "a\n", ".", "a/./b", "a/"]),
)
HASHES = st.one_of(
    st.binary(min_size=32, max_size=32).map(lambda b: "sha256:" + b.hex()),
    st.sampled_from(["sha256:", "sha256:AB" + "0" * 62, "md5:" + "0" * 32, HASH + "\n"]),
)
VALUES = st.one_of(
    st.text(max_size=8), st.integers(), st.floats(allow_nan=False), st.booleans(), st.lists(JSON)
)


def _near_miss(draw: st.DrawFn, data: dict[str, Any], keys: list[str]) -> dict[str, Any]:
    """``data``, or ``data`` with one field dropped, replaced by any JSON, or a key added."""
    choice = draw(st.sampled_from(["as is", "drop", "replace", "add"]))
    result = dict(data)
    if choice == "drop" and keys:
        result.pop(draw(st.sampled_from(keys)), None)
    elif choice == "replace" and keys:
        result[draw(st.sampled_from(keys))] = draw(JSON)
    elif choice == "add":
        result[draw(st.text(min_size=1, max_size=6))] = draw(JSON)
    return result


EFFECT_PATTERNS = st.one_of(
    PATHS,
    st.sampled_from(["**", "out/**", "src/*.py", "a?c", "a**", ".troupe/**", ".git/x", "**\n"]),
)


@st.composite
def effects(draw: st.DrawFn) -> dict[str, Any]:
    lists = st.lists(EFFECT_PATTERNS, max_size=3)
    data = draw(
        st.fixed_dictionaries({}, optional={"write": lists, "delete": lists, "move": lists})
    )
    return _near_miss(draw, data, list(data))


@st.composite
def actors(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {
        "runner": draw(st.one_of(NAMES, st.text(max_size=6))),
        "expect": draw(st.lists(PATHS, max_size=3)),
    }
    if draw(st.booleans()):
        data["options"] = draw(st.dictionaries(st.text(max_size=5), JSON, max_size=3))
    if draw(st.booleans()):
        data["effects"] = draw(effects())
    if draw(st.booleans()):
        data["$schema"] = draw(
            st.sampled_from(["../local/schemas/config/actor.schema.json", "actor.json", ""])
        )
    if draw(st.booleans()):
        data["runtime"] = draw(st.one_of(NAMES, st.text(max_size=6)))
    if draw(st.booleans()):
        data["model"] = draw(MODELS)
    return _near_miss(draw, data, list(data))


ENDPOINTS = st.one_of(
    st.sampled_from(
        [
            "https://api.openai.com/v1",
            "http://127.0.0.1:11434",
            "http://[::1]:1234/v1",
            "https://u:p@example.com",
            "https://example.com?q",
            "https://example.com#f",
            "https://example.com\n",
            "ftp://example.com",
            "https://",
            "localhost:1",
        ]
    ),
    st.text(max_size=12).map(lambda rest: "https://" + rest),
)
MODELS = st.one_of(st.sampled_from(["gpt-test", "llama3.2:1b", "", "a\n"]), st.text(max_size=6))
VARIABLES = st.one_of(
    st.sampled_from(["OPENAI_API_KEY", "_K", "1K", "MY KEY", "TROUPE_X", "troupe_x", "K\n"]),
    st.text(max_size=6),
)


@st.composite
def runtimes(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if draw(st.booleans()):
        data["endpoint"] = draw(ENDPOINTS)
    if draw(st.booleans()):
        data["model"] = draw(MODELS)
    if draw(st.booleans()):
        credential: dict[str, Any] = {"env": draw(VARIABLES)}
        data["credential"] = _near_miss(draw, credential, ["env"])
    if draw(st.booleans()):
        data["$schema"] = draw(st.sampled_from(["config/runtime.schema.json", "runtime.json"]))
    return _near_miss(draw, data, list(data))


@st.composite
def entries(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {
        "path": draw(st.lists(st.text(max_size=5), max_size=4)),
    }
    if draw(st.booleans()):
        data["before"] = draw(HASHES)
    if draw(st.booleans()):
        data["after"] = draw(st.one_of(VALUES, JSON))
    if draw(st.booleans()):
        data["renamedFrom"] = draw(st.lists(st.text(max_size=5), max_size=3))
    return _near_miss(draw, data, list(data))


@st.composite
def changes(draw: st.DrawFn) -> dict[str, Any]:
    files = st.fixed_dictionaries({"path": PATHS}, optional={"hash": HASHES})
    data = {
        "changes": draw(st.lists(entries(), max_size=3)),
        "files": draw(st.lists(files, max_size=2)),
    }
    return _near_miss(draw, data, list(data))


def _accepts(model: type[StrictModel], value: object) -> bool:
    try:
        model.parse(value)
    except ValidationError:
        return False
    return True


def _value(after: object) -> dict[str, Any]:
    return {"changes": [{"path": ["a"], "after": after}], "files": []}


@given(actors())
@example({"runner": "scripted\n", "expect": []})
@example({"runner": "s" * 65, "expect": []})
@example({"runner": "scripted", "expect": ["a\n"]})
@example({"runner": "scripted", "expect": ["a\\b"]})
@example({"runner": "scripted", "expect": [], "options": {"a": None}})
def test_the_actor_model_accepts_exactly_what_its_schema_accepts(value: dict[str, Any]) -> None:
    assert _accepts(Actor, value) == _bundled("Actor").is_valid(value)


@given(runtimes())
@example({"endpoint": "https://example.com\n"})
@example({"model": "gpt\n"})
@example({"credential": {"env": "K\n"}})
@example({"credential": {"env": "troupe_x"}})
def test_the_runtime_model_accepts_exactly_what_its_schema_accepts(value: dict[str, Any]) -> None:
    assert _accepts(Runtime, value) == _bundled("Runtime").is_valid(value)


@st.composite
def flow_steps(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {"performer": draw(st.one_of(NAMES, st.text(max_size=6)))}
    if draw(st.booleans()):
        data["next"] = draw(st.one_of(NAMES, st.text(max_size=6)))
    if draw(st.booleans()):
        data["direction"] = draw(st.text(max_size=6))
    if draw(st.booleans()):
        data["timeout"] = draw(st.sampled_from(["30m", "", "soon"]))
    return _near_miss(draw, data, list(data))


@st.composite
def flows(draw: st.DrawFn) -> dict[str, Any]:
    ids = st.one_of(NAMES, st.text(max_size=6))
    steps = draw(
        st.dictionaries(ids, flow_steps(), max_size=3) | st.lists(flow_steps(), max_size=2)
    )
    data: dict[str, Any] = {"steps": steps}
    if draw(st.booleans()):
        data["start"] = draw(ids)
    return _near_miss(draw, data, list(data))


@given(flows())
@example({"steps": {"writer": {"performer": "writer"}}})
@example({"steps": {}})
@example({"steps": [{"performer": "writer"}]})
@example({"start": "w", "steps": {"w": {"performer": "writer", "next": "r", "direction": "d"}}})
@example({"steps": {"w": {"performer": "writer", "approvers": ["ada"]}}})
@example({"steps": {"w": {"actor": "writer"}}})
@example({"steps": {"w": {"performer": "w\n"}}})
@example({"steps": {"w\n": {"performer": "writer"}}})
@example({"steps": {"w": {"performer": "writer", "direction": ""}}})
@example({"steps": {"w": {"performer": "writer", "x": 1}}})
def test_the_flow_model_accepts_exactly_what_its_schema_accepts(value: dict[str, Any]) -> None:
    # Generated near-misses, as for actors and runtimes (#553, GitHub's review of 9f1f00eb).
    assert _accepts(Flow, value) == _bundled("Flow").is_valid(value)


@given(changes())
@example(_value([{"a": None}]))
@example(_value([{"a": [None]}]))
@example(_value([{"a": {"b": None}}]))
@example(_value([None]))
@example(_value([1.5, True]))
@example(_value(True))
@example(_value(3))
@example(_value({"a": 1}))
def test_the_change_model_accepts_exactly_what_its_schema_accepts(value: dict[str, Any]) -> None:
    assert _accepts(ConfigChanged, value) == _bundled("ConfigChanged").is_valid(value)


@given(actors().filter(lambda value: "options" not in value))
def test_the_bundle_agrees_with_the_actor_schema_wherever_options_are_absent(
    value: dict[str, Any],
) -> None:
    assert _bundled("Actor").is_valid(value) == validator_for(ACTOR_URI).is_valid(value)


@st.composite
def sources(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if draw(st.booleans()):
        data["endpoint"] = draw(ENDPOINTS)
    if draw(st.booleans()):
        credential: dict[str, Any] = {}
        if draw(st.booleans()):
            credential["env"] = draw(VARIABLES)
        if draw(st.booleans()):
            credential["login"] = draw(st.sampled_from(["gh", "glab", "GH", "gh\n", ""]))
        data["credential"] = _near_miss(draw, credential, list(credential))
    if draw(st.booleans()):
        data["$schema"] = draw(st.sampled_from(["config/source.schema.json", "source.json"]))
    return _near_miss(draw, data, list(data))


@given(sources())
@example({"endpoint": "https://ghe.example.com/api/v3"})
@example({"endpoint": "https://example.com\n"})
@example({"credential": {"env": "GHE_TOKEN", "login": "gh"}})
@example({"credential": {"env": "troupe_x"}})
@example({"credential": {"login": "glab"}})
@example({"credential": {}})
@example({})
def test_the_source_model_accepts_exactly_what_its_schema_accepts(value: dict[str, Any]) -> None:
    # The shared endpoint and variable patterns come through $refs to the runtime schema.
    assert _accepts(Source, value) == _bundled("Source").is_valid(value)


@st.composite
def roles(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if draw(st.booleans()):
        data["description"] = draw(
            st.one_of(st.text(max_size=20), st.sampled_from(["", " ", "\t\n", " qa ", "Checks"]))
        )
    if draw(st.booleans()):
        data["$schema"] = draw(st.sampled_from(["config/role.schema.json", "role.json"]))
    return _near_miss(draw, data, list(data))


@given(roles())
@example({"description": "Checks behaviour before release"})
@example({"description": "   "})
@example({"description": ""})
@example({"description": " x"})
@example({"description": "x\n"})
@example({})
@example({"description": "Checks", "holders": ["sam"]})
def test_the_role_model_accepts_exactly_what_its_schema_accepts(value: dict[str, Any]) -> None:
    assert _accepts(Role, value) == _bundled("Role").is_valid(value)


@st.composite
def people(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {}
    texts = st.one_of(st.text(max_size=12), st.sampled_from(["", "ada", "ada@example.com"]))
    for field in ("emails", "roles"):
        if draw(st.booleans()):
            data[field] = draw(st.one_of(st.lists(texts, max_size=3), texts))
    if draw(st.booleans()):
        data["$schema"] = draw(st.sampled_from(["config/person.schema.json", "person.json"]))
    return _near_miss(draw, data, list(data))


@given(people())
@example({"emails": ["ada@example.com"], "roles": ["director", "qa"]})
@example({"emails": []})
@example({"emails": [""]})
@example({"roles": ["qa", "qa"]})
@example({"emails": "ada@example.com"})
@example({})
@example({"name": "Ada"})
def test_the_person_model_accepts_exactly_what_its_schema_accepts(value: dict[str, Any]) -> None:
    assert _accepts(Person, value) == _bundled("Person").is_valid(value)


# A definition one source refers to in another source is the bundle's one copy of it, not a copy
# each, so it's one model; what each schema accepts through it is unchanged.

THEATRE_URI = PROTOCOL_BASE + "config/theatre.schema.json"
RUN_LIMIT_FIELDS = [
    "timeout",
    "startTimeout",
    "cancelGrace",
    "transcriptMax",
    "failFastOnAuthRetry",
]


def test_a_definition_another_source_refers_to_is_referenced_not_copied() -> None:
    theatre = BUNDLE["$defs"]["Theatre"]["properties"]["runs"]
    assert theatre["$ref"] == "#/$defs/ActorRunLimits"
    assert theatre["description"].startswith("The limits every actor's runs are held to")
    schemas = [BUNDLE, *BUNDLE["$defs"].values()]  # the actor's is the bundle's root
    runs = [s["properties"]["runs"] for s in schemas if "runs" in s.get("properties", {})]
    assert len(runs) == 3  # the theatre's, an actor step's and the actor's own
    assert all(r["$ref"] == "#/$defs/ActorRunLimits" for r in runs)
    assert Theatre.model_fields["runs"].annotation == ActorRunLimits | None


@given(
    st.dictionaries(
        st.sampled_from([*RUN_LIMIT_FIELDS, "unknown"]),
        st.sampled_from(["1h", "10s", "2GiB", "", True, 3]) | VALUES,
        max_size=3,
    )
)
@example({"timeout": "1h"})
@example({"timeout": ""})
@example({"unknown": "1h"})
@example({"failFastOnAuthRetry": "yes"})
def test_the_bundle_agrees_with_the_theatre_schema_on_its_run_limits(value: dict[str, Any]) -> None:
    theatre = {"runs": value}
    expected = validator_for(THEATRE_URI).is_valid(theatre)
    assert _bundled("Theatre").is_valid(theatre) == expected
    assert _accepts(Theatre, theatre) == expected
