"""How `troupe config set` types a value at a role's path, from the role schema, and what `troupe
config mv` says it renames (spec: roles, "A role is declared in config with a description";
config-renames, "Only a whole actor, runtime, flow, role or person can be renamed")."""

import argparse

import pytest

from troupe.cli import table, values


@pytest.mark.parametrize("path", [("roles",), ("roles", "qa")])
def test_the_roles_and_a_role_are_groups(path: tuple[str, ...]) -> None:
    assert values.kinds_at(path, None) == {"object"}


def test_a_roles_description_is_text() -> None:
    assert values.kinds_at(("roles", "qa", "description"), None) == {"string"}


def test_a_field_a_role_cant_hold_has_no_type() -> None:
    assert values.kinds_at(("roles", "qa", "holders"), None) == set()


def test_a_theatre_setting_is_typed_from_the_theatre_schema() -> None:
    assert values.kinds_at(("theatre", "questions"), None) == {"object"}


def test_config_mv_names_every_kind_it_renames() -> None:
    def wide(prog: str) -> argparse.HelpFormatter:  # one line per argument, whatever the terminal
        return argparse.HelpFormatter(prog, width=200)

    parser = argparse.ArgumentParser(prog="troupe config mv", formatter_class=wide)
    table._configure_mv(parser)
    text = parser.format_help()
    assert "troupe config mv [-h] [--reason REASON] [--rehearse] old new" in text
    assert "the actor, runtime, flow, role or person, such as actors.tester" in text
