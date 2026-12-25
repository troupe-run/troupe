"""Each hang guard that once was a fixed 30 s, the shared allowance's default, reads the allowance,
so raising TROUPE_TEST_ALLOWANCE raises it too, and a hand-written 30 can't come back unnoticed
(test-limits-allowance, coordinator decision 2026-12-25).

Each module is imported in a child process with the allowance at 45, from its own suite's
directories, so this test doesn't bring any suite in."""

import json
import os
import subprocess
import sys

import pytest
from conftest import REPO

RAISED = 45.0

BOUNDS = (
    ("packages/troupe/tests", "platform_processes_shared", "EXIT_BOUND_SECONDS"),
    ("packages/troupe/tests", "claude_stand_in", "TIMEOUT"),
    ("packages/troupe/tests", "test_event_service_integration", "CHILD_LINE_SECONDS"),
    ("packages/troupe/tests", "test_platform_locks", "STALL_ALLOWANCE"),
    ("packages/troupe/tests", "test_platform_processes", "WAIT_LIMIT"),
    ("plugins/runner-scripted/tests", "test_scripted_runner_unit", "INPUT_OPEN_LIMIT"),
    ("scripts/tests", "conftest", "STOP_TREE_WITHIN"),
    ("scripts/tests", "test_flake_campaign_integration", "STOP_SEEN_WITHIN"),
)
"""Each bound: its suite's tests directory, its module and its name. A new one is added here."""

READ = """
import importlib, json, sys
from pathlib import Path

suite, module, name = sys.argv[1:]
root = Path(suite)
sys.path[:0] = [str(path) for path in (root, *sorted(p for p in root.rglob("*") if p.is_dir()))]
print(json.dumps(getattr(importlib.import_module(module), name)))
"""
"""Put the suite's tests directory and every directory under it on the path, as its runs do, then
print the bound as its module reads it."""


@pytest.mark.parametrize(("suite", "module", "name"), BOUNDS, ids=[b[2] for b in BOUNDS])
def test_each_bound_that_was_a_fixed_30_s_reads_the_allowance(
    suite: str, module: str, name: str
) -> None:
    env = {**os.environ, "TROUPE_TEST_ALLOWANCE": str(RAISED)}
    env.pop("PYTHONPATH", None)
    read = subprocess.run(
        [sys.executable, "-c", READ, str(REPO / suite), module, name],
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO,
        timeout=120,
        check=False,
    )
    assert read.returncode == 0, read.stderr
    assert json.loads(read.stdout) == RAISED, (
        f"{suite}'s {module}.{name} is {read.stdout.strip()} with TROUPE_TEST_ALLOWANCE={RAISED:g}:"
        " a bound on a step the test doesn't control takes the shared allowance"
    )
