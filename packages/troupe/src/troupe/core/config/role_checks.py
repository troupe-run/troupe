"""The rules a role must keep, checked with the rest of config by ``kinds.problems`` (spec: roles;
roles-config design D2, D3).

A role is a group holding only its description, which must be text that isn't blank. ``troupe`` is
troupe's own automatic approver, so config can't declare it; ``director`` is built in, and config
holding it overrides its description.
"""

from collections.abc import Mapping

from troupe.core import schemas
from troupe.core.config.kinds import (
    ACTOR_NAME,
    ROLE_SCHEMA,
    ROLES,
    WRITTEN_BY_TROUPE,
    Problem,
    Typed,
    _bad_name,
    _in_value,
    _schema_problems,
)
from troupe.core.config_paths import shown
from troupe.core.roles import DESCRIPTION, TROUPE

NEEDS_DESCRIPTION = "a role needs a description of what it's for in this theatre"


def role_problems(name: str, role: object, typed: Typed = None) -> list[Problem]:
    """Every way the role ``name`` breaks a rule (spec: roles). A name from inside a value is
    named by the group it's in, never itself."""
    base = (ROLES, name)
    if name == TROUPE:
        if _in_value(base, typed):
            return [
                Problem(
                    base[:1],
                    f"it holds a role named {TROUPE}, which is reserved: {TROUPE} is troupe's own "
                    "automatic approver, never a role config declares",
                    f"Set {shown(base[:1])} without it, and give the role another name.",
                )
            ]
        return [
            Problem(
                base,
                f"{TROUPE} is reserved: it's troupe's own automatic approver, never a role config "
                "declares",
                f"Unset {shown(base)}, and give the role another name.",
            )
        ]
    if not ACTOR_NAME.match(name):
        if _in_value(base, typed):
            return [_bad_name("role", base)]
        return [
            Problem(
                base,
                f"{name!r} isn't a role name: lowercase letters, digits and -, starting with a "
                "letter, at most 64",
                f"Unset {shown(base)}, and use a name that fits.",
            )
        ]
    if not isinstance(role, Mapping):
        return [Problem(base, "a role is a group of values, not a value", "Unset it.")]
    found: list[Problem] = []
    for key in WRITTEN_BY_TROUPE:
        if key in role:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    at = (*base, DESCRIPTION)
    description = role.get(DESCRIPTION)
    if description is None or (isinstance(description, str) and not description.strip()):
        found.append(
            Problem(
                at,
                NEEDS_DESCRIPTION,
                f'Set {shown(at)} to what the role is for, such as "Checks behaviour before '
                'release".',
            )
        )
    fields = {k: v for k, v in role.items() if k not in WRITTEN_BY_TROUPE}
    checked = _schema_problems(
        base, fields, schemas.validator(ROLE_SCHEMA), against="role", typed=typed
    )
    # A missing or blank description is said once, in the role's own words above.
    said = {problem.path for problem in found}
    found += [problem for problem in checked if problem.path not in said]
    return sorted(found, key=lambda problem: problem.path)
