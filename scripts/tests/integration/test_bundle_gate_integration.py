"""bundle_gate.py run as the release workflow and check.py run it: a release pull request's commit
judged against its parent, with git (spec: releases; bundle-stale-pins design D2). Its tests that
stay in their own process are in unit/test_bundle_gate.py."""

import shutil
import subprocess
import sys
from pathlib import Path

from conftest import SCRIPTS, build_repo, clean_env, git

FIXTURES = SCRIPTS / "tests" / "fixtures" / "bundle-gate"


def release_pull_request(tmp_path: Path, release: str) -> Path:
    """A repository whose last commit is the release pull request's, on top of its base."""
    repo = build_repo(tmp_path / release).path
    for side in ("base", "head"):
        shutil.copytree(FIXTURES / release / side, repo, dirs_exist_ok=True)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", f"chore: {side}")
    return repo


def run(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "bundle_gate.py"), "--root", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env=clean_env(),
    )


def test_552_judged_against_its_parent_exits_1_naming_the_pins(tmp_path: Path) -> None:
    result = run(release_pull_request(tmp_path, "pr552"), "--base", "HEAD^1")
    assert result.returncode == 1
    assert "this releases troupe-run 0.5.0" in result.stderr
    assert "troupe pinned at 0.4.0, but .release-please-manifest.json gives it 0.5.0" in (
        result.stderr
    )
    assert result.stderr.count("  - ") == 14
    assert result.stdout == ""


def test_637_judged_against_its_parent_exits_0(tmp_path: Path) -> None:
    result = run(release_pull_request(tmp_path, "pr637"), "--base", "HEAD^1")
    assert (result.returncode, result.stderr) == (0, "")
    assert "troupe-run 0.6.0 releases at pins that match" in result.stdout


def test_judged_against_itself_releases_nothing_and_exits_0(tmp_path: Path) -> None:
    result = run(release_pull_request(tmp_path, "pr552"), "--base", "HEAD")
    assert (result.returncode, result.stderr) == (0, "")
    assert "releases no troupe-run" in result.stdout


def test_without_a_base_it_judges_against_origin_mains_merge_base(tmp_path: Path) -> None:
    repo = release_pull_request(tmp_path, "pr552")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD^1")
    assert run(repo).returncode == 1
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert run(repo).returncode == 0


def test_a_base_that_isnt_a_commit_exits_2_naming_it(tmp_path: Path) -> None:
    result = run(release_pull_request(tmp_path, "pr637"), "--base", "no-such-ref")
    assert result.returncode == 2
    assert "the base 'no-such-ref' isn't a commit here" in result.stderr


def test_no_origin_main_and_no_base_exits_2_with_the_fix(tmp_path: Path) -> None:
    result = run(release_pull_request(tmp_path, "pr637"))
    assert result.returncode == 2
    assert "git fetch origin main" in result.stderr
