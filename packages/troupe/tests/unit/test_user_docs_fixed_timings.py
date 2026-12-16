"""The performances page's fixed timings are troupe's defaults (spec: user-docs; docs-audit-fixes
design D6)."""

import re
from pathlib import Path

import pytest

from troupe.core import defaults

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

pytestmark = pytest.mark.docs  # reads docs/ (scripts/check-paths.toml)

PAGE = TESTS_ROOT.parents[2] / "docs" / "the-company" / "performances-and-runs.md"


def _seconds(value: float) -> str:
    """A duration as the page writes it, such as ``2s`` or ``2m``."""
    assert value == int(value), f"{value} isn't whole seconds: write it on the page another way"
    whole = int(value)
    return f"{whole // 60}m" if whole and whole % 60 == 0 else f"{whole}s"


def fixed_timings(page: str) -> str:
    match = re.search(r"^\*\*Fixed timings\.\*\*(.*?)(?:\n\n|\Z)", page, re.MULTILINE | re.DOTALL)
    assert match is not None, "the performances page has no **Fixed timings.** paragraph"
    return " ".join(match.group(1).split())


def test_the_worktree_notice_timing_is_troupes_default() -> None:
    text = fixed_timings(PAGE.read_text(encoding="utf-8"))
    assert f"after {_seconds(defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS)}" in text


def test_the_follow_check_timing_is_troupes_default() -> None:
    text = fixed_timings(PAGE.read_text(encoding="utf-8"))
    assert f"every {_seconds(defaults.LOGS_LEASE_CHECK_SECONDS)}" in text


def test_the_warm_up_timing_is_troupes_default() -> None:
    text = fixed_timings(PAGE.read_text(encoding="utf-8"))
    assert f"up to {_seconds(defaults.RUNNER_WARM_UP_TIMEOUT_SECONDS)}" in text
