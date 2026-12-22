"""A flow's tool steps, checked when the flow is set or swept (spec: tools, "A step names an actor
or a tool", "A tool step's inputs are checked when the flow is set or swept"; pause-and-resume
design D3). Split from ``kinds``, whose flow check calls it, to keep each small enough to review
in one read."""

import re
import zoneinfo
from collections.abc import Mapping, Sequence
from typing import Any

from troupe.core import tools
from troupe.core.config.kinds import TOOLS, Problem, Typed
from troupe.core.config_paths import shown

TOOL_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""A tool's name, as the flow schema's pattern has it: only a name of this shape is repeated in a
refusal, as it may then be one (spec: config-commands, "A refused config value is repeated
nowhere")."""


PERFORMER = "performer"
STEPS = "steps"


def steps_of(flow: Mapping[str, Any]) -> Mapping[str, Mapping[str, Any]]:
    """A flow's steps, by id, once its shape has been checked: each step a group of values."""
    steps = flow.get(STEPS)
    if not isinstance(steps, Mapping):
        return {}
    return {sid: step for sid, step in steps.items() if isinstance(step, Mapping)}


def step_shape_problems(base: tuple[str, ...], steps: object, typed: Typed = None) -> list[Problem]:
    """The rules a flow's steps break before the schema's alternatives would (spec: flows, "The
    list form and a step's approvers, id and actor are refused"; tools, "A step names an actor or
    a tool"; flow-steps-map design D2, D10): today's list form, with the map that replaces it; a
    step id that isn't a name; a step's ``actor``, ``id`` or ``approvers``; a step naming both a
    performer and a tool, or neither; a tool step with what only an actor step takes; an actor
    step's ``runs.timeout``; and its mid-step tools and run limits. Each is at the step's path."""
    at = (*base, STEPS)
    if isinstance(steps, list):
        return [_list_form(at, steps)]
    if not isinstance(steps, Mapping):
        return []
    from troupe.core.config.names import RESERVED_NAMES, reserved_problem

    found: list[Problem] = []
    for sid, step in steps.items():
        if not TOOL_NAME.match(sid):
            found.append(
                Problem(
                    at,
                    "a step's id isn't a name: lowercase letters, digits and -, starting with a "
                    "letter, at most 64",
                    f"Rename the step under {shown(at)} to an id that fits.",
                )
            )
            continue
        if sid in RESERVED_NAMES:
            found.append(reserved_problem("step", (*at, sid), typed))
            continue
        if isinstance(step, Mapping):
            found += _step_problems((*at, sid), sid, step, sorted(steps))
    return found


def _step_problems(
    at: tuple[str, ...], sid: str, step: Mapping[str, Any], ids: Sequence[str]
) -> list[Problem]:
    """One step's shape problems, ``at`` its path; ``ids`` the flow's steps."""
    found: list[Problem] = []
    performer = step.get(PERFORMER, step.get("actor"))
    actor = performer if isinstance(performer, str) and TOOL_NAME.match(performer) else "<actor>"
    approvers = (
        (
            "a tool step changes no files, so it reaches no gate",
            f"Unset {shown((*at, 'approvers'))}.",
        )
        if "tool" in step and PERFORMER not in step and "actor" not in step
        else (
            "a step's gate tries its actor's approvers, else troupe then director",
            f"Unset {shown((*at, 'approvers'))}, and set the approvers on its actor: troupe "
            f"config set {shown(('actors', actor, 'approvers'))} ...",
        )
    )
    refused = {
        "actor": (
            "a step names its actor as its performer",
            f"Set {shown((*at, PERFORMER))} to the actor, and unset {shown((*at, 'actor'))}.",
        ),
        "id": (
            "a step's id is its key in the flow's steps, so it has no id field",
            f"Unset {shown((*at, 'id'))}: the step is named {sid}.",
        ),
        "approvers": approvers,
    }
    for key, (rule, fix) in refused.items():
        if key in step:
            found.append(Problem((*at, key), f"step {sid}'s {key}: {rule}", fix))
    found += _next_problems(at, sid, step, ids)
    if PERFORMER in step and "tool" in step:
        found.append(
            Problem(
                at,
                f"step {sid} names both a performer and a tool: a step names exactly one of "
                "performer or tool",
                "Keep one of them, and make the other its own step.",
            )
        )
    elif PERFORMER not in step and "tool" not in step and "actor" not in step:
        found.append(
            Problem(
                at,
                f"step {sid} names neither a performer nor a tool: a step names exactly one of "
                "performer or tool",
                f"Give step {sid} a performer, or a tool with its inputs in with.",
            )
        )
    elif "tool" in step:
        why = {
            "direction": "a tool step is told nothing: its inputs go in with",
            "tools": "a tool step takes no tools: an actor step's tools are what its agent can "
            "call mid-step",
            "runs": "a tool step starts no runner, so no run limit applies to it: only an actor "
            "step takes runs",
        }
        for key, rule in why.items():
            if key in step:
                found.append(
                    Problem(
                        (*at, key),
                        f"{step_label(sid, step['tool'])} is a tool step with {key}: {rule}",
                        f"Unset {shown((*at, key))}.",
                    )
                )
    else:
        found += _actor_step_problems(at, sid, step)
    return found


_TOOL_EXITS = ("done", "failed", "timeout")
"""The exits a tool step other than ask takes: troupe's own, never named ones."""


def _next_problems(
    at: tuple[str, ...], sid: str, step: Mapping[str, Any], ids: Sequence[str]
) -> list[Problem]:
    """A step's ``next`` that the schema's alternatives would refuse less clearly (step-exits
    design D1): a list, an empty map, an exit routed to nothing, an exit name that isn't a name,
    a named exit on a tool step other than ask, ``failed`` or ``timeout`` routed to ``land``
    (#897 Q9), and an ask's or wait-for's ``onTimeout``, whose
    deadline takes the step's ``timeout`` exit (D9)."""
    from troupe.core.config.flow_graph import ENDS
    from troupe.core.config.names import LAND

    found: list[Problem] = []
    routes = f"one of its flow's steps ({', '.join(ids)}) or a built-in end ({', '.join(ENDS)})"
    given = step.get("next")
    here = (*at, "next")
    if isinstance(given, list):
        found.append(
            Problem(
                here,
                f"step {sid}'s next is a list: an exit names one step or end, never a list",
                f"Set {shown(here)} to {routes}, or to a map from each exit to one.",
            )
        )
    elif isinstance(given, Mapping):
        if not given:
            found.append(
                Problem(
                    here,
                    f"step {sid}'s next is an empty map: it names no exit",
                    f"Unset {shown(here)} to land the work after it, or name its exits.",
                )
            )
        tool = step.get("tool")
        for exit_, route in given.items():
            where = (*here, str(exit_))
            if not isinstance(exit_, str) or not TOOL_NAME.match(exit_):
                found.append(
                    Problem(
                        here,
                        f"step {sid} has an exit whose name isn't a name: lowercase letters, "
                        "digits and -, starting with a letter, at most 64",
                        f"Rename the exit under {shown(here)} to a name that fits.",
                    )
                )
                continue
            if not isinstance(route, str) or not route:
                found.append(
                    Problem(
                        where,
                        f"step {sid}'s exit {exit_} is routed to nothing: an exit names one step "
                        "or end",
                        f"Set {shown(where)} to {routes}, or unset it.",
                    )
                )
            if exit_ in ("failed", "timeout") and route == LAND:
                # Nothing approved a failed or timed-out step's work, so it lands nothing (#897 Q9).
                found.append(
                    Problem(
                        where,
                        f"{step_label(sid, tool)}'s exit {exit_} names land: a failed or "
                        "timed-out step lands nothing, as no gate approved it",
                        f"troupe config set {shown(where)} <step, discard or stop>",
                    )
                )
            if isinstance(tool, str) and tool != "ask" and exit_ not in _TOOL_EXITS:
                found.append(
                    Problem(
                        where,
                        f"{step_label(sid, tool)} has the exit {exit_}: a {tool} takes only done, "
                        "failed and timeout",
                        f"Unset {shown(where)}, or route done, failed or timeout instead.",
                    )
                )
    if step.get("tool") in ("ask", "wait-for") and "onTimeout" in step:
        found.append(
            Problem(
                (*at, "onTimeout"),
                f"{step_label(sid, step['tool'])}'s onTimeout: a step's deadline takes its "
                "timeout exit, which next can route",
                f"Unset {shown((*at, 'onTimeout'))}, and route the exit: troupe config set "
                f"{shown((*here, 'timeout'))} <step or end>",
            )
        )
    return found


def _actor_step_problems(at: tuple[str, ...], sid: str, step: Mapping[str, Any]) -> list[Problem]:
    """An actor step's mid-step tools, its ``timeout`` and its run limits, checked as an actor's
    are (run-limits design D1; flow-steps-map design D2)."""
    from troupe.core.config.run_limit_checks import runs_problems
    from troupe.core.runners import limit_settings

    found: list[Problem] = []
    if isinstance(step.get(TOOLS), list):
        can = ", ".join(tools.mid_step())
        found.extend(
            Problem(
                (*at, TOOLS),
                f"step {sid}'s tools: {rule}",
                f"Give step {sid}'s tools only tools from {can}, each once.",
            )
            for rule in tools.mid_step_problems(step[TOOLS])
        )
    if "timeout" in step:
        setting = limit_settings.BY_NAME["timeout"]
        try:
            limit_settings.parse(setting, step["timeout"])
        except limit_settings.Malformed as malformed:
            found.append(
                Problem(
                    (*at, "timeout"),
                    f"step {sid}'s timeout {malformed.problem}: it takes {malformed.valid}",
                    f"Set {shown((*at, 'timeout'))} to {malformed.valid}, or unset it for its "
                    "actor's.",
                )
            )
    runs = step.get("runs")
    if isinstance(runs, Mapping):
        if "timeout" in runs:
            # The value is repeated only when it's a duration, so nothing else typed is shown
            # (spec: config-commands, "A refused config value is repeated nowhere").
            setting = limit_settings.BY_NAME["timeout"]
            try:
                limit_settings.parse(setting, runs["timeout"])
                given = str(runs["timeout"])
            except limit_settings.Malformed:
                given = "<duration>"
            found.append(
                Problem(
                    (*at, "runs", "timeout"),
                    f"step {sid}'s runs.timeout: a step's run timeout is its timeout",
                    f"troupe config set {shown((*at, 'timeout'))} {given}, and unset "
                    f"{shown((*at, 'runs', 'timeout'))}",
                )
            )
        rest = {key: value for key, value in runs.items() if key != "timeout"}
        found += runs_problems((*at, "runs"), rest)[0]
    return found


def _list_form(at: tuple[str, ...], steps: list[object]) -> Problem:
    """Today's list of steps, refused with the map that replaces it: each step under its ``id``,
    else its actor's or tool's name, numbered on a clash, the first as ``start``, each going on to
    the next. Only names are repeated; every other field is said to carry over as it was (spec:
    config-commands, "A refused config value is repeated nowhere")."""
    import json

    ids = list_ids(steps)
    mapped: dict[str, dict[str, str]] = {}
    for index, (sid, step) in enumerate(zip(ids, steps, strict=True)):
        shaped: dict[str, str] = {}
        if isinstance(step, Mapping):
            actor, tool = step.get("actor"), step.get("tool")
            if isinstance(actor, str) and TOOL_NAME.match(actor):
                shaped[PERFORMER] = actor
            elif isinstance(tool, str) and TOOL_NAME.match(tool):
                shaped["tool"] = tool
        if index + 1 < len(ids):
            shaped["next"] = ids[index + 1]
        mapped[sid] = shaped
    written = {"start": ids[0], STEPS: mapped} if len(ids) > 1 else {STEPS: mapped}
    return Problem(
        at,
        "steps is a map of steps by id, each going on to the one its next names, not a list",
        f"Write the steps as a map, with each step's other fields (direction, with, tools, runs) "
        f"as they were, its approvers on its actor, and runs.timeout as its timeout: "
        f"{json.dumps(written)}",
    )


def list_ids(steps: Sequence[object]) -> list[str]:
    """The id each step of a list would have as a map: its ``id``, else its actor's or tool's
    name, else ``step``, with ``-2``, ``-3`` and on for a name already taken."""
    taken: set[str] = set()
    ids: list[str] = []
    for step in steps:
        named = "step"
        if isinstance(step, Mapping):
            for key in ("id", "actor", "tool"):
                value = step.get(key)
                if isinstance(value, str) and TOOL_NAME.match(value):
                    named = value
                    break
        sid, n = named, 1
        while sid in taken:
            n += 1
            sid = f"{named}-{n}"
        taken.add(sid)
        ids.append(sid)
    return ids


def for_the_schema(flow: Mapping[str, Any]) -> dict[str, Any]:
    """``flow`` with each ask step's ``with`` left out, and each actor step's list of tools and
    ``timeout``, for the schema's check: the question is checked whole by ``tool_step_problems``,
    in the question's own words (questions design D3), the tools by ``step_shape_problems``,
    naming each tool (runner-resume design D3), and the timeout by its setting's form."""
    steps = flow.get(STEPS)
    if not isinstance(steps, Mapping):
        return dict(flow)

    def checked(step: object) -> object:
        if not isinstance(step, Mapping):
            return step
        if step.get("tool") == "ask":
            return {k: v for k, v in step.items() if k != "with"}
        if PERFORMER in step and "tool" not in step:
            return {k: v for k, v in step.items() if k not in (TOOLS, "timeout")}
        return step

    return {**flow, STEPS: {sid: checked(step) for sid, step in steps.items()}}


_LIMIT_FIELDS = ("with.timeout", "with.onTimeout")
_LIMIT_HINT = (
    " (a question's time limit is set on the step itself, beside tool: timeout, and its deadline"
    " takes the step's timeout exit)"
)
"""A time limit written inside the question: the question doesn't take it, as an agent's call
can't set it, and the refusal says where it goes (question-timeouts design D1)."""


def limit_problems(at: tuple[str, ...], sid: str, step: Mapping[str, Any]) -> list[Problem]:
    """An ask or wait-for step's ``timeout`` that isn't a duration longer than zero or ``never``
    (spec: question-limits, "A question's time limit is set only in config"). Named by the step
    and what's valid, never repeated. A step's ``onTimeout`` is refused with its shape (step-exits
    design D9)."""
    from troupe.core.questions import limits

    tool = step.get("tool")
    found: list[Problem] = []
    if "timeout" not in step:
        return found
    try:
        limits.seconds(step["timeout"], never=True)
    except limits.Malformed as malformed:
        otherwise = "the theatre's limit" if tool == "ask" else "no limit"
        found.append(
            Problem(
                (*at, "timeout"),
                f"{step_label(sid, tool)}'s timeout {malformed.problem}: it takes "
                f"{malformed.valid}",
                f"Set {shown((*at, 'timeout'))} to {malformed.valid}, or unset it for {otherwise}.",
            )
        )
    return found


def _listed(names: Sequence[str]) -> str:
    """Names as a refusal lists them: ``keep``, ``keep and drop``, ``a, b and c``."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def choice_problems(at: tuple[str, ...], sid: str, step: Mapping[str, Any]) -> list[Problem]:
    """An ask step whose exits aren't its answer's choices (spec: questions, "An ask step's
    choices are its exits"; step-exits design D5). An ask step that names exits other than
    ``done``, ``failed`` and ``timeout`` takes a choice of one option with no ``other``, whose
    labels are exactly its exits, or a yes-no, whose exits are ``yes`` and ``no``. Its exits are
    checked as a set: their order is how ``next`` is written, which needn't be the options'."""
    from troupe.core.config.flow_graph import DONE, choosable

    exits = choosable(step)
    if exits == [DONE]:
        return []
    given = step.get("with")
    answer = given.get("answer") if isinstance(given, Mapping) else None
    if not isinstance(answer, Mapping):
        return []  # the question's own checker refuses a missing or malformed answer
    kind = answer.get("type")
    where = (*at, "next")
    label = step_label(sid, step.get("tool"))
    said = f"{label}'s exits are {_listed(exits)}"
    if kind == "yes-no":
        options = ["yes", "no"]
    elif kind == "choice" and not answer.get("several") and "other" not in answer:
        listed = answer.get("options")
        options = [
            str(option["label"])
            for option in (listed if isinstance(listed, list) else [])
            if isinstance(option, Mapping) and "label" in option
        ]
    else:
        has = (
            "a choice of several"
            if kind == "choice" and answer.get("several")
            else "a choice that allows other"
            if kind == "choice"
            else f"{kind}"
            if isinstance(kind, str) and TOOL_NAME.match(kind)
            else "of no type it can choose by"
        )
        return [
            Problem(
                where,
                f"{said}, but its answer is {has}: an ask step's exits need a choice of one "
                "option or a yes-no answer, whose choice is the exit it takes",
                f"Set {shown((*at, 'with', 'answer'))} to a choice of one option for each exit, "
                f"or a yes-no with the exits yes and no, or set {shown(where)} to one step or end.",
            )
        ]
    if set(options) == set(exits) and len(options) == len(exits):
        return []
    return [
        Problem(
            where,
            f"{said}, but its options are {_listed(options)}: an ask step's exits are exactly its "
            "answer's options",
            f"Set {shown(where)}'s exits to {_listed(options)}, or the options to "
            f"{_listed(exits)}.",
        )
    ]


def step_label(sid: str, tool: object) -> str:
    """How a problem names a tool step: ``step pause (wait)``, or ``step wait`` when its id is its
    tool's name; the tool is left out when it isn't shaped as a name (flow-steps-map design D5)."""
    named = isinstance(tool, str) and TOOL_NAME.match(tool) is not None and tool != sid
    return f"step {sid} ({tool})" if named else f"step {sid}"


def _role(given: Mapping[str, Any]) -> tuple[tuple[str, ...], ...]:
    """The role an ask step's ``to`` names, as a path a merge can meet; none for a ``to`` that isn't
    shaped as a role's name."""
    from troupe.core.config.kinds import ROLES

    to = given.get("to")
    return ((ROLES, to),) if isinstance(to, str) and TOOL_NAME.match(to) else ()


def tool_step_problems(
    at: tuple[str, ...], sid: str, step: Mapping[str, Any], roles: Sequence[str]
) -> list[Problem]:
    """Every way a tool step breaks its tool's declaration (spec: tools, "A tool step's inputs are
    checked when the flow is set or swept"). A refused value is named by its field and what's
    valid, never repeated (spec: config-commands, "A refused config value is repeated nowhere").
    ``roles``: the roles config declares, which an ``ask`` step's ``to`` may name; a ``to`` that
    names none relates to the role it names, so a merge removing that role meets it."""
    from troupe.core import tools
    from troupe.core.client.session import utc_now
    from troupe.core.config.references import reference
    from troupe.core.tools import running
    from troupe_plugin_sdk import value_lists, values

    name = str(step["tool"])
    where = step_label(sid, name)
    refused = tools.problem(name)
    if refused is not None:
        return [
            Problem(
                at,
                f"{where}: {refused}",
                f"Name one of the tools this troupe has: {', '.join(tools.available())}.",
            )
        ]
    declared = tools.declaration(name)
    given: Mapping[str, Any] = step.get("with") or {}
    # Only the form is checked here, so any zone does; the run reads its inputs again in the zone
    # of the machine that runs it, or the step's own (wait-until design D3), and a question's
    # recommendation is checked again when it's asked (questions design D5).
    recording = running.recording(name, given, utc_now(), lambda: zoneinfo.ZoneInfo("UTC"))
    whole = tools.checker(name)
    if whole is not None:
        asked = [
            Problem(
                at,
                f"{where}'s {found.field} {found.problem}: it takes {found.valid}"
                f"{_LIMIT_HINT if found.field in _LIMIT_FIELDS else ''}",
                f"Set step {sid}'s {found.field} to {found.valid}.",
                related=_role(given) if found.field == "with.to" else (),
            )
            for found in whole(given, recording, roles)
        ]
        # The exits are judged against a question that holds: a malformed answer is refused once.
        chosen = [] if asked else choice_problems(at, sid, step)
        return limit_problems(at, sid, step) + chosen + asked
    takes = ", ".join(declared.inputs) or "nothing"
    found: list[Problem] = []
    for key in sorted(given):
        if key not in declared.inputs:
            found.append(
                Problem(
                    at,
                    f"{where}'s with.{key}: {name} doesn't take {key} (it takes {takes})",
                    f"Take with.{key} off step {sid}.",
                )
            )
    for key, field in declared.inputs.items():
        if key not in given:
            if field.required:
                found.append(
                    Problem(
                        at,
                        f"{where}'s with.{key} is required: {field.description}",
                        f"Give step {sid} with.{key}.",
                    )
                )
            continue
        if reference(given[key]) is not None:
            continue  # checked by step-references' rules (spec: step-references)
        if field.shape is not None:
            if not tools.shape_fits(field.shape, given[key]):
                found.append(
                    Problem(
                        at,
                        f"{where}'s with.{key} isn't valid: it takes {field.description}",
                        f"Set step {sid}'s with.{key} as {name}'s declaration describes.",
                    )
                )
            continue
        if not field.value:  # the declaration schema makes a field typed or shaped
            raise ValueError(f"{name}'s input {key} is neither typed nor shaped")
        try:
            value_lists.parse_one_of(
                field.value, given[key], field=f"with.{key}", recording=recording
            )
        except values.Refused as refusal:
            found.append(
                Problem(
                    at,
                    f"{where}'s with.{key} {refusal.problem}: it takes {refusal.valid}",
                    f"Set step {sid}'s with.{key} to {refusal.valid}.",
                )
            )
    # A wait-for's time limit is beside tool:, as an ask's is (wait-for design D9).
    limited = limit_problems(at, sid, step) if name == "wait-for" else []
    if found:
        return limited + found
    return limited + [
        Problem(at, f"{where}'s with.{rule.field} {rule.problem}", f"Step {sid}: {rule.fix}")
        for rule in running.problems(name, given)
    ]
