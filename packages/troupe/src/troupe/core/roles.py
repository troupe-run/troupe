"""Roles: the jobs in a theatre's process that questions and steps are addressed to (spec:
roles; roles-config design D1, D4).

A role is declared in config as ``roles.<name>``, with a description of what it's for in this
theatre. ``director`` is built in and always declared, with a description config can override.
``troupe`` is troupe itself, as its landing check is recorded, and is never declared. A role says
nothing about who may hold it, a person or an agent.

This module is how the rest of troupe reads the declared roles: ``declared`` and ``names`` take a
config tree, as ``troupe.core.config.kinds.problems`` receives it, and never raise on a malformed
one, so a rule in another kind can name the roles there are inside its own check.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

__all__ = ["BUILT_IN", "DIRECTOR", "ROLES", "TROUPE", "Role", "declared", "names"]

ROLES = "roles"
"""The config kind roles are declared in, by its key at the top of config."""
DIRECTOR = "director"
"""The built-in role: the default for questions, what a landing conflict is recorded for, and,
with no people configured, the one role whoever is acting holds (``troupe.core.people.holds``)."""
TROUPE = "troupe"
"""troupe itself, as its landing check is recorded: reserved
(``troupe.core.config.names.RESERVED_NAMES``), never a role config declares."""
DESCRIPTION = "description"
"""A role's one field: what it's for in this theatre."""

BUILT_IN: Mapping[str, str] = {
    DIRECTOR: (
        "Answers the questions no other role is asked about, and settles a landing that conflicts."
    ),
}
"""Each built-in role's description, used when config doesn't override it."""


@dataclass(frozen=True)
class Role:
    """A declared role: its name, the description it has, and whether it's built in."""

    name: str
    description: str
    built_in: bool
    """Whether troupe declares it (``director``), whether or not config overrides its
    description."""


def _description(role: object) -> str | None:
    """The role's description, or None when ``role`` doesn't hold one that's text and not blank."""
    if not isinstance(role, Mapping):
        return None
    description = role.get(DESCRIPTION)
    if isinstance(description, str) and description.strip():
        return description
    return None


def declared(config: Mapping[str, Any]) -> dict[str, Role]:
    """The roles ``config`` declares, in name order: the built-in roles, with config's description
    where it overrides one, and every role config declares with a description. A role config holds
    that breaks a rule (a reserved name, a name that isn't one, not a group, no description) is left
    out: config's checks report it."""
    from troupe.core.config.kinds import ACTOR_NAME  # kinds imports this module, so not at the top
    from troupe.core.config.names import RESERVED_NAMES

    node = config.get(ROLES)
    given: Mapping[str, Any] = node if isinstance(node, Mapping) else {}
    found: dict[str, Role] = {}
    for name, built_in in BUILT_IN.items():
        found[name] = Role(name, _description(given.get(name)) or built_in, built_in=True)
    for name, role in given.items():
        if not isinstance(name, str) or name in BUILT_IN or name in RESERVED_NAMES:
            continue
        if not ACTOR_NAME.match(name):
            continue
        text = _description(role)
        if text is not None:
            found[name] = Role(name, text, built_in=False)
    return dict(sorted(found.items()))


def names(config: Mapping[str, Any]) -> tuple[str, ...]:
    """The names of the roles ``config`` declares, in order, ``director`` among them."""
    return tuple(declared(config))
