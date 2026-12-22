"""The diff a landing step's cue counts: read only when the gate's first approver is cued, a role
other than troupe, and the run reaches the gate at its landing step (spec: gates, "Reaching a role
other than troupe raises a cue"; gates-to-roles design D4). The cue raised for real is
integration/test_run_gates.py's."""

from typing import Any

import pytest

from troupe.core.runs.plan import StepPosition
from troupe.core.runs.recording import _cue_patch
from troupe.core.runs.routes import Routes

DIFF = "sha256:" + "d" * 64
SOFAR = "sha256:" + "s" * 64
CHANGES: dict[str, Any] = {"state": "captured", "diff": DIFF, "added": 1}
LANDS = StepPosition(1, 1)
GOES_ON = StepPosition(
    1,
    2,
    "write",
    Routes(
        "write",
        {"write": {"done": "review"}, "review": {"done": "land"}},
        frozenset({"write", "review"}),
    ),
)
"""A step whose done exit goes on to an actor step: its gate lets the work go on, landing none."""


class Reader:
    """A ``read`` that records what it was asked for."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def __call__(self, ref: str) -> bytes:
        self.asked.append(ref)
        return b"the patch of " + ref.encode()


@pytest.mark.parametrize("approvers", [["qa"], ["director"], ["qa", "troupe"]])
def test_a_landing_step_whose_first_approver_is_cued_reads_its_work(approvers: list[str]) -> None:
    read = Reader()
    patch = _cue_patch(approvers, CHANGES, "succeeded", LANDS, built=False, read=read)
    assert patch == b"the patch of " + DIFF.encode()
    assert read.asked == [DIFF]


def test_a_built_landing_step_reads_the_diff_so_far() -> None:
    read = Reader()
    changes = {**CHANGES, "sofar": SOFAR}
    assert _cue_patch(["qa"], changes, "succeeded", LANDS, built=True, read=read) is not None
    assert read.asked == [SOFAR]


@pytest.mark.parametrize(
    ("approvers", "changes", "outcome", "position"),
    [
        (["troupe", "qa"], CHANGES, "succeeded", LANDS),
        (None, CHANGES, "succeeded", LANDS),
        (["qa"], None, "succeeded", LANDS),
        (["qa"], CHANGES, "failed", LANDS),
        (["qa"], CHANGES, "succeeded", GOES_ON),
        (["qa"], {"state": "captured"}, "succeeded", LANDS),
    ],
    ids=["troupe-first", "no-gate", "no-changes", "failed", "not-landing", "nothing-to-land"],
)
def test_anything_else_reads_nothing(
    approvers: list[str] | None,
    changes: dict[str, Any] | None,
    outcome: str,
    position: StepPosition,
) -> None:
    read = Reader()
    assert _cue_patch(approvers, changes, outcome, position, built=False, read=read) is None
    assert read.asked == []


def test_a_cued_landing_step_with_no_reader_has_no_patch() -> None:
    assert _cue_patch(["qa"], CHANGES, "succeeded", LANDS, built=False, read=None) is None
