"""The rules a person must keep, checked with the rest of config by ``kinds.problems`` (spec:
people; people-config design D3).

A person is a group holding ``emails`` and ``roles``, each a list of text. Only an email identifies
a person, so a value in ``emails`` that isn't one is refused, naming it; an email belongs to one
person, compared case-insensitively. A person's roles must be declared roles (spec: roles), which
is checked against the config the change would make, so removing a role someone holds is refused.
Nothing is refused for want of a holder: roles are advisory.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from troupe.core import roles, schemas
from troupe.core.config.kinds import (
    ACTOR_NAME,
    PEOPLE,
    PERSON_SCHEMA,
    WRITTEN_BY_TROUPE,
    Problem,
    Typed,
    _bad_name,
    _in_value,
    _schema_problems,
)
from troupe.core.config_paths import shown
from troupe.core.notices import Notice
from troupe.core.people import EMAILS, ROLES, declared, is_email


def people_problems(
    people: Mapping[str, Any], config: Mapping[str, Any], typed: Typed = None
) -> list[Problem]:
    """Every way the people in ``config`` break a rule: each person's own, then an email two
    people list, named at the later handle's emails."""
    declared = roles.names(config)
    found: list[Problem] = []
    owners: dict[str, str] = {}
    for handle, person in sorted(people.items()):
        found += person_problems(handle, person, declared, typed)
        if not ACTOR_NAME.match(handle) or not isinstance(person, Mapping):
            continue
        for email in _texts(person, EMAILS):
            if not is_email(email):
                continue
            owner = owners.setdefault(email.casefold(), handle)
            if owner != handle:
                at = (PEOPLE, handle, EMAILS)
                found.append(
                    Problem(
                        at,
                        f"{email} is already {owner}'s: an email identifies one person, so "
                        f"{owner} and {handle} can't both list it",
                        f"Remove it from {shown(at)} or from {shown((PEOPLE, owner, EMAILS))}.",
                        related=((PEOPLE, owner, EMAILS),),
                    )
                )
    return sorted(found, key=lambda problem: problem.path)


def _texts(person: Mapping[str, Any], key: str) -> list[str]:
    """The text values of the list at ``key`` that aren't empty; the schema reports any other
    shape, an empty text among them."""
    found = person.get(key)
    return (
        [item for item in found if isinstance(item, str) and item]
        if isinstance(found, list)
        else []
    )


def person_problems(
    handle: str, person: object, declared: tuple[str, ...], typed: Typed = None
) -> list[Problem]:
    """Every way the person ``handle`` breaks a rule of their own (spec: people). ``declared`` is
    the roles config declares. A handle from inside a value is named by the group it's in, never
    itself."""
    base = (PEOPLE, handle)
    if not ACTOR_NAME.match(handle):
        if _in_value(base, typed):
            return [_bad_name("person", base)]
        return [
            Problem(
                base,
                f"{handle!r} isn't a person's handle: lowercase letters, digits and -, starting "
                "with a letter, at most 64",
                f"Unset {shown(base)}, and use a handle that fits.",
            )
        ]
    if not isinstance(person, Mapping):
        return [Problem(base, "a person is a group of values, not a value", "Unset it.")]
    found: list[Problem] = []
    for key in WRITTEN_BY_TROUPE:
        if key in person:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    fields = {k: v for k, v in person.items() if k not in WRITTEN_BY_TROUPE}
    found += _schema_problems(
        base, fields, schemas.validator(PERSON_SCHEMA), against="person", typed=typed
    )
    found += _email_problems(base, _texts(person, EMAILS))
    found += listed_role_problems(base, _texts(person, ROLES), declared)
    return found


def _email_problems(base: tuple[str, ...], emails: list[str]) -> list[Problem]:
    """A value that isn't an email, and an email listed twice, in one person's ``emails``."""
    at = (*base, EMAILS)
    found: list[Problem] = []
    seen: set[str] = set()
    for email in emails:
        if not is_email(email):
            found.append(
                Problem(
                    at,
                    f"{email} isn't an email: only an email identifies a person, since a bare "
                    "name, such as an OS login or a service username, isn't unique",
                    f"In {shown(at)}, list the email {base[1]} commits or answers as in place of "
                    f"{email}, such as git's user.email or a host's no-reply address.",
                )
            )
        elif email.casefold() in seen:
            found.append(
                Problem(
                    at,
                    f"{email} is listed twice (emails are compared case-insensitively)",
                    f"List it once in {shown(at)}.",
                )
            )
        seen.add(email.casefold())
    return found


def listed_role_problems(
    base: tuple[str, ...], held: list[str], declared: tuple[str, ...]
) -> list[Problem]:
    """A role that isn't declared, and a role listed twice, in one person's or one actor's
    ``roles``, at ``base``'s ``roles`` (agent-roles design D6)."""
    at = (*base, ROLES)
    found: list[Problem] = []
    seen: set[str] = set()
    for role in held:
        if role in seen:
            found.append(Problem(at, f"{role} is listed twice", f"List it once in {shown(at)}."))
        elif role not in declared:
            found.append(
                Problem(
                    at,
                    f"{role} isn't a declared role (the roles are: {', '.join(declared)})",
                    f"Name a declared role in {shown(at)}, or declare {role} first with troupe "
                    f'config set roles.{role}.description="<what it\'s for>".'
                    if ACTOR_NAME.match(role) and role != roles.TROUPE
                    else f"Name a declared role in {shown(at)}.",
                    related=((roles.ROLES, role),) if ACTOR_NAME.match(role) else (),
                )
            )
        seen.add(role)
    return found


def unmatched_notices(
    config: Mapping[str, Any], entries: Iterable[Mapping[str, Any]]
) -> list[Notice]:
    """A ``config.person-unmatched`` notice for each person ``entries`` touch who has no emails in
    ``config``, the config the change left, in handle order (spec: people, "A person with no emails
    is told they can't be matched"; design D4)."""
    touched = {
        str(path[1])
        for entry in entries
        if isinstance(path := entry.get("path"), list) and len(path) >= 2 and path[0] == PEOPLE
    }
    people = declared(config)
    return [
        Notice(
            "config.person-unmatched",
            problem=f"{shown((PEOPLE, handle))} lists no emails, so nobody acting can be matched "
            f"to {handle}: only an email identifies a person.",
            fix=f"List the email {handle} commits or answers as: troupe config set "
            f"'{shown((PEOPLE, handle, EMAILS))}=[\"<email>\"]'.",
            details={"person": handle},
        )
        for handle in sorted(touched)
        if handle in people and not people[handle].emails
    ]
