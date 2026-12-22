"""A flow's typed inputs, and the references in its tool steps' ``with`` (spec:
step-references; step-references design D2, D3). The one place references are decided: config's
flow check calls ``shape_problems`` before the schema and ``reference_problems`` after it, and
perform and resume resolve references with ``resolve``.

A reference takes a whole value: ``{input: <name>}`` for one of the flow's inputs, or
``{step: <id>, output: <name>}`` for an earlier step's output, a tool's or one its actor declares
(agent-step-tools design D11). A string is never read as a template.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from troupe.core.config.kinds import ACTORS, Problem
from troupe.core.config_paths import shown
from troupe_plugin_sdk import values

NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""A step's id, an input's name and an output's name: the actor name rule."""

NAME_RULE = "lowercase letters, digits and -, starting with a letter, at most 64"

FORMS = "{input: <name>} or {step: <id>, output: <name>}"
"""The two forms a reference takes, as a refusal names them."""


@dataclass(frozen=True)
class InputRef:
    """The whole value of one of the flow's inputs."""

    input: str

    def shown(self) -> str:
        return f"{{input: {self.input}}}"


@dataclass(frozen=True)
class StepRef:
    """The whole value of one output of an earlier step, a tool's or an actor's, named by its
    id."""

    step: str
    output: str

    def shown(self) -> str:
        return f"{{step: {self.step}, output: {self.output}}}"


type Reference = InputRef | StepRef


def reference(value: object) -> Reference | None:
    """``value`` as a reference, or None when it isn't one of the two forms (a value written in
    place, or an object ``shape_problems`` refuses)."""
    if not isinstance(value, Mapping):
        return None
    if set(value) == {"input"} and _is_name(value["input"]):
        return InputRef(str(value["input"]))
    if set(value) == {"step", "output"} and _is_name(value["step"]) and _is_name(value["output"]):
        return StepRef(str(value["step"]), str(value["output"]))
    return None


def _is_name(value: object) -> bool:
    return isinstance(value, str) and NAME.match(value) is not None


def _where(sid: str, step: Mapping[str, Any]) -> str:
    """How a problem names the step: ``step <id> (<tool or performer>)``, or ``step <id>`` when
    its id is that name, or it isn't shaped as one (flow-steps-map design D5)."""
    from troupe.core.config.tool_steps import step_label

    return step_label(sid, step.get("tool", step.get("performer")))


def shape_problems(base: tuple[str, ...], flow: Mapping[str, Any]) -> list[Problem]:
    """Every object in a tool step's ``with`` that isn't one of the two reference forms, and every
    flow input whose name or declaration is malformed (spec: step-references): read as rules,
    before the schema's alternatives would. A refused value is named by its field, never repeated
    unless it's a name."""
    found: list[Problem] = []
    steps = flow.get("steps")
    at = (*base, "steps")
    if isinstance(steps, Mapping):
        for sid, step in steps.items():
            if not isinstance(step, Mapping) or not _is_name(sid):
                continue
            where = _where(sid, step)
            given = step.get("with")
            # An ask step's with is a question, checked whole by its own checker, and takes no
            # references (questions design D3).
            if "tool" in step and step["tool"] != "ask" and isinstance(given, Mapping):
                for key, value in sorted(given.items(), key=lambda item: str(item[0])):
                    if isinstance(value, Mapping) and reference(value) is None:
                        found.append(
                            Problem(
                                (*at, sid, "with", str(key)),
                                f"{where}'s with.{key} is an object that isn't a reference: a "
                                f"reference is {FORMS}",
                                f"Set it to a value, or to {FORMS}.",
                            )
                        )
    inputs = flow.get("inputs")
    if inputs is None:
        return found
    if not isinstance(inputs, Mapping):
        found.append(
            Problem(
                (*base, "inputs"),
                "a flow's inputs are a group of values, not a value",
                "Unset it, and set each input's declaration under it.",
            )
        )
        return found
    for name in sorted(inputs, key=str):
        if not _is_name(name):
            found.append(
                Problem(
                    (*base, "inputs"),
                    f"an input's name isn't a name: {NAME_RULE}",
                    "Unset it, and use a name that fits.",
                )
            )
            continue
        try:
            values.read_declaration(inputs[name], field=f"inputs.{name}")
        except values.Refused as refusal:
            found.append(
                Problem(
                    (*base, "inputs", name),
                    f"the input {name}'s {refusal.field} {refusal.problem}: it takes "
                    f"{refusal.valid}",
                    f"Set {refusal.field} to {refusal.valid}.",
                )
            )
    return found


def declared_inputs(flow: Mapping[str, Any]) -> dict[str, values.Declaration]:
    """A flow's inputs, by name in the order config holds them, each declaration read. Config has
    checked them, so a refusal here is a fault, raised as ``ValueError``."""
    inputs: Mapping[str, Any] = flow.get("inputs") or {}
    read: dict[str, values.Declaration] = {}
    for name, declaration in inputs.items():
        try:
            read[name] = values.read_declaration(declaration, field=f"inputs.{name}")
        except values.Refused as refusal:
            raise ValueError(str(refusal)) from refusal
    return read


type Types = tuple[values.Declaration, ...]
"""A tool field's type: one declaration, or several when it takes a value of any of them
(wait-until design D1)."""

type Outputs = Callable[[str], Mapping[str, Types] | None]
"""A tool's outputs by name, from its declaration; None for a tool this troupe doesn't have."""

type Inputs = Callable[[str], Mapping[str, Types] | None]
"""A tool's inputs by name, from its declaration; None for a tool this troupe doesn't have."""

type ActorOutputs = Callable[[str], Mapping[str, Types] | None]
"""An actor's declared outputs by name; None for an actor config doesn't have, or whose outputs
don't read (the actor's own check names why)."""


def actor_outputs(actors: Mapping[str, Any]) -> ActorOutputs:
    """The declared outputs of the actors in ``actors``, as config holds them."""
    from troupe_plugin_sdk.outputs import read_outputs

    def outputs(name: str) -> Mapping[str, Types] | None:
        actor = actors.get(name)
        if not isinstance(actor, Mapping):
            return None
        try:
            read = read_outputs(actor.get("outputs") or {}, field=shown((ACTORS, name, "outputs")))
        except values.Refused:
            return None
        return {key: (output.declaration,) for key, output in read.items()}

    return outputs


def _tool_fields(kind: str) -> Callable[[str], Mapping[str, Types] | None]:
    def fields(name: str) -> Mapping[str, Types] | None:
        from troupe.core import tools

        if tools.problem(name) is not None:
            return None
        declared = tools.declaration(name)
        found = declared.inputs if kind == "inputs" else declared.outputs
        return {key: field.value for key, field in found.items()}

    return fields


def reference_problems(
    base: tuple[str, ...],
    flow: Mapping[str, Any],
    *,
    tool_inputs: Inputs | None = None,
    tool_outputs: Outputs | None = None,
    actor_outputs: ActorOutputs | None = None,
) -> list[Problem]:
    """Every reference that names nothing that will be there, or a step that isn't before its own
    on the path from start, or whose type doesn't fit the input it fills (spec: step-references, "A
    reference must name something that will be there", "A reference's type must fit the input it
    fills"). The flow has passed its schema and its shape rules. ``tool_inputs`` and
    ``tool_outputs`` read a tool's declaration; the defaults read this troupe's tools.
    ``actor_outputs`` reads an actor's declared outputs; without it, no actor has any."""
    inputs_of = tool_inputs or _tool_fields("inputs")
    outputs_of = tool_outputs or _tool_fields("outputs")
    actors_of: ActorOutputs = actor_outputs or (lambda _: {})

    at = (*base, "steps")
    steps: Mapping[str, Mapping[str, Any]] = flow["steps"]
    found: list[Problem] = []
    declared = declared_inputs(flow)
    for sid, step in steps.items():
        if "tool" not in step or step["tool"] == "ask":
            continue
        takes = inputs_of(str(step["tool"])) or {}
        # The edges a reference's "earlier" rests on: a merge that reroutes any of them meets it.
        before = tuple((*at, each, "next") for each in sorted(steps) if each != sid)
        for key, value in (step.get("with") or {}).items():
            ref = reference(value)
            if ref is None:
                continue
            here = (*at, sid, "with", str(key))
            where = f"{_where(sid, step)}'s with.{key}"
            source = _source(
                ref,
                _At(where, here, sid, before),
                steps,
                flow,
                declared,
                (outputs_of, actors_of),
                base,
                found,
            )
            target = takes.get(key)
            if source is None or target is None:
                continue
            unfit = fit_any(source, target)
            if unfit is not None:
                found.append(
                    Problem(
                        here,
                        f"{where}: {ref.shown()} {unfit}",
                        f"Name a value that is {_kinds(target)}, or write {key} in place.",
                        related=_actor_output(ref, steps),
                    )
                )
    return found


@dataclass(frozen=True)
class _At:
    """Where a reference is: its words, its path, its step's id, and the edges before its step."""

    where: str
    path: tuple[str, ...]
    step: str
    before: tuple[tuple[str, ...], ...]


def _actor_output(
    ref: Reference, steps: Mapping[str, Mapping[str, Any]]
) -> tuple[tuple[str, ...], ...]:
    """The actor's output declaration ``ref`` names, when it names an actor step's: a merge that
    changes it changes what the reference fits."""
    if not isinstance(ref, StepRef) or ref.step not in steps:
        return ()
    source = steps[ref.step]
    if "performer" not in source:
        return ()
    return ((ACTORS, str(source["performer"]), "outputs", ref.output),)


def _source(
    ref: Reference,
    at: _At,
    steps: Mapping[str, Mapping[str, Any]],
    flow: Mapping[str, Any],
    declared: Mapping[str, values.Declaration],
    readers: tuple[Outputs, ActorOutputs],
    base: tuple[str, ...],
    found: list[Problem],
) -> Types | None:
    """The types ``ref`` gives a value of, or None after adding why it gives none: a step it
    names must be on every path from start to its own, and reach it only by exits after which it has
    its outputs (step-exits design D6)."""
    where = at.where
    if isinstance(ref, InputRef):
        if ref.input not in declared:
            names = ", ".join(declared) or "none"
            path = shown((*base, "inputs", ref.input, "type"))
            found.append(
                Problem(
                    at.path,
                    f"{where}: the flow has no input {ref.input} (its inputs: {names})",
                    f"Declare it: troupe config set {path}=<type>",
                )
            )
            return None
        return (declared[ref.input],)
    if ref.step not in steps:
        found.append(
            Problem(
                at.path,
                f"{where}: the flow has no step {ref.step} (its steps: {', '.join(sorted(steps))})",
                f"Name a step before {at.step}.",
                related=((*base, "steps", ref.step),),
            )
        )
        return None
    from troupe.core.config import flow_graph

    if ref.step == at.step or flow_graph.dominates(flow, at.step, ref.step):
        found.append(
            Problem(
                at.path,
                f"{where}: {ref.step} isn't before {at.step} on the path from start, and a "
                "reference names a step before it",
                f"Name a step before {at.step}.",
                related=at.before,
            )
        )
        return None
    if not flow_graph.dominates(flow, ref.step, at.step):
        found.append(
            Problem(
                at.path,
                f"{where}: {ref.step} isn't on every path from start to {at.step}, so it may not "
                "have run, and a reference names a step every path passes",
                f"Name a step every path from start to {at.step} passes.",
                related=at.before,
            )
        )
        return None
    left_by = [
        e for e in flow_graph.TROUPES if flow_graph.reaches_by(flow, ref.step, at.step, (e,))
    ]
    if left_by:
        found.append(
            Problem(
                at.path,
                f"{where}: {ref.step}'s {' and '.join(left_by)} exit reaches {at.step}, after "
                f"which {ref.step} has no outputs",
                f"Route {ref.step}'s {' and '.join(left_by)} elsewhere, or name another step.",
                related=at.before,
            )
        )
        return None
    source = steps[ref.step]
    tools_of, actors_of = readers
    if "tool" in source:
        tool = str(source["tool"])
        outputs = tools_of(tool) or {}
        related: tuple[tuple[str, ...], ...] = ()
        fix = f"Name one of {tool}'s outputs."
    else:
        tool = str(source["performer"])
        read = actors_of(tool)
        if read is None:
            # An actor config doesn't have, or whose outputs don't read: its own check says so.
            return None
        outputs = read
        related = ((ACTORS, tool, "outputs"),)
        fix = (
            f"Name one of {tool}'s outputs, or declare {ref.output}: troupe config set "
            f"{shown((ACTORS, tool, 'outputs', ref.output, 'type'))}=<type>"
        )
    if ref.output not in outputs:
        found.append(
            Problem(
                at.path,
                f"{where}: {tool} has no output {ref.output} (its outputs: "
                f"{', '.join(outputs) or 'none'})",
                fix,
                related=related,
            )
        )
        return None
    if not outputs[ref.output]:
        found.append(
            Problem(
                at.path,
                f"{where}: {tool}'s {ref.output} is JSON of a shape, not a typed value, and a "
                "reference takes a typed value",
                f"Name another of {tool}'s outputs, or write the value in place.",
            )
        )
        return None
    return outputs[ref.output]


def _kind(declaration: values.Declaration) -> str:
    """A type in words: ``a duration``, ``a yes-no``."""
    name = declaration.TYPE
    article = "an" if name[0] in "aeiou" else "a"
    return f"{article} {name}"


def _kinds(types: Types) -> str:
    """Types in words: ``a duration``, ``a time or a datetime``."""
    return " or ".join(_kind(declaration) for declaration in types)


def fit_any(sources: Types, targets: Types) -> str | None:
    """Why a value of any of ``sources``' types can't fill an input taking any of ``targets``',
    or None when each source type fits one target (design D3; wait-until design D1)."""
    for source in sources:
        same = [target for target in targets if target.TYPE == source.TYPE]
        if not same:
            return f"gives {_kind(source)}, and it takes {_kinds(targets)}"
        reasons = [fit_problem(source, target) for target in same]
        if all(reason is not None for reason in reasons):
            return reasons[0]
    return None


def fit_problem(source: values.Declaration, target: values.Declaration) -> str | None:
    """Why a value of ``source``'s type can't fill an input of ``target``'s, or None when it
    fits (design D3): the same type, and for a choice, every label the source can give is one the
    target takes, several only into several, and free text only where it's allowed. Bounds are
    checked on the value itself, when it's known."""
    if source.TYPE != target.TYPE:
        return f"gives {_kind(source)}, and it takes {_kind(target)}"
    if isinstance(source, values.Choice) and isinstance(target, values.Choice):
        missing = [label for label in source.labels if label not in target.labels]
        if missing:
            return (
                f"can give {', '.join(missing)}, which it doesn't take (it takes "
                f"{', '.join(target.labels)})"
            )
        if source.several and not target.several:
            return "can give several labels, and it takes one"
        if source.other == "allowed" and target.other != "allowed":
            return "can give other text, and it takes only its labels"
    return None


def _checked(
    key: str,
    ref: Reference,
    types: Types,
    value: values.Value,
    recording: Callable[[], values.Recording],
) -> Refusal | None:
    """Why the tool input ``key``, taking any of ``types``, refuses ``value``, or None: it's
    checked against the declaration of its own type (config checked the type fits)."""
    kind = value.to_data()["type"]
    declaration = next((each for each in types if kind == each.TYPE), None)
    if declaration is None:
        return Refusal(key, ref, f"is a {kind}", _kinds(types))
    try:
        values.check(declaration, value, field=f"with.{key}", recording=recording())
    except values.Refused as refused:
        return Refusal(key, ref, refused.problem, refused.valid)
    return None


@dataclass(frozen=True)
class Refusal:
    """A reference whose value, once resolved, the tool input it fills refuses: by its bounds,
    since its type was checked when the flow was set (design D6); or one naming an actor's
    optional output its run didn't set, so there's no value (agent-step-tools design D11)."""

    input: str
    reference: Reference
    problem: str
    valid: str
    unset: bool = False
    """It names an output the step's run didn't set: ``problem`` says so."""

    def reference_data(self) -> dict[str, str]:
        """The reference as the flow writes it."""
        if isinstance(self.reference, InputRef):
            return {"input": self.reference.input}
        return {"step": self.reference.step, "output": self.reference.output}


def resolve(
    tool: str,
    refs: Mapping[str, Reference],
    inputs: Mapping[str, values.Value],
    outputs: Mapping[str, Mapping[str, Any]],
    recording: Callable[[], values.Recording],
    setters: Mapping[str, str] | None = None,
) -> tuple[dict[str, values.Value], Refusal | None]:
    """Each of a tool step's references as a typed value: an ``{input}`` from the performance's
    recorded ``inputs``, a ``{step}`` from ``outputs``, each earlier step's outputs as its run's
    end recorded them, by the step's id (design D6). Each value is checked against the tool
    input's declaration; the first it refuses is returned with the values, so its run's start can
    still record what they resolved to. ``recording`` is asked for only when there's a value to
    check. ``setters`` names the actor of each earlier actor step, by id: an output its run
    didn't set (an optional one) is a refusal naming that actor (agent-step-tools design D11).
    Any other reference with nothing recorded to resolve it is a fault: config checked it."""
    from troupe.core import tools

    declared = tools.declaration(tool).inputs
    resolved: dict[str, values.Value] = {}
    refusal: Refusal | None = None
    for key, ref in refs.items():
        if isinstance(ref, InputRef):
            if ref.input not in inputs:
                raise ValueError(f"{ref.shown()}: the performance recorded no such input")
            value = inputs[ref.input]
        else:
            recorded = (outputs.get(ref.step) or {}).get(ref.output)
            actor = (setters or {}).get(ref.step)
            if recorded is None and actor is not None and ref.step in outputs:
                if refusal is None:
                    refusal = Refusal(
                        key,
                        ref,
                        f"isn't set: {actor} didn't set {ref.output}",
                        _kinds(declared[key].value),
                        unset=True,
                    )
                continue
            if recorded is None:
                raise ValueError(f"{ref.shown()}: no earlier step recorded that output")
            value = values.read_value(recorded, field=f"{ref.step}.{ref.output}")
        resolved[key] = value
        if refusal is not None:
            continue
        refusal = _checked(key, ref, declared[key].value, value, recording)
    return resolved, refusal
