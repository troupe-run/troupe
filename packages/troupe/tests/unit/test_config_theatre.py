"""The theatre config kind: its checks, its file, and that it names no entity (spec: config,
"Config's kinds are actors and runtimes", "The theatre holds theatre-wide settings"; config-files,
"The theatre's settings are projected to their own file"; questions design D8)."""

import json
from typing import Any

import pytest

from protocol_schemas import ROOT, check_error
from troupe.core.config.changes import UNSET, apply, change
from troupe.core.config.kinds import THEATRE_FILE, check, file_kind, problems
from troupe.core.config.moves import refuse_move
from troupe.core.config.projection import THEATRE_FIELD_ORDER, render, render_theatre
from troupe.core.errors import TroupeError
from troupe.core.questions import ROLES

DIRECTOR: dict[str, Any] = {"theatre": {"questions": {"to": "director"}}}
SCHEMA = json.loads((ROOT / "protocol/schemas/config/theatre.schema.json").read_text())
MARKER = "marker-role-zz"


def _refused(config: dict[str, Any]) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        check(config)
    assert caught.value.code == "config.invalid"
    check_error(caught.value.to_data())
    return caught.value


# Requirement: Config's kinds are actors and runtimes


def test_a_kind_that_doesnt_exist_is_refused_naming_every_kind() -> None:
    error = _refused({"services": {"openai": {"endpoint": "https://x.example"}}})
    assert error.details["path"] == ["services"]
    assert "the kinds are: actors, runtimes, flows, sources, roles, theatre" in error.problem


# Requirement: The theatre holds theatre-wide settings


def test_the_theatres_role_for_questions_is_valid() -> None:
    assert problems(DIRECTOR) == []


def test_a_theatre_with_no_settings_is_valid() -> None:
    assert problems({"theatre": {}}) == []


def test_a_role_that_cant_be_asked_is_refused_naming_the_path_and_director_not_the_value() -> None:
    error = _refused({"theatre": {"questions": {"to": MARKER}}})
    assert error.details["path"] == ["theatre", "questions", "to"]
    assert "director" in error.problem
    assert MARKER not in f"{error.problem} {error.fix}"


@pytest.mark.parametrize(
    ("theatre", "path"),
    [
        ({"colour": "blue"}, ["theatre", "colour"]),
        ({"questions": {"to": "director", "when": "now"}}, ["theatre", "questions", "when"]),
    ],
)
def test_a_setting_the_theatre_doesnt_have_is_refused_naming_it(
    theatre: dict[str, Any], path: list[str]
) -> None:
    error = _refused({"theatre": theatre})
    assert error.details["path"] == path


@pytest.mark.parametrize("theatre", ["director", ["director"], {"questions": "director"}])
def test_a_theatre_of_the_wrong_shape_is_refused_naming_where(theatre: object) -> None:
    error = _refused({"theatre": theatre})
    assert error.details["path"][0] == "theatre"


def test_the_schema_key_is_troupes_to_write_never_set() -> None:
    error = _refused({"theatre": {"$schema": "https://example.com/mine.json"}})
    assert error.details["path"] == ["theatre", "$schema"]


def test_setting_and_unsetting_the_role_is_a_change_like_any_other() -> None:
    entries = change({}, [(("theatre", "questions", "to"), "director")])
    after = apply({}, entries)
    assert after == DIRECTOR
    unset = apply(after, change(after, [(("theatre", "questions", "to"), UNSET)]))
    assert unset.get("theatre", {}).get("questions", {}).get("to") is None
    assert problems(unset) == []


@pytest.mark.parametrize(
    ("new", "old"),
    [
        (("theatre", "stage"), ("theatre", "questions")),
        (("actors", "theatre"), ("theatre", "questions")),
        (("theatre",), ("theatre",)),
    ],
)
def test_the_theatre_names_no_entity_so_it_isnt_renamed(
    new: tuple[str, ...], old: tuple[str, ...]
) -> None:
    with pytest.raises(TroupeError) as caught:
        refuse_move(DIRECTOR, new, old)
    assert caught.value.code == "config.move-not-entity"


def test_the_roles_a_theatre_can_name_are_the_roles_a_question_can_be_for() -> None:
    question = json.loads((ROOT / "protocol/schemas/question.schema.json").read_text())
    to = SCHEMA["properties"]["questions"]["properties"]["to"]
    resolved = question["$defs"]["role"] if "$ref" in to else to
    assert tuple(resolved["enum"]) == ROLES


# Requirement: The theatre's settings are projected to their own file


def test_the_theatres_file_names_its_schema_twice_and_holds_the_role() -> None:
    text = render(DIRECTOR)[THEATRE_FILE].decode()
    assert text.startswith("# yaml-language-server: $schema=")
    assert text.count("config/theatre.schema.json") == 2
    assert "questions:\n  to: director\n" in text
    assert render(DIRECTOR)[THEATRE_FILE] == render_theatre(DIRECTOR["theatre"])


@pytest.mark.parametrize("config", [{}, {"theatre": {}}])
def test_a_theatre_with_no_settings_has_no_file(config: dict[str, Any]) -> None:
    assert THEATRE_FILE not in render(config)


def test_the_theatres_field_order_is_the_schemas() -> None:
    assert tuple(SCHEMA["properties"]) == THEATRE_FIELD_ORDER


def test_the_theatres_file_is_a_known_kind_and_only_at_the_top() -> None:
    kind = file_kind(THEATRE_FILE)
    assert kind is not None
    assert kind.kind == "theatre"
    actor = file_kind("actors/theatre.yaml")
    assert actor is not None
    assert actor.kind == "actors"
    assert file_kind("theatre.yml") is None
    assert file_kind("flows/theatre.yaml") is not None


def test_the_theatres_file_holds_its_wait_for_settings_after_its_questions() -> None:
    # A wait-for's own limit group (wait-for design D9).
    both = {"theatre": {"waitFor": {"timeout": "2h"}, "questions": {"to": "director"}}}
    text = render(both)[THEATRE_FILE].decode()
    assert text.index("questions:\n  to: director\n") < text.index("waitFor:\n  timeout: 2h\n")
