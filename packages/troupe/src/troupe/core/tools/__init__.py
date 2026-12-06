"""Tools: mechanical capabilities troupe runs itself, as steps in a flow (spec: tools;
pause-and-resume design D1, D2).

A tool is declared in the shape ``protocol/schemas/tool/declaration.schema.json`` publishes: its
name, what it does, its typed inputs and outputs, and whether it pauses. troupe's built-in tools
are declared as JSON files beside this module, in exactly that shape, and everything troupe knows
of a tool's inputs and outputs is read from its declaration.

There are four tool names (owner, #640 Q4). Only the ones with a declaration here are available;
the others are refused as not available yet, and a later slice adds its JSON file.
"""

import json
import zoneinfo
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from troupe_plugin_sdk import value_lists, values

NAMES = ("wait", "wait-until", "ask", "wait-for")
"""Every tool name there is, in the order troupe names them."""

DECLARATION_SCHEMA = "https://troupe.run/protocol/tool/declaration.schema.json"

_HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Field:
    """One input or output a tool declares."""

    description: str
    required: bool
    value: tuple[values.Declaration, ...]
    """Its type: one declaration, or several when it takes a value of any of them
    (wait-until design D1)."""


@dataclass(frozen=True)
class Declaration:
    """A tool, as its declaration says."""

    name: str
    description: str
    pauses: bool
    inputs: Mapping[str, Field]
    outputs: Mapping[str, Field]


def available() -> tuple[str, ...]:
    """The tool names this troupe has a declaration for, in ``NAMES``' order."""
    return tuple(name for name in NAMES if (_HERE / f"{name}.json").is_file())


def _listed(names: tuple[str, ...]) -> str:
    return ", ".join(names)


def problem(name: str) -> str | None:
    """Why ``name`` can't be a step's tool, or None when it can."""
    if name not in NAMES:
        return f"no tool named {name}; tools are {_listed(NAMES)}"
    if name not in available():
        return f"{name} isn't available yet: this troupe has {_listed(available())}"
    return None


def read_declaration(data: object, *, where: str) -> Declaration:
    """A declaration from its JSON form, checked against the schema and read whole: a malformed
    one raises ``ValueError`` naming ``where`` and the first problem, never a partial read."""
    from troupe.core import schemas

    errors = sorted(schemas.validator(DECLARATION_SCHEMA).iter_errors(data), key=str)
    if errors:
        first = errors[0]
        at = "/".join(str(part) for part in first.absolute_path) or "(top)"
        raise ValueError(f"{where}: {at}: {first.message}")
    checked: dict[str, Any] = data  # type: ignore[assignment]  # the schema says it's an object

    def fields(kind: str) -> dict[str, Field]:
        return {
            name: Field(
                description=str(spec["description"]),
                required=bool(spec["required"]),
                value=value_lists.read_one_of(spec["value"], field=f"{kind}.{name}.value"),
            )
            for name, spec in checked[kind].items()
        }

    return Declaration(
        name=str(checked["name"]),
        description=str(checked["description"]),
        pauses=bool(checked["pauses"]),
        inputs=fields("inputs"),
        outputs=fields("outputs"),
    )


@cache
def declaration(name: str) -> Declaration:
    """The declaration of the available tool ``name``. ``ValueError`` for any other name, with
    ``problem``'s wording."""
    refused = problem(name)
    if refused is not None:
        raise ValueError(refused)
    path = _HERE / f"{name}.json"
    found = read_declaration(json.loads(path.read_text(encoding="utf-8")), where=path.name)
    if found.name != name:
        raise ValueError(f"{path.name} declares the tool {found.name!r}, not {name!r}")
    return found


def inputs(
    name: str,
    given: Mapping[str, Any],
    now: datetime,
    machine: Callable[[], zoneinfo.ZoneInfo],
) -> dict[str, values.Value]:
    """A tool step's ``with`` as typed values, each by its declared type, read at ``now`` in the
    zone the tool reads them in: ``machine`` is asked for the machine's zone only when the tool
    needs it (wait-until design D8). Config has already checked them (spec: tools), so a refusal
    here is a fault, raised as ``ValueError``."""
    from troupe.core.tools import running

    declared = declaration(name)
    recording = running.recording(name, given, now, machine)
    parsed: dict[str, values.Value] = {}
    for key, field in declared.inputs.items():
        if key in given:
            try:
                parsed[key] = value_lists.parse_one_of(
                    field.value, given[key], field=f"with.{key}", recording=recording
                )
            except values.Refused as refusal:
                raise ValueError(f"{name}'s with.{key} {refusal.problem}") from refusal
    return parsed


def inputs_data(parsed: Mapping[str, values.Value]) -> dict[str, dict[str, object]]:
    """Typed inputs as recorded: each value's typed form."""
    return {key: value.to_data() for key, value in parsed.items()}


def read_inputs(data: Mapping[str, Any]) -> dict[str, values.Value]:
    """Typed inputs as a run's start recorded them."""
    return {key: values.read_value(value, field=f"inputs.{key}") for key, value in data.items()}
