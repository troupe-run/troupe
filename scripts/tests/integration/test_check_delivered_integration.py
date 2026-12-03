"""ruff, run as check.py's gates run it, leaves out a file only because the delivery manifest lists
it (spec: python-support; delivered-file-lists design D4)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import REPO

import check

FRESH = "scripts/fresh.py"
"""A newly delivered file, in a form troupe's lint and format both reject."""
REJECTED = "import os\nx  =  1\n"
"""An unused import (F401) and spacing ruff format rewrites."""


def repository(root: Path, delivered: list[str]) -> Path:
    root.mkdir()
    shutil.copy(REPO / "pyproject.toml", root / "pyproject.toml")
    (root / FRESH).parent.mkdir(parents=True)
    (root / FRESH).write_text(REJECTED, encoding="utf-8")
    (root / check.DELIVERY).parent.mkdir(parents=True)
    (root / check.DELIVERY).write_text(json.dumps({"files": delivered}), encoding="utf-8")
    return root


def run(label: str, root: Path) -> subprocess.CompletedProcess[str]:
    command = dict(check.gates(root=root))[label]
    return subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("label", ["ruff lint", "ruff format"])
def test_a_delivered_file_passes_only_while_the_manifest_lists_it(
    tmp_path: Path, label: str
) -> None:
    listed = run(label, repository(tmp_path / "listed", [".githooks/pre-commit", FRESH]))
    assert listed.returncode == 0, listed.stdout + listed.stderr

    unlisted = run(label, repository(tmp_path / "unlisted", [".githooks/pre-commit"]))
    output = (unlisted.stdout + unlisted.stderr).replace("\\", "/")
    assert unlisted.returncode == 1, output
    assert FRESH in output, output


def test_a_delivery_run_that_selects_no_tests_fails(tmp_path: Path) -> None:
    """--delivery's tests run unscoped, so pytest's "no tests ran" is a failure, not the scoped
    check's nothing-to-test (delivered-file-lists design D5)."""
    no_tests = [sys.executable, "-c", f"raise SystemExit({check.NO_TESTS_RAN})"]
    assert check.run_gates([("tests", no_tests)], tmp_path) == check.NO_TESTS_RAN
