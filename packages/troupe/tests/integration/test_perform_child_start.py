"""A test's perform child fails within a bound when it never starts, and shows why
(git-timeout-flake design D2 to D4, #613)."""

import shutil
import time
from pathlib import Path

import pytest

from run_queries_shared import Child
from runtesting import INIT, script, theatre, turn
from storetesting import WITHIN

HANG = script(INIT, turn("one"), {"hang": True})


def test_a_child_that_never_starts_fails_within_its_bound_with_its_stack(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    repo = theatre(tmp_path)
    began = time.monotonic()
    with pytest.raises(AssertionError) as caught:
        Child(repo, HANG, stop="never", start_within=1.0)
    assert time.monotonic() - began < 1.0 + WITHIN
    assert "before it printed STARTED" in str(caught.value)
    # The child's own stack, dumped as its bound passed: where it was stuck.
    err = capfd.readouterr().err
    assert "most recent call first" in err, err
    assert "perform_child.py" in err, err


def test_a_child_that_fails_before_its_first_event_fails_with_its_exit_status_and_error(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    repo = theatre(tmp_path)
    shutil.rmtree(repo.path / ".git")
    with pytest.raises(AssertionError) as caught:
        Child(repo, HANG)
    assert "exit status 1" in str(caught.value)
    assert "TroupeError" in capfd.readouterr().err
