"""The roles agents hold, and the one-agent rule for a role a step names (spec: actors, "An actor
declares the roles it holds", "An actor can't hold a built-in role"; roles, "A step names a role
that one agent holds, or that no agent holds (a person's step)", "The one-agent rule refuses
whichever change breaks it"; flows, "A role's agent works in a worktree"; agent-roles design D3,
D4, D6; person-steps design D2, D8).

An agent holds a role when its actor's ``roles`` lists it, checked as a person's list is. A step
whose ``performer`` is a declared role runs the one agent that holds it, when one does and no
person does; or, when no agent holds it, it's a person's step, done by whoever holds the role, or
by anyone when no people are configured. With people configured, a role a step names and nobody
holds is refused. Each problem names every holder and the steps in ``related``, so a merge whose
sides each add a holder, take the last one away, or name the role, is a conflict. ``problems`` is
called once from ``kinds.problems`` over the whole config; ``agent_for`` and ``performed_by`` are
how the plan resolves a role.
"""

import json
from collections.abc import Mapping
from typing import Any, Literal

from troupe.core import people, roles
from troupe.core.config.kinds import ACTORS, FLOWS, PEOPLE, Problem
from troupe.core.config_paths import shown

__all__ = [
    "actor_roles_problems",
    "agent_for",
    "agents_holding",
    "holder_problems",
    "performed_by",
    "problems",
]

ROLES = "roles"
"""An actor's field: the roles it holds, as a person's field of the same name."""

Path = tuple[str, ...]


def _held(actor: object) -> list[str]:
    """The text values of an actor's ``roles``: none when it isn't a list."""
    found = actor.get(ROLES) if isinstance(actor, Mapping) else None
    return [role for role in found if isinstance(role, str)] if isinstance(found, list) else []


def _actors(config: Mapping[str, Any]) -> Mapping[str, Any]:
    found = config.get(ACTORS)
    return found if isinstance(found, Mapping) else {}


def agents_holding(config: Mapping[str, Any], role: str) -> tuple[str, ...]:
    """The actors whose ``roles`` list ``role``, by name."""
    return tuple(name for name, actor in sorted(_actors(config).items()) if role in _held(actor))


def agent_for(config: Mapping[str, Any], role: str) -> str | None:
    """The agent a step whose performer is ``role`` runs: the one agent that holds it, when no
    person does; None otherwise, which config's checks refuse."""
    agents = agents_holding(config, role)
    if len(agents) != 1 or people.holders(config, role):
        return None
    return agents[0]


def performed_by(config: Mapping[str, Any], role: str) -> Literal["agent", "people"]:
    """Who does a step whose performer is ``role``: its one agent when an agent holds it, as
    ``agent_for`` resolves it; otherwise people, those who hold it, or anyone when no people are
    configured (person-steps design D8). Config's checks refuse every other case."""
    return "agent" if agents_holding(config, role) else "people"


def actor_roles_problems(
    base: Path, actor: Mapping[str, Any], declared: tuple[str, ...]
) -> list[Problem]:
    """The actor at ``base``'s ``roles``: each declared and named once, as a person's are, and none
    built in (design D3). The refusal hangs on the role being built in, so a built-in's removal
    lifts it for its name."""
    from troupe.core.config.person_checks import listed_role_problems

    held = _held(actor)
    at = (*base, ROLES)
    found = listed_role_problems(
        base, [role for role in held if role not in roles.BUILT_IN], declared
    )
    kept = [role for role in dict.fromkeys(held) if role not in roles.BUILT_IN]
    for role in dict.fromkeys(role for role in held if role in roles.BUILT_IN):
        found.append(
            Problem(
                at,
                f"{role} is one of troupe's built-in roles, which only people hold, so an agent "
                "can't list it",
                "Give the agent a role of your own instead. Declare it with troupe config set "
                f'roles.<name>.description="<what it\'s for>", then list it with troupe config set '
                f"--json {shown(at)}='{_listed([*kept, '<name>'])}'",
            )
        )
    return found


def _listed(names: list[str]) -> str:
    """A roles list as ``troupe config set --json`` takes it."""
    return json.dumps(names, separators=(",", ":"))


def _held_by(config: Mapping[str, Any], path: Path) -> list[str]:
    """The roles the actor or person at ``path`` (its ``roles``) lists now."""
    if path[0] == ACTORS:
        return list(dict.fromkeys(_held(_actors(config).get(path[1]))))
    person = people.declared(config).get(path[1])
    return list(person.roles) if person is not None else []


def _steps_naming(config: Mapping[str, Any], declared: tuple[str, ...]) -> dict[str, list[Path]]:
    """For each declared role a step's ``performer`` names, the paths of those performers, in path
    order. A name an actor also has is the actor's, as a step reads it, and the shared-names rule
    refuses it."""
    found: dict[str, list[Path]] = {}
    actors = _actors(config)
    flows = config.get(FLOWS)
    for name, flow in sorted(flows.items()) if isinstance(flows, Mapping) else ():
        steps = flow.get("steps") if isinstance(flow, Mapping) else None
        for sid, step in sorted(steps.items()) if isinstance(steps, Mapping) else ():
            performer = step.get("performer") if isinstance(step, Mapping) else None
            if isinstance(performer, str) and performer in declared and performer not in actors:
                found.setdefault(performer, []).append((FLOWS, name, "steps", sid, "performer"))
    return found


def _named_by(performers: list[Path]) -> str:
    return " and ".join(f"step {path[3]} of {path[1]}" for path in performers)


def _said(agents: tuple[str, ...], handles: tuple[str, ...]) -> str:
    parts = []
    if agents:
        parts.append(f"the agent{'s' if len(agents) > 1 else ''} {' and '.join(agents)}")
    if handles:
        noun = "person" if len(handles) == 1 else "people"
        parts.append(f"the {noun} {' and '.join(handles)}")
    return " and ".join(parts)


def holder_problems(config: Mapping[str, Any]) -> list[Problem]:
    """The holder rule for each role a step names (agent-roles design D4, person-steps design D2):
    nobody holds it while people are configured, more than one agent does, or an agent and a
    person both do; and its one agent working in the theatre. A role only people hold, or that no
    one holds with no people configured, is a person's step, and fine."""
    found: list[Problem] = []
    for role, performers in sorted(_steps_naming(config, roles.names(config)).items()):
        agents = agents_holding(config, role)
        handles = people.holders(config, role)
        named = _named_by(performers)
        first = performers[0]
        if not agents:
            if not handles and people.declared(config):
                found.append(
                    Problem(
                        first,
                        f"{named[0].upper()}{named[1:]} names the role {role} as who does it, but "
                        f"nobody holds {role}: a person who holds it does the step, or the one "
                        "agent that holds it",
                        _nobody_fix(role, first),
                        # Every actor and every person: the change that took the role from its
                        # last holder touched one of them, even one it removed, which merged
                        # config no longer has, so a merge with it conflicts.
                        related=(*performers[1:], (roles.ROLES, role), (ACTORS,), (PEOPLE,)),
                    )
                )
            continue
        holders: list[Path] = [(ACTORS, agent, ROLES) for agent in agents]
        holders += [(PEOPLE, handle, ROLES) for handle in handles]
        if len(holders) > 1:
            for index, path in enumerate(holders[1:], start=1):
                found.append(
                    Problem(
                        path,
                        f"{named} names the role {role} as its performer, and {role} is held by "
                        f"{_said(agents, handles)}: a role a step names must be held by exactly "
                        "one agent and no person, so troupe knows which agent does the step",
                        f"Take {role} from {path[1]}: troupe config set --json {shown(path)}="
                        f"'{_listed([r for r in _held_by(config, path) if r != role])}'. Or name "
                        "one agent as the step's performer: troupe config set "
                        f"{shown(first)}=<agent>",
                        related=(*performers, *holders[:index], *holders[index + 1 :]),
                    )
                )
            continue
        agent = agents[0]
        actor = _actors(config).get(agent)
        if isinstance(actor, Mapping) and actor.get("workspace") == "theatre":
            found.append(
                Problem(
                    first,
                    f"{named} names the role {role}, held by {agent}, which works in the theatre: "
                    "a flow's steps build on each other in worktrees, and your files change only "
                    "at its end",
                    f"Let {agent} work in a worktree: troupe config set "
                    f"{shown((ACTORS, agent, 'workspace'))}=worktree. Or give the step another "
                    f"performer: troupe config set {shown(first)}=<actor>",
                    related=(*performers[1:], (ACTORS, agent, "workspace"), holders[0]),
                )
            )
    return found


def _nobody_fix(role: str, first: Path) -> str:
    """How to fix a step naming ``role`` when nobody holds it: give it to a person first, or name
    an actor for the step."""
    return (
        f"Give {role} to a person first (troupe config set --json people.<handle>.{ROLES}="
        f"'{_listed([role])}', listing their other roles too), or name an actor for the step: "
        f"troupe config set {shown(first)}=<actor>"
    )


def problems(config: Mapping[str, Any]) -> list[Problem]:
    """Every actor's ``roles`` problems, then the one-agent rule's, over the whole of ``config``."""
    declared = roles.names(config)
    found: list[Problem] = []
    for name, actor in sorted(_actors(config).items()):
        if isinstance(actor, Mapping) and isinstance(actor.get(ROLES), list):
            found += actor_roles_problems((ACTORS, name), actor, declared)
    return found + holder_problems(config)
