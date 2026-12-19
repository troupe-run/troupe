"""A flow's tool steps, checked when the flow is set or swept (spec: tools, "A step names an actor
or a tool", "A tool step's inputs are checked when the flow is set or swept"; pause-and-resume
design D3). Split from ``kinds``, whose flow check calls it, to keep each small enough to review
in one read."""

import re
import zoneinfo
from collections.abc import Mapping, Sequence
from typing import Any

from troupe.core import tools
from troupe.core.config.kinds import TOOLS, Problem

TOOL_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""A tool's name, as the flow schema's pattern has it: only a name of this shape is repeated in a
refusal, as it may then be one (spec: config-commands, "A refused config value is repeated
nowhere")."""


def step_shape_problems(base: tuple[str, ...], steps: object) -> list[Problem]:
    """Each step that names both an actor and a tool, or neither, or a tool step that gives a
    direction or approvers (spec: tools, "A step names an actor or a tool"): read as rules, before
    the schema's alternatives would."""
    if not isinstance(steps, list):
        return []
    at = (*base, "steps")
    found: list[Problem] = []
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, Mapping):
            continue
        if "actor" in step and "tool" in step:
            found.append(
                Problem(
                    at,
                    f"step {index} names both an actor and a tool: a step names exactly one of "
                    "actor or tool",
                    "Keep one of them, and make the other its own step.",
                )
            )
        elif "actor" not in step and "tool" not in step:
            found.append(
                Problem(
                    at,
                    f"step {index} names neither an actor nor a tool: a step names exactly one of "
                    "actor or tool",
                    "Give the step an actor, or a tool with its inputs in with.",
                )
            )
        elif "tool" in step:
            why = {
                "direction": "a tool step is told nothing: its inputs go in with",
                "approvers": "a tool step changes no files, so it reaches no gate",
                "tools": "a tool step takes no tools: an actor step's tools are what its agent "
                "can call mid-step",
                "runs": "a tool step starts no runner, so no run limit applies to it: only an "
                "actor step takes runs",
            }
            for key, rule in why.items():
                if key in step:
                    found.append(
                        Problem(
                            at,
                            f"step {index}{_named(step['tool'])} is a tool step with {key}: {rule}",
                            f"Take {key} off step {index}.",
                        )
                    )
        elif isinstance(step.get(TOOLS), list):
            where = f"step {index}{_named(step['actor'])}'s tools"
            can = ", ".join(tools.mid_step())
            found.extend(
                Problem(
                    at,
                    f"{where}: {rule}",
                    f"Give step {index}'s tools only tools from {can}, each once.",
                )
                for rule in tools.mid_step_problems(step[TOOLS])
            )
    found.extend(_run_limit_problems(at, steps))
    return found


def _run_limit_problems(at: tuple[str, ...], steps: list[object]) -> list[Problem]:
    """Each actor step's ``runs``, checked as an actor's are, named by the step (run-limits
    design D1)."""
    from troupe.core.config.run_limit_checks import runs_problems

    found: list[Problem] = []
    for index, step in enumerate(steps, start=1):
        if isinstance(step, Mapping) and "actor" in step and "tool" not in step:
            runs = step.get("runs")
            if isinstance(runs, Mapping):
                found += runs_problems(at, runs, step=index)[0]
    return found


def for_the_schema(flow: Mapping[str, Any]) -> dict[str, Any]:
    """``flow`` with each ask step's ``with`` left out, and each actor step's list of tools, for
    the schema's check: the question is checked whole by ``tool_step_problems``, in the question's
    own words (questions design D3), and the tools by ``step_shape_problems``, naming each tool
    (runner-resume design D3)."""
    steps = flow.get("steps")
    if not isinstance(steps, list):
        return dict(flow)

    def checked(step: object) -> object:
        if not isinstance(step, Mapping):
            return step
        if step.get("tool") == "ask":
            return {k: v for k, v in step.items() if k != "with"}
        if step.get("tool") == "wait-for" and step.get("onTimeout") == "recommendation":
            return {k: v for k, v in step.items() if k != "onTimeout"}
        if "actor" in step and "tool" not in step and isinstance(step.get(TOOLS), list):
            return {k: v for k, v in step.items() if k != TOOLS}
        return step

    return {**flow, "steps": [checked(step) for step in steps]}


_LIMIT_FIELDS = ("with.timeout", "with.onTimeout")
_LIMIT_HINT = (
    " (a question's time limit is set on the step itself, beside tool: timeout and onTimeout)"
)
"""A time limit written inside the question: the question doesn't take it, as an agent's call
can't set it, and the refusal says where it goes (question-timeouts design D1)."""


def limit_problems(at: tuple[str, ...], index: int, step: Mapping[str, Any]) -> list[Problem]:
    """An ask or wait-for step's ``timeout`` that isn't a duration longer than zero or ``never``
    (spec: question-limits, "A question's time limit is set only in config"), and a wait-for's
    ``onTimeout: recommendation``, which it has none to take (wait-for design D9). ``onTimeout``'s
    enum is otherwise the schema's. Named by the step and what's valid, never repeated."""
    from troupe.core.questions import limits

    tool = step.get("tool")
    found: list[Problem] = []
    if tool == "wait-for" and step.get("onTimeout") == "recommendation":
        found.append(
            Problem(
                at,
                f"step {index} (wait-for)'s onTimeout is recommendation: a wait-for has no "
                "recommendation to take; onTimeout takes only fail",
                f"Set step {index}'s onTimeout to fail, or take it off.",
            )
        )
    if "timeout" not in step:
        return found
    try:
        limits.seconds(step["timeout"], never=True)
    except limits.Malformed as malformed:
        otherwise = "the theatre's limit" if tool == "ask" else "no limit"
        found.append(
            Problem(
                at,
                f"step {index} ({tool})'s timeout {malformed.problem}: it takes {malformed.valid}",
                f"Set step {index}'s timeout to {malformed.valid}, or take it off for {otherwise}.",
            )
        )
    return found


def _named(tool: object) -> str:
    """`` (wait)`` for a tool named as names are; nothing for a value that isn't one."""
    return f" ({tool})" if isinstance(tool, str) and TOOL_NAME.match(tool) else ""


def _role(given: Mapping[str, Any]) -> tuple[tuple[str, ...], ...]:
    """The role an ask step's ``to`` names, as a path a merge can meet; none for a ``to`` that isn't
    shaped as a role's name."""
    from troupe.core.config.kinds import ROLES

    to = given.get("to")
    return ((ROLES, to),) if isinstance(to, str) and TOOL_NAME.match(to) else ()


def tool_step_problems(
    at: tuple[str, ...], index: int, step: Mapping[str, Any], roles: Sequence[str]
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
    where = f"step {index} ({name})"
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
        return limit_problems(at, index, step) + [
            Problem(
                at,
                f"{where}'s {found.field} {found.problem}: it takes {found.valid}"
                f"{_LIMIT_HINT if found.field in _LIMIT_FIELDS else ''}",
                f"Set step {index}'s {found.field} to {found.valid}.",
                related=_role(given) if found.field == "with.to" else (),
            )
            for found in whole(given, recording, roles)
        ]
    takes = ", ".join(declared.inputs) or "nothing"
    found: list[Problem] = []
    for key in sorted(given):
        if key not in declared.inputs:
            found.append(
                Problem(
                    at,
                    f"{where}'s with.{key}: {name} doesn't take {key} (it takes {takes})",
                    f"Take with.{key} off step {index}.",
                )
            )
    for key, field in declared.inputs.items():
        if key not in given:
            if field.required:
                found.append(
                    Problem(
                        at,
                        f"{where}'s with.{key} is required: {field.description}",
                        f"Give step {index} with.{key}.",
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
                        f"Set step {index}'s with.{key} as {name}'s declaration describes.",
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
                    f"Set step {index}'s with.{key} to {refusal.valid}.",
                )
            )
    # A wait-for's time limit is beside tool:, as an ask's is (wait-for design D9).
    limited = limit_problems(at, index, step) if name == "wait-for" else []
    if found:
        return limited + found
    return limited + [
        Problem(at, f"{where}'s with.{rule.field} {rule.problem}", f"Step {index}: {rule.fix}")
        for rule in running.problems(name, given)
    ]
