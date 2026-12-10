"""Timestamps as the UTC instants they name, so a record that writes a time in the machine's own
offset (a wait's due time) compares equal on a machine in any zone."""

import json
import re
from datetime import UTC, datetime
from typing import Any

_STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:[+-]\d\d:\d\d|Z)")


def _utc(match: re.Match[str]) -> str:
    return datetime.fromisoformat(match.group(0)).astimezone(UTC).isoformat()


def in_utc(document: Any) -> Any:  # noqa: ANN401
    """``document``, JSON data, with every timestamp in it, nested JSON text included, written as
    its UTC instant."""
    if isinstance(document, str):
        return _STAMP.sub(_utc, document)
    return json.loads(_STAMP.sub(_utc, json.dumps(document, sort_keys=True)))
