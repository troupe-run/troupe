"""Resuming a paused flow, in this process, on a theatre with no version control: flows of wait
steps performed and resumed at a clock the test moves (spec: pauses, "troupe resume is refused
before it's due", "troupe resume carries a paused performance on"; pause-and-resume design D8,
D9; #694, unit-tests-runs-resume design D2).

The same against a git theatre, with actor steps either side of the wait, is in
integration/test_flows_resume.py; a question's limit and answer are in test_resume_answer_unit.py,
and an actor's run carried on mid-step in test_resume_mid_step_unit.py."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from resumetesting import BASE, NOW, PREFIX, Theatre, files_theatre, wait
from troupe.core.client import messages as m
from troupe.core.runs import queries
from troupe.core.runs import resume as resuming
from troupe.core.runs.changes import view_of
from troupe.core.runs.perform import prepare
from troupe.core.runs.queries import claim_performance

DUE = NOW + timedelta(minutes=10)
PERSON = {"kind": "human", "id": "ada@example.com", "source": "env"}


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


def _waiting(theatre: Theatre, *steps: dict[str, Any]) -> m.RunSummary:
    """A flow of a 10 minute wait and then ``steps``, performed: waiting at the wait."""
    theatre.flow("waits", [wait(10), *steps])
    return theatre.perform("waits")


def _refused(theatre: Theatre, run: str, **asked: Any) -> Any:  # noqa: ANN401
    return theatre.refused(resuming.resume, m.ResumeRequest.from_data({"run": run, **asked}))


def _at(value: dict[str, Any]) -> datetime:
    """A datetime value's instant, whichever zone it's written in."""
    assert value["type"] == "datetime"
    return datetime.fromisoformat(value["value"])


# Requirement: troupe resume is refused before it's due


def test_resume_a_second_before_its_due_is_refused_and_records_nothing(theatre: Theatre) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = DUE - timedelta(seconds=1)
    refused = _refused(theatre, paused.performance_id)
    assert refused.code == "performance.not-due"
    assert "--now --reason" in refused.fix
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Paused"]


def test_resume_of_an_ended_performance_is_refused_as_not_paused(theatre: Theatre) -> None:
    paused = _waiting(theatre)
    theatre.now = DUE
    theatre.resume(paused.performance_id)
    refused = _refused(theatre, paused.performance_id)
    assert refused.code == "performance.not-paused"
    assert refused.details == {"performance": paused.performance_id}


def test_resume_naming_no_run_or_performance_is_refused_and_records_nothing(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre)
    theatre.now = DUE
    assert _refused(theatre, "0000000f").code == "run.not-found"
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Paused"]


# Requirement: troupe resume carries a paused performance on


def test_resume_when_due_records_the_wait_resumed_and_ended_by_the_person(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = DUE
    result = theatre.resume(paused.performance_id[:8])
    assert result.run == paused.run_id
    assert result.rehearsed is False
    assert theatre.topics(paused.run_id) == [
        "Run.Started",
        "Run.Paused",
        "Run.Resumed",
        "Run.Ended",
        "Run.Exited",
    ]
    resumed = theatre.event(paused.run_id, "Run.Resumed")
    assert resumed["early"] is False
    assert resumed["_lineage"]["actor"] == PERSON
    assert resumed["_lineage"]["via"] == "cli"
    assert resumed["_lineage"]["performance"] == paused.performance_id
    assert "reason" not in resumed["_lineage"]
    ended = theatre.event(paused.run_id, "Run.Ended")
    assert ended["outcome"] == {"outcome": "succeeded"}
    output = ended["output"]
    assert set(output) == {"for", "due", "resumed", "early"}
    assert output["for"] == {"type": "duration", "value": 600}
    assert (_at(output["due"]), _at(output["resumed"])) == (DUE, DUE)
    assert output["early"] == {"type": "yes-no", "value": "no"}
    assert ended["_lineage"]["change"] == resumed["_lineage"]["change"]


def test_resume_when_due_drives_the_next_step_and_returns_it_and_the_performance(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = DUE
    carried = theatre.resume(paused.performance_id).carried_on
    assert carried.rehearsal is None
    assert carried.landing is None
    following = carried.run
    assert following is not None
    assert following.run_id != paused.run_id
    assert (following.step, following.seq, following.state) == ("wait-2", 2, "waiting")
    assert following.tool is not None
    assert following.tool.inputs == {"for": {"type": "duration", "value": 300}}
    assert theatre.topics(following.run_id) == ["Run.Started", "Run.Paused"]
    performance = carried.performance
    assert performance is not None
    assert performance.performance_id == paused.performance_id
    assert (performance.state, performance.step, performance.seq, performance.steps) == (
        "waiting",
        "wait-2",
        2,
        2,
    )
    assert performance.runs == [paused.run_id, following.run_id]


def test_resume_now_cuts_the_wait_short_recording_who_and_why(theatre: Theatre) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = NOW + timedelta(minutes=3)
    theatre.resume(paused.run_id, now=True, reason="the build is green")
    resumed = theatre.event(paused.run_id, "Run.Resumed")
    assert resumed["early"] is True
    assert resumed["_lineage"]["reason"] == "the build is green"
    assert resumed["_lineage"]["actor"] == PERSON
    ended = theatre.event(paused.run_id, "Run.Ended")
    assert ended["output"]["early"] == {"type": "yes-no", "value": "yes"}
    assert _at(ended["output"]["resumed"]) == theatre.now
    assert ended["_lineage"]["reason"] == "the build is green"


def test_a_second_wait_pauses_again_and_a_second_resume_ends_the_performance(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = DUE
    second = theatre.resume(paused.performance_id).carried_on.run
    assert second is not None
    theatre.now = DUE + timedelta(minutes=5)
    result = theatre.resume(paused.performance_id)
    assert result.run == second.run_id
    *_, (topic, end) = theatre.events(paused.performance_id)
    assert (topic, end["outcome"]) == ("Performance.Ended", "completed")
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == second.run_id
    assert result.carried_on.run.state == "ended"


def test_resuming_the_last_step_ends_the_run_and_the_performance_completed(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre)
    theatre.now = DUE
    carried = theatre.resume(paused.performance_id).carried_on
    assert carried.run is not None
    assert (carried.run.run_id, carried.run.state, carried.run.outcome) == (
        paused.run_id,
        "ended",
        "succeeded",
    )
    assert carried.performance is not None
    assert (carried.performance.state, carried.performance.outcome) == ("ended", "completed")
    assert carried.landing is None
    assert theatre.topics(paused.performance_id) == ["Performance.Started", "Performance.Ended"]


def test_resume_hands_the_driver_the_rest_the_steps_so_far_and_the_wait_ended(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = _waiting(theatre, wait(5), wait(1))
    calls: list[dict[str, Any]] = []

    async def drive(
        prepared: Any,  # noqa: ANN401
        steps: Any,  # noqa: ANN401
        at: str,
        seq: int,
        performance: str,
        *rest: Any,  # noqa: ANN401
        **kw: Any,  # noqa: ANN401
    ) -> Any:  # noqa: ANN401
        calls.append(
            {"steps": steps, "at": at, "seq": seq, "performance": performance, "rest": rest, **kw}
        )
        return kw["before"]

    monkeypatch.setattr(resuming, "_drive", drive)
    theatre.now = DUE
    result = theatre.resume(paused.performance_id)
    [call] = calls
    # The steps the paused one reaches, driven from the step its exit goes on to, as the
    # performance's second run (step-exits design D2). The paused tool step carries on from what
    # its start recorded, so it isn't planned again (wait-until design D8).
    assert (call["at"], call["seq"]) == ("wait-2", 2)
    assert list(call["steps"]) == ["wait-2", "wait-3"]
    assert call["performance"] == paused.performance_id
    direction, base = call["rest"]
    assert (direction, base) == ("", None)  # nothing given; no actor step, so no worktree
    [earlier] = call["earlier"]
    assert (earlier.index, earlier.actor, earlier.outcome) == (1, "wait", "succeeded")
    assert call["built_on"] is None
    assert call["inputs"] == {}
    before = call["before"]
    assert (before.run_id, before.state) == (paused.run_id, "ended")
    assert result.carried_on.run == before


# Requirement: A resume can be rehearsed


def test_a_rehearsed_resume_records_nothing_and_rehearses_the_steps_after(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre, wait(5), wait(1))
    theatre.now = NOW
    result = theatre.resume(paused.performance_id, now=True, reason="go", rehearse=True)
    assert result.run == paused.run_id
    assert result.rehearsed is True
    assert result.carried_on.run is None
    rehearsal = result.carried_on.rehearsal
    assert rehearsal is not None
    assert rehearsal.flow == "waits"
    tools = [step.tool for step in rehearsal.steps or []]
    assert [tool.inputs if tool else None for tool in tools] == [
        {"for": {"type": "duration", "value": 300}},
        {"for": {"type": "duration", "value": 60}},
    ]
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Paused"]


def test_a_rehearsed_resume_of_the_last_step_returns_the_run_still_waiting(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre)
    theatre.now = DUE
    result = theatre.resume(paused.performance_id, rehearse=True)
    assert result.rehearsed is True
    carried = result.carried_on
    assert carried.rehearsal is None
    assert carried.run is not None
    assert (carried.run.run_id, carried.run.state) == (paused.run_id, "waiting")
    assert carried.performance is not None
    assert (carried.performance.performance_id, carried.performance.state) == (
        paused.performance_id,
        "waiting",
    )
    assert theatre.topics(paused.performance_id) == ["Performance.Started"]


def test_a_rehearsed_resume_before_its_due_is_refused_as_the_resume_would_be(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre, wait(5))
    assert _refused(theatre, paused.performance_id, rehearse=True).code == "performance.not-due"


# Requirement: A Ctrl-C before the resume is recorded records nothing


def test_a_ctrl_c_before_the_batch_records_nothing_and_returns_the_run_waiting(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = DUE
    theatre.cancel.request()
    result = theatre.resume(paused.performance_id)
    assert (result.run, result.rehearsed) == (paused.run_id, False)
    assert result.carried_on.run is not None
    assert (result.carried_on.run.run_id, result.carried_on.run.state) == (
        paused.run_id,
        "waiting",
    )
    assert result.carried_on.performance is not None
    assert result.carried_on.performance.runs == [paused.run_id]
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Paused"]
    assert theatre.topics(paused.performance_id) == ["Performance.Started"]


# Requirement: A resume holds the performance's claim


def test_resume_while_another_command_holds_the_claim_is_refused_before_preparing_anything(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = DUE
    prepared: list[object] = []

    async def preparing(*given: Any) -> Any:  # noqa: ANN401
        prepared.append(given)
        return await prepare(*given)

    monkeypatch.setattr(resuming, "prepare", preparing)
    with claim_performance(theatre.path, paused.performance_id):
        refused = _refused(theatre, paused.performance_id)
    assert refused.code == "performance.running"
    assert refused.details == {"performance": paused.performance_id}
    assert prepared == []  # the home check refused it, not the claim
    assert theatre.topics(paused.run_id) == ["Run.Started", "Run.Paused"]


def test_resume_releases_the_claim_so_the_next_resume_takes_it(theatre: Theatre) -> None:
    paused = _waiting(theatre, wait(5))
    theatre.now = DUE
    theatre.resume(paused.performance_id)
    with claim_performance(theatre.path, paused.performance_id):
        pass  # taken at once: the resume let it go


def test_a_resume_decided_again_under_the_claim_sees_what_came_first(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Another resume records while this one waits for the claim: decided again, it's refused
    # for what the first recorded, and records nothing more.
    paused = _waiting(theatre)
    theatre.now = DUE
    real = resuming._claim

    def first_comes_first(held: Any, *args: Any) -> None:  # noqa: ANN401
        monkeypatch.setattr(resuming, "_claim", real)
        # The other resume, in its own thread, as another command would be.
        with ThreadPoolExecutor(1) as other:
            other.submit(theatre.resume, paused.performance_id).result()
        real(held, *args)

    monkeypatch.setattr(resuming, "_claim", first_comes_first)
    refused = _refused(theatre, paused.performance_id)
    assert refused.code == "performance.not-paused"
    assert theatre.topics(paused.run_id).count("Run.Resumed") == 1


def test_a_claim_taken_first_by_another_resume_is_refused_for_what_that_one_recorded(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Another resume records, then holds the claim while this one tries to take it: this one
    # can't, reads the performance again and is refused for what the other recorded, not as
    # running (questions D11).
    paused = _waiting(theatre)
    theatre.now = DUE
    monkeypatch.setattr(queries, "CLAIM_WAIT_SECONDS", 0.05)
    real = resuming._claim

    def taken_first(held: Any, *args: Any) -> None:  # noqa: ANN401
        monkeypatch.setattr(resuming, "_claim", real)
        with ThreadPoolExecutor(1) as other:
            other.submit(theatre.resume, paused.performance_id).result()
        with claim_performance(theatre.path, paused.performance_id):
            real(held, *args)

    monkeypatch.setattr(resuming, "_claim", taken_first)
    refused = _refused(theatre, paused.performance_id)
    assert refused.code == "performance.not-paused"
    assert theatre.topics(paused.run_id).count("Run.Resumed") == 1


def test_resume_before_an_actor_step_hands_the_driver_heads_base_and_the_direction(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    theatre.writer()
    theatre.flow("writes", [wait(10), {"actor": "writer"}])
    paused = theatre.perform("writes", "Write the release notes.")
    calls: list[tuple[Any, ...]] = []

    async def drive(prepared: Any, steps: Any, at: str, seq: int, *rest: Any, **kw: Any) -> Any:  # noqa: ANN401
        calls.append(rest[1:])  # after the performance: its direction and base
        return kw["before"]

    monkeypatch.setattr(resuming, "_drive", drive)
    theatre.now = DUE
    theatre.resume(paused.performance_id)
    assert calls == [("Write the release notes.", (BASE, PREFIX))]


def test_a_resumed_runs_view_is_what_the_result_returns_for_the_last_step(
    theatre: Theatre,
) -> None:
    paused = _waiting(theatre)
    theatre.now = DUE
    carried = theatre.resume(paused.performance_id).carried_on
    assert carried.run == view_of(theatre.store(), paused.run_id).summary("ended")
