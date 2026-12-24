"""discard's result naming the person steps' branches it deleted or kept: what its schema accepts
and refuses (person-steps design D5). The rest of discard's result is in test_client_schemas.py;
real results are validated against it in test_person_steps_integration.py."""

from typing import Any

import pytest

from client_schemas import is_valid

RESULT = "discard-result.schema.json"
RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"
DISCARDED: dict[str, Any] = {"run": RUN, "rehearsed": False, "notices": []}

ACCEPTED = [
    (
        {
            **DISCARDED,
            "worktree": ".troupe/local/worktrees/x",
            "branches": [
                {"name": f"troupe/{RUN}/review-1", "deleted": True},
                {"name": f"troupe/{RUN}/edit-2", "deleted": False},
            ],
        },
        "a discard that deleted one person step's branch and kept another",
    ),
]

REFUSED = [
    ({**DISCARDED, "branches": []}, "an empty branches list, which leaving it out says"),
    (
        {**DISCARDED, "branches": [{"name": f"troupe/{RUN}/review-1"}]},
        "a person step's branch that doesn't say whether it was deleted",
    ),
    (
        {**DISCARDED, "branches": [{"name": "", "deleted": True}]},
        "a branch with no name",
    ),
]


@pytest.mark.parametrize(("value", "label"), ACCEPTED, ids=[a[1] for a in ACCEPTED])
def test_the_schema_accepts(value: dict[str, Any], label: str) -> None:
    assert is_valid(value, RESULT), label


@pytest.mark.parametrize(("value", "label"), REFUSED, ids=[r[1] for r in REFUSED])
def test_the_schema_refuses(value: dict[str, Any], label: str) -> None:
    assert not is_valid(value, RESULT), label
