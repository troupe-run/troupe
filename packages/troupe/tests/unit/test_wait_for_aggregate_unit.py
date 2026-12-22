"""The run aggregate's rules for what a source saw (spec: pauses, "A paused run records ...";
wait-for design D4, D5): Run.Observed before a pause or an end, and while waiting on an event; a
resume only after a reached observation, never early; a failed end after wait-for.timed-out."""

from typing import Any

import pytest

from troupe.core import schemas
from troupe.core.errors import TroupeError
from troupe.core.runs.aggregate import Run

RUN = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f"
SUBJECT = {"kind": "pull-request", "number": 12, "repo": "o/n"}
NOT_YET = {
    "source": "github",
    "subject": SUBJECT,
    "transition": "merged",
    "outcome": "not-yet",
    "state": {"status": "open", "observedAt": "2026-12-05T10:42:00Z"},
}
REACHED = NOT_YET | {
    "outcome": "reached",
    "state": {"status": "merged", "observedAt": "2026-12-05T10:45:00Z"},
    "event": {"transition": "merged", "at": "2026-12-05T10:31:00Z", "by": {"name": "ada"}},
}
EVENT_CUE = {"kind": "event", "source": "github", "subject": SUBJECT, "transition": "merged"}
OBSERVED = "https://troupe.run/protocol/events/run-observed.schema.json"


def tool_run() -> Run:
    return Run(
        run_id=RUN, config=[], step="wait-for", seq=1, tool={"name": "wait-for", "inputs": {}}
    )


def topics(run: Run) -> list[str]:
    return [type(event).__name__ for event in run.collect_events()]


def refused(action: Any) -> None:  # noqa: ANN401
    with pytest.raises(TroupeError) as caught:
        action()
    assert caught.value.code == "run.out-of-sequence"


def test_a_step_already_reached_is_observed_then_ends() -> None:
    run = tool_run()
    run.observe(REACHED)
    run.end_tool({"outcome": "succeeded"}, {})
    assert topics(run) == ["Started", "Observed", "Ended", "Exited"]


def test_a_waiting_step_is_observed_any_number_of_times_and_resumed_once_reached() -> None:
    run = tool_run()
    run.observe(NOT_YET)
    run.pause(EVENT_CUE)
    run.observe(NOT_YET)
    run.observe(NOT_YET)
    refused(lambda: run.resume(early=False))
    run.observe(REACHED)
    run.resume(early=False)
    run.end_tool({"outcome": "succeeded"}, {})
    assert topics(run) == [
        "Started",
        "Observed",
        "Paused",
        "Observed",
        "Observed",
        "Observed",
        "Resumed",
        "Ended",
        "Exited",
    ]


def test_a_reached_observation_before_the_pause_doesnt_carry_it_on() -> None:
    run = tool_run()
    run.observe(REACHED)
    run.pause(EVENT_CUE)
    refused(lambda: run.resume(early=False))


def test_an_event_is_never_resumed_early() -> None:
    run = tool_run()
    run.pause(EVENT_CUE)
    run.observe(REACHED)
    refused(lambda: run.resume(early=True))


def test_a_waiting_step_ends_failed_only_after_its_timed_out_notice() -> None:
    run = tool_run()
    run.pause(EVENT_CUE)
    refused(lambda: run.end_tool({"outcome": "failed"}, None))
    run.observe(NOT_YET)
    run.notice({"code": "wait-for.timed-out", "problem": "p", "fix": "f"})
    run.end_tool({"outcome": "failed"}, None)
    assert topics(run)[-3:] == ["Noticed", "Ended", "Exited"]


def test_a_waiting_step_is_cancelled_when_discarded_with_no_observation() -> None:
    run = tool_run()
    run.pause(EVENT_CUE)
    run.end_tool({"outcome": "cancelled"}, None)


def test_a_question_timed_out_notice_doesnt_time_out_an_event() -> None:
    run = tool_run()
    run.pause(EVENT_CUE)
    run.notice({"code": "question.timed-out", "problem": "p", "fix": "f"})
    refused(lambda: run.end_tool({"outcome": "failed"}, None))


@pytest.mark.parametrize(
    "cue",
    [
        {"kind": "time", "until": "2026-12-05T10:52:00+00:00"},
        {"kind": "answer", "question": {}},
    ],
    ids=["time", "answer"],
)
def test_an_observation_is_refused_while_waiting_on_a_time_or_an_answer(
    cue: dict[str, Any],
) -> None:
    run = tool_run()
    run.pause(cue)
    refused(lambda: run.observe(NOT_YET))


def test_an_observation_is_refused_once_ended_or_once_a_tools_run_resumed() -> None:
    run = tool_run()
    run.pause(EVENT_CUE)
    run.observe(REACHED)
    run.resume(early=False)
    refused(lambda: run.observe(REACHED))
    run.end_tool({"outcome": "succeeded"}, {})
    refused(lambda: run.observe(REACHED))


def test_an_actors_run_observes_before_each_mid_step_pause() -> None:
    run = Run(run_id=RUN, config=[], step="writer", seq=1, actor="writer")
    run.observe(NOT_YET)
    run.pause(EVENT_CUE, mid_step={"call": {"callId": "c", "tool": "wait-for", "input": {}}})
    run.observe(REACHED)
    run.resume(early=False)
    run.observe(NOT_YET)
    assert topics(run)[1:] == ["Observed", "Paused", "Observed", "Resumed", "Observed"]


NO_SUCH_PR = {"code": "wait-for.no-such-pr", "problem": "PR #99 isn't there.", "fix": "Check it."}
CALLED = {"call": {"callId": "c", "tool": "wait-for", "input": {}}}


def actor_run() -> Run:
    return Run(run_id=RUN, config=[], step="writer", seq=1, actor="writer")


def test_an_agents_call_whose_pr_isnt_there_is_resumed_after_the_notice() -> None:
    run = actor_run()
    run.pause(EVENT_CUE, mid_step=CALLED)
    refused(lambda: run.resume(early=False))
    run.notice(NO_SUCH_PR)
    run.resume(early=False)
    assert topics(run)[1:] == ["Paused", "Noticed", "Resumed"]


def test_the_notice_carries_on_only_the_pause_it_follows() -> None:
    run = actor_run()
    run.notice(NO_SUCH_PR)
    run.pause(EVENT_CUE, mid_step=CALLED)
    refused(lambda: run.resume(early=False))
    run.notice(NO_SUCH_PR)
    run.resume(early=False)
    run.pause(EVENT_CUE, mid_step=CALLED)
    refused(lambda: run.resume(early=False))


def test_the_notice_never_carries_on_a_tools_run_or_early() -> None:
    run = tool_run()
    run.pause(EVENT_CUE)
    run.notice(NO_SUCH_PR)
    refused(lambda: run.resume(early=False))
    agent = actor_run()
    agent.pause(EVENT_CUE, mid_step=CALLED)
    agent.notice(NO_SUCH_PR)
    refused(lambda: agent.resume(early=True))


@pytest.mark.parametrize("payload", [NOT_YET, REACHED], ids=["not yet", "reached"])
def test_an_observation_validates_against_its_schema(payload: dict[str, Any]) -> None:
    data = {"lineage": {}, "timestamp": "2026-12-05T10:42:00.000000Z", **payload}
    errors = [
        e
        for e in schemas.validator(OBSERVED).iter_errors(data)
        if list(e.path)[:1] not in (["lineage"], ["timestamp"])
    ]
    assert errors == []


@pytest.mark.parametrize(
    "payload",
    [NOT_YET | {"event": REACHED["event"]}, {k: v for k, v in REACHED.items() if k != "event"}],
    ids=["an event not yet reached", "reached with no event"],
)
def test_the_schema_holds_event_present_exactly_when_reached(payload: dict[str, Any]) -> None:
    data = {"lineage": {}, "timestamp": "2026-12-05T10:42:00.000000Z", **payload}
    assert any(
        list(e.path)[:1] not in (["lineage"], ["timestamp"])
        for e in schemas.validator(OBSERVED).iter_errors(data)
    )
