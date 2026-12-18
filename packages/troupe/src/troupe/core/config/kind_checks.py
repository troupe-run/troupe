"""The rules a flow, a source and the theatre's settings must keep, checked with the rest of config
by ``kinds.problems`` (spec: flows, "A flow's steps must be performable"; spec: sources; spec:
config, "The theatre holds theatre-wide settings"). Split from ``kinds`` to keep each file readable
in one go.
"""

from collections.abc import Mapping
from typing import Any

from troupe.core import interim, schemas
from troupe.core.config.kinds import (
    ACTOR_NAME,
    ACTORS,
    FLOW_SCHEMA,
    FLOWS,
    QUESTIONS,
    RUNS,
    SOURCE_SCHEMA,
    SOURCES,
    THEATRE,
    THEATRE_SCHEMA,
    WAIT_FOR,
    WRITTEN_BY_TROUPE,
    Problem,
    Typed,
    _bad_name,
    _in_value,
    _schema_problems,
)
from troupe.core.config_paths import shown


def flow_problems(
    name: str,
    flow: object,
    actors: Mapping[str, Any],
    typed: Typed = None,
    theatre: Mapping[str, Any] | None = None,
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
        for_the_schema,
        step_shape_problems,
        tool_step_problems,
    )

    shape = step_shape_problems(base, fields.get("steps")) + references.shape_problems(base, fields)
    if shape:
        return sorted(found + shape, key=lambda problem: problem.path)
    # An ask step's question is checked whole by the question's own checker, which names each
    # field and what's valid; the schema would say the same as an alternative's failure
    # (questions design D3).
    schema = _schema_problems(
        base, for_the_schema(fields), schemas.validator(FLOW_SCHEMA), against="flow", typed=typed
    )
    if schema:
        return sorted(found + schema, key=lambda problem: problem.path)
    at = (*base, "steps")
    for index, step in enumerate(fields["steps"], start=1):
        if "tool" in step:
            found += tool_step_problems(at, index, step)
            found += _recommendation_problems(at, index, step, theatre or {})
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
    found += references.reference_problems(
        base, fields, actor_outputs=references.actor_outputs(actors)
    )
    return sorted(found, key=lambda problem: problem.path)


def _recommendation_problems(
    at: tuple[str, ...], index: int, step: Mapping[str, Any], theatre: Mapping[str, Any]
) -> list[Problem]:
    """An ask step with no recommendation whose limit, resolved through the layers, takes the
    recommendation (spec: question-limits, "A limit that takes a recommendation needs one";
    question-timeouts design D3). It names the settings that made the limit, and in ``related``
    the theatre's that took part, so a change to either side is refused, and a merge of the two
    is a conflict. A malformed setting is refused by its own check, and isn't judged here."""
    from troupe.core.questions import limits

    if step.get("tool") != "ask":
        return []
    given = step.get("with")
    if not isinstance(given, Mapping) or "recommendation" in given:
        return []
    questions = theatre.get("questions")
    step_layer, theatre_layer = limits.Layer.of(step), limits.Layer.of(questions)
    try:
        resolved = limits.resolve(step_layer, theatre_layer)
    except limits.Malformed:
        return []
    if resolved is None or resolved.on_timeout != "recommendation":
        return []
    theatre_path = (THEATRE, "questions")
    made: list[str] = []
    related: list[tuple[str, ...]] = []
    for setting, source in (
        ("timeout", resolved.timeout_source),
        ("onTimeout", resolved.on_timeout_source),
    ):
        if source == "theatre":
            path = (*theatre_path, setting)
            made.append(shown(path))
            related.append(path)
        else:
            made.append(f"the step's {setting}")
    return [
        Problem(
            at,
            f"step {index} (ask) has a time limit that takes the recommendation (from "
            f"{' and '.join(made)}), but its question has no recommendation to take",
            f"Give step {index} a recommendation in with, set its onTimeout to fail, or its "
            "timeout to never.",
            related=tuple(related),
        )
    ]


def question_settings_problems(
    path: tuple[str, ...], questions: Mapping[str, Any], *, never: bool
) -> tuple[list[Problem], dict[str, Any]]:
    """A ``questions`` group's ``to`` and ``timeout`` problems, named by their paths and what's
    valid, never repeated, and the group without them, for the schema to check the rest: the
    theatre's, or an actor's, whose ``timeout`` may be ``never`` (``never``; mid-step-ask design
    D6)."""
    from troupe.core.questions import ROLES

    found: list[Problem] = []
    rest = dict(questions)
    if "to" in rest and rest["to"] not in ROLES:
        here = (*path, "to")
        found.append(
            Problem(
                here,
                f"it isn't a role a question can be for: only {', '.join(ROLES)} can be asked in "
                "this troupe",
                f"Set {shown(here)}={ROLES[0]}, or unset it.",
            )
        )
        del rest["to"]
    said, rest = limit_settings_problems(path, rest, never=never)
    return found + said, rest


def limit_settings_problems(
    path: tuple[str, ...], group: Mapping[str, Any], *, never: bool
) -> tuple[list[Problem], dict[str, Any]]:
    """A time-limit group's ``timeout`` problem, named by its path and what's valid, never
    repeated, and the group without it, for the schema to check the rest: a ``questions`` group,
    or a ``waitFor`` one (wait-for design D9), the theatre's or an actor's, whose ``timeout`` may
    be ``never`` (``never``; mid-step-ask design D6)."""
    from troupe.core.questions import limits

    found: list[Problem] = []
    rest = dict(group)
    if isinstance(rest.get("timeout"), str):
        try:
            limits.seconds(rest["timeout"], never=never)
        except limits.Malformed as malformed:
            here = (*path, "timeout")
            found.append(
                Problem(
                    here,
                    f"it {malformed.problem}: it takes {malformed.valid}",
                    f"Set {shown(here)} to {malformed.valid}, or unset it"
                    + (" for the theatre's." if never else " for no limit."),
                )
            )
            del rest["timeout"]
    return found, rest


def wait_for_settings_problems(
    path: tuple[str, ...], group: Mapping[str, Any], *, never: bool
) -> tuple[list[Problem], dict[str, Any]]:
    """A ``waitFor`` group's problems, the theatre's or an actor's, as ``limit_settings_problems``
    names them, and an ``onTimeout`` of recommendation in a wait-for's own words, as a step's is,
    once (wait-for design D9)."""
    found, rest = limit_settings_problems(path, group, never=never)
    if rest.get("onTimeout") == "recommendation":
        here = (*path, "onTimeout")
        found.append(
            Problem(
                here,
                "it's recommendation: a wait-for has no recommendation to take; onTimeout takes "
                "only fail",
                f"Set {shown(here)}=fail, or unset it.",
            )
        )
        del rest["onTimeout"]
    return found, rest


def actor_limit_problems(base: tuple[str, ...], fields: dict[str, Any]) -> list[Problem]:
    """An actor's ``questions``, ``waitFor`` and ``runs`` problems, as the theatre's are, with
    ``never`` allowed for each timeout (mid-step-ask design D6; wait-for design D9), and its run
    limits checked where their forms are (run-limits design D2). Each group checked is replaced
    in ``fields`` by what's left of it, for the schema to check the rest."""
    from troupe.core.config.run_limit_checks import runs_problems

    found: list[Problem] = []
    if isinstance(fields.get(QUESTIONS), Mapping):
        said, fields[QUESTIONS] = question_settings_problems(
            (*base, QUESTIONS), fields[QUESTIONS], never=True
        )
        found += said
    if isinstance(fields.get(WAIT_FOR), Mapping):
        said, fields[WAIT_FOR] = wait_for_settings_problems(
            (*base, WAIT_FOR), fields[WAIT_FOR], never=True
        )
        found += said
    if isinstance(fields.get(RUNS), Mapping):
        said, fields[RUNS] = runs_problems((*base, RUNS), fields[RUNS])
        found += said
    return found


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
    if isinstance(fields.get("questions"), Mapping):
        said, fields["questions"] = question_settings_problems(
            (*base, "questions"), fields["questions"], never=False
        )
        found += said
    if isinstance(fields.get(WAIT_FOR), Mapping):
        said, fields[WAIT_FOR] = wait_for_settings_problems(
            (*base, WAIT_FOR), fields[WAIT_FOR], never=False
        )
        found += said
    if isinstance(fields.get(RUNS), Mapping):
        from troupe.core.config.run_limit_checks import runs_problems

        said, fields[RUNS] = runs_problems((*base, RUNS), fields[RUNS])
        found += said
    found += _schema_problems(
        base, fields, schemas.validator(THEATRE_SCHEMA), against="theatre", typed=typed
    )
    return found


def source_problems(name: str, source: object, typed: Typed = None) -> list[Problem]:
    """Every way the source ``name`` breaks a rule (spec: sources). A source is a plugin, so its
    name must be one troupe knows; its values are only references, checked by the schema."""
    base = (SOURCES, name)
    if name not in interim.SOURCES:
        known = ", ".join(sorted(interim.SOURCES))
        if _in_value(base, typed):
            return [
                Problem(
                    base[:1],
                    f"it holds a source troupe doesn't know (the sources are: {known})",
                    f"Set {shown(base[:1])} with only these sources.",
                )
            ]
        return [
            Problem(
                base,
                f"there's no source named {name!r} (the sources are: {known})",
                f"Unset {shown(base)}. Until plugins are named in config (#38), troupe's own "
                "sources are the only ones.",
            )
        ]
    if not isinstance(source, Mapping):
        return [Problem(base, "a source is a group of values, not a value", "Unset it.")]
    found: list[Problem] = []
    for key in WRITTEN_BY_TROUPE:
        if key in source:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    fields = {k: v for k, v in source.items() if k not in WRITTEN_BY_TROUPE}
    found += _schema_problems(
        base, fields, schemas.validator(SOURCE_SCHEMA), against="source", typed=typed
    )
    return sorted(found, key=lambda problem: problem.path)
