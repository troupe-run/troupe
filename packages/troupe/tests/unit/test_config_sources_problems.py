"""The rules a source in config is checked by: each refusal's exact words, path and fix (spec:
sources, "A source troupe doesn't know is refused"; config-commands, "A refused config value is
repeated nowhere"; signal-sources design D7)."""

import pytest

from troupe.core import interim
from troupe.core.config.kind_checks import source_problems
from troupe.core.config.kinds import Problem, problems

UNKNOWN_FIX = (
    "Unset sources.gitlab. Until plugins are named in config (#38), troupe's own sources are the "
    "only ones."
)


# Requirement: A source troupe doesn't know is refused


def test_a_source_troupe_doesnt_know_is_refused_with_its_exact_words_and_fix() -> None:
    assert source_problems("gitlab", {}) == [
        Problem(
            ("sources", "gitlab"),
            "there's no source named 'gitlab' (the sources are: github)",
            UNKNOWN_FIX,
        )
    ]


def test_the_sources_there_are_are_listed_comma_separated_in_name_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(interim.SOURCES, "gitea", interim.SOURCES["github"])
    [problem] = source_problems("gitlab", {})
    assert problem.rule == "there's no source named 'gitlab' (the sources are: gitea, github)"


def test_an_unknown_source_from_inside_a_typed_value_is_named_by_where_the_value_was_set() -> None:
    assert source_problems("gitlab", {}, typed=[("sources",)]) == [
        Problem(
            ("sources",),
            "it holds a source troupe doesn't know (the sources are: github)",
            "Set sources with only these sources.",
        )
    ]


def test_an_unknown_source_on_a_typed_path_is_named_itself() -> None:
    [problem] = source_problems("gitlab", {}, typed=[("sources", "gitlab")])
    assert problem.path == ("sources", "gitlab")
    assert problem.fix == UNKNOWN_FIX


def test_config_passes_what_was_typed_on_to_a_sources_check() -> None:
    found = problems({"sources": {"gitlab": {}}}, typed=[("sources",)])
    assert [(p.path, p.rule) for p in found] == [
        (("sources",), "it holds a source troupe doesn't know (the sources are: github)")
    ]


def test_a_sources_problems_are_kept_alongside_those_of_a_kind_checked_before_it() -> None:
    found = problems({"bogus": 1, "sources": {"gitlab": {}}})
    assert [p.path for p in found] == [("bogus",), ("sources", "gitlab")]


# Requirement: A source is a named connection with an endpoint and a credential reference


def test_a_source_that_isnt_a_group_is_refused_with_its_exact_words_and_fix() -> None:
    assert source_problems("github", "https://api.github.com") == [
        Problem(("sources", "github"), "a source is a group of values, not a value", "Unset it.")
    ]


def test_a_schema_line_set_in_config_is_refused_with_its_exact_words_and_fix() -> None:
    assert source_problems("github", {"$schema": "config/source.schema.json"}) == [
        Problem(
            ("sources", "github", "$schema"), "$schema is written by troupe, never set", "Unset it."
        )
    ]


def test_a_sources_problems_are_in_path_order_the_schema_line_among_the_fields() -> None:
    # "!" sorts before "$", so path order differs from the order the checks find them in.
    found = source_problems("github", {"$schema": "x", "!x": 1, "endpoint": "nowhere"})
    assert [p.path for p in found] == [
        ("sources", "github", "!x"),
        ("sources", "github", "$schema"),
        ("sources", "github", "endpoint"),
    ]


def test_a_field_the_source_schema_doesnt_define_is_refused_naming_that_schema() -> None:
    assert source_problems("github", {"token": "x"}) == [
        Problem(
            ("sources", "github", "token"),
            "there's no such field: the source schema doesn't define it",
            "Unset sources.github.token.",
        )
    ]


def test_a_value_the_source_schema_refuses_is_fixed_by_a_value_that_schema_allows() -> None:
    [problem] = source_problems("github", {"credential": {"login": "glab"}})
    assert problem.path == ("sources", "github", "credential", "login")
    assert problem.fix == "Set sources.github.credential.login to a value the source schema allows."


def test_a_field_from_inside_a_typed_value_is_named_by_where_the_value_was_set() -> None:
    found = source_problems("github", {"token": "x"}, typed=[("sources", "github")])
    assert found == [
        Problem(
            ("sources", "github"),
            "it holds 1 field the source schema doesn't define "
            "(it defines: $schema, credential, endpoint)",
            "Set sources.github with only the fields the source schema defines.",
        )
    ]
