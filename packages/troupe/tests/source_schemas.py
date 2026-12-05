"""The source contract's JSON Schemas, for validation in tests (spec: source-protocol).

The schemas in protocol/schemas/ are the source of truth (decision #7), loaded once by
protocol_schemas, so references between them, the runner contract's envelope and the shared error
fields included, resolve.
"""

from typing import Any
from urllib.parse import urljoin

import jsonschema

import protocol_schemas

BASE = "https://troupe.run/protocol/source/"

RESULT_SCHEMAS = {
    "initialize": "initialize.schema.json#/$defs/result",
    "source/check": "check.schema.json#/$defs/result",
    "shutdown": "shutdown.schema.json#/$defs/result",
}
"""The schema for the result of each request method."""


def validator(ref: str) -> jsonschema.Draft202012Validator:
    """A validator for ``ref``, relative to the source schemas (``file.schema.json#/$defs/x``)."""
    return protocol_schemas.validator({"$ref": urljoin(BASE, ref)})


def validate(instance: object, ref: str) -> None:
    validator(ref).validate(instance)


def is_valid(instance: object, ref: str) -> bool:
    return validator(ref).is_valid(instance)


def validate_exchange(sent: list[dict[str, Any]], received: list[dict[str, Any]]) -> None:
    """Validate a conversation: every message, and each success result against its method's schema.

    ``sent`` is what troupe wrote and ``received`` what the source wrote, each in order."""
    methods: dict[object, str] = {}
    for message in sent:
        validate(message, "message.schema.json#/$defs/fromHost")
        methods[message["id"]] = message["method"]
    for message in received:
        validate(message, "message.schema.json#/$defs/fromSource")
        if "result" in message:
            validate(message["result"], RESULT_SCHEMAS[methods[message["id"]]])
