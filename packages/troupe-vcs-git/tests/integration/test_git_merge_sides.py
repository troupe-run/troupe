"""The git adapter's merge sides, against real repositories (spec: vcs; config-projection-conflicts
design D2, D3)."""

from pathlib import Path

import pytest

from gitrepo import Repo, make_repo
from merge_sides_shared import (
    BOTH_EDITED,
    CHARACTER,
    FIRST_EDITED,
    THIRD_EDITED,
    branches,
    git_may_fail,
    write,
)
from troupe.core.vcs import MergeSides
from troupe_vcs_git import GitAdapter

ACTORS = ".troupe/actors"
YAML = f"{ACTORS}/tester.yaml"
MD = f"{ACTORS}/tester.md"


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return make_repo(tmp_path)


def _sides(repo: Repo, theatre: Path | None = None) -> dict[str, MergeSides]:
    adapter = GitAdapter(theatre or repo.path, source=repo.env)
    return dict(adapter.merge_sides_under(ACTORS))


# Requirement: The git adapter reads a conflicted path's sides from the index


def test_a_content_conflict_reports_both_sides_byte_for_byte(repo: Repo) -> None:
    branches(
        repo, {YAML: b"runner: a\n"}, feature=({YAML: b"runner: b\n"}), main={YAML: b"runner: c\n"}
    )
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    assert _sides(repo) == {YAML: MergeSides("conflicted", (b"runner: c\n", b"runner: b\n"))}


def test_a_modify_delete_conflict_reports_the_removed_side_as_absent(repo: Repo) -> None:
    branches(repo, {MD: b"Old.\n"}, feature={MD: b"New.\n"}, main={MD: None})
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    assert _sides(repo) == {MD: MergeSides("conflicted", (None, b"New.\n"))}


def test_a_cherry_pick_that_stops_on_the_file_reports_it_conflicted(repo: Repo) -> None:
    branches(
        repo, {YAML: b"runner: a\n"}, feature={YAML: b"runner: b\n"}, main={YAML: b"runner: c\n"}
    )
    assert git_may_fail(repo, "cherry-pick", "feature") != 0
    assert _sides(repo) == {YAML: MergeSides("conflicted", (b"runner: c\n", b"runner: b\n"))}


def test_two_reads_of_the_same_unmerged_path_record_the_same_index_entries(repo: Repo) -> None:
    branches(repo, {YAML: b"a\n"}, feature={YAML: b"b\n"}, main={YAML: b"c\n"})
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    first, second = _sides(repo)[YAML], _sides(repo)[YAML]
    assert first.index is not None
    assert first.index == second.index


def test_a_path_resolved_with_git_add_between_reads_is_left_out_of_the_second(repo: Repo) -> None:
    branches(repo, {YAML: b"a\n"}, feature={YAML: b"b\n"}, main={YAML: b"c\n"})
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    assert YAML in _sides(repo)
    repo.git("add", YAML)
    assert YAML not in _sides(repo)


def test_a_different_conflict_on_the_same_path_records_different_index_entries(
    repo: Repo,
) -> None:
    branches(
        repo,
        {YAML: b"a\n"},
        feature={YAML: b"b\n"},
        other={YAML: b"d\n"},
        main={YAML: b"c\n"},
    )
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    first = _sides(repo)[YAML]
    repo.git("merge", "--abort")
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "other") != 0
    second = _sides(repo)[YAML]
    assert first.index != second.index


def test_a_theatre_in_a_subdirectory_gets_theatre_relative_paths(repo: Repo) -> None:
    nested = f"sub/{YAML}"
    branches(repo, {nested: b"a\n"}, feature={nested: b"b\n"}, main={nested: b"c\n"})
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    assert _sides(repo, repo.path / "sub") == {YAML: MergeSides("conflicted", (b"c\n", b"b\n"))}


def test_a_conflicted_path_outside_the_directory_is_left_out(repo: Repo) -> None:
    branches(repo, {"notes.txt": b"a\n"}, feature={"notes.txt": b"b\n"}, main={"notes.txt": b"c\n"})
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    assert _sides(repo) == {}


# Requirement: The git adapter reports a clean merge only when it reproduces it


def test_a_clean_merge_in_progress_reports_the_parents_and_what_the_index_holds(repo: Repo) -> None:
    branches(
        repo,
        {MD: CHARACTER, YAML: b"runner: a\n"},
        feature={MD: FIRST_EDITED, YAML: b"runner: b\n"},
        main={MD: THIRD_EDITED, YAML: b"runner: c\n"},
    )
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0  # stopped by YAML
    sides = _sides(repo)
    assert sides[MD] == MergeSides("clean", (THIRD_EDITED, FIRST_EDITED), BOTH_EDITED)
    assert sides[YAML].kind == "conflicted"


def test_a_committed_clean_merge_reports_each_parents_version(repo: Repo) -> None:
    branches(repo, {MD: CHARACTER}, feature={MD: FIRST_EDITED}, main={MD: THIRD_EDITED})
    repo.git("merge", "-q", "--no-edit", "feature")
    assert _sides(repo) == {MD: MergeSides("clean", (THIRD_EDITED, FIRST_EDITED), BOTH_EDITED)}


def test_a_merge_commit_edited_before_it_was_committed_is_left_out(repo: Repo) -> None:
    branches(repo, {MD: CHARACTER}, feature={MD: FIRST_EDITED}, main={MD: THIRD_EDITED})
    repo.git("merge", "-q", "--no-commit", "--no-ff", "feature")
    write(repo, MD, BOTH_EDITED + b"Added by hand.\n")
    repo.commit_all("merge")
    assert _sides(repo) == {}


def test_a_merge_committed_with_its_conflict_markers_is_left_out(repo: Repo) -> None:
    branches(
        repo, {YAML: b"runner: a\n"}, feature={YAML: b"runner: b\n"}, main={YAML: b"runner: c\n"}
    )
    assert git_may_fail(repo, "merge", "-q", "--no-edit", "feature") != 0
    repo.commit_all("merge, markers and all")
    assert _sides(repo) == {}


def test_an_octopus_merge_reports_no_clean_merges(repo: Repo) -> None:
    other = f"{ACTORS}/other.md"
    branches(
        repo,
        {MD: CHARACTER, other: CHARACTER},
        one={MD: FIRST_EDITED},
        two={other: FIRST_EDITED},
        main={MD: THIRD_EDITED},
    )
    repo.git("merge", "-q", "--no-edit", "one", "two")
    assert len(repo.git("rev-parse", "HEAD^@").split()) == 3
    assert _sides(repo) == {}


def test_a_single_parent_head_with_no_merge_in_progress_reports_none(repo: Repo) -> None:
    branches(repo, {MD: CHARACTER}, main={MD: THIRD_EDITED})
    assert _sides(repo) == {}


def test_a_path_the_merge_left_equal_to_one_parent_is_left_out(repo: Repo) -> None:
    other = f"{ACTORS}/other.md"
    branches(
        repo,
        {MD: CHARACTER, other: CHARACTER},
        feature={other: FIRST_EDITED},
        main={MD: THIRD_EDITED},
    )
    repo.git("merge", "-q", "--no-edit", "feature")
    assert _sides(repo) == {}


def test_before_the_first_commit_there_are_no_merge_sides(repo: Repo) -> None:
    write(repo, MD, CHARACTER)
    assert _sides(repo) == {}
