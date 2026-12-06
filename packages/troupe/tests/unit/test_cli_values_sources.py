"""How `troupe config set` types a value at a source's path, from the source schema (spec: sources;
config-commands, "Command-line values are typed by the schema")."""

import pytest

from troupe.cli import values


@pytest.mark.parametrize("path", [("sources",), ("sources", "github")])
def test_the_sources_and_a_source_are_groups(path: tuple[str, ...]) -> None:
    assert values.kinds_at(path, None) == {"object"}


def test_a_sources_endpoint_is_a_string() -> None:
    assert values.kinds_at(("sources", "github", "endpoint"), None) == {"string"}


def test_a_sources_credential_is_a_group_and_its_login_a_string() -> None:
    assert values.kinds_at(("sources", "github", "credential"), None) == {"object"}
    assert values.kinds_at(("sources", "github", "credential", "login"), None) == {"string"}


def test_a_field_the_source_schema_doesnt_define_has_no_single_type() -> None:
    assert values.kinds_at(("sources", "github", "token"), None) == set()


def test_a_kind_config_doesnt_have_has_no_single_type_even_on_its_own() -> None:
    assert values.kinds_at(("bogus",), None) == set()
