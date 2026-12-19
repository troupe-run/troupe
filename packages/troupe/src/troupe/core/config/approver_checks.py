"""The rules for an actor's and a flow step's approvers, checked with the rest of config by
``kinds.problems`` (spec: actors, "An actor's approvers name troupe and declared roles";
gates-to-roles design D1, D2). Split from ``kinds`` to keep it under the size gate.

The rules themselves are ``troupe.core.gates``'s; this module turns each into a problem at its
path. A problem naming a role config doesn't declare relates it to that role's ``roles.<name>``, so
a merge where one line removes a role and the other names it is a conflict between the two.
"""

from collections.abc import Collection, Mapping
from typing import Any

from troupe.core import gates
from troupe.core.config.kinds import ACTORS, ROLES, Problem
from troupe.core.config_paths import shown


def actor_approvers_problems(
    name: str, actor: Mapping[str, Any], roles: Collection[str]
) -> list[Problem]:
    """The rules for the actor ``name``'s approvers (spec: actors, "An actor that works in place
    has no approvers"; manual-gates design D5)."""
    approvers = actor.get("approvers")
    if approvers is None:
        return []
    base = (ACTORS, name)
    at = (*base, "approvers")
    workspace = actor.get("workspace")
    related = ((*base, "workspace"),) if workspace == "theatre" else ()
    return [
        Problem(
            at,
            rule.rule if not related else f"{rule.rule} ({shown(related[0])} is theatre)",
            rule.fix,
            (*related, *_undeclared(rule)),
        )
        for rule in gates.approvers_problems(approvers, workspace=workspace, roles=roles)
    ]


def step_approvers_problems(
    at: tuple[str, ...], where: str, approvers: list[str], roles: Collection[str]
) -> list[Problem]:
    """The rules for a flow step's approvers, at the flow's ``steps``, the step named ``where``
    (spec: flows, "A flow's steps must be performable")."""
    return [
        Problem(at, f"{where}'s approvers: {rule.rule}", rule.fix, _undeclared(rule))
        for rule in gates.approvers_problems(approvers, workspace=None, roles=roles)
    ]


def _undeclared(rule: gates.Rule) -> tuple[tuple[str, ...], ...]:
    return tuple((ROLES, name) for name in rule.undeclared)
