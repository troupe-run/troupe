"""A person's step's branch, deleted once its work settles (spec: person-steps, "A person step's
branch is cleaned up when its changes settle"; person-steps design D5). Every path that removes
a settled run's worktree (the landing, a discard end, troupe discard, later work settling) calls
``delete_step_branch`` for a person's step after it, through the port's safe delete: the branch
is kept, with a ``step.branch-kept`` notice, when it's checked out elsewhere or has moved past
the commit ``troupe done`` took (or, when the person worked on a branch of their own, its first
commit). A branch already gone is nothing to do. It says what it did, so troupe discard can
report it, and ``predict_step_branch`` says what it would do, by the same check, for a
rehearsal. Its own module, so the settle paths reach it without importing perform."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.core.runs.projections import RunView
from troupe.core.vcs import BranchKept, Vcs

BRANCH_KEPT = "step.branch-kept"

__all__ = [
    "BRANCH_KEPT",
    "StepBranch",
    "delete_step_branch",
    "expected_tip",
    "predict_step_branch",
]


@dataclass(frozen=True)
class StepBranch:
    """What became of a person's step's branch when its work settled, or would in a rehearsal:
    deleted, or kept, with why (``reason``, as its ``step.branch-kept`` notice says it)."""

    name: str
    deleted: bool
    reason: str | None = None


def expected_tip(view: RunView) -> str | None:
    """Where a person's step's branch should be when its work settles: the commit ``troupe done``
    took, else its first commit; None before its worktree was made."""
    commit = (view.ended or {}).get("commit")
    return str(commit) if commit else view.branch_base


def _target(vcs: Vcs, view: RunView) -> tuple[str, str] | None:
    """``view``'s step's branch and the commit it may be deleted at; None for any other run, and
    for a branch already gone."""
    branch = view.workspace.get("branch") if view.person is not None else None
    expected = expected_tip(view)
    if not branch or expected is None:
        return None
    branch = str(branch)
    tip = vcs.branch_tip(branch)
    if tip is None:
        return None
    if view.branch_base is not None and tip == view.branch_base:
        # Still at its first commit: the person worked on a branch of their own from it, which
        # --commit named, so nothing is on troupe's that the work doesn't hold (D7).
        expected = view.branch_base
    return branch, expected


def delete_step_branch(
    vcs: Vcs, view: RunView, announce: Callable[[Notice], None]
) -> StepBranch | None:
    """Delete ``view``'s step's branch, or say why it's kept (D5), and say which. None for any
    other run, and for a branch already gone."""
    target = _target(vcs, view)
    if target is None:
        return None
    branch, expected = target
    try:
        kept = vcs.delete_branch(branch, expected)
    except TroupeError as error:
        said = f"troupe couldn't delete it: {error.problem}"
        announce(_kept(branch, said, "branch"))
        return StepBranch(branch, deleted=False, reason=said)
    return _outcome(branch, expected, kept, announce)


def predict_step_branch(vcs: Vcs, view: RunView, worktree: Path) -> StepBranch | None:
    """What ``delete_step_branch`` would do with ``view``'s step's branch, deleting nothing: the
    same check and reason, its own ``worktree``, which goes first, not counted (a rehearsal)."""
    target = _target(vcs, view)
    if target is None:
        return None
    branch, expected = target
    return _outcome(branch, expected, vcs.branch_kept(branch, expected, worktree), None)


def _outcome(
    branch: str, expected: str, kept: BranchKept | None, announce: Callable[[Notice], None] | None
) -> StepBranch:
    """The branch deleted, or kept and why, said as a notice unless rehearsed (``announce``
    None)."""
    if kept is None:
        return StepBranch(branch, deleted=True)
    if kept.checked_out:
        where = ", ".join(str(path) for path in kept.checked_out)
        said = f"it's checked out in {where}"
        fix = f"Switch away from it there (git switch -), then delete it: git branch -D {branch}"
    else:
        said = f"it has moved on since the step was done: it's at {kept.tip[:7]}, not "
        said += expected[:7]
        fix = f"Look at what's on it (git log {expected[:7]}..{branch}), then delete it if you "
        fix += f"don't need it: git branch -D {branch}"
    if announce is not None:
        announce(_kept(branch, said, fix))
    return StepBranch(branch, deleted=False, reason=said)


def _kept(branch: str, said: str, fix: str) -> Notice:
    if fix == "branch":
        fix = f"Delete it yourself once you've looked at it: git branch -D {branch}"
    return Notice(
        BRANCH_KEPT,
        problem=f"troupe kept the branch {branch}, made for a person's step whose work has now "
        f"been kept or thrown away: {said}.",
        fix=fix,
        details={"branch": branch},
    )
