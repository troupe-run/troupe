"""The changelog page links the changelog of every part that has a release tag (spec: user-docs,
"A released part's changelog is linked"; docs-audit-fixes design D4). An integration test, since it
asks git for the tags."""

import subprocess
from pathlib import Path

import pytest

from user_docs_changelog_shared import CONFIG, PAGE, unlinked_releases

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

pytestmark = pytest.mark.docs  # reads docs/ (scripts/check-paths.toml)

ROOT = TESTS_ROOT.parents[2]


def _tags() -> list[str]:
    result = subprocess.run(
        ["git", "tag", "--list"],  # noqa: S607 - git from the test environment's PATH
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.split()


def test_the_page_links_every_released_parts_changelog() -> None:
    page = (ROOT / PAGE).read_text(encoding="utf-8")
    assert unlinked_releases(page, (ROOT / CONFIG).read_text(encoding="utf-8"), _tags()) == []
