"""What a rename may do when a source, or a path that isn't a whole entity, is named, and which hand
moves a sweep pairs (spec: config-renames, "Only a whole actor, runtime, flow, role or person can be
renamed", "A built-in runtime's name is never renamed to or from"; config-hand-edits; sources;
config-mv design D5, D6)."""

from pathlib import Path
from typing import Any

import pytest

from troupe.core.config.moves import already_moved, files_of, pair_moves, refuse_move
from troupe.core.config.reading import FileValues
from troupe.core.errors import TroupeError

VALUES = {"endpoint": "https://ghe.example.com/api/v3"}
WHOLE = "only a whole actor, runtime, flow, role or person can be renamed"


def _refused(config: dict[str, Any], path: tuple[str, ...], source: tuple[str, ...]) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        refuse_move(config, path, source)
    return caught.value


def _arrived(kind: str, name: str, values: dict[str, Any]) -> FileValues:
    return FileValues(f"{kind}/{name}.yaml", (kind, name), "fields", values)


# refuse_move


def test_renaming_a_source_to_an_actor_is_refused_as_not_a_whole_entity() -> None:
    error = _refused({"sources": {"github": VALUES}}, ("actors", "qa"), ("sources", "github"))
    assert error.code == "config.move-not-entity"
    assert error.details["rule"] == WHOLE


def test_renaming_an_actor_to_a_source_is_refused_as_not_a_whole_entity() -> None:
    error = _refused({"actors": {"tester": {}}}, ("sources", "github"), ("actors", "tester"))
    assert error.details["rule"] == WHOLE


def test_a_rename_to_a_path_below_an_entity_is_refused_as_not_a_whole_entity() -> None:
    config = {"actors": {"tester": {"runner": "scripted"}}}
    error = _refused(config, ("actors", "qa", "runner"), ("actors", "tester"))
    assert error.code == "config.move-not-entity"
    assert error.details["rule"] == WHOLE


# files_of and already_moved


def test_a_sources_file_is_its_yaml_under_sources() -> None:
    assert files_of("sources", "github") == ("sources/github.yaml",)


def test_a_source_moved_by_hand_never_counts_as_already_moved(tmp_path: Path) -> None:
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "gitlab.yaml").write_text("{}\n", encoding="utf-8")
    assert not already_moved(tmp_path, ("sources", "gitlab"), ("sources", "github"))


def test_a_path_below_an_entity_never_counts_as_already_moved(tmp_path: Path) -> None:
    (tmp_path / "actors").mkdir()
    (tmp_path / "actors" / "qa.yaml").write_text("{}\n", encoding="utf-8")
    assert not already_moved(tmp_path, ("actors", "qa", "runner"), ("actors", "tester"))


# pair_moves


def test_a_source_moved_by_hand_is_not_paired_and_is_named_in_a_notice() -> None:
    config = {"sources": {"github": VALUES}}
    pairs, notices = pair_moves(
        config, [_arrived("sources", "gitlab", VALUES)], ["sources/github.yaml"]
    )
    assert pairs == []
    [notice] = notices
    assert notice.code == "config.move-not-detected"
    assert notice.details == {
        "removed": ["sources.github"],
        "added": ["sources.gitlab"],
        "reason": "built-in",
    }


def test_a_runtime_of_the_theatres_own_moved_by_hand_is_paired() -> None:
    values = {"base": "openai", "endpoint": "https://llm.example.com/v1"}
    config = {"runtimes": {"mine": values}}
    pairs, notices = pair_moves(
        config, [_arrived("runtimes", "yours", values)], ["runtimes/mine.yaml"]
    )
    assert [(p.kind, p.old, p.new, p.gone) for p in pairs] == [
        ("runtimes", "mine", "yours", ("runtimes/mine.yaml",))
    ]
    assert notices == []


@pytest.mark.parametrize(("old", "new"), [("openai", "mine"), ("mine", "openai")])
def test_a_runtime_moved_by_hand_to_or_from_a_built_in_name_is_not_paired(
    old: str, new: str
) -> None:
    values = {"endpoint": "https://llm.example.com/v1"}
    config = {"runtimes": {old: values}}
    pairs, notices = pair_moves(
        config, [_arrived("runtimes", new, values)], [f"runtimes/{old}.yaml"]
    )
    assert pairs == []
    [notice] = notices
    assert notice.details == {
        "removed": [f"runtimes.{old}"],
        "added": [f"runtimes.{new}"],
        "reason": "built-in",
    }
