"""Running a model's tool calls in a workspace (spec: runner-tools; runner-sdk design D5, D8, D9).

A runner whose engine returns tool calls rather than doing them itself gives each call to
``Tools.run``. It checks the call, checks every path against the workspace and the actor's declared
effects, carries it out, and returns what happened: the ``tool_call`` and ``tool_result`` events to
send, and the text to give the model. Nothing a model can get wrong ends the run: an unknown tool,
malformed input, a refused path or effect, or a call that fails is an error result saying why.

The tools are file tools: ``Read``, ``Write``, ``Edit``, ``Glob`` and ``Grep``, named as Claude
Code names them, and troupe's own ``Delete`` and ``Move``. There's no shell (#239). With them come
the step tools (spec: step-tools), offered when the runner took the ``step-tools`` capability at
the handshake (``step_tools=True``): ``Steps``, which reads back the performance's earlier steps,
``Output``, when the run's actor declares outputs, which sets one, and ``Finish``, when run start
names the step's exits, which chooses one; ``outputs_data()`` and ``exit_data()`` give what was set
and chosen, for the result event. A run start's ``pausing`` adds the pausing tools it offers
(``wait``, ``wait-until``): ``Tools.call`` checks a call to one and returns a ``PauseStep`` rather
than carrying it out (runner-resume design D5).

::

    tools = Tools(workspace, effects, limits=ToolLimits(), scratch=scratch)
    # or: tools = Tools.for_declaration(Declaration.from_run_start(params))
    tools.offered()       # each tool's name, description and input schema, for the model
    step = tools.run(call_id, name, arguments, numbering)
    step.events           # (ToolCallEvent, ToolResultEvent): send them
    step.output           # give this to the model

    # A runner that accepted resume:
    tools = Tools.for_run_start(params)
    pending = PendingPause(tools)   # one per answer
    step = pending.call(call_id, name, arguments, numbering)   # a ToolStep or a PauseStep
    pending.pause         # the answer's pause, once its calls are done

The SDK sends nothing and does no I/O except on the workspace.
"""

import json
import os
import re
import stat
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Literal
from zoneinfo import ZoneInfo

from troupe_plugin_sdk import questions
from troupe_plugin_sdk import step_tools as agent_steps
from troupe_plugin_sdk.defaults import ToolLimits
from troupe_plugin_sdk.effects import READ_ONLY, Effect, Effects, PatternError, pattern_regex
from troupe_plugin_sdk.events import EventNumbering, fit, utf8_size
from troupe_plugin_sdk.messages import fail
from troupe_plugin_sdk.outputs import Output
from troupe_plugin_sdk.paths import GIT, PathRefusedError, Workspace, WorkspacePath, is_troupe
from troupe_plugin_sdk.runner import (
    ASK,
    PauseCall,
    Pausing,
    PausingInput,
    PausingTool,
    RunStartParams,
    ToolCallEvent,
    ToolResultEvent,
    unicode_text_counted,
)
from troupe_plugin_sdk.value_lists import given_schema, parse_one_of
from troupe_plugin_sdk.values import Recording, ValueRefused

if TYPE_CHECKING:
    from troupe_plugin_sdk.declaration import Declaration, Mode

# Each tool's input: its fields, their types, and whether they're required. The input schemas the
# model sees and the checks a call goes through are both made from this, so they can't disagree.

FieldType = Literal["string", "integer", "boolean", "value"]
"""A field's type. ``value`` is ``Output``'s value: a string, a JSON number, or a list of
strings."""


@dataclass(frozen=True)
class Field:
    name: str
    type: FieldType
    description: str
    required: bool = True
    minimum: int | None = None


@dataclass(frozen=True)
class ToolDefinition:
    """What a runner tells its model about a tool."""

    name: str
    description: str
    input_schema: dict[str, Any]


_TOOLS: dict[str, tuple[str, tuple[Field, ...]]] = {
    "Read": (
        "Read a text file in the workspace. Returns its lines, each with its line number. Use "
        "offset and limit to read part of a large file.",
        (
            Field("file_path", "string", "The file, relative to the workspace, such as src/a.py."),
            Field("offset", "integer", "The first line to read, from 1.", False, 1),
            Field("limit", "integer", "How many lines to read.", False, 1),
        ),
    ),
    "Write": (
        "Create a file, or replace a whole file, with the content given. Missing directories are "
        "made. To change part of a file, use Edit.",
        (
            Field("file_path", "string", "The file, relative to the workspace."),
            Field("content", "string", "The whole of the file's new content."),
        ),
    ),
    "Edit": (
        "Replace old_string with new_string in a file. old_string must occur exactly once, unless "
        "replace_all is true.",
        (
            Field("file_path", "string", "The file, relative to the workspace."),
            Field("old_string", "string", "The exact text to replace."),
            Field("new_string", "string", "The text to put in its place."),
            Field("replace_all", "boolean", "Replace every occurrence.", False),
        ),
    ),
    "Glob": (
        "List the files whose paths match a pattern: * matches within one part of a path, ? one "
        "character, and ** any number of parts, as in src/**/*.py.",
        (
            Field("pattern", "string", "The pattern, relative to path."),
            Field("path", "string", "The directory to search, relative to the workspace.", False),
        ),
    ),
    "Grep": (
        "Search files for lines matching a regular expression (Python's syntax). Returns each "
        "match as path:line:text.",
        (
            Field("pattern", "string", "The regular expression."),
            Field(
                "path", "string", "A file or directory to search, relative to the workspace.", False
            ),
            Field("glob", "string", "Only search files whose paths match this pattern.", False),
        ),
    ),
    "Delete": (
        "Delete one file.",
        (Field("file_path", "string", "The file, relative to the workspace."),),
    ),
    "Move": (
        "Move or rename one file. The destination must not exist yet; missing directories are "
        "made.",
        (
            Field("source", "string", "The file to move, relative to the workspace."),
            Field("destination", "string", "Where it goes, relative to the workspace."),
        ),
    ),
    agent_steps.STEPS: (
        agent_steps.STEPS_DESCRIPTION,
        (
            Field(
                "step",
                "string",
                agent_steps.STEPS_SCHEMA["properties"]["step"]["description"],
                False,
            ),
        ),
    ),
    agent_steps.OUTPUT: (
        # Replaced by agent_steps.output_description, which lists the run's outputs.
        "Set one of this actor's outputs.",
        (
            Field("name", "string", agent_steps.OUTPUT_SCHEMA["properties"]["name"]["description"]),
            Field(
                "value", "value", agent_steps.OUTPUT_SCHEMA["properties"]["value"]["description"]
            ),
        ),
    ),
    agent_steps.FINISH: (
        # Replaced by agent_steps.finish_description, which lists the run's exits.
        "Choose which of this step's exits the run takes.",
        (
            Field("exit", "string", agent_steps.FINISH_SCHEMA["properties"]["exit"]["description"]),
            Field(
                "reason", "string", agent_steps.FINISH_SCHEMA["properties"]["reason"]["description"]
            ),
        ),
    ),
}

NAMES: tuple[str, ...] = tuple(_TOOLS)
"""Every tool, in the order they're offered. The step tools are offered only with the capability,
``Output`` only to a run with outputs, and ``Finish`` only to a run with exits."""

FILE_TOOLS: tuple[str, ...] = NAMES[: NAMES.index(agent_steps.STEPS)]
"""The file tools, which check paths and effects."""


def _schema(fields: tuple[Field, ...]) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for field in fields:
        prop: dict[str, Any] = (
            {"type": ["string", "number", "array"], "items": {"type": "string"}}
            if field.type == "value"
            else {"type": field.type}
        )
        prop["description"] = field.description
        if field.minimum is not None:
            prop["minimum"] = field.minimum
        properties[field.name] = prop
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [field.name for field in fields if field.required],
        "properties": properties,
    }


class _CallError(Exception):
    """A call that can't be carried out, with the text the model gets."""

    def __init__(self, output: str) -> None:
        super().__init__(output)
        self.output = output


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for key, value in pairs:
        if key in data:
            raise _CallError(f"The input has the field {key!r} twice.")
        data[key] = value
    return data


def _no_constant(constant: str) -> Any:  # noqa: ANN401 - json's parse_constant hook
    raise _CallError(f"The input has {constant}, which isn't a JSON number.")


def _input_object(name: str, raw: object) -> Mapping[str, Any]:
    """The call's input as an object, parsed when it's JSON text, or a _CallError saying why it
    isn't one."""
    data: object = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
        except json.JSONDecodeError as error:
            raise _CallError(f"{name}'s input isn't valid JSON: {error.msg}.") from error
    if not isinstance(data, Mapping):
        raise _CallError(f"{name}'s input must be a JSON object.")
    return data


def _check_input(name: str, fields: tuple[Field, ...], raw: object) -> dict[str, Any]:
    """The call's input as an object that fits the tool's fields, or a _CallError naming the
    problem and the field."""
    data = _input_object(name, raw)
    known = {field.name: field for field in fields}
    unknown = sorted(str(key) for key in data if key not in known)
    if unknown:
        listed = ", ".join(known)
        raise _CallError(f"{name} doesn't take {', '.join(unknown)}. It takes {listed}.")
    for field in fields:
        if field.name not in data:
            if field.required:
                raise _CallError(f"{name} needs {field.name}.")
            continue
        value = data[field.name]
        if field.type == "string":
            ok = isinstance(value, str)
        elif field.type == "value":
            ok = _is_value(value)
            if not ok:
                raise _CallError(
                    f"{name}'s {field.name} must be a string, a JSON number or a list of strings."
                )
        elif field.type == "boolean":
            ok = isinstance(value, bool)
        else:
            ok = isinstance(value, int) and not isinstance(value, bool)
            if ok and field.minimum is not None and value < field.minimum:
                raise _CallError(f"{name}'s {field.name} must be at least {field.minimum}.")
        if not ok:
            article = "an" if field.type == "integer" else "a"
            raise _CallError(f"{name}'s {field.name} must be {article} {field.type}.")
    return dict(data)


def _is_value(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, str | int | float):
        return True
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


type _WholeCheck = Callable[[PausingTool, Mapping[str, object], Recording], list[str]]


def _ask_problems(
    tool: PausingTool, given: Mapping[str, object], recording: Recording
) -> list[str]:
    # The roles are those run start's ask offers, as the model was told (questions-to-roles D4).
    return questions.call_problems(given, recording=recording, roles=tool.roles())


_WHOLE_CHECKS: dict[str, _WholeCheck] = {ASK: _ask_problems}
"""The check of a whole call, for a pausing tool with a shaped input: the SDK knows how to check
these tools only (mid-step-ask design D3)."""


def _whole_check(tool: PausingTool) -> _WholeCheck | None:
    """The check of ``tool``'s whole call when it has a shaped input; None when every input is
    typed. A ProtocolError for a shaped input the SDK has no check for: it can't pause on a call
    it can't check."""
    if not any(field.shaped for field in tool.inputs.values()):
        return None
    check = _WHOLE_CHECKS.get(tool.name)
    if check is None:
        raise fail(
            f"run/start pausing.{tool.name}",
            f"{tool.name} has a shaped input, and this SDK can't check a call to it",
        )
    return check


def _check_pausing(tool: PausingTool, raw: object, recording: Recording) -> dict[str, object]:
    """A pausing call's input, each value as written, once every one parses as its declared type,
    or a _CallError naming the input and the form it's written in. A tool with a shaped input is
    checked whole, by its check (``ask``: as a question), every problem in one error."""
    data = _input_object(tool.name, raw)
    whole = _whole_check(tool)
    if whole is not None:
        found = whole(tool, data, recording)
        if found:
            listed = "\n".join(f"- {line}" for line in found)
            raise _CallError(
                f"{tool.name}'s call isn't valid, so nothing was asked. Fix it and call "
                f"{tool.name} again:\n{listed}"
            )
        return dict(data)
    unknown = sorted(str(key) for key in data if key not in tool.inputs)
    if unknown:
        takes = ", ".join(tool.inputs) or "no input"
        raise _CallError(f"{tool.name} doesn't take {', '.join(unknown)}. It takes {takes}.")
    given: dict[str, object] = {}
    for name, field in tool.inputs.items():
        if name not in data:
            if field.required:
                raise _CallError(f"{tool.name} needs {name}.")
            continue
        value = data[name]
        declared = field.declared()
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            raise _CallError(
                f"{tool.name}'s {name} must be written as a string or a number: "
                f"{given_schema(declared, '')['description'].strip()}"
            )
        try:
            parse_one_of(declared, value, field=name, recording=recording)
        except ValueRefused as refused:
            raise _CallError(
                f"{tool.name}'s {refused.field} {json.dumps(value, ensure_ascii=False)} "
                f"{refused.problem}. Write it as {refused.valid}."
            ) from None
        given[name] = value
    return given


def _input_schema(field: PausingInput) -> dict[str, Any]:
    """What a model is told one pausing input is: a typed one, the form its value is written in;
    a shaped one, its shape's schema as run start gives it, described as the input is."""
    if field.schema is not None:
        return {**field.schema, "description": field.description}
    return given_schema(field.declared(), field.description)


def _pausing_definition(tool: PausingTool) -> ToolDefinition:
    """What a model is told about a pausing tool: its inputs as a closed object, each described
    with the form its value is written in."""
    return ToolDefinition(
        tool.name,
        tool.description,
        {
            "type": "object",
            "additionalProperties": False,
            "required": [name for name, field in tool.inputs.items() if field.required],
            "properties": {name: _input_schema(field) for name, field in tool.inputs.items()},
        },
    )


def _utc_now() -> datetime:
    return datetime.now(UTC)


_UTC = ZoneInfo("UTC")

ONE_PAUSE_PER_TURN = (
    "Only one pausing call is taken per turn; this one wasn't run. Call it again once this "
    "turn's other calls are done, if it's still needed."
)
"""The result of a second pausing call in one answer (spec: runner-tools, "A pausing call pauses
after the rest of its turn")."""


def _summary(raw: Mapping[str, object] | str) -> str:
    if isinstance(raw, str):
        return raw
    try:
        return json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
    except TypeError, ValueError:
        return repr(raw)


@dataclass(frozen=True)
class ToolStep:
    """One call, carried out or refused: its events and the text for the model."""

    call: ToolCallEvent
    result: ToolResultEvent
    output: str
    is_error: bool

    @property
    def events(self) -> tuple[ToolCallEvent, ToolResultEvent]:
        return (self.call, self.result)


@dataclass(frozen=True)
class PauseStep:
    """A valid call to a pausing tool: its ``tool_call`` event to send, and the call the run
    pauses on, for the ``paused`` result. It has no result: troupe gives it one on resume."""

    call: ToolCallEvent
    pause: PauseCall

    @property
    def events(self) -> tuple[ToolCallEvent]:
        return (self.call,)


def _lines(text: str) -> list[str]:
    """``text``'s lines without their endings (``\\n`` or ``\\r\\n``)."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def _decode(data: bytes, shown: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise _CallError(f"{shown} isn't a text file (it isn't valid UTF-8).") from error


def _write_atomically(target: Path, data: bytes) -> None:
    """Write ``data`` to ``target`` without ever leaving it half written: to a temporary file
    beside it, then replace. An existing file's mode is kept. Bytes, so no newline is
    translated."""
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else None
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".troupe-write-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _is_link(path: Path) -> bool:
    """Whether ``path`` is a symbolic link or a Windows junction."""
    return path.is_symlink() or os.path.isjunction(path)


class Tools:
    """The tools for one workspace and one actor's declared effects and outputs, and optionally
    the run's scratch directory: the seven file tools and, with ``step_tools``, ``Steps``, and
    ``Output`` when there are outputs. It's the SDK's ``checked`` way of applying a declaration:
    each call is checked against it before it's carried out."""

    mode: Mode = "checked"

    def __init__(
        self,
        workspace: Path,
        effects: Effects = READ_ONLY,
        limits: ToolLimits | None = None,
        scratch: Path | None = None,
        outputs: Mapping[str, Output] | None = None,
        zone: str | None = None,
        *,
        step_tools: bool = False,
        pausing: Pausing | None = None,
        clock: Callable[[], datetime] = _utc_now,
        exits: Sequence[str] = (),
    ) -> None:
        self.workspace = Workspace(workspace, scratch)
        self.step_tools = step_tools
        """Whether the runner took the step-tools capability, so offers ``Steps`` and ``Output``."""
        self.outputs = agent_steps.Outputs(outputs or {}, zone)
        self.finish = agent_steps.Finish(exits)
        """The exit the run chooses with ``Finish``, offered when run start names exits."""
        self.scratch = None if scratch is None else Path(scratch)
        self.effects = effects
        self.limits = limits if limits is not None else ToolLimits()
        self.pausing: Pausing | None = pausing
        self._pausing: dict[str, PausingTool] = (
            {} if pausing is None else {tool.name: tool for tool in pausing.tools}
        )
        for tool in self._pausing.values():
            _whole_check(tool)
        self._zone = None if zone is None else ZoneInfo(zone)
        """Run start's zone, which a question's recommendation is read in; UTC without one, which
        no typed pausing input reads (an offset is required, or none is read)."""
        self._clock = clock
        self._run: dict[str, Callable[[dict[str, Any]], str]] = {
            "Read": self._read,
            "Write": self._write,
            "Edit": self._edit,
            "Glob": self._glob,
            "Grep": self._grep,
            "Delete": self._delete,
            "Move": self._move,
            agent_steps.STEPS: self._steps,
            agent_steps.OUTPUT: self.outputs.set,
            agent_steps.FINISH: self.finish.choose,
        }

    @classmethod
    def for_declaration(
        cls, declaration: Declaration, limits: ToolLimits | None = None, *, step_tools: bool = False
    ) -> Tools:
        """The tools for a run's declaration: its workspace, effects, outputs and scratch
        directory, and the zone run start names. ``step_tools``: the runner took the step-tools
        capability at the handshake."""
        scratch = None if declaration.scratch is None else Path(declaration.scratch)
        return cls(
            Path(declaration.workspace),
            declaration.effects,
            limits,
            scratch,
            declaration.outputs,
            declaration.zone,
            step_tools=step_tools,
            exits=declaration.exits,
        )

    @classmethod
    def for_run_start(
        cls,
        params: RunStartParams,
        limits: ToolLimits | None = None,
        clock: Callable[[], datetime] = _utc_now,
        *,
        step_tools: bool = False,
    ) -> Tools:
        """The tools a run start offers: the file tools for its declaration, and the pausing
        tools its ``pausing`` names. Raises ProtocolError as ``Declaration.from_run_start``
        does."""
        from troupe_plugin_sdk.declaration import Declaration as Declared

        declaration = Declared.from_run_start(params)
        scratch = None if declaration.scratch is None else Path(declaration.scratch)
        return cls(
            Path(declaration.workspace),
            declaration.effects,
            limits,
            scratch,
            declaration.outputs,
            declaration.zone,
            step_tools=step_tools,
            pausing=params.pausing,
            clock=clock,
            exits=declaration.exits,
        )

    def translate(self, declaration: Declaration) -> Tools:
        """The ``EffectsTranslation`` form: the tools that check each call against
        ``declaration``, offering the same step and pausing tools."""
        scratch = None if declaration.scratch is None else Path(declaration.scratch)
        return Tools(
            Path(declaration.workspace),
            declaration.effects,
            self.limits,
            scratch,
            declaration.outputs,
            declaration.zone,
            step_tools=self.step_tools,
            pausing=self.pausing,
            clock=self._clock,
            exits=self.finish.exits,
        )

    @staticmethod
    def definitions(
        scratch: Path | str | None = None,
        outputs: Mapping[str, Output] | None = None,
        *,
        step_tools: bool = False,
        exits: Sequence[str] = (),
    ) -> tuple[ToolDefinition, ...]:
        """Each tool's name, description and closed input schema, to offer the model: the file
        tools, and with ``step_tools`` ``Steps``, ``Output`` when there are ``outputs``, its
        description listing them, and ``Finish`` when there are ``exits``, its ``exit`` one of
        them. With ``scratch``, each file tool's description names the scratch directory as the
        place for temporary files."""
        note = (
            ""
            if scratch is None
            else f" Temporary files go in the scratch directory, {scratch}, by absolute path: "
            "they need no effect, and are removed when the run ends."
        )
        found = []
        for name, (description, fields) in _TOOLS.items():
            if name not in FILE_TOOLS and not step_tools:
                continue
            schema = _schema(fields)
            if name == agent_steps.OUTPUT:
                if not outputs:
                    continue
                description = agent_steps.output_description(outputs)
            elif name == agent_steps.FINISH:
                if not exits:
                    continue
                description = agent_steps.finish_description(exits)
                schema = agent_steps.finish_schema(exits)
            elif name in FILE_TOOLS:
                description += note
            found.append(ToolDefinition(name, description, schema))
        return tuple(found)

    def offered(self) -> tuple[ToolDefinition, ...]:
        """The definitions to offer this run's model, naming its scratch directory if it has
        one, with the step tools when the runner took them, ``Output`` when its actor declares
        outputs, then each pausing tool the run offers."""
        pausing = tuple(_pausing_definition(tool) for tool in self._pausing.values())
        steps = Tools.definitions(
            self.scratch,
            self.outputs.declared,
            step_tools=self.step_tools,
            exits=self.finish.exits,
        )
        return steps + pausing

    def names(self) -> list[str]:
        """The names of the tools offered, the pausing ones last, for the init event's
        ``tools``."""
        return [definition.name for definition in self.offered()]

    def outputs_data(self) -> dict[str, object] | None:
        """The outputs set, each its last value as a recorded typed value, for the result
        event's ``outputs``; None when none was set, so the result carries none."""
        return self.outputs.data() or None

    def exit_data(self) -> dict[str, str] | None:
        """The exit the agent last chose with ``Finish``, ``{exit, reason}``, for the result
        event's ``exit``; None when it chose none."""
        return self.finish.data()

    def pauses(self, name: str) -> bool:
        """Whether ``name`` is a pausing tool this run offers."""
        return name in self._pausing

    def call(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, object] | str,
        numbering: EventNumbering,
    ) -> ToolStep | PauseStep:
        """``run`` for any tool the run offers: a pausing tool's call is checked, each input
        parsed as its declared type, and a valid one comes back as a ``PauseStep``, with its
        ``tool_call`` event numbered and no result. A malformed one is an error result naming
        the input and its form, and nothing pauses."""
        tool = self._pausing.get(name)
        if tool is None:
            return self.run(call_id, name, arguments, numbering)
        call_id, arguments = self._clean(call_id, name, arguments, numbering)
        zone = self._zone if self._zone is not None else _UTC
        recording = Recording(now=self._clock().astimezone(zone), zone=zone)
        try:
            given = _check_pausing(tool, arguments, recording)
        except _CallError as error:
            return self._step(call_id, name, arguments, error.output, True, numbering)
        return PauseStep(
            self._call_event(call_id, name, arguments, numbering),
            PauseCall(call_id=call_id, tool=name, input=given),
        )

    def refused(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, object] | str,
        output: str,
        numbering: EventNumbering,
    ) -> ToolStep:
        """A call that isn't run, with ``output`` as its error result."""
        call_id, arguments = self._clean(call_id, name, arguments, numbering)
        return self._step(call_id, name, arguments, output, True, numbering)

    def _clean(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, object] | str,
        numbering: EventNumbering,
    ) -> tuple[str, Mapping[str, object] | str]:
        """The call's id and input as Unicode text, each replacement recorded before either
        event is numbered, so its context event comes before both (host-robustness design
        D3b). Both events carry the id: cleaned once here, so the record of it comes before both
        (review of #437)."""
        if not call_id:
            raise ValueError(
                "a tool call needs a non-empty call id; make one up if the engine gave none"
            )
        arguments, replaced = unicode_text_counted(arguments)
        numbering.lost(f"the input of a {name!r} tool call", replaced)
        call_id, replaced = unicode_text_counted(call_id)
        numbering.lost(f"the id of a {name!r} tool call", replaced)
        return call_id, arguments

    def run(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, object] | str,
        numbering: EventNumbering,
    ) -> ToolStep:
        """Check and carry out one file tool's call, and number its two events. ``arguments`` is
        the input as an object, or as the JSON text of one. An empty ``call_id`` is the runner's
        mistake, so it's a ValueError, as is a pausing tool's call, which only ``call`` takes;
        everything else is the result."""
        if name in self._pausing:
            raise ValueError(f"{name} is a pausing tool: run its call with Tools.call")
        call_id, arguments = self._clean(call_id, name, arguments, numbering)
        try:
            offered = self.names()
            if name not in offered:
                raise _CallError(
                    f"There's no tool named {name!r}. The tools are {', '.join(offered)}."
                )
            data = _check_input(name, _TOOLS[name][1], arguments)
            # Input sent as JSON text holds an escaped lone surrogate only once it's parsed: make
            # it Unicode text too, before a tool writes it (review of #437).
            data, escaped = unicode_text_counted(data)
            numbering.lost(f"the input of a {name!r} tool call", escaped)
            output, is_error = self._run[name](data), False
        except (_CallError, agent_steps.StepToolError) as error:
            output, is_error = error.output, True
        except PathRefusedError as error:
            output, is_error = error.problem, True
        return self._step(call_id, name, arguments, output, is_error, numbering)

    def _call_event(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, object] | str,
        numbering: EventNumbering,
    ) -> ToolCallEvent:
        call = fit(
            numbering.numbered(
                {
                    "type": "tool_call",
                    "callId": call_id,
                    "tool": name or "(no name)",
                    "inputSummary": _summary(arguments),
                }
            ),
            "inputSummary",
            min(numbering.summary_max_bytes, self.limits.summary_max_bytes),
            numbering.event_max_bytes,
        )
        return ToolCallEvent.from_data(call)

    def _step(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, object] | str,
        output: str,
        is_error: bool,
        numbering: EventNumbering,
    ) -> ToolStep:
        """A call's two events, numbered, and its output, as Unicode text."""
        output, replaced = unicode_text_counted(output)
        numbering.lost(f"the output of a {name!r} tool call", replaced)
        call = self._call_event(call_id, name, arguments, numbering)
        result = fit(
            numbering.numbered(
                {
                    "type": "tool_result",
                    "callId": call_id,
                    "isError": is_error,
                    "outputSummary": output,
                    "outputBytes": utf8_size(output),
                }
            ),
            "outputSummary",
            min(numbering.summary_max_bytes, self.limits.summary_max_bytes),
            numbering.event_max_bytes,
        )
        return ToolStep(call, ToolResultEvent.from_data(result), output, is_error)

    # Checks shared by the tools

    def _allowed(self, tool: str, effect: Effect, path: WorkspacePath) -> None:
        if path.scratch:
            return
        if is_troupe(path.relative):
            raise _CallError(
                f"{tool} on {path.relative} would change .troupe/, troupe's own state, which no "
                "effect allows. Reading it is fine."
            )
        if self.effects.allows(effect, path.relative):
            return
        declared = self.effects.declared(effect)
        has = (
            f"It declares {effect} for: {', '.join(declared)}."
            if declared
            else f"It declares no {effect} paths."
        )
        raise _CallError(
            f"{tool} on {path.relative} needs the {effect} effect for {path.relative}, which this "
            f"actor doesn't declare. {has}"
        )

    def _file(self, path: WorkspacePath, load: str | None = None) -> None:
        """Refuse a path that isn't an existing regular file. With ``load``, the tool that reads
        it whole, refuse one over the file limit too, before anything reads it."""
        try:
            status = path.absolute.stat()
        except FileNotFoundError:
            raise _CallError(f"{path.relative} doesn't exist.") from None
        except OSError as error:
            raise self._failed(load or "The call", path, error) from error
        if stat.S_ISDIR(status.st_mode):
            raise _CallError(f"{path.relative} is a directory, not a file.")
        if not stat.S_ISREG(status.st_mode):
            raise _CallError(
                f"{path.relative} isn't a regular file, so it can't be read or changed."
            )
        cap = self.limits.file_max_bytes
        if load is not None and status.st_size > cap:
            raise _CallError(
                f"{path.relative} is {status.st_size} bytes, over the {cap}-byte limit for {load}."
            )

    def _failed(self, tool: str, path: WorkspacePath, error: OSError) -> _CallError:
        # strerror, never str(error): the full message names the host path.
        reason = error.strerror or type(error).__name__
        return _CallError(f"{tool} on {path.relative} failed: {reason}.")

    # The tools

    def _read(self, data: dict[str, Any]) -> str:
        path = self.workspace.path(data["file_path"])
        self._file(path, load="Read")
        offset: int = data.get("offset", 1)
        wanted: int = min(data.get("limit", self.limits.read_max_lines), self.limits.read_max_lines)
        try:
            raw = path.absolute.read_bytes()
        except OSError as error:
            raise self._failed("Read", path, error) from error
        lines = _lines(_decode(raw, path.relative))
        if not lines:
            return f"{path.relative} is empty."
        if offset > len(lines):
            raise _CallError(
                f"{path.relative} has {len(lines)} lines, so offset {offset} is past its end."
            )
        last = min(len(lines), offset - 1 + wanted)
        cap = self.limits.read_max_bytes
        out: list[str] = []
        size = 0
        number = offset
        while number <= last:
            line = f"{number}\t{lines[number - 1]}"
            if size + utf8_size(line) + 1 > cap:
                if not out:
                    out.append(line.encode("utf-8")[:cap].decode("utf-8", errors="ignore"))
                    out.append(
                        f"[Line {number} is longer than {cap} bytes; only its start is shown.]"
                    )
                    number += 1
                break
            out.append(line)
            size += utf8_size(line) + 1
            number += 1
        if number <= len(lines):
            out.append(
                f"[Stopped before line {number} of {len(lines)}: read on with offset {number}.]"
            )
        return "\n".join(out)

    def _write(self, data: dict[str, Any]) -> str:
        path = self.workspace.path(data["file_path"])
        self._allowed("Write", "write", path)
        if path.absolute.is_dir():
            raise _CallError(f"{path.relative} is a directory, not a file.")
        content: str = data["content"]
        encoded = content.encode("utf-8")
        try:
            _write_atomically(path.absolute, encoded)
        except OSError as error:
            raise self._failed("Write", path, error) from error
        return f"Wrote {len(encoded)} bytes to {path.relative}."

    def _edit(self, data: dict[str, Any]) -> str:
        path = self.workspace.path(data["file_path"])
        self._allowed("Edit", "write", path)
        self._file(path, load="Edit")
        old: str = data["old_string"]
        new: str = data["new_string"]
        if not old:
            raise _CallError("Edit's old_string is empty. Give the exact text to replace.")
        if old == new:
            raise _CallError(
                "Edit's old_string and new_string are the same, so nothing would change."
            )
        try:
            text = _decode(path.absolute.read_bytes(), path.relative)
        except OSError as error:
            raise self._failed("Edit", path, error) from error
        count = text.count(old)
        if count == 0:
            raise _CallError(
                f"old_string isn't in {path.relative}. Read the file to find the exact text."
            )
        if count > 1 and not data.get("replace_all", False):
            raise _CallError(
                f"old_string occurs {count} times in {path.relative}. Give more context so it "
                "occurs once, or set replace_all."
            )
        try:
            _write_atomically(path.absolute, text.replace(old, new).encode("utf-8"))
        except OSError as error:
            raise self._failed("Edit", path, error) from error
        return f"Replaced {count} occurrence{'s' if count > 1 else ''} in {path.relative}."

    def _files(self, start: WorkspacePath) -> Iterator[tuple[str, str, Path]]:
        """Every file under ``start``, sorted: how it's shown to the model, its path relative to
        ``start`` (for matching), and where it is. It never follows links out of the workspace or
        the scratch directory, or into ``.git``.

        It never descends into a directory link: ``os.walk(followlinks=False)`` skips symbolic
        links but descends into a Windows junction, which isn't one, so each directory is checked
        with ``os.path.isjunction`` as well (runner-sdk design D9)."""
        root = start.root if start.root is not None else self.workspace.root
        shown_root = (
            self.workspace.scratch_shown
            if start.scratch and self.workspace.scratch_shown is not None
            else None
        )
        found: list[tuple[str, str, Path]] = []
        for directory, dirnames, filenames in os.walk(start.absolute, followlinks=False):
            here = Path(directory)
            relative = PurePosixPath(*here.relative_to(root).parts)
            if not relative.parts and not start.scratch:
                dirnames[:] = [d for d in dirnames if d.casefold() != GIT]
                filenames = [f for f in filenames if f.casefold() != GIT]
            dirnames[:] = sorted(d for d in dirnames if not _is_link(here / d))
            for name in filenames:
                file = here / name
                if file.is_symlink() and not self.workspace.contains(file):
                    continue
                inner = relative / name
                shown = (
                    inner.as_posix()
                    if shown_root is None
                    else str(shown_root.joinpath(*inner.parts))
                )
                under = PurePosixPath(*file.relative_to(start.absolute).parts).as_posix()
                found.append((shown, under, file))
        yield from sorted(found)

    def _start(self, data: dict[str, Any]) -> WorkspacePath:
        start = self.workspace.path(data.get("path", "."), directory=True)
        if not start.absolute.exists():
            raise _CallError(f"{start.relative or '.'} doesn't exist.")
        return start

    def _matcher(self, pattern: str, field: str) -> re.Pattern[str]:
        try:
            return pattern_regex(pattern, field)
        except PatternError as error:
            raise _CallError(f"The {error}.") from error

    def _glob(self, data: dict[str, Any]) -> str:
        matcher = self._matcher(data["pattern"], "pattern")
        start = self._start(data)
        if not start.absolute.is_dir():
            raise _CallError(f"{start.relative} is a file; Glob's path is a directory.")
        matched = [shown for shown, under, _ in self._files(start) if matcher.match(under)]
        if not matched:
            return "No files match."
        cap = self.limits.glob_max_paths
        shown = matched[:cap]
        if len(matched) > cap:
            shown.append(
                f"[{len(matched) - cap} more paths not shown: narrow the pattern or the path.]"
            )
        return "\n".join(shown)

    def _grep(self, data: dict[str, Any]) -> str:
        try:
            expression = re.compile(data["pattern"])
        except re.error as error:
            raise _CallError(
                f"The pattern {data['pattern']!r} isn't a valid regular expression: {error}."
            ) from error
        only = self._matcher(data["glob"], "glob") if "glob" in data else None
        start = self._start(data)
        if start.absolute.is_dir():
            files = [
                (shown, absolute)
                for shown, under, absolute in self._files(start)
                if only is None or only.match(under)
            ]
        else:
            files = [(start.relative, start.absolute)]
        cap = self.limits.grep_max_matches
        matches: list[str] = []
        more = 0
        too_large = not_text = special = 0
        for file, absolute in files:
            if not self.workspace.contains(absolute):
                continue  # never read outside the workspace, whatever the walk found
            try:
                status = absolute.stat()
                if not stat.S_ISREG(status.st_mode):
                    special += 1
                    continue
                if status.st_size > self.limits.grep_file_max_bytes:
                    too_large += 1
                    continue
                text = absolute.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                not_text += 1
                continue
            except OSError:
                not_text += 1
                continue
            for number, line in enumerate(_lines(text), start=1):
                if expression.search(line):
                    if len(matches) < cap:
                        matches.append(f"{file}:{number}:{line}")
                    else:
                        more += 1
        out = matches or ["No matches."]
        if more:
            out.append(f"[{more} more matches not shown: narrow the pattern, path or glob.]")
        if too_large:
            limit = self.limits.grep_file_max_bytes
            out.append(f"[{too_large} files over {limit} bytes were skipped.]")
        if not_text:
            out.append(f"[{not_text} files that aren't UTF-8 text were skipped.]")
        if special:
            out.append(f"[{special} entries that aren't regular files were skipped.]")
        return "\n".join(out)

    def _delete(self, data: dict[str, Any]) -> str:
        path = self.workspace.path(data["file_path"])
        self._allowed("Delete", "delete", path)
        if path.absolute.is_dir():
            raise _CallError(f"{path.relative} is a directory. Only files can be deleted.")
        if not path.absolute.exists():
            raise _CallError(f"{path.relative} doesn't exist.")
        try:
            path.absolute.unlink()
        except OSError as error:
            raise self._failed("Delete", path, error) from error
        return f"Deleted {path.relative}."

    def _move(self, data: dict[str, Any]) -> str:
        source = self.workspace.path(data["source"])
        destination = self.workspace.path(data["destination"])
        if source.scratch and not destination.scratch:
            self._allowed("Move", "write", destination)  # into the workspace: a new file
        elif destination.scratch and not source.scratch:
            self._allowed("Move", "delete", source)  # out of the workspace: the file is gone
        else:
            self._allowed("Move", "move", source)
            self._allowed("Move", "move", destination)
        self._file(source)
        if os.path.lexists(destination.absolute):
            raise _CallError(f"{destination.relative} already exists. Move doesn't replace a file.")
        try:
            destination.absolute.parent.mkdir(parents=True, exist_ok=True)
            os.rename(source.absolute, destination.absolute)
        except OSError as error:
            raise self._failed("Move", source, error) from error
        return f"Moved {source.relative} to {destination.relative}."

    def _steps(self, data: dict[str, Any]) -> str:
        return agent_steps.steps(self.workspace, self.limits, data)


class PendingPause:
    """One answer's calls, run in order through ``Tools.call``, holding its first pausing call.
    A second pausing call in the same answer isn't run: its result is an error saying so. Once
    every call of the answer has run, a runner pauses on ``pause`` if there is one (spec:
    runner-tools, "A pausing call pauses after the rest of its turn"). Make one per answer."""

    def __init__(self, tools: Tools) -> None:
        self.tools = tools
        self.pause: PauseStep | None = None

    def call(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, object] | str,
        numbering: EventNumbering,
    ) -> ToolStep | PauseStep:
        if self.pause is not None and self.tools.pauses(name):
            return self.tools.refused(call_id, name, arguments, ONE_PAUSE_PER_TURN, numbering)
        step = self.tools.call(call_id, name, arguments, numbering)
        if isinstance(step, PauseStep):
            self.pause = step
        return step
