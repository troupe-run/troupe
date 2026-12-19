"""The roles config kind: what a role must hold, its file, and what a rename of one may do (spec:
roles; config, "Config's kinds are actors and runtimes"; config-files, "Each role in config is
projected to its own file", "Role files are a known kind"; config-renames, "The built-in director's
name is never renamed to or from", "A role's rename carries the approvers that name it";
config-hand-edits, "A role's file moved by hand is renamed like any entity's"; roles-config design
D2, D3, D5, D6; gates-to-roles design D6)."""

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from config_files_shared import CONFIG, _theatre
from protocol_schemas import PROTOCOL_BASE, SCHEMAS, load, validator_for
from troupe.core import schemas
from troupe.core.config.changes import Rename, apply, change, value_hash
from troupe.core.config.kinds import Problem, file_kind, problems
from troupe.core.config.moves import files_of, pair_moves, refuse_move
from troupe.core.config.projection import ROLE_FIELD_ORDER, file_hash, flush, render
from troupe.core.config.reading import FileValues
from troupe.core.config.role_checks import NEEDS_DESCRIPTION, role_problems
from troupe.core.errors import TroupeError

ROLE_FILE = validator_for(PROTOCOL_BASE + "config/role.schema.json")
QA = {"description": "Checks behaviour before release"}


def _problems(roles: object, typed: list[tuple[str, ...]] | None = None) -> list[Problem]:
    return problems({"roles": roles}, typed=typed)


def _paths(roles: object) -> list[tuple[str, ...]]:
    return [problem.path for problem in _problems(roles)]


# Requirement: A role is declared in config with a description


def test_a_role_with_a_description_is_valid() -> None:
    assert _problems({"qa": QA}) == []


def test_a_roles_name_that_isnt_one_is_refused_naming_the_rule() -> None:
    [problem] = _problems({"Q_A": QA})
    assert problem.path == ("roles", "Q_A")
    assert problem.rule == (
        "'Q_A' isn't a role name: lowercase letters, digits and -, starting with a letter, at "
        "most 64"
    )


def test_a_bad_name_from_inside_a_value_is_named_by_roles_never_itself() -> None:
    [problem] = _problems({"Q_A": QA}, typed=[("roles",)])
    assert problem.path == ("roles",)
    assert "Q_A" not in problem.rule
    assert "a role whose name isn't one" in problem.rule


def test_a_role_that_is_a_value_is_refused_as_not_a_group() -> None:
    [problem] = _problems({"qa": "Checks"})
    assert (problem.path, problem.rule) == (
        ("roles", "qa"),
        "a role is a group of values, not a value",
    )


def test_roles_that_arent_a_group_are_refused() -> None:
    [problem] = _problems("qa")
    assert (problem.path, problem.rule) == (("roles",), "it must be a group of roles, not a value")


def test_a_schema_line_in_config_is_refused_as_written_by_troupe() -> None:
    [problem] = _problems({"qa": {**QA, "$schema": "config/role.schema.json"}})
    assert problem.path == ("roles", "qa", "$schema")
    assert problem.rule == "$schema is written by troupe, never set"


# Requirement: A role without a description is refused


@pytest.mark.parametrize(
    "description",
    [
        pytest.param("", id="empty"),
        pytest.param("   ", id="spaces"),
        pytest.param("\t\n", id="tab"),
    ],
)
def test_a_blank_description_is_refused_once_in_the_roles_own_words(description: str) -> None:
    [problem] = _problems({"qa": {"description": description}})
    assert problem.path == ("roles", "qa", "description")
    assert (
        problem.rule
        == NEEDS_DESCRIPTION
        == ("a role needs a description of what it's for in this theatre")
    )
    assert problem.fix == (
        'Set roles.qa.description to what the role is for, such as "Checks behaviour before '
        'release".'
    )


def test_a_role_with_only_another_field_is_refused_for_both() -> None:
    found = _problems({"qa": {"summary": "Checks behaviour"}})
    assert [(p.path, p.rule) for p in found] == [
        (("roles", "qa", "description"), NEEDS_DESCRIPTION),
        (("roles", "qa", "summary"), "there's no such field: the role schema doesn't define it"),
    ]


def test_another_field_from_inside_a_value_is_never_repeated() -> None:
    found = _problems({"qa": {"summary": "Checks behaviour"}}, typed=[("roles", "qa")])
    assert [p.path for p in found] == [("roles", "qa"), ("roles", "qa", "description")]
    assert all("summary" not in p.rule and "summary" not in p.fix for p in found)


def test_a_description_that_isnt_text_is_refused_by_the_schema() -> None:
    [problem] = _problems({"qa": {"description": 3}})
    assert problem.path == ("roles", "qa", "description")
    assert problem.rule == "it must be a string, not a number (the role schema)"


# Requirement: A role's shape doesn't say who can hold it


@pytest.mark.parametrize("field", ["holders", "people", "agents", "kind"])
def test_a_field_saying_who_holds_a_role_is_refused(field: str) -> None:
    assert _paths({"qa": {**QA, field: ["sam"]}}) == [("roles", "qa", field)]


def test_the_role_schema_holds_only_a_description() -> None:
    schema = load(SCHEMAS / "config" / "role.schema.json")
    assert list(schema["properties"]) == ["$schema", "description"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["description"]


# Requirement: director is built in


def test_director_overridden_with_a_description_is_valid() -> None:
    assert _problems({"director": {"description": "Signs off each release"}}) == []


def test_director_overridden_blank_is_refused() -> None:
    assert _paths({"director": {"description": " "}}) == [("roles", "director", "description")]


# Requirement: troupe is reserved


def test_declaring_troupe_is_refused_naming_it_as_troupes_automatic_approver() -> None:
    [problem] = _problems({"troupe": {"description": "Automatic checks"}})
    assert problem.path == ("roles", "troupe")
    assert problem.rule == (
        "troupe is reserved: it's troupe's own automatic approver, never a role config declares"
    )
    assert problem.fix == "Unset roles.troupe, and give the role another name."


def test_troupe_from_inside_a_value_is_named_by_roles() -> None:
    [problem] = role_problems("troupe", QA, typed=[("roles",)])
    assert problem.path == ("roles",)
    assert problem.rule.startswith("it holds a role named troupe, which is reserved")
    assert problem.fix == "Set roles without it, and give the role another name."


def test_troupe_is_refused_whatever_it_holds() -> None:
    assert _paths({"troupe": "x"}) == [("roles", "troupe")]


# Requirement: Each role in config is projected to its own file


def test_a_roles_file_holds_its_schema_lines_and_description_and_nothing_else() -> None:
    files = render({"roles": {"qa": QA}})
    url = f"https://troupe.run/protocol/{schemas.protocol_major()}/config/role.schema.json"
    assert files["roles/qa.yaml"].decode("utf-8") == (
        f"# yaml-language-server: $schema={url}\n$schema: {url}\n"
        "description: Checks behaviour before release\n"
    )


def test_director_has_no_file_unless_config_overrides_it() -> None:
    assert not any(path.startswith("roles/") for path in render({}))
    files = render({"roles": {"director": {"description": "Signs off"}}})
    assert [path for path in files if path.startswith("roles/")] == ["roles/director.yaml"]


def test_no_roles_in_config_means_no_roles_directory(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    assert not (theatre / ".troupe" / "roles").exists()


def test_a_removed_roles_file_is_removed(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    config: dict[str, Any] = {"roles": {"qa": QA}}
    flush(theatre, config, {})
    written = theatre / ".troupe" / "roles" / "qa.yaml"
    assert written.is_file()
    recorded = {path: frozenset({file_hash(data)}) for path, data in render(config).items()}
    flush(theatre, {}, recorded)
    assert not written.exists()


def test_a_written_role_file_validates_against_its_schema() -> None:
    data = YAML(typ="safe", pure=True).load(render({"roles": {"qa": QA}})["roles/qa.yaml"])
    ROLE_FILE.validate(data)
    assert list(data) == ["$schema", "description"]


def test_the_role_files_fields_are_every_field_its_schema_defines_in_its_order() -> None:
    schema = load(SCHEMAS / "config" / "role.schema.json")
    assert list(ROLE_FIELD_ORDER) == list(schema["properties"])


# Requirement: Role files are a known kind


def test_a_role_file_is_a_known_kind() -> None:
    found = file_kind("roles/qa.yaml")
    assert found is not None
    assert (found.kind, found.holds) == ("roles", "fields")
    assert file_kind("roles/qa.md") is None


def test_a_stray_file_among_roles_is_refused_naming_it(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    (theatre / ".troupe" / "roles").mkdir()
    (theatre / ".troupe" / "roles" / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        flush(theatre, CONFIG, {})
    assert caught.value.code == "config.unknown-file"
    assert caught.value.details["paths"] == [".troupe/roles/notes.txt"]


# Requirement: The built-in director's name is never renamed to or from


def _refused(config: dict[str, Any], path: tuple[str, ...], source: tuple[str, ...]) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        refuse_move(config, path, source)
    return caught.value


def test_renaming_directors_override_is_refused_naming_director() -> None:
    config = {"roles": {"director": {"description": "Signs off"}}}
    error = _refused(config, ("roles", "lead"), ("roles", "director"))
    assert error.code == "config.move-built-in"
    assert error.details == {
        "path": ["roles", "lead"],
        "from": ["roles", "director"],
        "role": "director",
    }
    assert error.problem.startswith("director is troupe's built-in role")


def test_renaming_onto_director_is_refused() -> None:
    error = _refused({"roles": {"qa": QA}}, ("roles", "director"), ("roles", "qa"))
    assert error.code == "config.move-built-in"
    assert error.details["role"] == "director"


def test_renaming_a_role_to_an_actor_is_refused_as_keeping_its_kind() -> None:
    error = _refused({"roles": {"qa": QA}}, ("actors", "qa"), ("roles", "qa"))
    assert error.code == "config.move-not-entity"
    assert error.details["rule"] == "a rename keeps its kind"


def test_renaming_a_role_to_a_free_name_isnt_refused() -> None:
    refuse_move({"roles": {"qa": QA}}, ("roles", "quality"), ("roles", "qa"))


# Requirement: A role's file moved by hand is renamed like any entity's


def _arrived(name: str, values: dict[str, Any]) -> FileValues:
    return FileValues(f"roles/{name}.yaml", ("roles", name), "fields", values)


def test_a_roles_file_is_its_yaml_under_roles() -> None:
    assert files_of("roles", "qa") == ("roles/qa.yaml",)


def test_a_role_moved_by_hand_is_paired_as_a_rename() -> None:
    pairs, notices = pair_moves({"roles": {"qa": QA}}, [_arrived("quality", QA)], ["roles/qa.yaml"])
    assert [(p.kind, p.old, p.new) for p in pairs] == [("roles", "qa", "quality")]
    assert notices == []


@pytest.mark.parametrize(
    ("config", "arrived", "removed"),
    [
        pytest.param({"roles": {"director": QA}}, "lead", "director", id="from director"),
        pytest.param({"roles": {"qa": QA}}, "director", "qa", id="onto director"),
    ],
)
def test_a_move_to_or_from_directors_file_is_not_paired_and_says_why(
    config: dict[str, Any], arrived: str, removed: str
) -> None:
    pairs, notices = pair_moves(config, [_arrived(arrived, QA)], [f"roles/{removed}.yaml"])
    assert pairs == []
    [notice] = notices
    assert notice.code == "config.move-not-detected"
    assert notice.details["reason"] == "built-in"
    assert "a built-in role's name is never renamed to or from" in notice.problem


def test_every_role_in_the_wrong_is_named_not_only_the_last() -> None:
    assert _paths({"a": {}, "b": {}}) == [
        ("roles", "a", "description"),
        ("roles", "b", "description"),
    ]


@pytest.mark.parametrize(
    ("config", "path", "source", "words"),
    [
        pytest.param(
            {"roles": {"qa": QA}},
            ("actors", "qa"),
            ("roles", "qa"),
            "roles.qa is a role and actors.qa would be an actor",
            id="role to actor",
        ),
        pytest.param(
            {"flows": {"review": {"steps": [{"actor": "tester"}]}}},
            ("runtimes", "review"),
            ("flows", "review"),
            "flows.review is a flow and runtimes.review would be a runtime",
            id="flow to runtime",
        ),
    ],
)
def test_a_rename_across_kinds_names_both_kinds(
    config: dict[str, Any], path: tuple[str, ...], source: tuple[str, ...], words: str
) -> None:
    assert words in _refused(config, path, source).problem


# spec: config-renames. Requirement: A role's rename carries the approvers that name it
# (gates-to-roles design D6)

SCRIPTED: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
}
QUALITY = (("roles", "quality"), Rename(("roles", "qa")))


def _carried(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The entries a rename carries, without the rename's own."""
    return [entry for entry in entries if "renamedFrom" not in entry]


def _with_approvers(**actors: list[str]) -> dict[str, Any]:
    return {
        "roles": {"qa": QA},
        "actors": {name: {**SCRIPTED, "approvers": list(a)} for name, a in actors.items()},
    }


def test_a_roles_rename_sets_each_actors_approvers_that_name_it_in_place() -> None:
    whole = _with_approvers(tester=["troupe", "qa"], writer=["troupe", "director"])
    entries = change(whole, [QUALITY])
    assert _carried(entries) == [
        {
            "path": ["actors", "tester", "approvers"],
            "before": value_hash(["troupe", "qa"]),
            "after": ["troupe", "quality"],
        }
    ]
    after = apply(whole, entries)
    assert after["actors"]["tester"]["approvers"] == ["troupe", "quality"]
    assert after["actors"]["writer"]["approvers"] == ["troupe", "director"]
    assert problems(after) == []


def test_a_roles_rename_sets_a_flows_steps_whose_approvers_name_it() -> None:
    steps = [{"actor": "writer"}, {"actor": "writer", "approvers": ["qa"]}]
    whole = {
        **_with_approvers(writer=["troupe", "director"]),
        "flows": {"review": {"steps": steps}},
    }
    entries = change(whole, [QUALITY])
    renamed = [{"actor": "writer"}, {"actor": "writer", "approvers": ["quality"]}]
    assert _carried(entries) == [
        {"path": ["flows", "review", "steps"], "before": value_hash(steps), "after": renamed}
    ]
    assert problems(apply(whole, entries)) == []


def test_a_roles_rename_sets_nothing_on_an_actor_or_flow_naming_another_role() -> None:
    steps = [{"actor": "writer", "approvers": ["director"]}]
    whole = {
        **_with_approvers(writer=["troupe", "director"]),
        "flows": {"review": {"steps": steps}},
    }
    [rename] = change(whole, [QUALITY])
    assert rename["renamedFrom"] == ["roles", "qa"]
    assert _carried([rename]) == []
