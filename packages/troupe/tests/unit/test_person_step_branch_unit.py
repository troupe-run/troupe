"""A person's step's branch that already exists is refused before troupe makes anything
(person-steps design D14)."""

from types import SimpleNamespace
from typing import Any, cast

import pytest

from troupe.core.errors import TroupeError
from troupe.core.runs import person_steps

BRANCH = "troupe/7f3a9c2e-4b1d-4e8a-9c3f-2d6b8e0a1f47/review-1"


class _Vcs:
    """A repository where the step's branch is already there, and nothing else may be called."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def branch_tip(self, branch: str) -> str:
        self.asked.append(branch)
        return "a" * 40

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        raise AssertionError(f"troupe called {name} after finding the branch there")


def test_a_branch_already_there_is_refused_and_nothing_is_made() -> None:
    vcs = _Vcs()

    def build(worktree: Any) -> Any:  # noqa: ANN401
        raise AssertionError("troupe built a worktree after finding the branch there")

    with pytest.raises(TroupeError) as refused:
        person_steps._prepare(
            cast(Any, vcs),
            cast(Any, None),
            BRANCH,
            "troupe: the work so far",
            build,
            lambda notice: None,
        )
    assert refused.value.code == "step.branch-exists"
    assert refused.value.details == {"branch": BRANCH}
    assert f"the branch {BRANCH} for this step" in refused.value.problem
    assert f"git branch -D {BRANCH}" in refused.value.fix
    assert vcs.asked == [BRANCH]


class _NoHead:
    """A repository with no commit yet, which can make worktrees."""

    def theatre_prefix(self) -> str:
        return ""

    def head(self) -> None:
        return None


def test_a_theatre_with_no_commit_is_refused_naming_the_step() -> None:
    # Its details name the step, as the schema allows for a person's step (review of f48f014e):
    # the protocol guard checks them against workspace.no-head's details as it's raised.
    step = SimpleNamespace(step_id="review", role="editor")
    with pytest.raises(TroupeError) as refused:
        person_steps.branch_base(cast(Any, _NoHead()), cast(Any, step))
    assert refused.value.code == "workspace.no-head"
    assert refused.value.details == {"step": "review"}
    assert "Step review is done by a person who holds editor" in refused.value.problem
