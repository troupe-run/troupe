"""Config's files: the kinds of file, rendering them, the check before replacing one, staged writes
and flush (spec: config-files; config-model design D7, D8, D9).

Its tests that start a process, open a socket or use a git theatre are in
integration/test_config_files_integration.py."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml as yaml_1_1  # PyYAML reads YAML 1.1, as many editors do
from hypothesis import example, given
from hypothesis import strategies as st
from ruamel.yaml import YAML

from append_faults import fail_appends
from config_files_shared import CONFIG, _actor_file, _theatre
from configtesting import TESTER
from protocol_schemas import (
    PROTOCOL_BASE,
    SCHEMAS,
    SCRIPTED,
    check_error,
    check_notice,
    load,
    validator_for,
)
from troupe.core import schemas
from troupe.core.config.kinds import file_kind, staged_name, staged_target
from troupe.core.config.projection import (
    FIELD_ORDER,
    MERGED,
    RUNTIME_FIELD_ORDER,
    WRITTEN,
    Action,
    Plan,
    Resolved,
    execute,
    file_hash,
    flush,
    locked,
    merge_notices,
    on_disk,
    plan,
    refuse,
    render,
    render_actor,
    stage,
    still,
    written_by_flush,
)
from troupe.core.errors import TroupeError
from troupe.core.settings import Marking
from troupe.core.vcs import Marked, MergeSides, Resolve

ACTOR_FILE = validator_for(PROTOCOL_BASE + "config/actor.schema.json", SCRIPTED)

# Requirement: Files in config directories are known kinds


def test_an_actors_files_are_known_kinds_and_their_staged_writes_are_named_beside_them() -> None:
    assert file_kind("actors/tester.yaml") is not None
    assert file_kind("actors/tester.md") is not None
    assert file_kind("actors/Tester.yaml") is None
    assert file_kind("actors/notes.txt") is None
    assert staged_name("actors/tester.yaml") == "actors/.tester.yaml.troupe~"
    assert staged_target("actors/.tester.yaml.troupe~") == "actors/tester.yaml"
    assert staged_target("actors/tester.yaml") is None


def test_a_stray_file_in_a_config_directory_is_refused_naming_it(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    (theatre / ".troupe" / "actors").mkdir()
    (theatre / ".troupe" / "actors" / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        flush(theatre, CONFIG, {})
    assert caught.value.code == "config.unknown-file"
    assert caught.value.details["paths"] == [".troupe/actors/notes.txt"]
    check_error(caught.value.to_data())
    assert not _actor_file(theatre).exists()  # refused before anything was written


def test_finders_metadata_is_ignored(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    (theatre / ".troupe" / "actors").mkdir()
    (theatre / ".troupe" / "actors" / ".DS_Store").write_bytes(b"\x00\x01")
    flush(theatre, CONFIG, {})
    assert on_disk(theatre / ".troupe").unknown == ()


# Requirement: Each actor is projected to its own files


def test_an_actor_is_written_to_its_yaml_file_and_its_character_to_its_md_file(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    text = _actor_file(theatre).read_text(encoding="utf-8")
    assert "character" not in text
    assert (theatre / ".troupe" / "actors" / "tester.md").read_bytes() == b"You are the tester."


def test_an_actor_with_no_character_has_no_md_file() -> None:
    without = {key: value for key, value in TESTER.items() if key != "character"}
    assert set(render({"actors": {"tester": without}})) == {"actors/tester.yaml"}


def test_a_removed_actors_files_are_removed(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    recorded = {path: frozenset({file_hash(data)}) for path, data in render(CONFIG).items()}
    flush(theatre, {}, recorded)
    assert not (theatre / ".troupe" / "actors").exists()


# Requirement: Each config file names its schema twice


def test_an_actor_file_names_its_schema_in_its_first_line_and_its_first_key() -> None:
    text = render_actor(TESTER)["yaml"].decode("utf-8")
    first, second, *_ = text.splitlines()
    url = "https://troupe.run/protocol/0/config/actor.schema.json"
    assert first == f"# yaml-language-server: $schema={url}"
    assert second == f"$schema: {url}"


def test_an_actor_file_names_its_schema_by_the_major_of_the_protocol_troupe_carries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "version.json"
    record.write_bytes(b'{"version":"1.3.0"}\n')
    monkeypatch.setattr(schemas, "PROTOCOL_RECORD", record)
    text = render_actor(TESTER)["yaml"].decode("utf-8")
    first, second, *_ = text.splitlines()
    url = "https://troupe.run/protocol/1/config/actor.schema.json"
    assert first == f"# yaml-language-server: $schema={url}"
    assert second == f"$schema: {url}"


def test_the_keys_are_in_the_schemas_order() -> None:
    keys = [
        line.split(":")[0]
        for line in render_actor(TESTER)["yaml"].decode("utf-8").splitlines()
        if line and not line.startswith((" ", "#", "-"))
    ]
    assert keys == ["$schema", "runner", "options", "expect", "effects"]


def test_the_actor_files_fields_are_every_field_its_schema_defines_in_its_order() -> None:
    schema = load(SCHEMAS / "config" / "actor.schema.json")
    assert list(FIELD_ORDER) == list(schema["properties"])


def test_a_written_actor_file_validates_against_the_actor_schema() -> None:
    data = YAML(typ="safe", pure=True).load(render_actor(TESTER)["yaml"])
    ACTOR_FILE.validate(data)


SCALARS = st.one_of(
    st.text(max_size=12),
    st.sampled_from(["yes", "no", "on", "off", "~", "null", "1e3", "012", "1:20", "a: b", "- x"]),
    st.integers(),
    st.floats(allow_nan=False, allow_infinity=False),
    st.booleans(),
)
JSON = st.recursive(
    SCALARS,
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=5), inner),
    max_leaves=8,
)


@given(st.dictionaries(st.text(min_size=1, max_size=6), JSON, max_size=4))
@example({"\x85": []})  # NEL: a line break to YAML 1.1
@example({"0": 1e-05})  # a YAML 1.1 float needs a dot
@example({"yes": "no", "on": "~"})
def test_a_written_file_reads_back_the_same_under_yaml_1_2_and_yaml_1_1(
    options: dict[str, Any],
) -> None:
    actor = {"runner": "scripted", "options": options, "expect": []}
    data = render_actor(actor)["yaml"]
    expected = {"$schema": "https://troupe.run/protocol/0/config/actor.schema.json", **actor}
    assert YAML(typ="safe", pure=True).load(data) == expected
    assert yaml_1_1.safe_load(data) == expected


# Requirement: Only a file troupe wrote is replaced


def test_writing_without_the_sweep_refuses_a_file_troupe_didnt_write_or_read(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    edited = _actor_file(theatre).read_text(encoding="utf-8").replace("scripted", "mine")
    _actor_file(theatre).write_text(edited, encoding="utf-8")
    changed = {"actors": {"tester": {**TESTER, "character": "New."}}}
    with pytest.raises(TroupeError) as caught:
        flush(theatre, changed, {})
    assert caught.value.code == "config.file-not-troupes"
    assert caught.value.details["paths"] == [".troupe/actors/tester.yaml"]
    assert "Run troupe sync, which reads the file back" in caught.value.fix
    assert "troupe sync --force" in caught.value.fix
    check_error(caught.value.to_data())
    assert _actor_file(theatre).read_text(encoding="utf-8") == edited
    assert (theatre / ".troupe" / "actors" / "tester.md").read_text("utf-8") == TESTER["character"]


def test_an_older_version_troupe_recorded_is_written_again_with_a_notice(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    old = {"actors": {"tester": {**TESTER, "expect": []}}}
    flush(theatre, old, {})
    recorded = {path: frozenset({file_hash(data)}) for path, data in render(old).items()}
    flushed = flush(theatre, CONFIG, recorded)
    assert _actor_file(theatre).read_bytes() == render(CONFIG)["actors/tester.yaml"]
    [notice] = flushed.notices()
    assert notice.code == "config.file-rewritten"
    assert "an older version troupe wrote" in notice.problem
    check_notice(notice.to_data())


def test_an_actor_file_written_before_it_held_every_field_is_replaced_on_the_next_flush(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    actors = theatre / ".troupe" / "actors"
    actors.mkdir()
    # The file as troupe wrote it before #288: runner, options and expect, nothing else.
    old = render_actor({k: v for k, v in TESTER.items() if k != "effects"})["yaml"]
    (actors / "tester.yaml").write_bytes(old)
    (actors / "tester.md").write_bytes(TESTER["character"].encode("utf-8"))
    recorded = {
        "actors/tester.yaml": frozenset({file_hash(old)}),
        "actors/tester.md": frozenset({file_hash(TESTER["character"].encode("utf-8"))}),
    }
    flush(theatre, CONFIG, recorded)
    assert _actor_file(theatre).read_bytes() == render(CONFIG)["actors/tester.yaml"]
    assert "effects:" in _actor_file(theatre).read_text(encoding="utf-8")


def test_a_version_flush_wrote_itself_counts_as_troupes(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    old = {"actors": {"tester": {**TESTER, "expect": []}}}
    flush(theatre, old, {})  # written with no event: only this clone's record vouches for it
    assert (theatre / ".troupe" / WRITTEN).is_file()
    flush(theatre, CONFIG, {})
    assert _actor_file(theatre).read_bytes() == render(CONFIG)["actors/tester.yaml"]


def test_a_deleted_file_is_written_again_with_a_notice_naming_it(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    _actor_file(theatre).unlink()
    recorded = {path: frozenset({file_hash(data)}) for path, data in render(CONFIG).items()}
    flushed = flush(theatre, CONFIG, recorded)
    assert _actor_file(theatre).exists()
    [notice] = flushed.notices()
    assert notice.path == ".troupe/actors/tester.yaml"


def test_nothing_to_do_changes_nothing(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    before = _actor_file(theatre).stat().st_mtime_ns
    assert flush(theatre, CONFIG, {}).actions == ()
    assert _actor_file(theatre).stat().st_mtime_ns == before


# Requirement: A file git merged from troupe's versions is rewritten from the merged config, and
# Only an explicit command rewrites a file git merged (config-projection-conflicts design D4, D5).
# These drive the plan with the merge sides a VCS would report; the git adapter's own tests show
# it reports them.

YAML_FILE = "actors/tester.yaml"
MD_FILE = "actors/tester.md"
OURS: dict[str, Any] = {"actors": {"tester": {**TESTER, "expect": ["out/ours.txt"]}}}
THEIRS: dict[str, Any] = {"actors": {"tester": {**TESTER, "runner": "theirs"}}}
MERGED_CONFIG: dict[str, Any] = {
    "actors": {"tester": {**TESTER, "runner": "theirs", "expect": ["out/ours.txt"]}}
}
MARKERS = b"<<<<<<< HEAD\nexpect: ours\n=======\nrunner: theirs\n>>>>>>> feature\n"


def _recorded(*configs: dict[str, Any]) -> dict[str, frozenset[str]]:
    hashes: dict[str, set[str]] = {}
    for config in configs:
        for path, data in render(config).items():
            hashes.setdefault(path, set()).add(file_hash(data))
    return {path: frozenset(found) for path, found in hashes.items()}


def _conflicted(theatre: Path, working: bytes) -> dict[str, MergeSides]:
    (theatre / ".troupe" / "actors").mkdir(parents=True, exist_ok=True)
    _actor_file(theatre).write_bytes(working)
    (theatre / ".troupe" / MD_FILE).write_bytes(render(OURS)[MD_FILE])
    return {
        YAML_FILE: MergeSides("conflicted", (render(OURS)[YAML_FILE], render(THEIRS)[YAML_FILE]))
    }


def _kept(theatre: Path, kept: str) -> bytes:
    return (
        theatre / ".troupe" / "local" / "artifacts" / "sha256" / kept[7:9] / kept[7:]
    ).read_bytes()


@pytest.mark.parametrize(
    "working",
    [MARKERS, b"expect: ours\nrunner: theirs\n>>>>>>> feature\n"],
    ids=["markers", "half-resolved-by-hand"],
)
def test_a_conflicted_file_from_troupes_versions_is_written_from_the_merged_config_and_kept(
    tmp_path: Path, working: bytes
) -> None:
    theatre = _theatre(tmp_path)
    merged = _conflicted(theatre, working)
    troupe_dir = theatre / ".troupe"
    planned = plan(
        troupe_dir,
        render(MERGED_CONFIG),
        _recorded(OURS, THEIRS),
        merged=merged,
        resolve=frozenset(merged),
    )
    [action] = planned.changes
    assert (action.path, action.action, action.keep, action.merge) == (
        YAML_FILE,
        "write",
        True,
        "conflicted",
    )
    kept = execute(troupe_dir, planned)
    assert _actor_file(theatre).read_bytes() == render(MERGED_CONFIG)[YAML_FILE]
    assert _actor_file(theatre).read_bytes() not in (
        render(OURS)[YAML_FILE],
        render(THEIRS)[YAML_FILE],
    )
    assert _kept(theatre, kept[YAML_FILE]) == working


def test_a_conflicted_file_with_one_side_absent_and_edited_since_is_removed_and_kept(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    # git leaves the surviving side in the file; here the person has since started editing it.
    (theatre / ".troupe" / MD_FILE).write_bytes(b"Changed on the side that kept it, and edited.")
    changed = {"actors": {"tester": {**TESTER, "character": "Changed on the side that kept it."}}}
    merged = {MD_FILE: MergeSides("conflicted", (None, render(changed)[MD_FILE]))}
    no_character = {"actors": {"tester": {k: v for k, v in TESTER.items() if k != "character"}}}
    troupe_dir = theatre / ".troupe"
    planned = plan(
        troupe_dir,
        render(no_character),
        _recorded(changed),
        merged=merged,
        resolve=frozenset(merged),
    )
    [action] = [a for a in planned.changes if a.path == MD_FILE]
    assert (action.action, action.keep) == ("remove", True)
    kept = execute(troupe_dir, planned)
    assert not (troupe_dir / MD_FILE).exists()
    assert _kept(theatre, kept[MD_FILE]) == b"Changed on the side that kept it, and edited."


def test_a_conflicted_file_with_a_side_troupe_didnt_write_is_refused_naming_that_side(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    merged = _conflicted(theatre, MARKERS)
    with pytest.raises(TroupeError) as caught:
        flush(theatre, MERGED_CONFIG, _recorded(OURS), vcs=_Reports(merged), resolve=True)
    assert caught.value.code == "config.file-not-troupes"
    assert "theirs isn't a version troupe wrote" in caught.value.problem
    assert f"git checkout --ours .troupe/{YAML_FILE}" in caught.value.fix
    assert "troupe sync --force" in caught.value.fix
    check_error(caught.value.to_data())
    assert _actor_file(theatre).read_bytes() == MARKERS


def test_a_clean_merge_still_as_git_made_it_is_written_from_the_merged_config_and_kept(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    git_merged = b"git's clean merge of the two sides\n"
    _conflicted(theatre, git_merged)
    merged = {
        YAML_FILE: MergeSides(
            "clean", (render(OURS)[YAML_FILE], render(THEIRS)[YAML_FILE]), git_merged
        )
    }
    troupe_dir = theatre / ".troupe"
    planned = plan(
        troupe_dir,
        render(MERGED_CONFIG),
        _recorded(OURS, THEIRS),
        merged=merged,
        resolve=frozenset(merged),
    )
    [action] = planned.changes
    assert (action.action, action.keep, action.merge) == ("write", True, "clean")


def test_a_clean_merge_edited_after_git_made_it_is_refused_as_a_hand_edit(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    _conflicted(theatre, b"git's clean merge, then edited\n")
    merged = {
        YAML_FILE: MergeSides(
            "clean", (render(OURS)[YAML_FILE], render(THEIRS)[YAML_FILE]), b"git's clean merge\n"
        )
    }
    troupe_dir = theatre / ".troupe"
    planned = plan(
        troupe_dir,
        render(MERGED_CONFIG),
        _recorded(OURS, THEIRS),
        merged=merged,
        resolve=frozenset(merged),
    )
    [action] = planned.refused
    assert action.reason == "troupe didn't write it"


def test_a_merged_file_already_a_version_troupe_wrote_is_replaced_with_no_copy(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    merged = _conflicted(theatre, render(OURS)[YAML_FILE])  # as after git checkout --ours
    troupe_dir = theatre / ".troupe"
    planned = plan(
        troupe_dir,
        render(MERGED_CONFIG),
        _recorded(OURS, THEIRS),
        merged=merged,
        resolve=frozenset(merged),
    )
    [action] = planned.changes
    assert (action.reason, action.keep) == ("an older version troupe wrote", False)
    assert execute(troupe_dir, planned) == {}


def test_a_merged_file_this_command_may_not_resolve_is_refused_naming_troupe_sync_and_left_alone(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    merged = _conflicted(theatre, MARKERS)
    with pytest.raises(TroupeError) as caught:
        flush(theatre, MERGED_CONFIG, _recorded(OURS, THEIRS), vcs=_Reports(merged))
    assert caught.value.code == "config.file-not-troupes"
    assert "git merged it from versions troupe wrote" in caught.value.problem
    assert caught.value.fix == (
        "Run troupe sync to write it from the merged config. troupe keeps a copy of what it holds "
        "now. Then git add it and commit the merge."
    )
    check_error(caught.value.to_data())
    assert _actor_file(theatre).read_bytes() == MARKERS
    assert not (theatre / ".troupe" / "local" / "artifacts").exists()


@pytest.mark.parametrize("staged", [False, True])
def test_still_refuses_a_planned_write_or_finish_whose_file_changed_after_the_sweep(
    tmp_path: Path, staged: bool
) -> None:
    troupe_dir = _theatre(tmp_path) / ".troupe"
    (troupe_dir / "actors").mkdir(parents=True, exist_ok=True)
    (troupe_dir / YAML_FILE).write_bytes(b"changed")
    path = staged_name(YAML_FILE) if staged else YAML_FILE
    planned = Plan((Action(path, "finish" if staged else "write", "new", b"new"),))
    still(troupe_dir, planned, {})
    with pytest.raises(TroupeError) as caught:
        still(troupe_dir, planned, {YAML_FILE: b"as the sweep read it"})
    assert caught.value.code == "config.file-changing"
    assert caught.value.details == {"file": f".troupe/{YAML_FILE}"}
    still(troupe_dir, planned, {YAML_FILE: b"changed"})


def test_refusing_two_unknown_files_lists_both_in_the_problem_and_points_at_the_first() -> None:
    with pytest.raises(TroupeError) as caught:
        refuse(Plan(unknown=("actors/notes.txt", "runtimes/old.yaml~")))
    assert caught.value.code == "config.unknown-file"
    assert caught.value.problem == (
        ".troupe/actors/notes.txt, .troupe/runtimes/old.yaml~: no kind of config file is named "
        "like this, so troupe doesn't know what it is."
    )
    assert caught.value.fix == (
        "Move it out of .troupe/, or delete it. Config files are written by troupe config set; an "
        "actor is actors/<name>.yaml, with actors/<name>.md for its character, a runtime "
        "runtimes/<name>.yaml, a flow flows/<name>.yaml, a source sources/<name>.yaml, a role "
        "roles/<name>.yaml, and a person people/<handle>.yaml."
    )
    assert caught.value.path == ".troupe/actors/notes.txt"
    assert caught.value.details == {
        "paths": [".troupe/actors/notes.txt", ".troupe/runtimes/old.yaml~"]
    }
    check_error(caught.value.to_data())


def test_refusing_two_merged_files_lists_both_in_the_problem_and_points_at_the_first() -> None:
    merged = tuple(
        Action(path, "refuse", MERGED, b"new", merge="clean")
        for path in ("actors/tester.yaml", "actors/tester.md")
    )
    with pytest.raises(TroupeError) as caught:
        refuse(Plan(merged))
    assert caught.value.code == "config.file-not-troupes"
    assert caught.value.problem == (
        ".troupe/actors/tester.yaml, .troupe/actors/tester.md: git merged it from versions troupe "
        "wrote, so troupe can write it again from the merged config, but only when you ask, in "
        "case you're resolving it."
    )
    assert caught.value.fix == (
        "Run troupe sync to write it from the merged config. troupe keeps a copy of what it holds "
        "now. Then git add it and commit the merge."
    )
    assert caught.value.path == ".troupe/actors/tester.yaml"
    assert caught.value.details == {
        "paths": [".troupe/actors/tester.yaml", ".troupe/actors/tester.md"]
    }
    check_error(caught.value.to_data())


def test_refusing_two_hand_edited_files_lists_both_in_the_problem_and_points_at_the_first() -> None:
    edited = tuple(
        Action(path, "refuse", "troupe didn't write it", b"new")
        for path in ("actors/tester.yaml", "flows/review.yaml")
    )
    with pytest.raises(TroupeError) as caught:
        refuse(Plan(edited))
    assert caught.value.code == "config.file-not-troupes"
    assert caught.value.problem == (
        ".troupe/actors/tester.yaml, .troupe/flows/review.yaml isn't a version troupe wrote or "
        "read back, so troupe won't replace it: replacing it would lose what it holds."
    )
    assert caught.value.fix == (
        "Run troupe sync, which reads the file back into config. Or run troupe sync --force to "
        "replace it, keeping a copy of what it held."
    )
    assert caught.value.path == ".troupe/actors/tester.yaml"
    assert caught.value.details == {
        "paths": [".troupe/actors/tester.yaml", ".troupe/flows/review.yaml"]
    }
    check_error(caught.value.to_data())


def test_a_plan_with_a_merged_file_and_a_hand_edit_is_refused_naming_only_the_merged_file() -> None:
    planned = Plan(
        (
            Action("flows/review.yaml", "refuse", "troupe didn't write it", b"new"),
            Action("actors/tester.yaml", "refuse", MERGED, b"new", merge="clean"),
        )
    )
    with pytest.raises(TroupeError) as caught:
        refuse(planned)
    assert caught.value.problem.startswith(".troupe/actors/tester.yaml: git merged it from")
    assert caught.value.details == {"paths": [".troupe/actors/tester.yaml"]}


def test_a_staged_write_finished_over_a_merged_file_keeps_the_files_bytes_first(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    merged = _conflicted(theatre, MARKERS)
    troupe_dir = theatre / ".troupe"
    resolved = render(MERGED_CONFIG)[YAML_FILE]
    stage(troupe_dir, YAML_FILE, resolved)  # what config set stages before recording its change
    recorded = _recorded(OURS, THEIRS, MERGED_CONFIG)
    planned = plan(
        troupe_dir, render(MERGED_CONFIG), recorded, merged=merged, resolve=frozenset(merged)
    )
    [action] = planned.changes
    assert (action.action, action.keep) == ("finish", True)
    kept = execute(troupe_dir, planned)
    assert _actor_file(theatre).read_bytes() == resolved
    assert _kept(theatre, kept[YAML_FILE]) == MARKERS


def test_flushing_a_merged_file_reports_config_merge_rewritten_with_its_kept_hash(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    merged = _conflicted(theatre, MARKERS)
    flushed = flush(
        theatre, MERGED_CONFIG, _recorded(OURS, THEIRS), vcs=_Reports(merged), resolve=True
    )
    [notice] = [n for n in flushed.notices() if n.path == f".troupe/{YAML_FILE}"]
    assert notice.code == "config.merge-rewritten"
    assert notice.details == {
        "merge": "conflicted",
        "action": "write",
        "kept": file_hash(MARKERS),
        "resolved": False,
        "unresolved": "setting",
    }
    assert f"git add .troupe/{YAML_FILE}" in notice.fix
    check_notice(notice.to_data())


def test_a_rehearsed_flush_of_a_merged_file_names_it_and_its_reason_and_writes_nothing(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    merged = _conflicted(theatre, MARKERS)
    flushed = flush(
        theatre,
        MERGED_CONFIG,
        _recorded(OURS, THEIRS),
        vcs=_Reports(merged),
        resolve=True,
        rehearse=True,
    )
    [action] = [a for a in flushed.actions if a.path == YAML_FILE]
    assert action.reason == "git left it conflicted, from versions troupe wrote"
    assert _actor_file(theatre).read_bytes() == MARKERS
    assert not (theatre / ".troupe" / "local" / "artifacts").exists()


class _Reports:
    """A VCS reporting ``merged`` (paths relative to .troupe/) as its merge sides, recording each
    call to mark paths resolved and marking every one."""

    def __init__(self, merged: dict[str, MergeSides]) -> None:
        self.merged = merged
        self.marked: list[dict[str, Resolve]] = []

    def merge_sides_under(self, *directories: str) -> dict[str, MergeSides]:
        prefixes = tuple(directory.removeprefix(".troupe/") + "/" for directory in directories)
        return {f".troupe/{p}": s for p, s in self.merged.items() if p.startswith(prefixes)}

    def mark_resolved(self, paths: Mapping[str, Resolve]) -> Marked:
        self.marked.append(dict(paths))
        return Marked(dict.fromkeys(paths))


# Marking a rewritten unmerged file resolved (spec: config-files, "A rewritten unmerged file is
# marked resolved when the setting is on"; mark-config-resolved design D3, D6). These drive flush
# with a fake VCS; the git adapter's own tests show it marks what it's given.

ON = Marking(True)


def test_a_conflicted_file_rewritten_from_troupes_versions_is_marked_with_the_bytes_written(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, MARKERS))
    flushed = flush(
        theatre, MERGED_CONFIG, _recorded(OURS, THEIRS), vcs=vcs, resolve=True, marking=ON
    )
    want = render(MERGED_CONFIG)[YAML_FILE]
    assert vcs.marked == [{f".troupe/{YAML_FILE}": Resolve(vcs.merged[YAML_FILE], want)}]
    assert flushed.resolved == Resolved({YAML_FILE: None})
    [notice] = [n for n in flushed.notices() if n.code == "config.merge-rewritten"]
    assert notice.details["resolved"] is True
    assert "unresolved" not in notice.details
    assert notice.fix.startswith("Commit the merge: troupe marked")
    check_notice(notice.to_data())


def test_an_unmerged_file_already_troupes_and_both_sides_troupes_is_marked_when_rewritten(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, render(OURS)[YAML_FILE]))  # as after git checkout --ours
    flushed = flush(theatre, MERGED_CONFIG, _recorded(OURS, THEIRS), vcs=vcs, marking=ON)
    assert list(vcs.marked[0]) == [f".troupe/{YAML_FILE}"]
    [notice] = [n for n in flushed.notices() if n.path == f".troupe/{YAML_FILE}"]
    assert notice.code == "config.file-rewritten"
    assert notice.details["resolved"] is True
    check_notice(notice.to_data())


def test_a_finished_staged_write_over_a_recognised_file_is_marked_with_the_staged_bytes(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, MARKERS))
    want = render(MERGED_CONFIG)[YAML_FILE]
    (theatre / ".troupe" / staged_name(YAML_FILE)).write_bytes(want)  # recorded, not moved
    recorded = _recorded(OURS, THEIRS, MERGED_CONFIG)
    flushed = flush(theatre, MERGED_CONFIG, recorded, vcs=vcs, resolve=True, marking=ON)
    [action] = [a for a in flushed.actions if a.action == "finish"]
    assert action.keep
    assert vcs.marked == [{f".troupe/{YAML_FILE}": Resolve(vcs.merged[YAML_FILE], want)}]


def test_a_clean_merge_is_never_marked(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    git_merged = b"git's clean merge of the two sides\n"
    _conflicted(theatre, git_merged)
    vcs = _Reports(
        {
            YAML_FILE: MergeSides(
                "clean", (render(OURS)[YAML_FILE], render(THEIRS)[YAML_FILE]), git_merged
            )
        }
    )
    flushed = flush(
        theatre, MERGED_CONFIG, _recorded(OURS, THEIRS), vcs=vcs, resolve=True, marking=ON
    )
    assert vcs.marked == []
    [notice] = [n for n in flushed.notices() if n.code == "config.merge-rewritten"]
    assert notice.details["resolved"] is False
    assert "unresolved" not in notice.details
    check_notice(notice.to_data())


def test_a_file_forced_past_a_side_troupe_didnt_write_is_never_marked(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, MARKERS))
    flushed = flush(
        theatre, MERGED_CONFIG, _recorded(OURS), vcs=vcs, resolve=True, force=True, marking=ON
    )
    assert any(a.forced for a in flushed.actions)
    assert vcs.marked == []


def test_an_unmerged_file_already_troupes_with_a_side_troupe_didnt_write_is_never_marked(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, render(OURS)[YAML_FILE]))
    flushed = flush(theatre, MERGED_CONFIG, _recorded(OURS), vcs=vcs, marking=ON)
    assert [a.path for a in flushed.actions] == [YAML_FILE]  # rewritten, as an older version
    assert vcs.marked == []


def test_an_unmerged_file_already_what_config_writes_is_left_unmarked(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, render(MERGED_CONFIG)[YAML_FILE]))
    recorded = _recorded(OURS, THEIRS, MERGED_CONFIG)
    flushed = flush(theatre, MERGED_CONFIG, recorded, vcs=vcs, resolve=True, marking=ON)
    assert flushed.actions == ()
    assert vcs.marked == []


@pytest.mark.parametrize(
    ("marking", "variable"),
    [
        (Marking(False, "setting"), "TROUPE_SETTING_MARK_MERGES_RESOLVED=true"),
        (Marking(False, "policy"), "TROUPE_POLICY_ALLOW_MARK_MERGES_RESOLVED=false"),
    ],
    ids=["setting", "policy"],
)
def test_with_marking_off_nothing_is_marked_and_the_notice_says_why(
    tmp_path: Path, marking: Marking, variable: str
) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, MARKERS))
    flushed = flush(
        theatre, MERGED_CONFIG, _recorded(OURS, THEIRS), vcs=vcs, resolve=True, marking=marking
    )
    assert vcs.marked == []
    assert _actor_file(theatre).read_bytes() == render(MERGED_CONFIG)[YAML_FILE]
    [notice] = [n for n in flushed.notices() if n.code == "config.merge-rewritten"]
    assert notice.details["resolved"] is False
    assert notice.details["unresolved"] == marking.off_because
    assert f"git add .troupe/{YAML_FILE}" in notice.fix
    assert variable in notice.fix
    assert "#156" not in notice.fix
    check_notice(notice.to_data())


def test_a_rehearsal_marks_nothing_and_says_it_would_mark(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    vcs = _Reports(_conflicted(theatre, MARKERS))
    flushed = flush(
        theatre,
        MERGED_CONFIG,
        _recorded(OURS, THEIRS),
        vcs=vcs,
        resolve=True,
        rehearse=True,
        marking=ON,
    )
    assert vcs.marked == []
    assert flushed.resolved == Resolved({YAML_FILE: None})
    assert _actor_file(theatre).read_bytes() == MARKERS


@pytest.mark.parametrize(
    ("why", "says"),
    [
        ("index-changed", "git's index changed after troupe read it"),
        ("failed", "troupe couldn't mark it resolved (git broke)"),
        ("no-index", "git add .troupe/actors/tester.yaml and commit the merge."),
    ],
)
def test_each_reason_a_file_wasnt_marked_has_its_own_fix(why: str, says: str) -> None:
    action = Action(
        YAML_FILE, "write", "git left it conflicted", b"x", keep=True, merge="conflicted"
    )
    resolved = Resolved({YAML_FILE: why}, "git broke" if why == "failed" else None)  # type: ignore[dict-item]
    [notice] = merge_notices([action], {YAML_FILE: file_hash(b"x")}, resolved)
    assert says in notice.fix
    assert notice.details["unresolved"] == why
    check_notice(notice.to_data())


def test_a_notice_with_an_unknown_reason_for_not_marking_is_invalid() -> None:
    action = Action(
        YAML_FILE, "write", "git left it conflicted", b"x", keep=True, merge="conflicted"
    )
    [notice] = merge_notices([action], {YAML_FILE: file_hash(b"x")}, Resolved({YAML_FILE: None}))
    data = notice.to_data()
    data["details"] = {**data["details"], "resolved": False, "unresolved": "forgot"}
    with pytest.raises(jsonschema.ValidationError):
        check_notice(data)


# Requirement: Force replaces a file and keeps a copy


def test_force_replaces_a_hand_edit_and_names_the_hash_its_bytes_are_kept_under(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    _actor_file(theatre).write_bytes(b"# mine\n")  # these bytes exactly, on Windows too
    flushed = flush(theatre, CONFIG, {}, force=True)
    assert _actor_file(theatre).read_bytes() == render(CONFIG)["actors/tester.yaml"]
    kept = flushed.kept["actors/tester.yaml"]
    assert kept == file_hash(b"# mine\n")
    stored = theatre / ".troupe" / "local" / "artifacts" / "sha256" / kept[7:9] / kept[7:]
    assert stored.read_bytes() == b"# mine\n"


# Requirement: A file is staged beside its target, then replaced atomically


def test_a_staged_write_an_event_vouches_for_is_finished(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    data = render(CONFIG)["actors/tester.yaml"]
    staged = theatre / ".troupe" / staged_name("actors/tester.yaml")
    staged.parent.mkdir(parents=True)
    staged.write_bytes(data)  # recorded, then stopped before the move
    recorded = {"actors/tester.yaml": frozenset({file_hash(data)})}
    flush(theatre, CONFIG, recorded)
    assert _actor_file(theatre).read_bytes() == data
    assert not staged.exists()


def test_a_staged_write_no_event_vouches_for_is_removed(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    staged = theatre / ".troupe" / staged_name("actors/tester.yaml")
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"staged, then troupe stopped before recording\n")
    flush(theatre, CONFIG, {})
    assert not staged.exists()
    assert _actor_file(theatre).read_bytes() == render(CONFIG)["actors/tester.yaml"]


def test_the_lock_is_held_for_the_whole_write(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    with locked(theatre / ".troupe"):
        assert (theatre / ".troupe" / "local" / "config").is_dir()


# This clone's record of the files flush wrote


def test_a_torn_last_line_of_the_written_record_is_left_out(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    old = {"actors": {"tester": {**TESTER, "expect": []}}}
    flush(theatre, old, {})
    record = theatre / ".troupe" / WRITTEN
    record.write_bytes(record.read_bytes() + b'{"path":"actors/tes')  # an interrupted append
    flush(theatre, CONFIG, {})  # the earlier lines still vouch for the old file
    assert _actor_file(theatre).read_bytes() == render(CONFIG)["actors/tester.yaml"]


def test_a_flush_after_a_torn_last_line_records_its_file_and_reads_cleanly(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    old = {"actors": {"tester": {**TESTER, "expect": []}}}
    flush(theatre, old, {})
    record = theatre / ".troupe" / WRITTEN
    record.write_bytes(record.read_bytes() + b'{"path":"actors/tes')  # an interrupted append
    flush(theatre, CONFIG, {})
    new = render(CONFIG)["actors/tester.yaml"]
    assert file_hash(new) in written_by_flush(theatre / ".troupe")["actors/tester.yaml"]
    flush(theatre, old, {})  # and the record keeps reading as more is appended
    assert record.read_bytes().endswith(b"\n")


def test_a_flush_whose_record_append_fails_part_way_leaves_the_record_readable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    theatre = _theatre(tmp_path)
    old = {"actors": {"tester": {**TESTER, "expect": []}}}
    flush(theatre, old, {})
    record = theatre / ".troupe" / WRITTEN
    failing = fail_appends(monkeypatch, keep=10, only=record)
    with pytest.raises(OSError, match="space"):
        flush(theatre, CONFIG, {})
    assert failing.fired
    monkeypatch.undo()
    # The failed flush had replaced tester.yaml already; a flush that changes only tester.md,
    # which the record still vouches for, appends to the record again.
    third = {"actors": {"tester": {**CONFIG["actors"]["tester"], "character": "Another."}}}
    flush(theatre, third, {})
    assert record.read_bytes().endswith(b"\n")
    written = written_by_flush(theatre / ".troupe")
    assert file_hash(render(third)["actors/tester.md"]) in written["actors/tester.md"]


def test_a_malformed_line_before_the_last_is_refused_naming_the_record_and_the_fix(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    record = theatre / ".troupe" / WRITTEN
    record.write_bytes(b"not json\n" + record.read_bytes())
    with pytest.raises(TroupeError) as caught:
        flush(theatre, {"actors": {"tester": {**TESTER, "expect": []}}}, {})
    assert caught.value.code == "config.local-malformed"
    assert caught.value.path == str(record)
    assert "Delete the file" in caught.value.fix
    check_error(caught.value.to_data())


def _reordered(value: object, draw: Any) -> object:  # noqa: ANN401
    if isinstance(value, dict):
        keys = draw(st.permutations(list(value)))
        return {key: _reordered(value[key], draw) for key in keys}
    if isinstance(value, list):
        return [_reordered(item, draw) for item in value]
    return value


@given(st.dictionaries(st.text(min_size=1, max_size=4), JSON, max_size=4), st.data())
def test_a_file_depends_only_on_what_config_holds_not_the_order_values_were_set_in(
    options: dict[str, Any], data: st.DataObject
) -> None:
    # Replaying history sets an actor's values in another order than the command that set them.
    actor = {"runner": "scripted", "options": options, "expect": [], "character": "C."}
    reordered = _reordered(actor, data.draw)
    assert isinstance(reordered, dict)
    assert render_actor(reordered) == render_actor(actor)


# Requirement: Each runtime in config is projected to its own file

RUNTIME_FILE = validator_for(PROTOCOL_BASE + "config/runtime.schema.json")
MYHOST: dict[str, Any] = {
    "endpoint": "https://llm.example/v1",
    "model": "llama",
    "credential": {"env": "MY_KEY"},
}


def _runtime_file(theatre: Path, name: str) -> Path:
    return theatre / ".troupe" / "runtimes" / f"{name}.yaml"


def test_an_override_of_a_built_in_holds_only_what_config_sets() -> None:
    files = render({"runtimes": {"openai": {"model": "gpt-test"}}})
    url = f"https://troupe.run/protocol/{schemas.protocol_major()}/config/runtime.schema.json"
    assert files["runtimes/openai.yaml"].decode("utf-8") == (
        f"# yaml-language-server: $schema={url}\n$schema: {url}\nmodel: gpt-test\n"
    )


def test_no_runtimes_in_config_means_no_runtimes_directory(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    flush(theatre, CONFIG, {})
    assert not (theatre / ".troupe" / "runtimes").exists()


def test_a_removed_runtimes_file_is_removed(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    config = {"runtimes": {"myhost": MYHOST}}
    flush(theatre, config, {})
    assert _runtime_file(theatre, "myhost").is_file()
    recorded = {path: frozenset({file_hash(data)}) for path, data in render(config).items()}
    flush(theatre, {}, recorded)
    assert not _runtime_file(theatre, "myhost").exists()


def test_a_written_runtime_file_validates_against_its_schema_in_its_order() -> None:
    prices = {
        "gpt-4.1": {"input": 2, "output": 8, "cacheRead": 0.5},
        "llama": {"input": 0, "output": 0},
    }
    text = render({"runtimes": {"myhost": {**MYHOST, "prices": prices}}})["runtimes/myhost.yaml"]
    data = YAML(typ="safe", pure=True).load(text)
    RUNTIME_FILE.validate(data)
    assert list(data) == ["$schema", "endpoint", "model", "credential", "prices"]
    assert data["prices"] == prices


def test_the_runtime_files_fields_are_every_field_its_schema_defines_in_its_order() -> None:
    schema = load(SCHEMAS / "config" / "runtime.schema.json")
    assert list(RUNTIME_FIELD_ORDER) == list(schema["properties"])


# Requirement: Runtime files are a known kind


def test_a_runtime_file_is_a_known_kind() -> None:
    assert file_kind("runtimes/openai.yaml") is not None
    assert file_kind("runtimes/openai.md") is None
    assert file_kind("runtimes/OpenAI.yaml") is None


def test_a_stray_file_among_runtimes_is_refused_naming_it(tmp_path: Path) -> None:
    theatre = _theatre(tmp_path)
    (theatre / ".troupe" / "runtimes").mkdir()
    (theatre / ".troupe" / "runtimes" / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        flush(theatre, CONFIG, {})
    assert caught.value.code == "config.unknown-file"
    assert caught.value.details["paths"] == [".troupe/runtimes/notes.txt"]
