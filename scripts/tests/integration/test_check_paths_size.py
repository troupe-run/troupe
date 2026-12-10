"""The declaration skips no file the size gate measures, so a commit of OpenSpec files alone still
runs the size gate (spec: quality-check, "The declaration skips no file the size gate measures";
openspec-size-scope design D2; #733). Ported from troupe-run/infrastructure's
scripts/tests/test_guard_check_paths.py (#548)."""

import dataclasses
import subprocess
from collections.abc import Callable

from conftest import REPO, Repo, clean_env, git

import guard
import quality_gates


def skipped_measured_files(skip: tuple[str, ...]) -> list[str]:
    """Each tracked text file the size gate measures that an entry of `skip` covers, with the entry.
    Text files only, as git sees them (`git grep -I`), since the size gate doesn't measure binary
    ones."""
    size = quality_gates.read_config(REPO).size
    assert size is not None
    listed = subprocess.run(
        ["git", "grep", "-I", "--name-only", "-z", "-e", ""],
        cwd=REPO, capture_output=True, check=True, env=clean_env(),
    ).stdout.decode()  # fmt: skip
    delivered = quality_gates.delivered_paths(REPO)
    measured = [
        path
        for path in listed.split("\0")
        if path and path not in delivered and not quality_gates.excluded(path, size.exclude)
    ]
    assert measured, "the size gate measures some tracked file"
    return [
        f"{path} (skipped by `{entry}`)"
        for path in measured
        for entry in skip
        if guard.check_scope([path], guard.CheckPaths(skip=(entry,), scopes=())).label == "none"
    ]


def test_no_file_the_size_gate_measures_is_skipped() -> None:
    """A skipped path runs no gate before a commit, so a file the size gate measures must be in a
    scope or in no group."""
    skip = guard.check_paths((REPO / guard.CHECK_PATHS).read_text(encoding="utf-8")).skip
    skipped = skipped_measured_files(skip)
    assert not skipped, "the size gate measures these, but the commit check skips them:\n" + (
        "\n".join(skipped)
    )


def test_skipping_openspec_would_skip_a_main_spec_the_size_gate_measures() -> None:
    skipped = skipped_measured_files(("openspec/**",))
    assert "openspec/specs/quality-check/spec.md (skipped by `openspec/**`)" in skipped


def test_skipping_only_the_archive_skips_nothing_the_size_gate_measures() -> None:
    assert skipped_measured_files(("openspec/changes/archive/**",)) == []


def test_a_main_spec_grown_past_the_limit_fails_the_size_gate(
    make_repo: Callable[[], Repo],
) -> None:
    """What the `openspec` scope's check catches at an archive commit: a main spec grown past
    block_above, with no ceiling of its own (troupe's [size] without [size.allow])."""
    size = quality_gates.read_config(REPO).size
    assert size is not None
    limits = dataclasses.replace(size, allow={})
    repo = make_repo()
    spec = "openspec/specs/runs/spec.md"
    repo.write(spec, "x" * (limits.block_above - 1) + "\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "chore: base")
    repo.write(spec, "x" * limits.block_above + "\n")
    result = quality_gates.size_result(repo.path, "HEAD", limits)
    assert any(spec in problem for problem in result.problems), result.problems
