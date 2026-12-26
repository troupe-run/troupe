"""A person's step's branch and worktree, when making them fails: troupe deletes the branch only
once it has made it, so a branch already there is never deleted (person-steps design D9)."""

from pathlib import Path
from typing import Any, cast

import pytest

from troupe.core.workspaces import Planned, make_branch_worktree

BRANCH = "troupe/7f3a9c2e-4b1d-4e8a-9c3f-2d6b8e0a1f47/review-1"
BASE = "b" * 40


class _Vcs:
    """A port whose branch is refused (``exists``), or made with its worktree failing to fill."""

    def __init__(self, *, exists: bool) -> None:
        self.exists = exists
        self.called: list[str] = []

    def add_branch_worktree(self, path: Path, branch: str, at: str) -> None:
        self.called.append("add_branch_worktree")
        if self.exists:
            raise RuntimeError("a branch of that name already exists")

    def fill_worktree(self, *args: object) -> object:
        self.called.append("fill_worktree")
        raise RuntimeError("filling failed")

    def remove_worktree(self, path: Path) -> None:
        self.called.append("remove_worktree")

    def delete_branch(self, branch: str, expected: str) -> None:
        self.called.append(f"delete_branch {branch} {expected}")


def _make(tmp_path: Path, vcs: _Vcs) -> None:
    planned = Planned(tmp_path / "wt", BASE, "", frozenset(), ())
    with pytest.raises(RuntimeError):
        make_branch_worktree(cast(Any, vcs), planned, BRANCH, lambda notice: None)


def test_a_branch_the_port_refused_is_left_alone(tmp_path: Path) -> None:
    vcs = _Vcs(exists=True)
    _make(tmp_path, vcs)
    assert vcs.called == ["add_branch_worktree", "remove_worktree"]


def test_a_branch_troupe_made_is_deleted_when_filling_fails(tmp_path: Path) -> None:
    vcs = _Vcs(exists=False)
    _make(tmp_path, vcs)
    assert vcs.called == [
        "add_branch_worktree",
        "fill_worktree",
        "remove_worktree",
        f"delete_branch {BRANCH} {BASE}",
    ]
