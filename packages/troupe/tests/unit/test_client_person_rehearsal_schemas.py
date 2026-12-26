"""A person's step in a flow's rehearsal: what perform-result's schema accepts and refuses (spec:
person-steps; person-steps design D8). Real rehearsals are validated against it in
test_person_steps_integration.py and test_person_step_shapes_integration.py."""

from typing import Any

import pytest

from client_schemas import is_valid

RESULT = "perform-result.schema.json"
HASH = "sha256:" + "ab" * 32
ENDS: dict[str, Any] = {"ends": "failed"}
VISITS = {"limit": 10, "source": "default"}
REVIEWED: dict[str, Any] = {"approve": {"lands": True}, "failed": ENDS, "timeout": ENDS}
"""A person's step's exits, as a rehearsal naming its id shows them."""
PERSON: dict[str, Any] = {
    "role": "editor",
    "holders": ["sam"],
    "config": [HASH],
    "direction": {"hash": HASH, "length": 9},
    "timeout": {"timeout": 86400, "timeoutSource": "step"},
    "step": "review",
    "exits": REVIEWED,
    "visits": VISITS,
}
"""A person's step as a flow's rehearsal shows it: its role and who holds it, what it's told,
and its deadline, with no actor, runner, stage or workspace (person-steps design D8)."""
WORKSPACE: dict[str, Any] = {"kind": "worktree", "base": "c0ffee" + "0" * 34}
ACTOR_STEP: dict[str, Any] = {
    "actor": "writer",
    "runner": "scripted",
    "stage": {
        "name": "local",
        "effects": "unenforced",
        "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
    },
    "effectCheck": {"kind": "none"},
    "effects": {"write": ["**"], "delete": [], "move": []},
    "config": [HASH],
    "workspace": WORKSPACE,
    "step": "write",
    "next": "review",
    "exits": {"done": {"step": "review"}, "failed": ENDS, "timeout": ENDS},
    "visits": VISITS,
}
"""An agent's step before a person's, as a flow's rehearsal shows it."""


def person_flow(first: dict[str, Any], *steps: dict[str, Any]) -> dict[str, Any]:
    """A rehearsal of flow publish, whose fields are ``first``'s, starting there."""
    return {
        "rehearsal": {
            **first,
            "flow": "publish",
            "start": first["step"],
            "steps": [first, *steps],
        }
    }


def without(data: dict[str, Any], key: str) -> dict[str, Any]:
    """``data`` without ``key``."""
    return {k: v for k, v in data.items() if k != key}


ACCEPTED = [
    (person_flow(PERSON), "a person's step's rehearsal, as a flow's first step, with its deadline"),
    (
        person_flow({**PERSON, "holders": []}),
        "a person's step's rehearsal with nobody named, as with no people configured",
    ),
    (person_flow(without(PERSON, "timeout")), "a person's step's rehearsal with no deadline"),
    (person_flow(without(PERSON, "direction")), "a person's step's rehearsal told nothing"),
    (person_flow(ACTOR_STEP, PERSON), "a person's step's rehearsal as a later step of a flow's"),
]

REFUSED = [
    (person_flow({**PERSON, "actor": "writer"}), "a person's step's rehearsal naming an actor"),
    (person_flow({**PERSON, "runner": "scripted"}), "a person's step's rehearsal naming a runner"),
    (
        person_flow({**PERSON, "workspace": WORKSPACE}),
        "a person's step's rehearsal naming a workspace",
    ),
    (
        person_flow(without(PERSON, "holders")),
        "a person's step's rehearsal that doesn't say who holds its role",
    ),
    (person_flow(without(PERSON, "config")), "a person's step's rehearsal without its config"),
    (
        person_flow(ACTOR_STEP, {**PERSON, "actor": "writer"}),
        "a flow's later person step's rehearsal naming an actor",
    ),
    (
        person_flow({**ACTOR_STEP, "holders": ["sam"]}, PERSON),
        "an actor's rehearsal saying who holds a role",
    ),
    (
        {"rehearsal": {"tool": {"name": "wait", "inputs": {}}, "holders": ["sam"]}},
        "a tool's rehearsal saying who holds a role",
    ),
]


@pytest.mark.parametrize(("value", "label"), ACCEPTED, ids=[a[1] for a in ACCEPTED])
def test_the_schema_accepts(value: dict[str, Any], label: str) -> None:
    assert is_valid(value, RESULT), label


@pytest.mark.parametrize(("value", "label"), REFUSED, ids=[r[1] for r in REFUSED])
def test_the_schema_refuses(value: dict[str, Any], label: str) -> None:
    assert not is_valid(value, RESULT), label
