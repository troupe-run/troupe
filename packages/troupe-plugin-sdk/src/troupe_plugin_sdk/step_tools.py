"""The step tools, ``Steps``, ``Output`` and ``Finish``, as ``Tools`` carries them out (spec:
step-tools; agent-step-tools design D3, D4; step-exits design D3).

``Steps`` reads back every earlier step of the performance from the workspace's
``.troupe/performance/<seq>-<step>/step.json`` files, which troupe writes before the run starts
(protocol/schemas/performance/step.schema.json). ``Output`` sets one of the actor's declared
outputs, checked against its type, keeping the last value set of each. ``Finish`` chooses which
of the step's exits the run takes, with a reason, keeping the last choice. None changes the
workspace, so none needs an effect.

``Tools`` offers them only when the runner took the ``step-tools`` capability (``step_tools=True``):
then ``Steps`` on every run, ``Output`` when the run's declaration has outputs, and ``Finish``
when run start names the step's exits, its schema's ``exit`` narrowed to them.
The input schemas here are the ones ``protocol/schemas/runner/step-tools.schema.json`` publishes.
"""

import json
import re
import stat
import zoneinfo
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from troupe_plugin_sdk.defaults import ToolLimits
from troupe_plugin_sdk.outputs import Output
from troupe_plugin_sdk.paths import PathRefusedError, Workspace
from troupe_plugin_sdk.value_text import value_text
from troupe_plugin_sdk.values import Recording, Refused, Value, parse

HISTORY = ".troupe/performance"
"""Where a step's workspace holds the earlier steps' history (protocol: step.schema.json)."""

STEPS = "Steps"
OUTPUT = "Output"
FINISH = "Finish"

STEPS_DESCRIPTION = (
    "Read back what the earlier steps of this performance did, in the order they ran: each "
    "step's id and #<n>, its kind (actor, tool or person), its performer, tool or role and who "
    "did a person's step, its outcome and exit, "
    "and its inputs and outputs with their types and values. With step, one earlier step in "
    "full, by its id or as #<n>. Long values are cut, naming the step.json file that holds them "
    "whole."
)

STEPS_SCHEMA: dict[str, Any] = {
    "title": "Steps' input",
    "type": "object",
    "additionalProperties": False,
    "required": [],
    "properties": {
        "step": {
            "type": "string",
            "description": "One earlier step, by its id or as #<n> (#1 is the first step to "
            "run). Absent: every earlier step, in the order they ran.",
        }
    },
}

OUTPUT_SCHEMA: dict[str, Any] = {
    "title": "Output's input",
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "value"],
    "properties": {
        "name": {"type": "string", "description": "The output, by the name the actor declares."},
        "value": {
            "type": ["string", "number", "array"],
            "items": {"type": "string"},
            "description": "Its value: written as its type writes it (12, 1h30m, 2026-12-24, a "
            "choice's label), a JSON number for a number, or a list of labels for a choice of "
            "several.",
        },
    },
}

FINISH_SCHEMA: dict[str, Any] = {
    "title": "Finish's input",
    "type": "object",
    "additionalProperties": False,
    "required": ["exit", "reason"],
    "properties": {
        "exit": {
            "type": "string",
            "pattern": "^[a-z][a-z0-9-]{0,63}$",
            "description": "The exit the step ends by: one of run/start's exits, which a runner "
            "gives its model as this field's enum.",
        },
        "reason": {
            "type": "string",
            "pattern": "\\S",
            "description": "Why this exit: what a person reading the step's path sees beside it.",
        },
    },
}
"""Finish's input as the contract publishes it; a run offers it with ``exit``'s enum, its step's
exits."""


def finish_schema(exits: Sequence[str]) -> dict[str, Any]:
    """Finish's input schema for a run whose step has ``exits``: ``exit`` is one of them."""
    schema = {key: value for key, value in FINISH_SCHEMA.items() if key != "title"}
    properties = dict(schema["properties"])
    properties["exit"] = {**properties["exit"], "enum": list(exits)}
    return {**schema, "properties": properties}


_FOLDER = re.compile(r"\A([1-9][0-9]{0,8})-([a-z][a-z0-9-]{0,63})\Z")
_NUMBERED = re.compile(r"\A#([1-9][0-9]{0,8})\Z")


class StepToolError(Exception):
    """A step tool's call that can't be carried out, with the text the model gets."""

    def __init__(self, output: str) -> None:
        super().__init__(output)
        self.output = output


def output_description(outputs: Mapping[str, Output]) -> str:
    """``Output``'s description for a run whose actor declares ``outputs``: what it does, and each
    output with its type and whether it's required."""
    listed = "; ".join(_declared_line(name, output) for name, output in outputs.items())
    return (
        "Set one of this actor's outputs, which later steps can use. The value is checked "
        "against the output's type, and the last value set wins. Every required output must be "
        f"set before you finish. The outputs: {listed}."
    )


def _declared_line(name: str, output: Output) -> str:
    kind = output.declaration.TYPE
    need = "required" if output.required else "optional"
    about = f", {output.description}" if output.description else ""
    return f"{name} ({kind}, {need}{about})"


# Steps


@dataclass(frozen=True)
class _Step:
    """One earlier step as its ``step.json`` reads, with the folder it's in."""

    folder: str
    record: Mapping[str, Any]

    @property
    def number(self) -> int:
        """Its ``seq``: its place in the order the performance's steps ran, from 1."""
        return int(self.record["seq"])

    @property
    def id(self) -> str:
        """Its step id (flow-steps-map design D5)."""
        return str(self.record["step"])

    @property
    def by(self) -> str:
        """Its performer, or its tool."""
        return str(self.record.get("performer", self.record.get("tool")))

    @property
    def file(self) -> str:
        return f"{self.folder}/step.json"


def _well_formed(record: object) -> bool:
    if not isinstance(record, Mapping):
        return False
    status = record.get("status")
    return (
        isinstance(record.get("step"), str)
        and isinstance(record.get("seq"), int)
        and not isinstance(record.get("seq"), bool)
        and record.get("kind") in ("actor", "tool", "person")
        and isinstance(record.get("tool" if record.get("kind") == "tool" else "performer"), str)
        and _person_well_formed(record)
        and isinstance(record.get("inputs"), Mapping)
        and isinstance(record.get("outputs"), Mapping)
        and isinstance(status, Mapping)
        and isinstance(status.get("outcome"), str)
    )


def _person_well_formed(record: Mapping[str, Any]) -> bool:
    """A person's step's ``person``, when it has one: who did it and whether they hold its role.
    No other kind of step has one (person-steps design D20)."""
    person = record.get("person")
    if person is None:
        return True
    return (
        record.get("kind") == "person"
        and isinstance(person, Mapping)
        and isinstance(person.get("by"), str)
        and isinstance(person.get("holder"), bool)
    )


def _done_by(record: Mapping[str, Any]) -> str:
    """Who did a person's step: by them, saying when they don't hold its role, or nobody, when
    troupe took its timeout exit (person-steps design D20)."""
    person = record.get("person")
    if not isinstance(person, Mapping):
        return "nobody did it by its deadline"
    held = "" if person["holder"] else ", who doesn't hold it"
    return f"done by {person['by']}{held}"


def _earlier(workspace: Workspace, limits: ToolLimits) -> tuple[list[_Step], list[str]]:
    """Every earlier step whose ``step.json`` reads, in order, and a note for each folder whose
    doesn't. No history folder: the first step, so none."""
    try:
        history = workspace.path(HISTORY, directory=True)
    except PathRefusedError:
        return [], []
    if not history.absolute.is_dir():
        return [], []
    folders = []
    for entry in history.absolute.iterdir():
        matched = _FOLDER.match(entry.name)
        if matched is not None:
            folders.append((int(matched.group(1)), entry.name))
    steps: list[_Step] = []
    notes: list[str] = []
    for _, name in sorted(folders):
        folder = f"{HISTORY}/{name}"
        record = _read_record(workspace, folder, limits)
        if _well_formed(record):
            steps.append(_Step(folder, record))  # type: ignore[arg-type]
        else:
            notes.append(f"[{folder}/step.json couldn't be read as a step, so it's left out.]")
    return steps, notes


def _read_record(workspace: Workspace, folder: str, limits: ToolLimits) -> object:
    try:
        path = workspace.path(f"{folder}/step.json")
        status = path.absolute.stat()
        if not stat.S_ISREG(status.st_mode) or status.st_size > limits.file_max_bytes:
            return None
        return json.loads(path.absolute.read_bytes().decode("utf-8"))
    except PathRefusedError, OSError, UnicodeDecodeError, ValueError:
        return None


def _cut(text: str, cap: int, file: str) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= cap:
        return text
    kept = encoded[:cap].decode("utf-8", errors="ignore")
    return f"{kept} [cut at {cap} bytes: the whole value is in {file}]"


def _type_of(recorded: object) -> str:
    if isinstance(recorded, Mapping) and isinstance(recorded.get("type"), str):
        return str(recorded["type"])
    if isinstance(recorded, Mapping) and "shape" in recorded:
        return "shaped"
    return "value"


def _block(step: _Step, cap: int, files: list[str] | None = None) -> str:
    """One step: a heading line, then a line for each input and output."""
    record = step.record
    status = record["status"]
    if record["kind"] == "person":
        said = f"role {step.by}, {_done_by(record)}"
    else:
        said = f"{'performer' if record['kind'] == 'actor' else 'tool'} {step.by}"
    heading = f"{step.id} (#{step.number}): {said}, {status['outcome']}"
    if isinstance(record.get("exit"), str):
        heading += f", exit {record['exit']}"
    if isinstance(status.get("changes"), str):
        heading += f", changes {status['changes']}"
    lines = [heading]
    for kind in ("inputs", "outputs"):
        for name, recorded in record[kind].items():
            shown = _cut(value_text(recorded), cap, step.file)
            lines.append(f"  {kind[:-1]} {name} ({_type_of(recorded)}): {shown}")
    if len(lines) == 1:
        lines.append("  no inputs or outputs")
    if files is not None:
        lines.append(f"  files in {step.folder}/: {', '.join(files)}")
    return "\n".join(lines)


def _files(workspace: Workspace, folder: str) -> list[str]:
    try:
        where = workspace.path(folder, directory=True).absolute
        return sorted(entry.name for entry in where.iterdir() if entry.is_file())
    except PathRefusedError, OSError:
        return []


def steps(workspace: Workspace, limits: ToolLimits, data: Mapping[str, Any]) -> str:
    """``Steps``' result: every earlier step, or the one ``data["step"]`` names."""
    found, notes = _earlier(workspace, limits)
    wanted = data.get("step")
    if wanted is not None:
        return _one(workspace, limits, found, str(wanted))
    if not found:
        return "\n".join(["There are no earlier steps: this is the performance's first.", *notes])
    out: list[str] = []
    size = 0
    for index, step in enumerate(found):
        block = _block(step, limits.steps_list_value_max_bytes)
        cost = len(block.encode("utf-8")) + 1
        if out and size + cost > limits.steps_max_bytes:
            left = len(found) - index
            out.append(
                f"[{left} more step{'s' if left != 1 else ''} not shown: read one with "
                f'Steps(step: "#{step.number}").]'
            )
            break
        out.append(block)
        size += cost
    return "\n".join([*out, *notes])


def _one(workspace: Workspace, limits: ToolLimits, found: list[_Step], wanted: str) -> str:
    numbered = _NUMBERED.match(wanted)
    for step in found:
        if (numbered is not None and step.number == int(numbered.group(1))) or step.id == wanted:
            block = _block(step, limits.steps_value_max_bytes, _files(workspace, step.folder))
            return _cut(block, limits.steps_max_bytes, step.file)
    if not found:
        raise StepToolError(
            f"There's no earlier step {wanted!r}: this is the performance's first, so there are "
            "none."
        )
    listed = ", ".join(f"{step.id} (#{step.number})" for step in found)
    raise StepToolError(f"There's no earlier step {wanted!r}. The earlier steps are: {listed}.")


# Output


class Outputs:
    """The outputs one run sets: each checked against its declaration as it's set, the last value
    of each kept."""

    def __init__(self, declared: Mapping[str, Output], zone: str | None) -> None:
        self.declared = dict(declared)
        self.zone = zone
        self.values: dict[str, Value] = {}

    def recording(self) -> Recording:
        """The call's clock, in run start's zone, which a value with no zone or offset is read
        in."""
        if self.zone is None:
            raise StepToolError("This run has no zone to read a value in, so no output can be set.")
        zone = zoneinfo.ZoneInfo(self.zone)
        return Recording(now=datetime.now(zone), zone=zone)

    def set(self, data: Mapping[str, Any]) -> str:
        """``Output``'s result: the value set, or a StepToolError saying why it wasn't."""
        name = str(data["name"])
        if name not in self.declared:
            names = ", ".join(self.declared)
            raise StepToolError(
                f"This actor declares no output {name!r}, so it wasn't set. Its outputs are: "
                f"{names}."
            )
        output = self.declared[name]
        given = data["value"]
        kind = output.declaration.TYPE
        try:
            value = parse(output.declaration, given, field=name, recording=self.recording())
        except Refused as refusal:
            raise StepToolError(
                f"{name} wasn't set: it's {_article(kind)} {kind}, and the value "
                f"{refusal.problem}. It takes {refusal.valid}."
            ) from refusal
        earlier = self.values.get(name)
        self.values[name] = value
        text = f"Set {name} to {value_text(value.to_data())}."
        if earlier is not None:
            text += f" It replaces {value_text(earlier.to_data())}."
        return text

    def data(self) -> dict[str, object]:
        """Each output set, its last value, as a recorded typed value, in the declaration's
        order."""
        return {name: self.values[name].to_data() for name in self.declared if name in self.values}


def _article(kind: str) -> str:
    return "an" if kind[0] in "aeiou" else "a"


# Finish


def finish_description(exits: Sequence[str]) -> str:
    """``Finish``'s description for a run whose step has ``exits``: what it does, and each exit."""
    return (
        "Choose which way this step goes when you finish, with your reason: one of its exits, "
        f"{_listed(exits)}. Call it before you end your turn; a later call replaces an earlier "
        "one, and the last choice is the one taken."
    )


def _listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


class Finish:
    """The exit one run chooses with ``Finish``: checked against its step's exits as it's
    chosen, the last choice kept (step-exits design D3)."""

    def __init__(self, exits: Sequence[str] | None) -> None:
        self.exits = tuple(exits or ())
        self.chosen: dict[str, str] | None = None

    def choose(self, data: Mapping[str, Any]) -> str:
        """``Finish``'s result: the exit chosen, or a StepToolError saying why it wasn't."""
        exit_ = data.get("exit")
        reason = data.get("reason")
        if exit_ not in self.exits:
            raise StepToolError(
                f"This step has no exit {exit_!r}, so none was chosen. Its exits are "
                f"{_listed(self.exits)}."
            )
        if not isinstance(reason, str) or not reason.strip():
            raise StepToolError(
                f"No exit was chosen: give your reason for taking {exit_}, as reason."
            )
        earlier = self.chosen
        self.chosen = {"exit": str(exit_), "reason": reason}
        text = f"This step will exit {exit_} when you finish."
        if earlier is not None and earlier["exit"] != exit_:
            text += f" It replaces {earlier['exit']}."
        return text

    def data(self) -> dict[str, str] | None:
        """The last exit chosen, ``{exit, reason}``, for the result event's ``exit``; None when
        none was."""
        return dict(self.chosen) if self.chosen is not None else None
