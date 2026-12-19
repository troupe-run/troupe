"""The client protocol's lineage parts agree with lineage.schema.json: an actor, and the person a
human mapped to (spec: client-protocol; lineage, "A human actor names the person it maps to";
lineage-person design D1)."""

from typing import Any

import pytest

from event_schemas import is_valid, lineage
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

ACCEPTED = [
    {"kind": "system", "id": "core@build-01"},
    {"kind": "human", "id": "ada@example.com", "source": "vcs"},
    {"kind": "unknown"},
    {"kind": "agent", "id": "tester", "source": "troupe"},
    {
        "kind": "human",
        "id": "Ada@Example.com",
        "source": "vcs",
        "person": {"kind": "person", "handle": "ada"},
    },
    {"kind": "human", "id": "bob@example.com", "source": "env", "person": {"kind": "none"}},
]
REFUSED = [
    {"kind": "system", "id": "core@build-01", "source": "troupe"},
    {"kind": "system"},
    {"kind": "human", "id": "ada@example.com"},
    {"kind": "unknown", "id": "ada"},
    {"kind": "agent", "id": "tester", "source": "troupe", "person": {"kind": "none"}},
    {"kind": "system", "id": "core@build-01", "person": {"kind": "none"}},
    {"kind": "human", "id": "a@b.c", "source": "vcs", "person": {"kind": "person"}},
    {"kind": "human", "id": "a@b.c", "source": "vcs", "person": {"kind": "none", "handle": "a"}},
    {"kind": "human", "id": "a@b.c", "source": "vcs", "person": {"kind": "who"}},
    {"kind": "human", "id": "a@b.c", "source": "vcs", "person": {"kind": "person", "handle": "A"}},
    {"kind": "human", "id": "a@b.c", "source": "vcs", "person": None},
]


@pytest.mark.parametrize("actor", ACCEPTED)
def test_an_actor_the_lineage_schema_accepts_parses_and_serialises_back(
    actor: dict[str, Any],
) -> None:
    assert is_valid(lineage(actor=actor), "lineage.schema.json")
    assert m.ActorData.from_data(actor).to_data() == actor


@pytest.mark.parametrize("actor", REFUSED)
def test_an_actor_the_lineage_schema_refuses_is_refused(actor: dict[str, Any]) -> None:
    assert not is_valid(lineage(actor=actor), "lineage.schema.json")
    with pytest.raises(ProtocolError):
        m.ActorData.from_data(actor)


@pytest.mark.parametrize(
    ("actor", "said"),
    [
        ({"kind": "unknown", "id": "ada"}, "an unknown actor has only a kind"),
        ({"kind": "system"}, "a system actor has an id and no source"),
        (
            {"kind": "human", "id": "ada@example.com"},
            "a human or agent actor has an id and a source",
        ),
        (
            {"kind": "agent", "id": "tester", "source": "troupe", "person": {"kind": "none"}},
            "only a human actor names a person",
        ),
    ],
)
def test_a_refused_actor_says_where_and_why(actor: dict[str, Any], said: str) -> None:
    with pytest.raises(ProtocolError) as caught:
        m.ActorData.from_data(actor)
    assert str(caught.value) == f"ActorData: {said}"


@pytest.mark.parametrize(
    "person", [{"kind": "person"}, {"kind": "none", "handle": "ada"}], ids=["person", "none"]
)
def test_a_refused_person_says_where_and_why(person: dict[str, Any]) -> None:
    actor = {"kind": "human", "id": "a@b.c", "source": "vcs", "person": person}
    with pytest.raises(ProtocolError) as caught:
        m.ActorData.from_data(actor)
    assert str(caught.value) == "ActorData.person: a person has a handle, and none has none"


@pytest.mark.parametrize(
    "stage",
    [
        {"name": "local", "effects": "unenforced"},
        {
            "name": "docker",
            "effects": "enforced",
            "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
        },
    ],
    ids=["unenforced without", "enforced with"],
)
def test_a_stage_whose_allowance_doesnt_fit_its_effects_says_where_and_why(
    stage: dict[str, Any],
) -> None:
    with pytest.raises(ProtocolError) as caught:
        m.StageData.from_data(stage)
    assert str(caught.value) == (
        "StageData: allowedBy names what allowed it exactly when effects are unenforced"
    )
