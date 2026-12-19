"""How `troupe config set` types a value at a person's path, from the person schema, so a list is
read without --json (spec: people, "A person is declared in config by a handle"; people-config
design D5)."""

import pytest

from troupe.cli import values


@pytest.mark.parametrize("path", [("people",), ("people", "sam")])
def test_the_people_and_a_person_are_groups(path: tuple[str, ...]) -> None:
    assert values.kinds_at(path, None) == {"object"}


@pytest.mark.parametrize("field", ["emails", "roles"])
def test_a_persons_emails_and_roles_are_lists(field: str) -> None:
    assert values.kinds_at(("people", "sam", field), None) == {"array"}


def test_a_field_a_person_cant_hold_has_no_type() -> None:
    assert values.kinds_at(("people", "sam", "name"), None) == set()
