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
import re
import zoneinfo
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from troupe.core.roles import Role
from troupe_plugin_sdk import runner as protocol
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
    mid_step: Mapping[str, Field] | None = None
    """The inputs an agent gives when it calls the tool mid-step; None when it can't be called
    mid-step (runner-resume design D2)."""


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


def mid_step() -> tuple[str, ...]:
    """The tools an agent can be offered mid-step: the available ones whose declaration has
    ``midStep``, in ``NAMES``' order (runner-resume design D2, D3)."""
    return tuple(name for name in available() if declaration(name).mid_step is not None)


def mid_step_problem(name: str) -> str | None:
    """Why ``name`` can't be listed in an actor's or a step's tools, or None when it can."""
    can = _listed(mid_step())
    if name not in NAMES:
        return f"no tool named {name}; tools an agent can be offered are {can}"
    if name not in mid_step():
        return f"{name} can't be called mid-step yet; {can} can"
    return None


TOOL_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""A tool's name, as the config schemas' pattern has it: only a value of this shape is repeated in a
refusal, as it may then be one (spec: config-commands, "A refused config value is repeated
nowhere")."""


def mid_step_problems(names: object) -> list[str]:
    """Each way ``names``, an actor's or an actor step's ``tools``, breaks a rule: an entry that
    isn't a tool's name, a name troupe has no tool for or whose tool can't be called mid-step
    (``mid_step_problem``'s wording, naming the tools that can be listed), and a name listed twice,
    named once. Empty when it keeps them all. A value that isn't a list is the schema's to refuse
    (runner-resume design D3)."""
    if not isinstance(names, list):
        return []
    found: list[str] = []
    seen: set[str] = set()
    twice: set[str] = set()
    for given in names:
        if not isinstance(given, str) or not TOOL_NAME.match(given):
            found.append(
                f"an entry isn't a tool's name; tools an agent can be offered are "
                f"{_listed(mid_step())}"
            )
        elif given in seen:
            if given not in twice:
                twice.add(given)
                found.append(f"{given} is listed twice; list each tool once")
        else:
            seen.add(given)
            refused = mid_step_problem(given)
            if refused is not None:
                found.append(refused)
    return found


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

    def fields(kind: str, given: Mapping[str, Any]) -> dict[str, Field]:
        return {name: field(kind, name, spec) for name, spec in given.items()}

    mid_step = checked.get("midStep")
    return Declaration(
        name=str(checked["name"]),
        description=str(checked["description"]),
        pauses=bool(checked["pauses"]),
        inputs=fields("inputs", checked["inputs"]),
        outputs=fields("outputs", checked["outputs"]),
        mid_step=(
            fields("midStep.inputs", mid_step["inputs"]) if isinstance(mid_step, dict) else None
        ),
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


@cache
def pausing_tool(name: str, roles: tuple[Role, ...] = ()) -> protocol.PausingTool:
    """The tool ``name`` in its mid-step form, as run/start's ``pausing`` offers it: its name, what
    it does, and its ``midStep`` inputs, read from its declaration. ``ValueError``, with
    ``mid_step_problem``'s wording, for a tool that can't be called mid-step (runner-resume design
    D2, D4). ``ask`` takes ``roles``, the roles the performance's config declares: its ``to`` may
    name exactly those, and its description lists each with what it's for (questions-to-roles
    design D3). Any other tool takes none."""
    refused = mid_step_problem(name)
    if refused is not None:
        raise ValueError(refused)
    if (name == protocol.ASK) != bool(roles):
        raise ValueError(f"{protocol.ASK}, and only {protocol.ASK}, is offered with the roles")
    from troupe.core import schemas

    data = json.loads((_HERE / f"{name}.json").read_text(encoding="utf-8"))
    inputs = {
        key: {**field, "schema": schemas.resolved(field["shape"])} if "shape" in field else field
        for key, field in data["midStep"]["inputs"].items()
    }
    description = data["description"]
    if roles:
        to = inputs[protocol.ASK_TO]
        shape = to["schema"]
        # The roles are the enum, which the rule for a name is redundant beside.
        schema = {key: shape[key] for key in ("title", "description", "type")}
        inputs[protocol.ASK_TO] = {**to, "schema": {**schema, "enum": [r.name for r in roles]}}
        listed = "\n".join(f"- {role.name}: {role.description}" for role in roles)
        description = f"{description}\n\nThe roles you can ask, and what each is for:\n{listed}"
    return protocol.PausingTool.from_data(
        {"name": name, "description": description, "inputs": inputs}
    )


@dataclass(frozen=True)
class WithProblem:
    """Why a tool step's ``with`` isn't valid: the field, what's wrong and what's valid, never
    repeating the value."""

    field: str
    problem: str
    valid: str


type Checker = Callable[[Mapping[str, Any], values.Recording, Collection[str]], list[WithProblem]]
"""A whole ``with``'s check: given it, the recording it's read with, and the roles config
declares."""


def checker(name: str) -> Checker | None:
    """The check of a whole ``with`` for a tool whose rules span its fields (questions design D4):
    it replaces the field-by-field check. None for a tool checked field by field. ``ask``'s
    ``to`` may name any of the roles it's given (questions-to-roles design D1)."""
    if name == "ask":
        from troupe.core.questions import shape

        def ask(
            given: Mapping[str, Any], recording: values.Recording, roles: Collection[str]
        ) -> list[WithProblem]:
            return [
                WithProblem(p.field, p.problem, p.valid)
                for p in shape.problems(given, recording=recording, roles=roles)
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


_CLOCKED = ("date", "time", "datetime")
"""The answer types whose values read the clock or the zone: an ask's recommendation of one isn't
re-checked when its runner pauses (mid-step-ask design D5)."""


def mid_step_inputs(
    name: str, given: Mapping[str, object], *, roles: Collection[str] | None
) -> dict[str, Recorded]:
    """A pausing call's input, as its runner sent it, as recorded values: each typed input (as
    written) parsed by its mid-step type, and each shaped one (the JSON the model gave) checked
    against its shape. A tool with a shaped input is then checked whole: ``ask`` as a question,
    leaving out the fit of a recommendation that reads the clock or the zone, which troupe checks
    as it records the question (mid-step-ask design D3, D5). Nothing reads the clock or the
    machine's zone: a ``wait-until`` mid-step names its offset (runner-resume design D2).
    ``ValueError`` names an input that's unknown, missing or doesn't parse: a runner that paused on
    a call it hadn't checked (design D4). ``roles``: the roles run start's ``ask`` offered, which
    an ``ask``'s ``to`` must name (questions-to-roles design D4); None when the host has already
    checked the call against them, or the tool isn't ``ask``."""
    declared = declaration(name).mid_step
    if declared is None:
        raise ValueError(f"{name} can't be called mid-step")
    unknown = sorted(set(given) - set(declared))
    if unknown:
        raise ValueError(f"{name} doesn't take {', '.join(unknown)} mid-step")
    recording = values.Recording(datetime.now(zoneinfo.ZoneInfo("UTC")), zoneinfo.ZoneInfo("UTC"))
    parsed: dict[str, Recorded] = {}
    for key, field in declared.items():
        if key not in given:
            if field.required:
                raise ValueError(f"{name}'s {key} is missing")
            continue
        written = given[key]
        if field.shape is not None:
            if not shape_fits(field.shape, written):
                raise ValueError(f"{name}'s {key} isn't JSON of {field.shape}")
            parsed[key] = Shaped(field.shape, written)
            continue
        if isinstance(written, bool) or not isinstance(written, str | int | float):
            raise ValueError(f"{name}'s {key} isn't written as a string or a number")
        try:
            parsed[key] = value_lists.parse_one_of(
                field.value, written, field=key, recording=recording
            )
        except values.Refused as refusal:
            raise ValueError(f"{name}'s {key} {refusal.problem}") from refusal
    if name == "ask":
        from troupe.core.questions import shape

        # A recommendation read by the clock or the zone (a date, a time or a datetime) is left to
        # troupe's record, since the runner checked it a moment before, perhaps across midnight
        # or in another zone; any other is checked here (mid-step-ask design D5).
        answer = given.get("answer")
        timed = isinstance(answer, Mapping) and answer.get("type") in _CLOCKED
        to = given.get("to")
        offered = (
            roles
            if roles is not None
            # The shape check let through only a role's name or nothing, so this drops an absent to.
            else ([to] if isinstance(to, str) else ())  # pragma: no mutate
        )
        found = shape.problems(
            given,
            # Only a clocked recommendation reads the recording, and fit=False leaves those alone.
            recording=recording,  # pragma: no mutate
            roles=offered,
            prefix="",
            fit=not timed,
        )
        if found:
            raise ValueError(f"ask's question isn't valid: {shape.first_line(found)}")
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
