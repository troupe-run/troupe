"""What delete_step_branch says it did with a person step's branch, and predict_step_branch says
it would do, by the same check (person-steps design D5): troupe discard reports it, and its
rehearsal, so each way it goes has its own answer."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.core.runs.projections import RunView
from troupe.core.runs.step_branches import (
    BRANCH_KEPT,
    StepBranch,
    delete_step_branch,
    predict_step_branch,
)
from troupe.core.vcs import BranchKept, Vcs

BRANCH = "troupe/6ba7b810-9dad-11d1-80b4-00c04fd430c8/review-1"
BASE = "a" * 40
DONE = "b" * 40


class _Vcs:
    """The port calls delete_step_branch and predict_step_branch make, answering as told."""

    def __init__(self, tip: str | None, kept: BranchKept | TroupeError | None = None) -> None:
        self.tip = tip
        self.kept = kept
        self.deleted: list[tuple[str, str]] = []
        self.ignored: Path | None = None

    def branch_tip(self, branch: str) -> str | None:
        return self.tip

    def delete_branch(self, branch: str, expected: str) -> BranchKept | None:
        if isinstance(self.kept, TroupeError):
            raise self.kept
        if self.kept is None:
            self.deleted.append((branch, expected))
        return self.kept

    def branch_kept(self, branch: str, expected: str, ignoring: Path | None) -> BranchKept | None:
        self.ignored = ignoring
        return None if isinstance(self.kept, TroupeError) else self.kept


def _view(*, person: bool = True) -> RunView:
    view: Any = SimpleNamespace(
        person={"role": "editor"} if person else None,
        workspace={"branch": BRANCH},
        ended={"commit": DONE},
        branch_base=BASE,
    )
    return cast("RunView", view)


def _deleting(vcs: _Vcs, view: RunView) -> tuple[StepBranch | None, list[Notice]]:
    told: list[Notice] = []
    return delete_step_branch(cast("Vcs", vcs), view, told.append), told


def test_a_branch_at_the_commit_done_took_is_deleted_and_says_so() -> None:
    vcs = _Vcs(DONE)
    assert _deleting(vcs, _view()) == (StepBranch(BRANCH, deleted=True), [])
    assert vcs.deleted == [(BRANCH, DONE)]


def test_a_branch_already_gone_is_nothing_to_report() -> None:
    assert _deleting(_Vcs(None), _view()) == (None, [])


def test_a_run_that_isnt_a_persons_step_has_no_branch_to_report() -> None:
    assert _deleting(_Vcs(DONE), _view(person=False)) == (None, [])


@pytest.mark.parametrize(
    ("kept", "said"),
    [
        (BranchKept(DONE, (Path("/elsewhere"),)), f"checked out in {Path('/elsewhere')}"),
        (BranchKept("c" * 40), "has moved on"),
        (
            TroupeError(
                "vcs.failed",
                "git update-ref failed",
                "try again",
                details={"command": "git update-ref", "exitStatus": 128},
            ),
            "couldn't delete it",
        ),
    ],
    ids=["checked out elsewhere", "moved on", "the delete failed"],
)
def test_a_kept_branch_says_it_wasnt_deleted_with_its_notice(
    kept: BranchKept | TroupeError, said: str
) -> None:
    branch, told = _deleting(_Vcs(DONE, kept), _view())
    assert branch is not None
    assert (branch.name, branch.deleted) == (BRANCH, False)
    [notice] = told
    assert notice.code == BRANCH_KEPT
    assert said in notice.problem
    # The reason is the notice's own words, so a rehearsal's can't say otherwise.
    assert branch.reason is not None
    assert said in branch.reason
    assert branch.reason in notice.problem


WORKTREE = Path("/theatre/.troupe/local/worktrees/run")


@pytest.mark.parametrize(
    "kept",
    [None, BranchKept(DONE, (Path("/elsewhere"),)), BranchKept("c" * 40)],
    ids=["deleted", "checked out elsewhere", "moved on"],
)
def test_a_prediction_is_what_the_delete_would_say_and_deletes_nothing(
    kept: BranchKept | None,
) -> None:
    real, _ = _deleting(_Vcs(DONE, kept), _view())
    vcs = _Vcs(DONE, kept)
    assert predict_step_branch(cast("Vcs", vcs), _view(), WORKTREE) == real
    assert (vcs.deleted, vcs.ignored) == ([], WORKTREE)


def test_a_prediction_for_a_branch_already_gone_or_no_persons_step_is_nothing() -> None:
    assert predict_step_branch(cast("Vcs", _Vcs(None)), _view(), WORKTREE) is None
    assert predict_step_branch(cast("Vcs", _Vcs(DONE)), _view(person=False), WORKTREE) is None
