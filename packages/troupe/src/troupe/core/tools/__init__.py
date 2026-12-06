"""Tools: mechanical capabilities troupe runs itself, as steps in a flow (spec: tools;
pause-and-resume design D1, D2).

A tool is declared in the shape ``protocol/schemas/tool/declaration.schema.json`` publishes: its
name, what it does, its inputs and outputs, and whether it pauses. An input or output is typed (a
value of one of the value types, or of any of several) or shaped (JSON a schema troupe publishes
describes, such as a question's detail; questions design D4). troupe's built-in tools are declared
as JSON files beside this module, in exactly that shape, and everything troupe knows of a tool's
inputs and outputs is read from its declaration.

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
    """One input or output a tool declares: typed, with ``value`` its type, or shaped, with
    ``shape`` the ``$id`` of the schema its JSON must fit. Exactly one is set."""

    description: str
    required: bool
    value: tuple[values.Declaration, ...] = ()
    """Its type: one declaration, or several when it takes a value of any of them
    (wait-until design D1). Empty for a shaped field."""
    shape: str | None = None


@dataclass(frozen=True)
class Shaped:
    """A shaped input's or output's value: JSON of ``shape``, as given."""

    shape: str
    data: Any  # JSON the shape's schema describes

    def to_data(self) -> dict[str, object]:
        return {"shape": self.shape, "data": self.data}


type Recorded = values.Value | Shaped
"""An input or output as a tool's run records it."""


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
        first = _closest(errors[0])
        at = "/".join(str(part) for part in first.absolute_path) or "(top)"
        raise ValueError(f"{where}: {at}: {first.message}")
    checked: dict[str, Any] = data  # type: ignore[assignment]  # the schema says it's an object

    def field(kind: str, name: str, spec: Mapping[str, Any]) -> Field:
        if "shape" in spec:
            return Field(str(spec["description"]), bool(spec["required"]), shape=str(spec["shape"]))
        return Field(
            str(spec["description"]),
            bool(spec["required"]),
            value=value_lists.read_one_of(spec["value"], field=f"{kind}.{name}.value"),
        )

    def fields(kind: str) -> dict[str, Field]:
        return {name: field(kind, name, spec) for name, spec in checked[kind].items()}

    return Declaration(
        name=str(checked["name"]),
        description=str(checked["description"]),
        pauses=bool(checked["pauses"]),
        inputs=fields("inputs"),
        outputs=fields("outputs"),
    )


def _closest(error: Any) -> Any:  # noqa: ANN401 - a jsonschema ValidationError, loaded lazily
    """The error inside a ``oneOf`` that says what's wrong: the branch with the fewest errors,
    which is the one the declaration came closest to (a typed field missing its ``required``),
    rather than "not valid under any of the given schemas"."""
    while error.validator == "oneOf" and error.context:
        branches: dict[object, list[Any]] = {}
        for inner in error.context:
            branches.setdefault(inner.relative_schema_path[0], []).append(inner)
        error = min(branches.values(), key=len)[0]
    return error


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


@dataclass(frozen=True)
class WithProblem:
    """Why a tool step's ``with`` isn't valid: the field, what's wrong and what's valid, never
    repeating the value."""

    field: str
    problem: str
    valid: str


type Checker = Callable[[Mapping[str, Any], values.Recording], list[WithProblem]]


def checker(name: str) -> Checker | None:
    """The check of a whole ``with`` for a tool whose rules span its fields (questions design D4):
    it replaces the field-by-field check. None for a tool checked field by field."""
    if name == "ask":
        from troupe.core.questions import shape

        def ask(given: Mapping[str, Any], recording: values.Recording) -> list[WithProblem]:
            return [
                WithProblem(p.field, p.problem, p.valid)
                for p in shape.problems(given, recording=recording)
            ]

        return ask
    return None


def shape_fits(shape: str, data: object) -> bool:
    """Whether ``data`` is JSON of ``shape``."""
    from troupe.core import schemas

    return bool(schemas.validator(shape).is_valid(data))


def inputs(
    name: str,
    given: Mapping[str, Any],
    now: datetime,
    machine: Callable[[], zoneinfo.ZoneInfo],
) -> dict[str, Recorded]:
    """A tool step's ``with`` as recorded values: each typed input parsed by its declared type,
    read at ``now`` in the zone the tool reads them in, and each shaped one as given. ``machine``
    is asked for the machine's zone only when the tool needs it (wait-until design D8). Config has
    already checked them (spec: tools), so a refusal here is a fault, raised as ``ValueError``."""
    from troupe.core.tools import running

    declared = declaration(name)
    recording = running.recording(name, given, now, machine)
    parsed: dict[str, Recorded] = {}
    for key, field in declared.inputs.items():
        if key in given and field.shape is not None:
            if not shape_fits(field.shape, given[key]):
                raise ValueError(f"{name}'s with.{key} isn't JSON of {field.shape}")
            parsed[key] = Shaped(field.shape, given[key])
        elif key in given and field.value:
            try:
                parsed[key] = value_lists.parse_one_of(
                    field.value, given[key], field=f"with.{key}", recording=recording
                )
            except values.Refused as refusal:
                raise ValueError(f"{name}'s with.{key} {refusal.problem}") from refusal
    return parsed


def inputs_data(parsed: Mapping[str, Recorded]) -> dict[str, dict[str, object]]:
    """Inputs as recorded: each value's typed or shaped form."""
    return {key: value.to_data() for key, value in parsed.items()}


def read_recorded(data: object, *, field: str) -> Recorded:
    """An input or output as recorded: a shaped value (``{shape, data}``) checked against its
    shape, or a typed value. ``values.ValueRefused`` for anything else, naming ``field``."""
    if isinstance(data, Mapping) and set(data) == {"shape", "data"}:
        shape = data["shape"]
        if (
            not isinstance(shape, str)
            or shape not in shapes()
            or not shape_fits(shape, data["data"])
        ):
            raise values.ValueRefused(field, values.MISSING, "isn't a shaped value", _SHAPED)
        return Shaped(shape, data["data"])
    return values.read_value(data, field=field)


_SHAPED = "{shape, data}, with data JSON of a shape the tool contract names"


@cache
def shapes() -> tuple[str, ...]:
    """Every shape a field can name: the declaration schema's list."""
    from troupe.core import schemas

    path = schemas.PROTOCOL / "tool" / "declaration.schema.json"
    return tuple(json.loads(path.read_text(encoding="utf-8"))["$defs"]["shape"]["enum"])


def read_inputs(data: Mapping[str, Any]) -> dict[str, Recorded]:
    """Inputs as a run's start recorded them."""
    return {key: read_recorded(value, field=f"inputs.{key}") for key, value in data.items()}
