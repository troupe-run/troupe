"""The store attaches the person config maps a human identity to when it resolves who is acting
(spec: lineage, "A human actor names the person it maps to"; lineage-person design D2, D3, D4).
The same scenarios in a git theatre, through the client, are in
integration/test_lineage_person.py."""

from pathlib import Path

import pytest

from configrecording import record_change
from storetesting import files_service
from troupe.core.identity import Identity, PersonMatch

BOB = {"TROUPE_ACTOR": "human:bob@example.com"}


def _people(tmp_path: Path) -> None:
    """``ada`` lists ada@example.com in another case."""
    record_change(files_service(tmp_path), [(["people", "ada", "emails"], ["Ada@Example.com"])])


def test_a_human_someone_lists_carries_their_person(tmp_path: Path) -> None:
    _people(tmp_path)
    assert files_service(tmp_path).identify() == Identity(
        kind="human", id="ada@example.com", source="env", person=PersonMatch("ada")
    )


def test_a_human_nobody_lists_carries_none(tmp_path: Path) -> None:
    _people(tmp_path)
    assert files_service(tmp_path, env=BOB).identify() == Identity(
        kind="human", id="bob@example.com", source="env", person=PersonMatch(None)
    )


def test_with_no_people_a_human_carries_no_person(tmp_path: Path) -> None:
    record_change(files_service(tmp_path), [(["roles", "qa", "description"], "Checks things")])
    assert files_service(tmp_path).identify().person is None


def test_an_agent_carries_no_person_though_someone_lists_its_id(tmp_path: Path) -> None:
    _people(tmp_path)
    agent = files_service(tmp_path, env={"TROUPE_ACTOR": "agent:ada@example.com"}).identify()
    assert agent == Identity(kind="agent", id="ada@example.com", source="env")


def test_the_person_is_what_config_says_when_the_identity_is_resolved(tmp_path: Path) -> None:
    store = files_service(tmp_path)
    assert store.identify().person is None
    _people(tmp_path)
    assert store.identify().person == PersonMatch("ada")


def test_the_stores_own_chain_is_asked(tmp_path: Path) -> None:
    # TROUPE_ACTOR is set, but the chain asks only the OS login.
    store = files_service(tmp_path, identity_chain=("os-login",))
    assert store.identify().source == "os-login"


@pytest.mark.parametrize("handle", ["ada", None])
def test_a_human_identity_may_carry_a_person(handle: str | None) -> None:
    person = PersonMatch(handle)
    assert Identity(kind="human", id="a@b.c", source="vcs", person=person).person == person
