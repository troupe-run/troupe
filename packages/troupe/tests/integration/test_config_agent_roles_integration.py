"""The one-agent rule through config's commands and merges: each change that breaks it is refused
and records nothing, moving a role in one change is taken, and two branches that each keep it but
break it together conflict (spec: roles, "The one-agent rule refuses whichever change breaks it",
"Taking a step's role from its last holder is refused"; agent-roles design D4; person-steps design
D2). Each theatre has people, so a role nobody holds is refused rather than done by anyone."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import branched, merged_feature, on
from gitrepo import Repo, make_repo
from runtesting import INIT, OK, script
from storetesting import ADA, git_service
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.config.changes import UNSET
from troupe.core.errors import TroupeError

ACTOR: dict[str, Any] = {"runner": "scripted", "options": script(INIT, OK), "expect": []}
EDITOR = {"description": "Edits drafts"}
FLOW: dict[str, Any] = {
    "start": "write",
    "steps": {
        "write": {"performer": "writer", "next": "review"},
        "review": {"performer": "editor"},
    },
}
"""``write`` by the actor ``writer``, then ``review`` by the role ``editor``."""
ADA_PERSON: dict[str, Any] = {"emails": ["ada@example.com"], "roles": []}
"""``ada``, who holds no role yet: with her, people are configured."""


def _agent(*held: str) -> dict[str, Any]:
    return {**ACTOR, "roles": list(held)}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    """A theatre where ``claude-editor`` holds ``editor`` and ``publish``'s ``review`` names it."""
    made = make_repo(tmp_path, "theatre")
    (made.path / ".troupe").mkdir()
    _set(
        made,
        [
            (["roles", "editor"], EDITOR),
            (["actors", "writer"], ACTOR),
            (["actors", "claude-editor"], _agent("editor")),
            (["actors", "gpt-editor"], ACTOR),
            (["people", "ada"], ADA_PERSON),
            (["flows", "publish"], FLOW),
        ],
    )
    return made


def _call(repo: Repo, params: dict[str, Any]) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    return asyncio.run(call("config-set", params, session, lambda _: None))


def _set(repo: Repo, operations: list[tuple[list[str], object]]) -> Any:  # noqa: ANN401
    return _call(repo, {"operations": [{"path": p, "value": v} for p, v in operations]})


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _refused(repo: Repo, operations: list[tuple[list[str], object]]) -> TroupeError:
    before = len(_events(repo))
    with pytest.raises(TroupeError) as caught:
        _set(repo, operations)
    assert len(_events(repo)) == before
    assert caught.value.code == "config.invalid"
    return caught.value


def test_a_second_agent_taking_a_role_a_step_names_is_refused_naming_both(repo: Repo) -> None:
    error = _refused(repo, [(["actors", "gpt-editor", "roles"], ["editor"])])
    assert "actors.gpt-editor.roles" in error.problem
    assert "step review of publish names the role editor" in error.problem
    assert "the agents claude-editor and gpt-editor" in error.problem


def test_a_person_taking_a_role_an_agent_performs_is_refused(repo: Repo) -> None:
    error = _refused(
        repo, [(["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]})]
    )
    assert "people.sam.roles" in error.problem
    assert "the agent claude-editor and the person sam" in error.problem


def test_taking_the_role_from_its_one_agent_is_refused_naming_the_step(repo: Repo) -> None:
    error = _refused(repo, [(["actors", "claude-editor", "roles"], [])])
    assert "flows.publish.steps.review.performer" in error.problem
    assert "nobody holds editor" in error.problem


def test_moving_the_role_to_another_agent_in_one_change_is_taken(repo: Repo) -> None:
    _set(
        repo,
        [
            (["actors", "claude-editor", "roles"], []),
            (["actors", "gpt-editor", "roles"], ["editor"]),
        ],
    )
    text = (repo.path / ".troupe" / "actors" / "gpt-editor.yaml").read_text("utf-8")
    assert "roles:\n  - editor\n" in text


@pytest.fixture
def branches(tmp_path: Path) -> Repo:
    """``claude-editor`` holds ``editor``, and no step names it yet."""
    made = make_repo(tmp_path)
    branched(
        made,
        [
            (["roles", "editor"], EDITOR),
            (["actors", "writer"], ACTOR),
            (["actors", "claude-editor"], _agent("editor")),
            (["actors", "gpt-editor"], ACTOR),
            (["people", "ada"], ADA_PERSON),
        ],
    )
    return made


def test_naming_a_role_and_giving_it_a_second_agent_on_two_branches_conflict(
    branches: Repo,
) -> None:
    on(branches, "feature", [(["flows", "publish"], FLOW)])
    on(branches, "main", [(["actors", "gpt-editor", "roles"], ["editor"])])
    merged = merged_feature(branches)
    [conflict] = merged.conflicts
    assert conflict.rule is not None
    assert "must be held by exactly one agent and no person" in conflict.rule


def test_naming_a_role_while_its_only_agent_is_removed_on_another_branch_conflicts(
    branches: Repo,
) -> None:
    # The removed actor isn't in merged config, so the conflict can't hang on its roles alone
    # (#910 review).
    on(branches, "feature", [(["flows", "publish"], FLOW)])
    on(branches, "main", [(["actors", "claude-editor"], UNSET)])
    merged = merged_feature(branches)
    [conflict] = merged.conflicts
    assert conflict.rule is not None
    assert "names the role editor as who does it, but nobody holds editor" in conflict.rule
    assert len(conflict.changes) == 2


# A person's step's role (person-steps design D2)


def test_taking_the_role_from_its_last_person_is_refused_naming_the_step(repo: Repo) -> None:
    _set(
        repo,
        [
            (["actors", "claude-editor", "roles"], []),
            (["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]}),
        ],
    )
    error = _refused(repo, [(["people", "sam", "roles"], [])])
    assert "flows.publish.steps.review.performer" in error.problem
    assert "nobody holds editor" in error.problem
    assert "troupe config set --json people.<handle>.roles='[\"editor\"]'" in error.fix


def test_handing_a_person_steps_role_over_in_one_change_is_taken(repo: Repo) -> None:
    _set(
        repo,
        [
            (["actors", "claude-editor", "roles"], []),
            (["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]}),
        ],
    )
    _set(repo, [(["people", "sam", "roles"], []), (["people", "ada", "roles"], ["editor"])])
    text = (repo.path / ".troupe" / "people" / "ada.yaml").read_text("utf-8")
    assert "roles:\n  - editor\n" in text


def test_naming_a_role_while_its_last_person_gives_it_up_on_another_branch_conflicts(
    tmp_path: Path,
) -> None:
    made = make_repo(tmp_path)
    branched(
        made,
        [
            (["roles", "editor"], EDITOR),
            (["actors", "writer"], ACTOR),
            (["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]}),
        ],
    )
    on(made, "feature", [(["flows", "publish"], FLOW)])
    on(made, "main", [(["people", "sam", "roles"], [])])
    merged = merged_feature(made)
    [conflict] = merged.conflicts
    assert conflict.rule is not None
    assert "nobody holds editor" in conflict.rule
    assert len(conflict.changes) == 2
