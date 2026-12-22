"""An actor's run pausing mid-step: any number of pauses, one at a time, each resumed before the
next or the end, and no run event while it waits (spec: pauses, "A paused run records its pause
and its resume"; runner-resume design D8)."""

from collections.abc import Callable
from typing import Any

import pytest

from event_schemas import lineage
from protocol_schemas import PROTOCOL_BASE, validator_for
from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE, mid_step, outcome
from troupe.core.errors import TroupeError
from troupe.core.runs.aggregate import Run

CUE = {"kind": "time", "until": "2026-12-07T14:47:00+11:00"}
DURATION = {"type": "duration", "value": 900}


def new_run() -> Run:
    return Run(
        run_id="5e1c2a3b-0000-4000-8000-00000000000c",
        actor="tester",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        workspace={"kind": "theatre"},
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step="tester",
        seq=1,
    )


def log(run: Run, seq: int) -> dict[str, Any]:
    return {"runId": run.run_id, "seq": seq, "type": "log", "level": "info", "message": str(seq)}


def names(run: Run) -> list[str]:
    return [type(event).__qualname__ for event in run.collect_events()]


def refused(action: Callable[[], object]) -> str:
    with pytest.raises(TroupeError) as caught:
        action()
    return caught.value.code


def reported(run: Run, *seqs: int) -> None:
    for seq in seqs:
        run.report(seq, log(run, seq))


def test_an_agent_that_waits_twice_records_pause_resume_pause_and_is_still_open() -> None:
    run = new_run()
    reported(run, 0, 1)
    run.pause(CUE, mid_step(seq=1))
    run.resume(early=False)
    reported(run, 2, 3)
    run.pause(CUE, mid_step("c9", seq=3))
    assert names(run)[-6:] == [
        "Run.Reported",
        "Run.Paused",
        "Run.Resumed",
        "Run.Reported",
        "Run.Reported",
        "Run.Paused",
    ]
    assert not run.ended


def test_a_pause_records_the_call_the_conversation_and_the_part() -> None:
    run = new_run()
    run.collect_events()
    run.pause(CUE, mid_step())
    (paused,) = run.collect_events()
    assert paused.call == mid_step()["call"]  # type: ignore[attr-defined]
    assert paused.conversation == "sha256:" + "c" * 64  # type: ignore[attr-defined]
    assert paused.part["result"]["status"] == "paused"  # type: ignore[attr-defined]


def test_a_resumed_run_ends_after_its_last_resume() -> None:
    run = new_run()
    run.pause(CUE, mid_step())
    run.resume(early=True)
    run.end(outcome("succeeded"), None)
    assert names(run)[-4:] == ["Run.Paused", "Run.Resumed", "Run.Ended", "Run.Exited"]


def test_discarding_a_waiting_actor_run_ends_it_cancelled_with_no_resume() -> None:
    run = new_run()
    run.pause(CUE, mid_step())
    run.end(outcome("cancelled"), None)
    assert names(run)[-2:] == ["Run.Paused", "Run.Ended"]


def _second_pause(run: Run) -> Callable[[], object]:
    run.pause(CUE, mid_step())
    return lambda: run.pause(CUE, mid_step("c9"))


def _end_while_paused(run: Run) -> Callable[[], object]:
    run.pause(CUE, mid_step())
    return lambda: run.end(outcome("succeeded"), None)


def _report_while_paused(run: Run) -> Callable[[], object]:
    run.pause(CUE, mid_step(seq=0))
    return lambda: run.report(0, log(run, 0))


def _pause_with_no_call(run: Run) -> Callable[[], object]:
    return lambda: run.pause(CUE)


def _second_resume(run: Run) -> Callable[[], object]:
    run.pause(CUE, mid_step())
    run.resume(early=False)
    return lambda: run.resume(early=False)


def _pause_after_end(run: Run) -> Callable[[], object]:
    run.end(outcome("succeeded"), None)
    return lambda: run.pause(CUE, mid_step())


@pytest.mark.parametrize(
    "attempt",
    [
        pytest.param(_second_pause, id="a second pause before the first is resumed"),
        pytest.param(_end_while_paused, id="an end while paused"),
        pytest.param(_report_while_paused, id="a run event while paused"),
        pytest.param(_pause_with_no_call, id="a pause with no mid-step call"),
        pytest.param(_second_resume, id="a second resume"),
        pytest.param(_pause_after_end, id="a pause after the end"),
    ],
)
def test_an_actor_runs_pauses_out_of_order_are_refused_and_nothing_is_recorded(
    attempt: Callable[[Run], Callable[[], object]],
) -> None:
    run = new_run()
    action = attempt(run)
    run.collect_events()
    assert refused(action) == "run.out-of-sequence"
    assert names(run) == []


def test_a_tools_run_pausing_mid_step_is_refused() -> None:
    run = Run(
        run_id="5e1c2a3b-0000-4000-8000-00000000000a",
        config=["sha256:" + "b" * 64],
        step="wait",
        seq=2,
        tool={"name": "wait", "inputs": {"for": DURATION}},
    )
    run.collect_events()
    assert refused(lambda: run.pause(CUE, mid_step())) == "run.out-of-sequence"
    assert names(run) == []


PAUSED = validator_for(PROTOCOL_BASE + "events/run-paused.schema.json")
TIMESTAMP = {"_type_": "datetime_iso", "_data_": "2026-12-07T03:32:00.000000+00:00"}
AGENT = lineage(
    actor={"kind": "agent", "id": "tester", "source": "troupe"},
    via="runner",
    performance="6c1e2a3b-0000-4000-8000-000000000002",
)


def _payload(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    payload = {"lineage": AGENT, "timestamp": TIMESTAMP, "cue": CUE, **mid_step()}
    payload.update(changes)
    return {key: value for key, value in payload.items() if value is not None}


def test_an_actor_runs_pause_payload_is_valid() -> None:
    assert list(PAUSED.iter_errors(_payload(workspace={"baseline": "d" * 40}))) == []


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"part": None}, id="a call with no part"),
        pytest.param({"conversation": None}, id="a call with no conversation"),
        pytest.param({"call": None}, id="a part and a conversation with no call"),
        pytest.param(
            {"cue": {"kind": "answer", "question": {}}}, id="an answer cue with no question"
        ),
        pytest.param({"workspace": {"ownBaseline": "d" * 40}}, id="a workspace with no baseline"),
    ],
)
def test_an_actor_runs_pause_payload_missing_or_mismatched_is_refused(
    changes: dict[str, Any],
) -> None:
    assert not PAUSED.is_valid(_payload(**changes))


# An agent's question (mid-step-ask design D5, D7, D9)

QUESTION = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing reads --v1 any more.",
    "answer": {"type": "yes-no"},
    "recommendation": {"answer": {"type": "yes-no", "value": "yes"}, "rationale": "unused"},
    "to": "director",
    "toSource": "default",
}
ASKED = {"kind": "answer", "question": QUESTION}
YES = {"type": "yes-no", "value": "yes"}
TIMED_OUT = {"code": "question.timed-out", "problem": "No answer.", "fix": "Accept or discard."}


def _asked(call_id: str = "q1") -> dict[str, Any]:
    paused = mid_step(call_id)
    paused["call"] = {
        "callId": call_id,
        "tool": "ask",
        "input": {
            "headline": {
                "shape": "https://troupe.run/protocol/question.schema.json#/$defs/headline",
                "data": "Keep the v1 flag or drop it?",
            }
        },
    }
    return paused


def test_an_actor_runs_pause_on_an_agents_question_is_valid() -> None:
    assert list(PAUSED.iter_errors(_payload(cue=ASKED, **_asked()))) == []


def test_an_answer_carries_an_agents_run_on_to_more_events_another_pause_and_its_end() -> None:
    run = new_run()
    reported(run, 0)
    run.pause(ASKED, _asked())
    run.answer(YES, "director", holder=True, recommended=False)
    reported(run, 1)
    run.pause(CUE, mid_step(seq=1))
    run.resume(early=False)
    run.end(outcome("succeeded"), None)
    assert names(run)[-7:] == [
        "Run.Paused",
        "Run.Answered",
        "Run.Reported",
        "Run.Paused",
        "Run.Resumed",
        "Run.Ended",
        "Run.Exited",
    ]


def test_an_agents_second_question_is_answered_on_its_own() -> None:
    run = new_run()
    run.pause(ASKED, _asked())
    run.answer(YES, "director", holder=True, recommended=False)
    run.pause(ASKED, _asked("q2"))
    run.answer(YES, "director", holder=True, recommended=True)
    run.end(outcome("succeeded"), None)
    assert names(run).count("Run.Answered") == 2


def test_a_timed_out_agents_question_ends_its_run_failed_after_the_notice() -> None:
    run = new_run()
    run.pause(ASKED, _asked())
    run.notice(TIMED_OUT)
    run.end({"outcome": "failed"}, None)
    assert names(run)[-4:] == ["Run.Paused", "Run.Noticed", "Run.Ended", "Run.Exited"]


def _answer_to_a_wait(run: Run) -> Callable[[], object]:
    run.pause(CUE, mid_step())
    return lambda: run.answer(YES, "director", holder=True, recommended=False)


def _resume_of_a_question(run: Run) -> Callable[[], object]:
    run.pause(ASKED, _asked())
    return lambda: run.resume(early=False)


def _end_before_the_answer(run: Run) -> Callable[[], object]:
    run.pause(ASKED, _asked())
    return lambda: run.end(outcome("succeeded"), None)


def _failed_end_with_no_notice(run: Run) -> Callable[[], object]:
    run.pause(ASKED, _asked())
    return lambda: run.end({"outcome": "failed"}, None)


def _second_answer(run: Run) -> Callable[[], object]:
    run.pause(ASKED, _asked())
    run.answer(YES, "director", holder=True, recommended=False)
    return lambda: run.answer(YES, "director", holder=True, recommended=False)


def _answer_after_the_end(run: Run) -> Callable[[], object]:
    run.pause(ASKED, _asked())
    run.answer(YES, "director", holder=True, recommended=False)
    run.end(outcome("succeeded"), None)
    return lambda: run.answer(YES, "director", holder=True, recommended=False)


def _answer_after_it_timed_out(run: Run) -> Callable[[], object]:
    run.pause(ASKED, _asked())
    run.notice(TIMED_OUT)
    return lambda: run.answer(YES, "director", holder=True, recommended=False)


@pytest.mark.parametrize(
    "attempt",
    [
        pytest.param(_answer_to_a_wait, id="an answer to a wait"),
        pytest.param(_resume_of_a_question, id="a resume of a question"),
        pytest.param(_end_before_the_answer, id="an end before the answer"),
        pytest.param(_failed_end_with_no_notice, id="a failed end with no timed-out notice"),
        pytest.param(_second_answer, id="a second answer"),
        pytest.param(_answer_after_the_end, id="an answer after the end"),
        pytest.param(_answer_after_it_timed_out, id="an answer after it timed out"),
    ],
)
def test_an_agents_question_out_of_order_is_refused_and_nothing_is_recorded(
    attempt: Callable[[Run], Callable[[], object]],
) -> None:
    run = new_run()
    action = attempt(run)
    run.collect_events()
    assert refused(action) == "run.out-of-sequence"
    assert names(run) == []
