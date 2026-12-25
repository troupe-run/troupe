"""Each named hang guard that once was a fixed number of seconds reads its multiple of the shared
allowance, so raising TROUPE_TEST_ALLOWANCE raises it too, and a hand-written number can't come
back unnoticed (test-limits-allowance, coordinator decisions 2026-12-25). At the default of 30 each
reads what it was written as: 30 s is the allowance, 60 s twice it, and so on.

Each module is imported in a child process with the allowance at 45, from its own suite's
directories, so this test doesn't bring any suite in."""

import json
import os
import subprocess
import sys

import pytest
from allowance_shared import ALLOWANCE
from conftest import REPO

RAISED = 45.0

BOUNDS = (
    ("packages/troupe/tests", "platform_processes_shared", "EXIT_BOUND_SECONDS", 1),
    ("packages/troupe/tests", "claude_stand_in", "TIMEOUT", 1),
    ("packages/troupe/tests", "test_event_service_integration", "CHILD_LINE_SECONDS", 1),
    ("packages/troupe/tests", "test_platform_locks", "STALL_ALLOWANCE", 1),
    ("packages/troupe/tests", "test_platform_processes", "WAIT_LIMIT", 1),
    ("plugins/runner-scripted/tests", "test_scripted_runner_unit", "INPUT_OPEN_LIMIT", 1),
    ("scripts/tests", "conftest", "STOP_TREE_WITHIN", 1),
    ("scripts/tests", "test_flake_campaign_integration", "STOP_SEEN_WITHIN", 1),
    ("packages/troupe/tests", "storetesting", "OS_REPORT_WITHIN", 4),
    ("packages/troupe/tests", "storetesting", "SLOW_STRETCH_SECONDS", 2),
    ("packages/troupe/tests", "test_flows_question_timeouts_end_to_end", "OVERDUE_WITHIN", 2),
    ("packages/troupe/tests", "runtesting", "REAL_RUNNER_LIMITS.start_timeout", 2),
    ("packages/troupe/tests", "runtesting", "REAL_RUNNER_LIMITS.run_timeout", 4),
    ("plugins/runner-mistralrs/tests", "mistralrs_harness", "READ_TIMEOUT_SECONDS", 4),
    ("scripts/tests", "test_stop_tree", "STARTED_WITHIN", 2),
    ("scripts/tests", "test_flake_hunt", "HUNT_START_WITHIN", 2),
    ("scripts/tests", "test_flake_hunt", "HUNT_ROUND_WITHIN", 4),
    ("scripts/tests", "test_flake_campaign_integration", "HUNT_ROUND_WITHIN", 4),
    ("scripts/tests", "test_flake_campaign_integration", "CAMPAIGN_START_WITHIN", 10),
    ("scripts/tests", "test_flake_campaign_integration", "CAMPAIGN_RUN_WITHIN", 20),
)
"""Each bound: its suite's tests directory, its module, its name (an attribute path) and the
multiple of the allowance it is. A new one is added here."""

READ = """
import functools, importlib, json, sys
from pathlib import Path

suite, module, name = sys.argv[1:]
root = Path(suite)
sys.path[:0] = [str(path) for path in (root, *sorted(p for p in root.rglob("*") if p.is_dir()))]
print(json.dumps(functools.reduce(getattr, name.split("."), importlib.import_module(module))))
"""
"""Put the suite's tests directory and every directory under it on the path, as its runs do, then
print the bound as its module reads it."""


@pytest.mark.parametrize(
    ("suite", "module", "name", "multiple"), BOUNDS, ids=[f"{b[1]}.{b[2]}" for b in BOUNDS]
)
def test_each_bound_reads_its_multiple_of_the_allowance(
    suite: str, module: str, name: str, multiple: int
) -> None:
    env = {**os.environ, "TROUPE_TEST_ALLOWANCE": str(RAISED)}
    env.pop("PYTHONPATH", None)
    read = subprocess.run(
        [sys.executable, "-c", READ, str(REPO / suite), module, name],
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO,
        timeout=4 * ALLOWANCE,
        check=False,
    )
    assert read.returncode == 0, read.stderr
    assert json.loads(read.stdout) == multiple * RAISED, (
        f"{suite}'s {module}.{name} is {read.stdout.strip()} with TROUPE_TEST_ALLOWANCE={RAISED:g},"
        f" not {multiple} times it: a bound on a step the test doesn't control takes the allowance"
    )
