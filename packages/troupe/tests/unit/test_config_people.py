"""The people config kind: what a person must hold, their file, renames, and the notice for a person
with no emails (spec: people; config, "Config's kinds are actors and runtimes"; config-files, "Each
person in config is projected to its own file", "Person files are a known kind"; config-renames,
"Only a whole actor, runtime, flow, role or person can be renamed", "A role's rename carries the
people who hold it"; people-config design D2, D3, D4, D5, D6)."""

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from config_files_shared import CONFIG, _theatre
from protocol_schemas import PROTOCOL_BASE, SCHEMAS, load, validator_for
from troupe.core import schemas
from troupe.core.config.changes import RENAMED_FROM, Rename, apply, change, rename, value_hash
from troupe.core.config.kinds import Problem, file_kind, problems
from troupe.core.config.moves import files_of, pair_moves, refuse_move
from troupe.core.config.person_checks import unmatched_notices
from troupe.core.config.projection import PERSON_FIELD_ORDER, file_hash, flush, render
from troupe.core.config.reading import FileValues
from troupe.core.errors import TroupeError

PERSON_FILE = validator_for(PROTOCOL_BASE + "config/person.schema.json")
QA = {"description": "Checks behaviour before release"}
ADA = {"emails": ["ada@example.com", "ada@personal.dev"], "roles": ["director", "qa"]}
SAM = {"emails": ["sam@example.com"], "roles": ["qa"]}


def _problems(
    people: object, roles: object = None, typed: list[tuple[str, ...]] | None = None
) -> list[Problem]:
    config: dict[str, Any] = {"people": people, "roles": {"qa": QA} if roles is None else roles}
    if not config["roles"]:
        del config["roles"]
    return problems(config, typed=typed)


def _only(people: object, roles: object = None) -> Problem:
    [problem] = _problems(people, roles)
    return problem


# Requirement: A person is declared in config by a handle


def test_a_person_with_emails_and_declared_roles_is_valid() -> None:
    assert _problems({"ada": ADA, "sam": SAM}) == []


def test_a_handle_that_isnt_one_is_refused_naming_the_rule() -> None:
    problem = _only({"Sam_L": {"emails": ["sam@example.com"]}})
    assert problem.path == ("people", "Sam_L")
    assert problem.rule == (
        "'Sam_L' isn't a person's handle: lowercase letters, digits and -, starting with a "
        "letter, at most 64"
    )


def test_a_bad_handle_from_inside_a_value_is_named_by_people_never_itself() -> None:
    [problem] = _problems({"Sam_L": {"emails": ["sam@example.com"]}}, typed=[("people",)])
    assert problem.path == ("people",)
    assert "Sam_L" not in problem.rule
    assert "a person whose name isn't one" in problem.rule


def test_a_person_that_is_a_value_is_refused_as_not_a_group() -> None:
    problem = _only({"ada": "ada@example.com"})
    assert (problem.path, problem.rule) == (
        ("people", "ada"),
        "a person is a group of values, not a value",
    )


def test_people_that_arent_a_group_are_refused() -> None:
    problem = _only("ada")
    assert (problem.path, problem.rule) == (
        ("people",),
        "it must be a group of people, not a value",
    )


def test_a_field_a_person_doesnt_have_is_refused_naming_it() -> None:
    problem = _only({"sam": {"name": "Sam"}})
    assert problem.path == ("people", "sam", "name")


def test_a_schema_line_in_config_is_refused_as_written_by_troupe() -> None:
    problem = _only({"sam": {**SAM, "$schema": "config/person.schema.json"}})
    assert (problem.path, problem.rule) == (
        ("people", "sam", "$schema"),
        "$schema is written by troupe, never set",
    )


@pytest.mark.parametrize(("field", "value"), [("emails", "sam@example.com"), ("roles", "qa")])
def test_emails_or_roles_that_arent_a_list_are_refused_by_the_schema(
    field: str, value: str
) -> None:
    problem = _only({"sam": {field: value}})
    assert problem.path == ("people", "sam", field)
    assert value not in problem.rule


# Requirement: Only an email identifies a person


@pytest.mark.parametrize("bare", ["ada", "bob", "ada@", "@example.com", "ada @example.com"])
def test_a_value_that_isnt_an_email_is_refused_naming_it_and_asking_for_an_email(
    bare: str,
) -> None:
    problem = _only({"ada": {"emails": [bare]}})
    assert problem.path == ("people", "ada", "emails")
    assert problem.rule == (
        f"{bare} isn't an email: only an email identifies a person, since a bare name, such as an "
        "OS login or a service username, isn't unique"
    )
    assert problem.fix == (
        f"In people.ada.emails, list the email ada commits or answers as in place of {bare}, such "
        "as git's user.email or a host's no-reply address."
    )


def test_a_hosts_no_reply_address_is_an_email() -> None:
    assert _problems({"sam": {"emails": ["123+sam@users.noreply.github.com"]}}) == []


def test_each_bare_name_is_named_not_only_the_first() -> None:
    found = _problems({"ada": {"emails": ["ada", "ada@example.com", "a-l"]}})
    assert [problem.rule.split(" ")[0] for problem in found] == ["ada", "a-l"]


# Requirement: An email belongs to one person


def test_an_email_two_people_list_in_any_case_is_refused_naming_both_and_the_email() -> None:
    problem = _only(
        {"ada": {"emails": ["ada@example.com"]}, "sam": {"emails": ["Ada@Example.com"]}}
    )
    assert problem.path == ("people", "sam", "emails")
    assert problem.rule == (
        "Ada@Example.com is already ada's: an email identifies one person, so ada and sam can't "
        "both list it"
    )
    assert problem.related == (("people", "ada", "emails"),)


def test_an_email_one_person_lists_twice_is_refused_naming_it() -> None:
    problem = _only({"ada": {"emails": ["ada@example.com", "ADA@example.com"]}})
    assert problem.path == ("people", "ada", "emails")
    assert problem.rule == (
        "ADA@example.com is listed twice (emails are compared case-insensitively)"
    )


def test_a_bare_name_two_people_list_is_refused_once_each_as_not_an_email() -> None:
    found = _problems({"ada": {"emails": ["ada"]}, "sam": {"emails": ["ada"]}})
    assert [(p.path[1], p.rule.startswith("ada isn't an email")) for p in found] == [
        ("ada", True),
        ("sam", True),
    ]


# Requirement: A person with no emails is told they can't be matched


def test_a_person_with_no_emails_is_accepted() -> None:
    assert _problems({"lee": {"roles": ["qa"]}, "kim": {"emails": []}}) == []


def test_a_change_that_leaves_a_person_with_no_emails_gets_a_notice_naming_them() -> None:
    config = {"people": {"lee": {"roles": ["qa"]}}}
    [notice] = unmatched_notices(config, [{"path": ["people", "lee", "roles"], "after": ["qa"]}])
    assert notice.code == "config.person-unmatched"
    assert notice.details == {"person": "lee"}
    assert notice.problem == (
        "people.lee lists no emails, so nobody acting can be matched to lee: only an email "
        "identifies a person."
    )
    assert notice.fix == (
        "List the email lee commits or answers as: troupe config set "
        "'people.lee.emails=[\"<email>\"]'."
    )


def test_no_notice_for_a_person_the_change_doesnt_touch_or_who_has_an_email() -> None:
    config = {"people": {"lee": {"roles": ["qa"]}, "sam": SAM}}
    assert unmatched_notices(config, [{"path": ["people", "sam", "emails"], "after": []}]) == []
    assert unmatched_notices(config, [{"path": ["roles", "qa"], "before": "x"}]) == []


def test_a_person_removed_by_the_change_gets_no_notice() -> None:
    assert unmatched_notices({}, [{"path": ["people", "lee"], "before": "x"}]) == []


def test_a_renamed_person_with_no_emails_is_named_by_their_new_handle() -> None:
    config = {"people": {"lee-k": {"roles": ["qa"]}}}
    entry = {"path": ["people", "lee-k"], RENAMED_FROM: ["people", "lee"], "before": "x"}
    [notice] = unmatched_notices(config, [entry])
    assert notice.details == {"person": "lee-k"}


# Requirement: A person's roles are declared roles


def test_an_undeclared_role_is_refused_naming_it_and_the_declared_roles() -> None:
    problem = _only({"sam": {"roles": ["ops"]}})
    assert problem.path == ("people", "sam", "roles")
    assert problem.rule == "ops isn't a declared role (the roles are: director, qa)"
    assert problem.fix == (
        "Name a declared role in people.sam.roles, or declare ops first with troupe config set "
        'roles.ops.description="<what it\'s for>".'
    )
    assert problem.related == (("roles", "ops"),)


def test_troupe_as_a_role_is_refused_without_offering_to_declare_it() -> None:
    problem = _only({"sam": {"roles": ["troupe"]}})
    assert problem.rule == "troupe isn't a declared role (the roles are: director, qa)"
    assert problem.fix == "Name a declared role in people.sam.roles."


def test_a_role_that_isnt_a_name_is_refused_without_offering_to_declare_it() -> None:
    problem = _only({"sam": {"roles": ["Q A"]}})
    assert problem.rule.startswith("Q A isn't a declared role")
    assert problem.fix == "Name a declared role in people.sam.roles."
    assert problem.related == ()


def test_director_needs_no_declaring() -> None:
    assert _problems({"ada": {"roles": ["director"]}}, roles={}) == []


def test_a_role_listed_twice_is_refused_naming_it() -> None:
    problem = _only({"sam": {"roles": ["qa", "qa"]}})
    assert (problem.path, problem.rule) == (("people", "sam", "roles"), "qa is listed twice")


def test_removing_a_role_someone_holds_is_refused_naming_their_roles() -> None:
    problem = _only({"sam": SAM}, roles={})
    assert problem.path == ("people", "sam", "roles")
    assert problem.rule == "qa isn't a declared role (the roles are: director)"


# Requirement: Roles are advisory


def test_people_with_nobody_holding_director_are_accepted() -> None:
    assert _problems({"sam": SAM}) == []


def test_a_declared_role_nobody_holds_is_accepted() -> None:
    assert problems({"roles": {"qa": QA}, "people": {"ada": {"roles": ["director"]}}}) == []


# Requirement: Each person in config is projected to its own file


def test_a_persons_file_holds_its_schema_lines_then_emails_then_roles() -> None:
    files = render({"roles": {"qa": QA}, "people": {"ada": ADA}})
    url = f"https://troupe.run/protocol/{schemas.protocol_major()}/config/person.schema.json"
    assert files["people/ada.yaml"].decode("utf-8") == (
        f"# yaml-language-server: $schema={url}\n$schema: {url}\n"
        "emails:\n  - ada@example.com\n  - ada@personal.dev\nroles:\n  - director\n  - qa\n"
    )


def test_a_person_with_only_roles_has_no_emails_line() -> None:
    text = render({"people": {"lee": {"roles": ["director"]}}})["people/lee.yaml"].decode("utf-8")
    assert "emails" not in text
    assert text.endswith("roles:\n  - director\n")


def test_no_people_in_config_means_no_people_directory(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    assert not (theatre / ".troupe" / "people").exists()


def test_a_removed_persons_file_is_removed(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    config: dict[str, Any] = {"people": {"sam": {"emails": SAM["emails"]}}}
    flush(theatre, config, {})
    written = theatre / ".troupe" / "people" / "sam.yaml"
    assert written.is_file()
    recorded = {path: frozenset({file_hash(data)}) for path, data in render(config).items()}
    flush(theatre, {}, recorded)
    assert not written.exists()


def test_a_written_person_file_validates_against_its_schema() -> None:
    rendered = render({"roles": {"qa": QA}, "people": {"ada": ADA}})["people/ada.yaml"]
    data = YAML(typ="safe", pure=True).load(rendered)
    PERSON_FILE.validate(data)
    assert list(data) == ["$schema", "emails", "roles"]


def test_the_person_files_fields_are_every_field_its_schema_defines_in_its_order() -> None:
    schema = load(SCHEMAS / "config" / "person.schema.json")
    assert list(PERSON_FIELD_ORDER) == list(schema["properties"])


# Requirement: Person files are a known kind


def test_a_person_file_is_a_known_kind() -> None:
    found = file_kind("people/ada.yaml")
    assert found is not None
    assert (found.kind, found.holds) == ("people", "fields")
    assert file_kind("people/ada.md") is None


def test_a_stray_file_among_people_is_refused_naming_it(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    (theatre / ".troupe" / "people").mkdir()
    (theatre / ".troupe" / "people" / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        flush(theatre, CONFIG, {})
    assert caught.value.code == "config.unknown-file"
    assert caught.value.details["paths"] == [".troupe/people/notes.txt"]


# Requirement: Only a whole actor, runtime, flow, role or person can be renamed


def _refused(config: dict[str, Any], path: tuple[str, ...], source: tuple[str, ...]) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        refuse_move(config, path, source)
    return caught.value


def test_renaming_a_person_to_a_free_handle_isnt_refused() -> None:
    refuse_move({"people": {"ada": ADA}}, ("people", "ada-l"), ("people", "ada"))


def test_renaming_a_person_to_a_role_is_refused_naming_both_kinds() -> None:
    error = _refused({"people": {"ada": ADA}}, ("roles", "ada"), ("people", "ada"))
    assert error.code == "config.move-not-entity"
    assert "people.ada is a person and roles.ada would be a role" in error.problem


def test_a_value_under_a_person_isnt_renamed() -> None:
    error = _refused({"people": {"ada": ADA}}, ("people", "ada", "roles"), ("people", "ada", "x"))
    assert error.code == "config.move-not-entity"
    assert (
        error.details["rule"] == "only a whole actor, runtime, flow, role or person can be renamed"
    )


def test_a_persons_files_are_their_yaml_under_people() -> None:
    assert files_of("people", "ada") == ("people/ada.yaml",)


def test_a_person_moved_by_hand_is_paired_as_a_rename() -> None:
    arrived = FileValues("people/ada-l.yaml", ("people", "ada-l"), "fields", ADA)
    pairs, notices = pair_moves({"people": {"ada": ADA}}, [arrived], ["people/ada.yaml"])
    assert [(p.kind, p.old, p.new) for p in pairs] == [("people", "ada", "ada-l")]
    assert notices == []


def test_a_persons_rename_carries_nothing_else() -> None:
    tree = {"roles": {"qa": QA}, "people": {"ada": ADA, "sam": SAM}}
    entries = rename(tree, ("people", "ada-l"), ("people", "ada"))
    assert entries == [
        {"path": ["people", "ada-l"], RENAMED_FROM: ["people", "ada"], "before": value_hash(ADA)}
    ]


# Requirement: A role's rename carries the people who hold it


def test_a_roles_rename_sets_each_holders_roles_in_place_in_handle_order() -> None:
    tree = {
        "roles": {"qa": QA},
        "people": {"sam": SAM, "ada": ADA, "lee": {"roles": ["director"]}},
    }
    entries = change(tree, [(("roles", "quality"), Rename(("roles", "qa")))])
    assert entries == [
        {
            "path": ["people", "ada", "roles"],
            "before": value_hash(["director", "qa"]),
            "after": ["director", "quality"],
        },
        {"path": ["people", "sam", "roles"], "before": value_hash(["qa"]), "after": ["quality"]},
        {"path": ["roles", "quality"], RENAMED_FROM: ["roles", "qa"], "before": value_hash(QA)},
    ]


def test_a_roles_rename_reads_a_malformed_person_without_raising() -> None:
    tree = {"roles": {"qa": QA}, "people": {"ada": "not a group", "sam": {"roles": "qa"}}}
    entries = rename(tree, ("roles", "quality"), ("roles", "qa"))
    assert [entry["path"] for entry in entries] == [["roles", "quality"]]


def test_the_config_a_roles_rename_makes_is_valid() -> None:
    tree: dict[str, Any] = {"roles": {"qa": QA}, "people": {"sam": SAM, "ada": ADA}}
    renamed = apply(tree, change(tree, [(("roles", "quality"), Rename(("roles", "qa")))]))
    assert problems(renamed) == []
    assert renamed["people"]["ada"]["roles"] == ["director", "quality"]


def test_a_roles_rename_carries_both_the_tos_naming_it_and_its_holders() -> None:
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "theatre": {"questions": {"to": "qa"}},
        "people": {"sam": SAM},
    }
    renamed = apply(tree, change(tree, [(("roles", "quality"), Rename(("roles", "qa")))]))
    assert renamed["theatre"]["questions"]["to"] == "quality"
    assert renamed["people"]["sam"]["roles"] == ["quality"]
    assert problems(renamed) == []


@pytest.mark.parametrize("field", ["emails", "roles"])
def test_an_empty_text_in_a_list_is_refused_once_by_the_schema(field: str) -> None:
    [problem] = _problems({"sam": {field: [""]}})
    assert problem.path[:3] == ("people", "sam", field)
    assert "isn't an email" not in problem.rule
    assert "isn't a declared role" not in problem.rule
