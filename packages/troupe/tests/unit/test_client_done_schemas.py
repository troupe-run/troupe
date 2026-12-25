"""The done method's schemas, and a person's step in a run summary: what each accepts and refuses
(spec: person-steps, "troupe done finishes a person step"; person-steps design D6, D9, D19). Real
done requests and results are validated against them in test_person_steps_integration.py."""

from typing import Any

import pytest

from client_schemas import is_valid

REQUEST = "done-request.schema.json"
DOING = "done-result.schema.json#/$defs/doing"
PERSON = "person-step.schema.json"
RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"
COMMIT = "4e1f2a7c9b3d5e6f708192a3b4c5d6e7f8091a2b"

ASKED: dict[str, Any] = {"run": RUN, "message": "Reads well"}
DID: dict[str, Any] = {
    "step": "review",
    "role": "editor",
    "by": "sam",
    "holder": True,
    "exit": "approve",
    "goes": "land",
    "branch": f"troupe/{RUN}/review-1",
    "added": 0,
    "modified": 1,
    "deleted": 0,
}
STOP: dict[str, Any] = {"step": "write", "visit": 2, "limit": 1, "chose": "amend"}


def _with(data: dict[str, Any], **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    return {**data, **changes}


def _without(data: dict[str, Any], key: str) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k != key}


ACCEPTED = [
    (REQUEST, ASKED, "a done with only its run and message"),
    (REQUEST, _with(ASKED, run=RUN[:8]), "a run by an 8-digit prefix"),
    (
        REQUEST,
        _with(ASKED, commit="my-review", exit="approve", override=True, rehearse=True),
        "a done with every option",
    ),
    (DOING, DID, "a rehearsed done of a step that changed nothing"),
    (DOING, _with(DID, commit=COMMIT, lands=True), "a rehearsed done whose landing applies"),
    (
        DOING,
        _with(DID, holder=False, lands=False, conflicts=["post.md"]),
        "an override whose landing would conflict",
    ),
    (DOING, _with(DID, exit="reject", goes="stop"), "an exit that stops the flow"),
    (
        DOING,
        _with(DID, exit="failed", goes="failed", visitLimit=STOP),
        "an override of a visit limit, failing the step",
    ),
    (PERSON, {"role": "editor"}, "a person's step before its worktree is made"),
    (
        PERSON,
        {"role": "editor", "base": COMMIT, "doneBy": "sam", "holder": True, "commit": COMMIT},
        "a person's step done with a commit",
    ),
]

REFUSED = [
    (REQUEST, _without(ASKED, "message"), "a done with no message"),
    (REQUEST, _with(ASKED, message=""), "an empty message"),
    (REQUEST, _without(ASKED, "run"), "a done naming no run"),
    (REQUEST, _with(ASKED, run=RUN[:7]), "a run prefix under 8 digits"),
    (REQUEST, _with(ASKED, exit="Approve"), "an exit that isn't a name"),
    (REQUEST, _with(ASKED, commit=""), "an empty commit"),
    (REQUEST, _with(ASKED, override="yes"), "an override that isn't a boolean"),
    (REQUEST, _with(ASKED, actor="sam"), "a field done doesn't take"),
    (DOING, _without(DID, "by"), "a rehearsed done naming nobody"),
    (DOING, _without(DID, "holder"), "a rehearsed done not saying whether they hold it"),
    (DOING, _with(DID, added=-1), "a negative count"),
    (DOING, _with(DID, conflicts=[]), "an empty list of conflicts"),
    (DOING, _with(DID, effects=[]), "a field a rehearsed done doesn't have"),
    (DOING, _with(DID, visitLimit=_without(STOP, "chose")), "a visit limit naming no exit chosen"),
    (PERSON, {}, "a person's step with no role"),
    (PERSON, {"role": "Editor"}, "a role that isn't a name"),
    (PERSON, {"role": "editor", "base": "4e1f2a7"}, "a short base"),
    (PERSON, {"role": "editor", "actor": "writer"}, "a person's step naming an actor"),
]


@pytest.mark.parametrize(("schema", "value", "label"), ACCEPTED, ids=[a[2] for a in ACCEPTED])
def test_the_schema_accepts(schema: str, value: dict[str, Any], label: str) -> None:
    assert is_valid(value, schema), label


@pytest.mark.parametrize(("schema", "value", "label"), REFUSED, ids=[r[2] for r in REFUSED])
def test_the_schema_refuses(schema: str, value: dict[str, Any], label: str) -> None:
    assert not is_valid(value, schema), label
