"""Resuming an actor's run paused mid-step, in this process (spec: pauses, "Resume carries an
agent's run on as the same run", "Resume refuses what it can't carry on"; runner-resume design D10,
D11; #694, unit-tests-runs-resume design D4). An actor's step runs its runner in a process of its
own, so the paused run is recorded by the test, from resumetesting's MID_STEP_FIXTURE, a real
perform's record that integration/test_resume_mid_step_fixture.py keeps true, and the driver
resume hands it to is replaced by one that records what it's given.

Carrying it on for real, the runner re-entered, is in integration/test_flows_mid_step_resume.py."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from resumetesting import (
    DIRECTION,
    MID_STEP_FIXTURE,
    WORKED_AT,
    MidStep,
    Theatre,
    files_theatre,
    normalised,
    substituted,
)
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import resume as resuming
from troupe.core.runs.changes import view_of

PAUSED = [
    "Run.Started",
    "Run.WorktreeMade",
    "Run.Reported",
    "Run.Reported",
    "Run.Reported",
    "Run.Paused",
]
"""What the paused run's stream holds before it's resumed, as the fixture records it."""


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


class _Driven:
    """``_drive`` replaced: what each call was given, answered with the paused run's summary."""

    def __init__(self, run: str, monkeypatch: pytest.MonkeyPatch) -> None:
        self.run = run
        self.calls: list[dict[str, Any]] = []
        self.reentered: list[tuple[Any, ...]] = []
        monkeypatch.setattr(resuming, "_drive", self._drive)
        monkeypatch.setattr(resuming, "reenter_step", self._reenter)

    async def _drive(
        self,
        prepared: Any,  # noqa: ANN401
        steps: Any,  # noqa: ANN401
        at: str,
        seq: int,
        performance: str,
        direction: str,
        base: Any,  # noqa: ANN401
        **given: Any,  # noqa: ANN401
    ) -> m.RunSummary:
        self.calls.append(
            {
                "steps": steps,
                "at": at,
                "seq": seq,
                "performance": performance,
                "direction": direction,
                "base": base,
            }
            | given
        )
        return view_of(prepared.store, self.run).summary("waiting")

    async def _reenter(self, *given: Any) -> None:  # noqa: ANN401
        self.reentered.append(given)


def _paused(theatre: Theatre, monkeypatch: pytest.MonkeyPatch, **needs: bool) -> MidStep:
    paused = theatre.paused_mid_step(monkeypatch, **needs)
    theatre.now = paused.due
    return paused


# Requirement: Resume refuses what it can't carry on


@pytest.mark.parametrize(
    ("needs", "missing"),
    [
        ({"conversation": False}, ["conversation"]),
        ({"worktree": False}, ["worktree"]),
        ({"baseline": False}, ["baseline"]),
        (
            {"conversation": False, "worktree": False, "baseline": False},
            ["conversation", "worktree", "baseline"],
        ),
    ],
)
def test_resume_of_a_run_whose_conversation_worktree_or_baseline_is_gone_is_refused(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch, needs: dict[str, bool], missing: list[str]
) -> None:
    paused = _paused(theatre, monkeypatch, **needs)
    for rehearse in (True, False):
        refused = theatre.refused(
            resuming.resume, m.ResumeRequest(run=paused.performance, rehearse=rehearse)
        )
        assert refused.code == "run.cannot-carry-on"
        assert refused.details == {"run": paused.run, "missing": missing}
    assert theatre.topics(paused.run) == PAUSED


def test_resume_of_a_run_that_started_before_runs_recorded_their_limits_is_refused(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec: run-limits, "A run paused before limits were recorded".
    paused = _paused(theatre, monkeypatch, limits=False)
    for rehearse in (True, False):
        refused = theatre.refused(
            resuming.resume, m.ResumeRequest(run=paused.performance, rehearse=rehearse)
        )
        assert refused.code == "run.cannot-carry-on"
        assert refused.details == {"run": paused.run, "missing": ["limits"]}
        assert "before troupe recorded a run's limits" in refused.problem
        assert f"troupe discard {paused.performance[:8]}" in refused.fix
    assert theatre.topics(paused.run) == PAUSED


def test_a_run_with_no_recorded_limits_is_refused_saying_why_and_to_discard_it_by_short_id(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = _paused(theatre, monkeypatch, limits=False)
    refused = theatre.refused(resuming.resume, m.ResumeRequest(run=paused.performance))
    assert refused.problem == (
        f"Run {paused.run} started before troupe recorded a run's limits, so it can't be "
        "carried on under the limits it started with."
    )
    assert refused.fix == (
        f"Discard the performance, then perform it again: troupe discard {paused.performance[:8]}"
    )


# Requirement: Resume carries an agent's run on as the same run


def test_a_rehearsed_mid_step_resume_rehearses_its_step_again_and_the_steps_after(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = _paused(theatre, monkeypatch)
    result = theatre.resume(paused.performance, rehearse=True)
    assert (result.run, result.rehearsed) == (paused.run, True)
    rehearsal = result.carried_on.rehearsal
    assert rehearsal is not None
    assert (rehearsal.flow, rehearsal.actor) == ("mid", "writer")
    steps = rehearsal.steps or []
    assert [step.actor for step in steps] == ["writer", None]
    assert steps[1].tool is not None
    assert steps[1].tool.inputs == {"for": {"type": "duration", "value": 300}}
    assert rehearsal.workspace is not None
    assert rehearsal.workspace.base == WORKED_AT  # the run's own base, not HEAD's
    assert rehearsal.direction is not None
    assert rehearsal.direction.length >= len(DIRECTION)  # told the performance's direction
    assert theatre.topics(paused.run) == PAUSED


def test_a_mid_step_resume_records_only_the_resume_and_re_enters_its_step(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = _paused(theatre, monkeypatch)
    driven = _Driven(paused.run, monkeypatch)
    result = theatre.resume(paused.performance)
    assert result.run == paused.run
    assert theatre.topics(paused.run) == [*PAUSED, "Run.Resumed"]
    [call] = driven.calls
    # The step re-entered as the performance's second run, and the steps it reaches (D2).
    assert (call["at"], call["seq"]) == ("writer", 2)
    assert list(call["steps"]) == ["writer", "wait-2"]
    assert call["steps"]["writer"].step.what.actor == "writer"
    assert call["performance"] == paused.performance
    assert call["direction"] == DIRECTION
    assert call["base"] == (WORKED_AT, "")  # its own base; recorded with no prefix
    [earlier] = call["earlier"]
    assert (earlier.index, earlier.actor) == (1, "wait")
    assert call["built_on"] is None  # the wait before it holds no work
    assert call["inputs"] == {}
    assert "before" not in call
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == paused.run
    assert result.carried_on.performance is not None
    assert result.carried_on.performance.performance_id == paused.performance


def test_re_entering_hands_the_step_the_run_and_the_tools_output(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = _paused(theatre, monkeypatch)
    driven = _Driven(paused.run, monkeypatch)
    theatre.resume(paused.performance)
    [call] = driven.calls
    ready = object()
    asyncio.run(call["reenter"](ready, "told"))
    [(prepared, handed, view, output, told)] = driven.reentered
    assert prepared.session.theatre == theatre.path
    assert prepared.store.theatre == theatre.path
    assert handed is ready
    assert told == "told"
    assert view.run_id == paused.run
    assert view.pauses[-1]["resumed"]["early"] is False
    assert set(output) == {"for", "due", "resumed", "early"}
    assert output["for"] == {"type": "duration", "value": 600}
    assert output["early"] == {"type": "yes-no", "value": "no"}


def test_a_mid_step_resume_now_is_recorded_early_with_the_reason(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = theatre.paused_mid_step(monkeypatch)
    driven = _Driven(paused.run, monkeypatch)
    theatre.resume(paused.run, now=True, reason="the review is in")
    resumed = theatre.event(paused.run, "Run.Resumed")
    assert resumed["early"] is True
    assert resumed["_lineage"]["reason"] == "the review is in"
    [call] = driven.calls
    asyncio.run(call["reenter"](object(), "told"))
    [(*_, output, _)] = driven.reentered
    assert output["early"] == {"type": "yes-no", "value": "yes"}


def test_a_drive_that_fails_after_a_mid_step_resume_with_no_work_held_is_raised_as_it_was(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = _paused(theatre, monkeypatch)

    async def failing(*_: object, **__: object) -> None:
        raise TroupeError(
            "performance.running",
            problem="Another command drives it.",
            fix="Wait for it.",
            details={"performance": paused.performance},
        )

    monkeypatch.setattr(resuming, "_drive", failing)
    refused = theatre.refused(resuming.resume, m.ResumeRequest(run=paused.performance))
    assert refused.code == "performance.running"
    # Nothing holds work yet (writer is mid-step, the wait holds none), so there's nothing to
    # settle and no hint is added (perform's stopped_says).
    assert (refused.problem, refused.fix) == ("Another command drives it.", "Wait for it.")
    assert theatre.topics(paused.run)[-1] == "Run.Resumed"


def test_normalising_a_record_with_a_windows_scratch_path_gives_back_the_fixture() -> None:
    held = json.loads(MID_STEP_FIXTURE.read_text(encoding="utf-8"))
    recorded = substituted(
        held,
        {
            "<run>": "0f6b1c3e-5a2d-4e8f-9b7a-1c2d3e4f5a6b",
            "<base>": WORKED_AT,
            "<baseline>": "b0a5" + "1" * 36,
            "<conversation>": "sha256:" + "c" * 64,
            "<config>": "c0f1" + "2" * 36,
            "<direction>": DIRECTION,
            "<until>": "2026-12-11T20:10:00+11:00",
            "<scratch>": r"C:\Users\runneradmin\AppData\Local\Temp\troupe-scratch-x1",
        },
    )
    assert "\\" in recorded["paused"]["scratch"]
    events = [
        ("Run.Started", recorded["started"]),
        ("Run.WorktreeMade", recorded["worktreeMade"]),
        *(("Run.Reported", reported) for reported in recorded["reported"]),
        ("Run.Paused", recorded["paused"]),
    ]

    assert normalised(events) == held
