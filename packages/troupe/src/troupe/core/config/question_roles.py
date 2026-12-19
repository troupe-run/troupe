"""A question's ``to`` names a declared role: the theatre's and each actor's ``questions.to``,
checked against the roles of the config being checked (spec: config, "The theatre's first setting
is the role questions go to", "An actor's question settings are checked when they're set";
questions, "A role a question's to names can't be removed"; questions-to-roles design D1).

One rule spans the two kinds: a ``to`` and the roles. It's checked across the whole config, so a
change that removes (or renames away) a role a ``to`` still names is refused at that ``to``, and a
merge that removes a role on one branch while the other names it is a conflict, through
``related``. A flow's ``ask`` steps are checked by the question's own checker, given the same roles
(``kind_checks.flow_problems``).
"""

from collections.abc import Mapping, Sequence
from typing import Any

from troupe.core import roles
from troupe.core.config.kinds import ACTOR_NAME, ACTORS, ROLES, THEATRE, Problem
from troupe.core.config_paths import shown

QUESTIONS = "questions"
TO = "to"


def problems(config: Mapping[str, Any]) -> list[Problem]:
    """Each ``questions.to``, the theatre's and every actor's, that doesn't name a role ``config``
    declares, named by its path and the declared roles, never repeating the value."""
    declared = roles.names(config)
    found: list[Problem] = []
    for path, to in _settings(config):
        if to not in declared:
            found.append(not_declared(path, to, declared))
    return found


def not_declared(path: tuple[str, ...], to: object, declared: Sequence[str]) -> Problem:
    """``path``'s ``to`` names no declared role: the problem, naming the roles there are. A ``to``
    shaped as a role's name relates to that role, so declaring or removing it on another branch
    meets this one in a merge."""
    related = ((ROLES, to),) if isinstance(to, str) and ACTOR_NAME.match(to) else ()
    return Problem(
        path,
        f"it isn't a declared role: the roles declared are {', '.join(declared)}",
        f"Set {shown(path)} to one of them, or unset it; or declare the role first, with troupe "
        f"config set {ROLES}.<name>.description=<what it's for>.",
        related=related,
    )


def _settings(config: Mapping[str, Any]) -> list[tuple[tuple[str, ...], object]]:
    """Every ``questions.to`` config sets, by its path, in path order."""
    theatre = config.get(THEATRE)
    found = _to((THEATRE,), theatre) if isinstance(theatre, Mapping) else []
    actors = config.get(ACTORS)
    if isinstance(actors, Mapping):
        for name, actor in sorted(actors.items()):
            # An actor whose name breaks the rule is refused by its own check, never repeated.
            if isinstance(actor, Mapping) and ACTOR_NAME.match(name):
                found += _to((ACTORS, name), actor)
    return found


def _to(base: tuple[str, ...], group: Mapping[str, Any]) -> list[tuple[tuple[str, ...], object]]:
    questions = group.get(QUESTIONS)
    if isinstance(questions, Mapping) and TO in questions:
        return [((*base, QUESTIONS, TO), questions[TO])]
    return []
