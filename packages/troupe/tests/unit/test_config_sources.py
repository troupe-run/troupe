"""The sources config kind: its values, its files, and refusing a source troupe doesn't know (spec:
sources, config, config-files; signal-sources design D7)."""

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from config_files_shared import CONFIG, _theatre
from protocol_schemas import PROTOCOL_BASE, SCHEMAS, load, validator_for
from troupe.core import schemas
from troupe.core.config.kinds import file_kind, problems
from troupe.core.config.projection import SOURCE_FIELD_ORDER, file_hash, flush, render
from troupe.core.errors import TroupeError

SOURCE_FILE = validator_for(PROTOCOL_BASE + "config/source.schema.json")
GHE = "https://ghe.example.com/api/v3"


def _problems(sources: dict[str, Any]) -> list[tuple[tuple[str, ...], str]]:
    return [(problem.path, problem.rule) for problem in problems({"sources": sources})]


# Requirement: A source is a named connection with an endpoint and a credential reference


def test_the_github_sources_fields_are_valid() -> None:
    config = {"github": {"endpoint": GHE, "credential": {"env": "GHE_TOKEN", "login": "gh"}}}
    assert _problems(config) == []


def test_a_login_tool_other_than_gh_is_refused_naming_the_path() -> None:
    [(path, problem)] = _problems({"github": {"credential": {"login": "glab"}}})
    assert path == ("sources", "github", "credential", "login")
    assert "gh" in problem


def test_a_variable_of_troupes_own_is_refused_naming_the_path() -> None:
    [(path, _)] = _problems({"github": {"credential": {"env": "TROUPE_TOKEN"}}})
    assert path == ("sources", "github", "credential", "env")


def test_a_credentials_value_has_no_place_in_config() -> None:
    [(path, _)] = _problems({"github": {"credential": {"token": "ghp_secret123"}}})
    assert path[:3] == ("sources", "github", "credential")


def test_an_endpoint_that_isnt_a_url_is_refused() -> None:
    [(path, _)] = _problems({"github": {"endpoint": "ghe.example.com"}})
    assert path == ("sources", "github", "endpoint")


# Requirement: A source troupe doesn't know is refused


def test_a_source_troupe_doesnt_know_is_refused_naming_the_sources_there_are() -> None:
    [(path, problem)] = _problems({"gitlab": {"endpoint": "https://gitlab.com/api/v4"}})
    assert path == ("sources", "gitlab")
    assert "there's no source named 'gitlab' (the sources are: github)" in problem


def test_a_source_is_a_group_of_values() -> None:
    [(path, problem)] = _problems({"github": "https://api.github.com"})
    assert path == ("sources", "github")
    assert "a group of values" in problem


# Requirement: Each source in config is projected to its own file


def test_an_override_of_the_built_in_holds_only_what_config_sets() -> None:
    files = render({"sources": {"github": {"endpoint": GHE}}})
    url = f"https://troupe.run/protocol/{schemas.protocol_major()}/config/source.schema.json"
    assert files["sources/github.yaml"].decode("utf-8") == (
        f"# yaml-language-server: $schema={url}\n$schema: {url}\nendpoint: {GHE}\n"
    )


def test_no_sources_in_config_means_no_sources_directory(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    assert not (theatre / ".troupe" / "sources").exists()


def test_a_removed_sources_file_is_removed(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    config = {"sources": {"github": {"endpoint": GHE}}}
    flush(theatre, config, {})
    written = theatre / ".troupe" / "sources" / "github.yaml"
    assert written.is_file()
    recorded = {path: frozenset({file_hash(data)}) for path, data in render(config).items()}
    flush(theatre, {}, recorded)
    assert not written.exists()


def test_a_written_source_file_validates_against_its_schema() -> None:
    config = {"github": {"endpoint": GHE, "credential": {"env": "GHE_TOKEN", "login": "gh"}}}
    data = YAML(typ="safe", pure=True).load(render({"sources": config})["sources/github.yaml"])
    SOURCE_FILE.validate(data)
    assert list(data) == ["$schema", "endpoint", "credential"]


def test_the_source_files_fields_are_every_field_its_schema_defines_in_its_order() -> None:
    schema = load(SCHEMAS / "config" / "source.schema.json")
    assert list(SOURCE_FIELD_ORDER) == list(schema["properties"])


# Requirement: Source files are a known kind


def test_a_source_file_is_a_known_kind() -> None:
    assert file_kind("sources/github.yaml") is not None
    assert file_kind("sources/github.md") is None


def test_a_stray_file_among_sources_is_refused_naming_it(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    (theatre / ".troupe" / "sources").mkdir()
    (theatre / ".troupe" / "sources" / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        flush(theatre, CONFIG, {})
    assert caught.value.code == "config.unknown-file"
    assert caught.value.details["paths"] == [".troupe/sources/notes.txt"]
