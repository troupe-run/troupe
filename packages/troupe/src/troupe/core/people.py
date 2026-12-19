"""People: who works in a theatre, the emails that are them, and the roles they hold (spec: people;
people-config design D1).

A person is declared in config as ``people.<handle>``. The handle is their name in config, which
lineage and status name; troupe never matches who is acting against it. Only an email identifies a
person (#44): ``emails`` lists the ones that are them, compared case-insensitively, each belonging
to one person. ``roles`` lists the declared roles they hold (spec: roles). Roles are advisory: they
say whom to ask, not who may answer.

This module is how the rest of troupe reads the people: ``declared``, ``person_for``, ``holders``
and ``holds`` take a config tree, as ``troupe.core.config.kinds.problems`` receives it, and never
raise on a malformed one. Nothing here depends on the actor being a person: ``person_for`` takes
the identity's raw value, whatever kind of actor it is.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from troupe.core.roles import DIRECTOR

__all__ = [
    "EMAILS",
    "PEOPLE",
    "ROLES",
    "Person",
    "declared",
    "holders",
    "holders_said",
    "holds",
    "is_email",
    "person_for",
]

PEOPLE = "people"
"""The config kind people are declared in, by its key at the top of config."""
EMAILS = "emails"
"""A person's field: the emails that are them."""
ROLES = "roles"
"""A person's field: the roles they hold."""


@dataclass(frozen=True)
class Person:
    """A declared person: their handle, and the emails and roles config lists for them."""

    handle: str
    emails: tuple[str, ...]
    """As config holds them, in its order."""
    roles: tuple[str, ...]
    """As config holds them, in its order."""


def is_email(value: str) -> bool:
    """Whether ``value`` is an email: exactly one ``@``, something on each side, and no white
    space (design D3). Deliberately loose: it tells a bare name, such as an OS login, from an
    email, and accepts any address git would."""
    local, at, domain = value.partition("@")
    spaced = any(character.isspace() for character in value)
    return bool(at and local and domain) and "@" not in domain and not spaced


def _texts(group: Mapping[str, Any], key: str) -> tuple[str, ...]:
    """The text values of the list at ``key``: empty when it's absent or not a list."""
    found = group.get(key)
    if not isinstance(found, list):
        return ()
    return tuple(item for item in found if isinstance(item, str))


def declared(config: Mapping[str, Any]) -> dict[str, Person]:
    """The people ``config`` declares, in handle order. An entry whose handle isn't a name or that
    isn't a group is left out, and so is any value in a list that isn't text: config's checks
    report them."""
    from troupe.core.config.kinds import ACTOR_NAME  # kinds imports this module, so not at the top

    node = config.get(PEOPLE)
    given: Mapping[str, Any] = node if isinstance(node, Mapping) else {}
    found = {
        handle: Person(handle, _texts(person, EMAILS), _texts(person, ROLES))
        for handle, person in given.items()
        if isinstance(handle, str) and ACTOR_NAME.match(handle) and isinstance(person, Mapping)
    }
    return dict(sorted(found.items()))


def person_for(config: Mapping[str, Any], identity: str) -> str | None:
    """The handle of the person whose emails hold ``identity``, the raw value the identity chain
    resolved (an email, or an OS login), compared case-insensitively; None when nobody lists it,
    or when it isn't an email, so an OS login never maps to a person."""
    if not is_email(identity):
        return None
    wanted = identity.casefold()
    for person in declared(config).values():
        if any(email.casefold() == wanted for email in person.emails):
            return person.handle
    return None


def holders(config: Mapping[str, Any], role: str) -> tuple[str, ...]:
    """The handles of the people whose roles name ``role``, in handle order."""
    return tuple(person.handle for person in declared(config).values() if role in person.roles)


def holds(config: Mapping[str, Any], identity_id: str | None, role: str) -> bool:
    """Whether the identity whose raw value is ``identity_id`` holds ``role``: it maps to a person
    whose roles name it. With no people declared, every identity holds ``director`` and nothing
    else, as before people existed (spec: people, "An identity holds a role when it maps to a
    person who lists the role"; status-holders design D1), whether or not an identity was
    resolved; once people are declared, an identity troupe couldn't resolve (None) holds nothing.
    It looks only at the value, never at the identity's kind."""
    if not declared(config):
        return role == DIRECTOR
    if identity_id is None:
        return False
    handle = person_for(config, identity_id)
    return handle is not None and handle in holders(config, role)


def holders_said(role: str, handles: tuple[str, ...] | list[str], *, you: str | None = None) -> str:
    """Who holds ``role``, as every message says it: ``held by ada, sam``, with ``you`` first in
    place of ``you``'s handle when it's among them (``held by you, ada``), or ``nobody holds qa``
    (owner's example on #148, question 9; status-holders design D5)."""
    if not handles:
        return f"nobody holds {role}"
    named = [handle for handle in handles if handle != you]
    return "held by " + ", ".join(["you", *named] if you in handles else named)
