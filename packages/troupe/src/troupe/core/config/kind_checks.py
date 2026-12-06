"""The rules a flow and the theatre's settings must keep, checked with the rest of config by
``kinds.problems`` (spec: flows, "A flow's steps must be performable"; spec: config, "The theatre
holds theatre-wide settings"). Split from ``kinds`` to keep each file readable in one go.
"""

from collections.abc import Mapping
from typing import Any

from troupe.core import schemas
from troupe.core.config.kinds import (
    ACTOR_NAME,
    ACTORS,
    FLOW_SCHEMA,
    FLOWS,
    THEATRE,
    THEATRE_SCHEMA,
    WRITTEN_BY_TROUPE,
    Problem,
    Typed,
    _bad_name,
    _in_value,
    _schema_problems,
)
from troupe.core.config_paths import shown


def flow_problems(
    name: str, flow: object, actors: Mapping[str, Any], typed: Typed = None
) -> list[Problem]:
    """Every way the flow ``name`` breaks a rule (spec: flows, "A flow's steps must be
    performable", "Flows and actors share one namespace"). Each rule that spans an actor names it
    in ``related``, so a merge that breaks one on either side is a conflict."""
    base = (FLOWS, name)
    if not ACTOR_NAME.match(name) and _in_value(base, typed):
        return [_bad_name("flow", base)]
    if not ACTOR_NAME.match(name):
        return [
            Problem(
                base,
                f"{name!r} isn't a flow name: lowercase letters, digits and -, starting with a "
                "letter, at most 64",
                f"Unset {shown(base)}, and use a name that fits.",
            )
        ]
    if not isinstance(flow, Mapping):
        return [Problem(base, "a flow is a group of values, not a value", "Unset it.")]
    found: list[Problem] = []
    if name in actors:
        found.append(
            Problem(
                base,
                f"an actor is named {name!r} too: flows and actors share one namespace, so "
                "troupe perform can tell which to run",
                f"Rename one of them: troupe config mv {shown(base)} {shown((FLOWS, '<name>'))}",
                related=((ACTORS, name),),
            )
        )
    for key in WRITTEN_BY_TROUPE:
        if key in flow:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    fields = {k: v for k, v in flow.items() if k not in WRITTEN_BY_TROUPE}
    from troupe.core.config import references
    from troupe.core.config.tool_steps import (
        step_shape_problems,
        tool_step_problems,
        without_questions,
    )

    shape = step_shape_problems(base, fields.get("steps")) + references.shape_problems(base, fields)
    if shape:
        return sorted(found + shape, key=lambda problem: problem.path)
    # An ask step's question is checked whole by the question's own checker, which names each
    # field and what's valid; the schema would say the same as an alternative's failure
    # (questions design D3).
    schema = _schema_problems(
        base, without_questions(fields), schemas.validator(FLOW_SCHEMA), against="flow", typed=typed
    )
    if schema:
        return sorted(found + schema, key=lambda problem: problem.path)
    at = (*base, "steps")
    for index, step in enumerate(fields["steps"], start=1):
        if "tool" in step:
            found += tool_step_problems(at, index, step)
            continue
        actor = step["actor"]
        where = f"step {index} ({actor})"
        if actor not in actors:
            found.append(
                Problem(
                    at,
                    f"{where} names an actor config doesn't have",
                    f"Set the actor first, or name one that exists: troupe config get {ACTORS}",
                    related=((ACTORS, actor),),
                )
            )
            continue
        defined = actors[actor] if isinstance(actors[actor], Mapping) else {}
        if defined.get("workspace") == "theatre":
            found.append(
                Problem(
                    at,
                    f"{where} names an actor that works in the theatre: a flow's steps build on "
                    "each other in worktrees, and your files change only at its end",
                    f"Set {shown((ACTORS, actor, 'workspace'))}=worktree, or name another actor.",
                    related=((ACTORS, actor, "workspace"),),
                )
            )
        if "approvers" in step:
            from troupe.core import gates

            for rule in gates.approvers_problems(step["approvers"], workspace=None):
                found.append(Problem(at, f"{where}'s approvers: {rule.rule}", rule.fix))
    found += references.reference_problems(base, fields)
    return sorted(found, key=lambda problem: problem.path)


def theatre_problems(theatre: Mapping[str, Any], typed: Typed = None) -> list[Problem]:
    """Every way the theatre's settings break its schema (spec: config, "The theatre holds
    theatre-wide settings"). A role a question can't be for is named by its path and what's valid,
    never repeated."""
    base = (THEATRE,)
    found: list[Problem] = []
    for key in WRITTEN_BY_TROUPE:
        if key in theatre:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    fields = {k: v for k, v in theatre.items() if k not in WRITTEN_BY_TROUPE}
    questions = fields.get("questions")
    if isinstance(questions, Mapping) and "to" in questions:
        from troupe.core.questions import ROLES

        if questions["to"] not in ROLES:
            path = (*base, "questions", "to")
            roles = ", ".join(ROLES)
            found.append(
                Problem(
                    path,
                    f"it isn't a role a question can be for: only {roles} can be asked in this "
                    "troupe",
                    f"Set {shown(path)}={ROLES[0]}, or unset it.",
                )
            )
            fields = {**fields, "questions": {k: v for k, v in questions.items() if k != "to"}}
    found += _schema_problems(
        base, fields, schemas.validator(THEATRE_SCHEMA), against="theatre", typed=typed
    )
    return found
