"""A recorded value as a person reads it, the one renderer for every surface that shows one: briefs,
status, logs (pause-and-resume D11, D12), the step tools (agent-step-tools design D3) and the
rehearsal. A typed value reads as its value: a duration as ``10m``, an instant as recorded, yes-no
as ``yes``, a choice as its labels. A shaped value reads by its shape: an ask's answer declaration
as its type, its recommendation as its answer and rationale, its detail as a count
(ask-inputs-text design D1-D5). Light to load, so the CLI's rendering can use it."""

import json
from collections.abc import Callable, Mapping


def value_text(data: object) -> str:
    """A recorded value as text: a typed value (``{type, value}``) as its value, a shaped one
    (``{shape, data}``) by its shape, else its data as unshaped; a string or number as itself,
    and a dict or list that's none of these as compact JSON, never ``None`` (design D2)."""
    if isinstance(data, Mapping) and "shape" in data and "data" in data:
        shaped = _SHAPED.get(_shape_name(data["shape"]))
        return shaped(data["data"]) if shaped is not None else value_text(data["data"])
    if isinstance(data, Mapping) and _typed(data):
        return _typed_text(data)
    if isinstance(data, Mapping | list):
        return _json(data)
    return str(data)


def _shape_name(shape: object) -> str:
    """A shape's name: its schema file and ``$defs`` fragment, ``value.schema.json#/$defs/value``,
    whatever the URI before them (design D1)."""
    document, _, fragment = str(shape).partition("#")
    return document.rsplit("/", 1)[-1] + "#" + fragment


def _typed(data: Mapping[str, object]) -> bool:
    """Whether ``data`` is a typed value: one with a value, or a choice's other text."""
    return "value" in data or (data.get("type") == "choice" and "other" in data)


def _typed_text(data: Mapping[str, object]) -> str:
    """A typed value: a choice as its labels, or ``other: "<text>"`` (questions D12)."""
    value = data.get("value")
    if data.get("type") == "choice":
        if "other" in data:
            return f'other: "{data["other"]}"'
        if isinstance(value, list):
            return ", ".join(str(label) for label in value)
    if data.get("type") == "duration" and isinstance(value, int):
        return duration_text(value)
    if data.get("type") == "time" and isinstance(data.get("zone"), str):
        return f"{value} {data['zone']}"
    return str(value)


def _declaration(data: object) -> str:
    """An answer's declaration as its type, a choice's with its options' labels: ``yes-no``,
    ``choice: ship, hold`` (design D3). The rest of it is in the question as recorded."""
    if not isinstance(data, Mapping) or not isinstance(data.get("type"), str):
        return value_text(data)
    options = data.get("options")
    if data["type"] == "choice" and isinstance(options, list):
        labels = [
            str(option["label"])
            for option in options
            if isinstance(option, Mapping) and "label" in option
        ]
        return "choice: " + ", ".join(labels) if labels else "choice"
    return str(data["type"])


def _recommendation(data: object) -> str:
    """A recommendation as its answer as given, then why: ``ship (it's one line)`` (design D4)."""
    if not isinstance(data, Mapping) or "answer" not in data or "rationale" not in data:
        return value_text(data)
    return f"{_given_text(data['answer'])} ({data['rationale']})"


def _given_text(answer: object) -> str:
    """An answer as a person gives it (question.schema.json's ``given``): a string or number as
    itself, a list of labels joined, other text as a choice value's other reads."""
    if isinstance(answer, list):
        return ", ".join(str(label) for label in answer)
    if isinstance(answer, Mapping) and set(answer) == {"other"}:
        return f'other: "{answer["other"]}"'
    return value_text(answer)


def _detail(data: object) -> str:
    """A question's detail as its count: ``2 items`` (design D5)."""
    if not isinstance(data, list):
        return value_text(data)
    return f"{len(data)} item" + ("" if len(data) == 1 else "s")


def _json(data: object) -> str:
    """Compact JSON in recorded order, as written: what a shape troupe doesn't know reads as."""
    return json.dumps(data, ensure_ascii=False, default=_plain)


def _plain(data: object) -> object:
    """A mapping ``json`` doesn't take as a dict (a ``MappingProxyType``), as one; else its text."""
    return dict(data) if isinstance(data, Mapping) else str(data)


_SHAPED: dict[str, Callable[[object], str]] = {
    "value.schema.json#/$defs/declaration": _declaration,
    "question.schema.json#/$defs/recommendation": _recommendation,
    "question.schema.json#/$defs/detail": _detail,
}
"""The shapes read by what they are, by their name (design D1); any other shape's data reads as
unshaped."""


def duration_text(seconds: int) -> str:
    """A whole number of seconds as days, hours, minutes and seconds: ``1h30m``, ``0s``."""
    if seconds == 0:
        return "0s"
    parts = []
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        count, seconds = divmod(seconds, size)
        if count:
            parts.append(f"{count}{unit}")
    return "".join(parts)
