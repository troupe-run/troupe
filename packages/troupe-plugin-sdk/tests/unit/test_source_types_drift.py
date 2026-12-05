"""Each source contract type has exactly its schema's fields, so a schema that gains, loses or
changes the requiredness of a field fails here until the type follows (spec: plugin-sdk, "The
SDK's source types are checked against the contract's schemas"; signal-sources design D1).

A schema that is a ``oneOf`` of objects (an event, a check's result) is compared as the union of
its branches' properties: a field is required when every branch requires it. The rules between
fields (a blocked event has reasons and no time) are the type's ``_check``, tested in
test_source_types.py."""

import copy
import dataclasses
import json
import typing
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag, urljoin

import pytest

from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.messages import Message

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
PROTOCOL = TESTS_ROOT.parents[2] / "protocol" / "schemas"
ROOT = "https://troupe.run/protocol/"
BASE = ROOT + "source/"

TYPES: list[tuple[type[Message], str]] = [
    (s.InitializeParams, "initialize.schema.json#/properties/params"),
    (s.InitializeResult, "initialize.schema.json#/$defs/result"),
    (s.CheckParams, "check.schema.json#/properties/params"),
    (s.CheckResult, "check.schema.json#/$defs/result"),
    (s.Subject, "shapes.schema.json#/$defs/subject"),
    (s.ResolvedSubject, "shapes.schema.json#/$defs/resolvedSubject"),
    (s.State, "shapes.schema.json#/$defs/state"),
    (s.Event, "shapes.schema.json#/$defs/event"),
    (s.Actor, "shapes.schema.json#/$defs/actor"),
]


def _load(uri: str) -> Any:  # noqa: ANN401 - JSON
    url, fragment = urldefrag(uri)
    node: Any = json.loads((PROTOCOL / url.removeprefix(ROOT)).read_text(encoding="utf-8"))
    for part in [part for part in fragment.split("/") if part]:
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def _resolve(node: Any, base: str) -> tuple[Any, str]:  # noqa: ANN401 - JSON
    """``node`` with any `$ref` chain followed, and the URI it now lives at."""
    while isinstance(node, dict) and "$ref" in node and "properties" not in node:
        base = urljoin(base, node["$ref"])
        node = _load(base)
    return node, base


def _object(node: Any) -> tuple[dict[str, Any], set[str]]:  # noqa: ANN401 - JSON
    """The properties an object schema has, and those it requires. For a ``oneOf`` of objects:
    every branch's properties, and those every branch requires."""
    if "oneOf" in node and "properties" not in node:
        branches = [_object(branch) for branch in node["oneOf"]]
        properties: dict[str, Any] = {}
        for branch_properties, _ in branches:
            for name, schema in branch_properties.items():
                properties.setdefault(name, schema)
        return properties, set.intersection(*(required for _, required in branches))
    return dict(node.get("properties", {})), set(node.get("required", []))


def _fields(cls: type[Message]) -> dict[str, tuple[bool, Any]]:
    hints = typing.get_type_hints(cls)
    return {
        field.metadata["json"]: (
            field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING,
            hints[field.name],
        )
        for field in dataclasses.fields(cls)
    }


def _message_type(hint: Any) -> type[Message] | None:  # noqa: ANN401 - a type hint
    for candidate in (hint, *typing.get_args(hint)):
        if isinstance(candidate, type) and issubclass(candidate, Message):
            return candidate
    return None


def differences(cls: type[Message], node: Any, base: str, where: str) -> list[str]:  # noqa: ANN401
    """Every way cls's fields differ from the object schema at node, nested types included. A
    field with a default whose schema is a const (``kind``) counts as the schema's requiredness:
    the type always writes it."""
    node, base = _resolve(node, base)
    properties, required = _object(node)
    fields = _fields(cls)
    found = [
        f"{where}: the schema has {name!r}, which {cls.__name__} doesn't"
        for name in sorted(set(properties) - set(fields))
    ]
    found += [
        f"{where}: {cls.__name__} has {name!r}, which the schema doesn't"
        for name in sorted(set(fields) - set(properties))
    ]
    for name in sorted(set(fields) & set(properties)):
        is_required, hint = fields[name]
        always_written = typing.get_origin(hint) is typing.Literal and not is_required
        if not always_written and is_required != (name in required):
            should = "required" if name in required else "optional"
            found.append(f"{where}: {cls.__name__}.{name} should be {should}, as in the schema")
        nested = _message_type(hint)
        if nested is not None:
            found += differences(nested, properties[name], base, f"{where}.{name}")
    return found


@pytest.mark.parametrize(("cls", "ref"), TYPES, ids=[cls.__name__ for cls, _ in TYPES])
def test_each_source_types_fields_are_exactly_its_schemas_properties(
    cls: type[Message], ref: str
) -> None:
    uri = urljoin(BASE, ref)
    assert differences(cls, _load(uri), uri, cls.__name__) == []


def test_a_field_the_event_schema_gains_is_named_with_the_type() -> None:
    uri = urljoin(BASE, "shapes.schema.json#/$defs/event")
    schema = copy.deepcopy(_load(uri))
    schema["oneOf"][0]["properties"]["url"] = {"type": "string"}

    assert differences(s.Event, schema, uri, "event") == [
        "event: the schema has 'url', which Event doesn't"
    ]


def test_a_field_that_becomes_required_is_named() -> None:
    uri = urljoin(BASE, "shapes.schema.json#/$defs/state")
    schema = copy.deepcopy(_load(uri))
    schema["required"].append("blockedBy")

    assert differences(s.State, schema, uri, "state") == [
        "state: State.blockedBy should be required, as in the schema"
    ]


@pytest.mark.parametrize(
    ("values", "ref"),
    [
        (s.TRANSITIONS, "transition"),
        (s.REASONS, "reason"),
    ],
)
def test_the_sdks_enums_are_exactly_the_schemas(values: tuple[str, ...], ref: str) -> None:
    assert list(values) == _load(f"{BASE}shapes.schema.json#/$defs/{ref}")["enum"]


def test_the_statuses_are_exactly_the_schemas() -> None:
    schema = _load(f"{BASE}shapes.schema.json#/$defs/state/properties/status")
    assert list(s.STATUSES) == schema["enum"]


def test_the_error_codes_are_exactly_the_schemas() -> None:
    schema = _load(f"{BASE}errors.schema.json")
    codes = [branch["properties"]["code"]["const"] for branch in schema["oneOf"]]
    assert sorted(codes) == sorted(s.ERROR_CODES)
