"""The fixture resume's unit tests record an actor's mid-step pause from is what a real perform
records (#694, unit-tests-runs-resume design D4): the scripted runner's writer calls wait mid-step
at step 2, after a flow's wait, in a real git theatre, and its run's events, normalised, are the
fixture's. When what perform records changes, this fails, rather than the unit tests going on
passing against a shape troupe no longer records."""

import dataclasses
import difflib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from flowtesting import actor, events, flow, run_flow, settle
from gitrepo import Repo
from resumetesting import MID_STEP_FIXTURE, normalised
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.runs.resume import resume

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
WAIT = {"tool": {"name": "wait", "input": {"for": "10m"}, "callId": "c7"}}


class _Clocked(Harness):
    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def test_a_real_mid_step_pause_records_what_the_unit_tests_fixture_holds(
    repo: Repo, tmp_path: Path
) -> None:
    made = _Clocked(repo)
    actor(made, "writer", INIT, WAIT, OK, tools=["wait"])
    flow(
        made,
        "mid",
        [
            {"tool": "wait", "with": {"for": "10m"}},
            {"actor": "writer"},
            {"tool": "wait", "with": {"for": "5m"}},
        ],
    )
    waited = run_flow(made, "mid")
    made.now = NOW + timedelta(minutes=10)
    request = m.ResumeRequest.from_data({"run": waited.performance_id})
    result: m.ResumeResult = settle(made, resume, request)
    paused = result.carried_on.run
    assert paused is not None
    assert (paused.step, paused.seq, paused.actor, paused.state) == (
        "writer",
        2,
        "writer",
        "waiting",
    )
    recorded = normalised(events(made, paused.run_id))
    held = json.loads(MID_STEP_FIXTURE.read_text(encoding="utf-8"))
    # The limits are the ones this run was given, which follow the shared allowance (and so does
    # whether each reads "caller" or "default"): checked against what it was given, and the rest
    # against the fixture, which holds what the default allowance records (test-limits-allowance).
    for held_in in (recorded["started"], recorded["paused"]["part"]):
        limits = held_in["limits"]
        assert {name: limit["value"] for name, limit in limits.items()} == made.limits.to_data()
        held_in["limits"] = held["started"]["limits"]
    if recorded != held:
        now = tmp_path / MID_STEP_FIXTURE.name
        text = json.dumps(recorded, sort_keys=True, indent=2) + "\n"
        now.write_text(text, encoding="utf-8")
        diff = "".join(
            difflib.unified_diff(
                MID_STEP_FIXTURE.read_text(encoding="utf-8").splitlines(keepends=True),
                text.splitlines(keepends=True),
                "fixture",
                "recorded now",
            )
        )
        pytest.fail(
            f"perform records an actor's mid-step pause differently from {MID_STEP_FIXTURE}. "
            f"What it records now is in {now}: if the change is meant, copy it over the fixture "
            "and check resume's unit tests (test_resume_mid_step_unit.py) still say what they "
            f"check.\n{diff}"
        )
