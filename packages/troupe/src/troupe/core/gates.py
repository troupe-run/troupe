"""Gates: who may let a worktree run's work through (spec: gates; manual-gates design D5,
gates-to-roles design D1).

The built-in default list and the rules for a list are here and nowhere else. An approver is
``troupe``, troupe's own automatic approver, or a role the theatre declares (``troupe.core.roles``),
held or not. No rule asks who or what holds a role.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Literal

from troupe.core.errors import TroupeError
from troupe.core.events.lineage import System
from troupe.core.people import holders_said
from troupe.core.roles import DIRECTOR as DIRECTOR
from troupe.core.roles import TROUPE as TROUPE
from troupe.platform.processes import host_name

DEFAULT_APPROVERS: tuple[str, ...] = (TROUPE, DIRECTOR)
"""An actor that sets no approvers gets these (decision 6)."""

ApproversSource = Literal["actor", "default"]


@dataclass(frozen=True)
class Approvers:
    """A run's approvers, in order, and where they came from."""

    value: tuple[str, ...]
    source: ApproversSource

    def to_data(self) -> dict[str, object]:
        return {"value": list(self.value), "source": self.source}


def resolve(configured: Sequence[str] | None) -> Approvers:
    """The approvers a run of an actor uses: its own list, or the default."""
    if configured is None:
        return Approvers(DEFAULT_APPROVERS, "default")
    return Approvers(tuple(configured), "actor")


def cued(approvers: Sequence[str]) -> list[str]:
    """The approvers a gate raises a cue for when it reaches them: every one but ``troupe``."""
    return [name for name in approvers if name != TROUPE]


@dataclass(frozen=True)
class Rule:
    """A rule an approvers list breaks, and how to fix it. ``undeclared``: the role names it found
    that config doesn't declare, so the caller can relate the problem to each one's
    ``roles.<name>``."""

    rule: str
    fix: str
    undeclared: tuple[str, ...] = field(default=())


def _listed(names: Sequence[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    if len(names) < 2:
        # Fewer than two names have nothing between them, so the separator is never used.
        return "".join(names)  # pragma: no mutate
    return f"{', '.join(names[:-1])} and {names[-1]}"


def approvers_problems(
    approvers: Sequence[str], *, workspace: str | None, roles: Collection[str]
) -> list[Rule]:
    """Every rule ``approvers`` breaks on an actor whose workspace is ``workspace`` (None: the
    default, a worktree), where ``roles`` are the roles config declares. The schema has already
    checked that it's a list of role names."""
    if workspace == "theatre":
        return [
            Rule(
                "an actor that works in the theatre has no gate: its work lands as it's made",
                "Unset approvers, or set workspace to worktree.",
            )
        ]
    found: list[Rule] = []
    unknown = tuple(
        dict.fromkeys(name for name in approvers if name != TROUPE and name not in roles)
    )
    if unknown:
        declared = sorted(roles)
        isnt = "isn't a declared role" if len(unknown) == 1 else "aren't declared roles"
        found.append(
            Rule(
                f"{_listed(unknown)} {isnt}: the roles are {_listed(declared)}, and "
                f"{TROUPE}, troupe's own automatic approver",
                f'Declare it first (troupe config set roles.{unknown[0]}.description="..."), or '
                "name a declared role.",
                unknown,
            )
        )
    repeated = sorted({name for name in approvers if list(approvers).count(name) > 1})
    if repeated:
        found.append(Rule(f"{', '.join(repeated)} is named more than once", "Name each role once."))
    if TROUPE in approvers[1:]:
        found.append(
            Rule(
                f"{TROUPE} can come only first: after another role, it could never be reached",
                f"Move {TROUPE} to the front, or remove it.",
            )
        )
    if not approvers or approvers[-1] == TROUPE:
        found.append(
            Rule(
                f"the last approver must be a role other than {TROUPE}, such as {DIRECTOR}, so "
                f"work {TROUPE} can't keep is always cued to a role",
                f"End the list with a role other than {TROUPE}, or unset approvers to get the "
                f"default, {', '.join(DEFAULT_APPROVERS)}.",
            )
        )
    others = list(dict.fromkeys(cued(approvers)))
    if len(others) > 1:
        use = f"[{TROUPE}, {others[0]}]" if TROUPE in approvers else f"[{others[0]}]"
        after = f"one role after {TROUPE}" if TROUPE in approvers else "one role"
        found.append(
            Rule(
                f"only {after} can be reached until approvals can time out: use {use}",
                f"Set approvers to {use}, or unset them to get the default, "
                f"{', '.join(DEFAULT_APPROVERS)}.",
            )
        )
    return found


def troupe_actor() -> System:
    """troupe acting by itself: the core, on this host (#15; design D2)."""
    return System(id=f"core@{host_name()}")


def source_actor(source: str) -> System:
    """A source troupe asked, on this host, as the actor of what it saw (wait-for design D5):
    ``github@build-01``, as troupe's own is ``core@build-01``."""
    return System(id=f"{source}@{host_name()}")


def waiting_at_gate(run_id: str, role: str, *, discarding: bool) -> TroupeError:
    """accept or discard of a run whose cue is open (spec: run-workspaces, "Accept and discard
    leave an open cue to its answer")."""
    answer = "reject" if discarding else "approve"
    command = f"troupe {answer} {run_id[:8]}"
    return TroupeError(
        "run.waiting-at-gate",
        problem=f"Run {run_id} waits at its gate for {role}, so its changes are settled by "
        f"{role}'s answer, not by {'discard' if discarding else 'accept'}.",
        fix=f"Answer the gate: {command}",
        details={"run": run_id, "role": role, "command": command},
    )


def no_cue(run_id: str, state: str) -> TroupeError:
    """approve or reject of a run with no open cue (spec: gates, "A cue is answered once")."""
    fix = (
        f"Its changes are pending, with no gate: keep them with troupe accept {run_id[:8]}, or "
        f"throw them away with troupe discard {run_id[:8]}."
        if state == "pending"
        else f"See what its changes are with troupe status {run_id[:8]}."
    )
    return TroupeError(
        "gate.no-cue",
        problem=f"Run {run_id} has no open cue to answer: its changes are {state}.",
        fix=fix,
        details={"run": run_id, "state": state},
    )


def not_a_holder(role: str, kind: str) -> TroupeError:
    """An answer for ``role`` from an identity that isn't a person's (spec: gates, "An agent can't
    answer a cue"; gates-to-roles design D5)."""
    return TroupeError(
        "gate.not-a-holder",
        problem=f"An {kind} can't answer for {role}: for now, only a person can answer for a role.",
        fix="Answer as a person: unset TROUPE_ACTOR, or set it to human:<id>.",
        details={"role": role, "kind": kind},
    )


def not_held(run: str, role: str, holders: tuple[str, ...], command: str) -> TroupeError:
    """A cue's answer for ``role`` from someone who doesn't hold it and didn't give
    ``--override`` (spec: gates, "Answering a cue for a role you don't hold needs --override";
    role-holders design D4). ``command``: approve or reject."""
    return TroupeError(
        "gate.not-held",
        problem=f"Run {run[:8]} is for {role} ({holders_said(role, holders)}); you don't hold "
        f"{role}.",
        fix=f"Add --override to {command} anyway: roles say whom to ask, and anyone may answer in "
        "their place, recorded as an override.",
        details={"role": role, "holders": list(holders)},
    )
