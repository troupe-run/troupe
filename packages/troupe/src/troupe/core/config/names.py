"""The names actors, roles and flows share, and the ones none of them may take (spec: config,
"Actors, roles and flows share one set of names", "Some names are reserved"; shared-names design
D1, D2, D3).

``RESERVED_NAMES`` is the one set of reserved names: every name check uses it, a step's id included.
``reserved_problem`` is the problem a check gives for one. ``shared_problems`` finds each name that
more than one of actors, roles and flows holds, the built-in ``director`` counting as a role.
"""

from collections.abc import Mapping
from typing import Any

from troupe.core.config.kinds import (
    ACTOR_NAME,
    ACTORS,
    FLOWS,
    ROLES,
    Problem,
    Typed,
    _in_value,
    _refuse,
)
from troupe.core.config_paths import shown
from troupe.core.roles import BUILT_IN, TROUPE
from troupe.core.roles import names as role_names

__all__ = [
    "DISCARD",
    "LAND",
    "RESERVED_NAMES",
    "STOP",
    "check_performed",
    "name_problems",
    "reserved_problem",
    "shared_problems",
]

LAND = "land"
"""The built-in end that lands the work there, as a step with no next does."""
DISCARD = "discard"
"""The built-in end that ends a performance rejected, its work discarded."""
STOP = "stop"
"""The built-in end that ends a performance stopped at once, its work held."""

RESERVED_NAMES: Mapping[str, str] = {
    TROUPE: "troupe itself, as its landing check is recorded",
    LAND: "a built-in end of a flow, which lands the work",
    DISCARD: "a built-in end of a flow, which discards the work",
    STOP: "a built-in end of a flow, which stops it with its work held",
}
"""Each name no actor, role, flow or step may take, and what it is."""

_KINDS: Mapping[str, str] = {ACTORS: "actor", ROLES: "role", FLOWS: "flow"}
"""The kinds that share one set of names, in the order a clash is reported: on each holder after
the first."""


def _a(kind: str) -> str:
    return f"an {kind}" if kind[0] in "aeiou" else f"a {kind}"


def reserved_problem(kind: str, base: tuple[str, ...], typed: Typed = None) -> Problem:
    """The problem for the reserved name that ends ``base``, of ``kind`` (``actor``, ``role``,
    ``flow`` or ``step``). A name from inside a value the person typed is named by the group it's
    in, as every bad name is, and never repeated."""
    name = base[-1]
    reason = RESERVED_NAMES[name]
    group = base[:-1]
    if _in_value(base, typed) and _typed_group(base, typed):
        return Problem(
            group,
            f"it holds {_a(kind)} named {name}, which is reserved: {name} is {reason}",
            f"Set {shown(group)} without it, and give the {kind} another name.",
        )
    return Problem(
        base,
        f"{name} is reserved: it's {reason}, so no actor, role, flow or step can take it",
        f"Give the {kind} another name. To rename one config holds: troupe config mv "
        f"{shown(base)} {shown((*group, '<name>'))}",
    )


def _typed_group(base: tuple[str, ...], typed: Typed) -> bool:
    """Whether a group holding ``base`` was typed, so the name came from inside the value set: a
    name config already held, under nothing typed, is named by its own path, with its rename."""
    return typed is not None and any(
        len(each) < len(base) and tuple(base[: len(each)]) == tuple(each) for each in typed
    )


def _held(config: Mapping[str, Any], kind: str) -> set[str]:
    """The names ``kind`` holds that are names, aren't reserved and are groups: any other is its
    own kind's problem."""
    if kind == ROLES:
        return set(role_names(config))
    node = config.get(kind)
    if not isinstance(node, Mapping):
        return set()
    return {
        name
        for name, value in node.items()
        if isinstance(name, str)
        and ACTOR_NAME.match(name)
        and name not in RESERVED_NAMES
        and isinstance(value, Mapping)
    }


def shared_problems(config: Mapping[str, Any]) -> list[Problem]:
    """A problem for each holder of a name another kind holds too, after the first in the order
    actors, roles, flows, with ``related`` the holders before it, so a merge whose sides each set
    one is a conflict. A built-in role can't be renamed, so its clash is always on the actor or
    flow (design D2)."""
    held = {kind: _held(config, kind) for kind in _KINDS}
    found: list[Problem] = []
    for name in sorted(set().union(*held.values())):
        holders = [(kind, name) for kind in _KINDS if name in held[kind]]
        if len(holders) < 2:
            continue
        built_in = name in BUILT_IN
        for index, path in enumerate(holders):
            if built_in and path[0] == ROLES:
                continue
            if built_in:
                before = [(ROLES, name), *(h for h in holders[:index] if h[0] != ROLES)]
            elif index == 0:
                continue
            else:
                before = holders[:index]
            found.append(_shared(path, before, built_in=built_in))
    return found


def _shared(path: tuple[str, str], before: list[tuple[str, str]], *, built_in: bool) -> Problem:
    kind, name = path
    others = " and ".join(
        "the built-in role" if built_in and other[0] == ROLES else _a(_KINDS[other[0]])
        for other in before
    )
    verb = "are" if len(before) > 1 else "is"
    fix = f"Rename the {_KINDS[kind]}" if built_in else "Rename one of them"
    return Problem(
        path,
        f"{others} {verb} named {name!r} too: actors, roles and flows share one set of names, so a "
        "name a step or troupe perform gives means one of them",
        f"{fix}: troupe config mv {shown(path)} {shown((kind, '<name>'))}",
        related=tuple(before),
    )


def name_problems(config: Mapping[str, Any], name: str) -> list[Problem]:
    """The reserved-name and shared-name problems of every actor, role or flow named ``name``."""
    found: list[Problem] = []
    if name in RESERVED_NAMES:
        for kind, label in _KINDS.items():
            node = config.get(kind)
            if isinstance(node, Mapping) and name in node:
                found.append(reserved_problem(label, (kind, name)))
    found += [problem for problem in shared_problems(config) if problem.path[1] == name]
    return found


def check_performed(config: Mapping[str, Any], name: str) -> None:
    """Refuse with ``config.invalid`` performing ``name`` when it's reserved or held by more than
    one kind: config recorded before the rules can hold either, and perform mustn't pick one
    (design D3)."""
    _refuse(name_problems(config, name))
