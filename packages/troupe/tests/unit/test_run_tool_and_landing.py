"""A tool's run, its pause and its resume, and a run approved to keep at the flow's end (spec:
tools, "A run's start names an actor or a tool"; pauses, "A paused run records its pause and its
resume"; flows, "A run approved to keep at the end is settled at the landing"; pause-and-resume
design D4, D6, D13). The aggregate is the backstop behind the decider."""

from collections.abc import Callable
from uuid import uuid4

import pytest

from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE, outcome
from troupe.core.errors import TroupeError
from troupe.core.runs.aggregate import Run

CONFIG = ["sha256:" + "b" * 64]
DIFF = "sha256:" + "d" * 64
CUE = {"kind": "time", "until": "2026-12-05T14:32:00+11:00"}
OUTPUT = {
    "for": "10m",
    "due": "2026-12-05T14:32:00+11:00",
    "resumed": "2026-12-05T14:35:10+11:00",
    "early": "no",
}
BRIEF = {"actor": "writer", "outcome": "succeeded", "diff": DIFF, "files": ["src/a.txt"]}


def wait_run() -> Run:
    run = Run(
        run_id=str(uuid4()),
        config=CONFIG,
        step="wait",
        seq=2,
        tool={"name": "wait", "inputs": {"for": "10m"}},
    )
    run.collect_events()
    return run


def names(run: Run) -> list[str]:
    return [type(event).__qualname__ for event in run.collect_events()]


def refused(action: object) -> str:
    with pytest.raises(TroupeError) as caught:
        action()  # type: ignore[operator]
    return caught.value.code


def test_a_tool_runs_start_names_the_tool_and_no_actor() -> None:
    run = Run(
        run_id=str(uuid4()),
        config=CONFIG,
        step="wait",
        seq=2,
        tool={"name": "wait", "inputs": {"for": "10m"}},
    )
    (started,) = run.collect_events()
    assert started.tool == {"name": "wait", "inputs": {"for": "10m"}}  # type: ignore[attr-defined]
    assert run.actor is None
    assert run.workspace is None


def test_a_wait_pauses_resumes_then_ends_with_its_output() -> None:
    run = wait_run()
    run.pause(CUE)
    run.resume(early=False)
    run.end_tool(outcome("succeeded"), OUTPUT)
    assert names(run) == ["Run.Paused", "Run.Resumed", "Run.Ended", "Run.Exited"]


def test_a_tool_due_at_once_ends_with_no_pause() -> None:
    run = wait_run()
    run.end_tool(outcome("succeeded"), OUTPUT)
    assert names(run) == ["Run.Ended", "Run.Exited"]


def test_a_resume_with_no_pause_is_refused_and_nothing_is_recorded() -> None:
    run = wait_run()
    assert refused(lambda: run.resume(early=False)) == "run.out-of-sequence"
    assert names(run) == []


def test_ending_a_run_still_paused_is_refused() -> None:
    run = wait_run()
    run.pause(CUE)
    run.collect_events()
    assert refused(lambda: run.end_tool(outcome("succeeded"), OUTPUT)) == "run.out-of-sequence"
    assert names(run) == []


def test_cancelling_a_paused_run_ends_it_with_no_resume_and_no_output() -> None:
    run = wait_run()
    run.pause(CUE)
    run.end_tool(outcome("cancelled"), None)
    assert names(run) == ["Run.Paused", "Run.Ended"]


@pytest.mark.parametrize(
    "action",
    [
        "second pause",
        "second resume",
        "pause after end",
        "output on cancel",
        "no output on success",
        "actor end",
    ],
)
def test_a_tool_runs_events_out_of_order_are_refused(action: str) -> None:
    run = wait_run()
    if action == "second pause":
        run.pause(CUE)
        attempt = lambda: run.pause(CUE)  # noqa: E731
    elif action == "second resume":
        run.pause(CUE)
        run.resume(early=True)
        attempt = lambda: run.resume(early=True)  # noqa: E731
    elif action == "pause after end":
        run.end_tool(outcome("succeeded"), OUTPUT)
        attempt = lambda: run.pause(CUE)  # noqa: E731
    elif action == "output on cancel":
        attempt = lambda: run.end_tool(outcome("cancelled"), OUTPUT)  # noqa: E731
    elif action == "no output on success":
        attempt = lambda: run.end_tool(outcome("succeeded"), None)  # noqa: E731
    else:
        attempt = lambda: run.end(outcome("succeeded"), None)  # noqa: E731
    run.collect_events()
    assert refused(attempt) == "run.out-of-sequence"
    assert names(run) == []


def writer() -> Run:
    run = Run(
        run_id=str(uuid4()),
        config=CONFIG,
        step="writer",
        seq=1,
        actor="writer",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        workspace={"kind": "worktree", "path": "w", "base": "c" * 40, "dirty": False},
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
    )
    run.end(outcome("succeeded"), None, {"diff": DIFF, "added": 1, "modified": 0, "deleted": 0})
    run.collect_events()
    return run


def test_an_actors_run_can_pause_neither_nor_end_as_a_tool() -> None:
    run = writer()
    assert refused(lambda: run.pause(CUE)) == "run.out-of-sequence"
    assert refused(lambda: run.end_tool(outcome("succeeded"), OUTPUT)) == "run.out-of-sequence"


def test_an_approval_to_keep_at_the_end_is_recorded_with_at_end() -> None:
    run = writer()
    run.approve_changes("troupe", at_end=True)
    (approved,) = run.collect_events()
    assert approved.atEnd is True  # type: ignore[attr-defined]


def test_an_approval_to_go_on_records_no_at_end() -> None:
    run = writer()
    run.approve_changes("troupe")
    (approved,) = run.collect_events()
    assert approved.atEnd is None  # type: ignore[attr-defined]


def test_a_run_approved_to_keep_at_the_end_lands_at_the_end() -> None:
    run = writer()
    run.approve_changes("troupe", at_end=True)
    run.accept_changes(DIFF, ["src/a.txt"], approved_as="troupe")
    assert names(run) == ["Run.ChangesApproved", "Run.ChangesAccepted"]


def test_a_conflict_at_the_landing_passes_and_cues_after_the_approval() -> None:
    run = writer()
    run.approve_changes("director", at_end=True)
    run.pass_gate("troupe", "director", ["src/a.txt"])
    run.raise_cue("director", BRIEF)
    run.accept_changes(DIFF, ["src/a.txt"], approved_as="director")
    assert names(run) == [
        "Run.ChangesApproved",
        "Run.GatePassed",
        "Run.CueRaised",
        "Run.ChangesAccepted",
    ]


def test_a_pass_at_the_writers_end_then_another_at_the_landing() -> None:
    run = writer()
    run.pass_gate("troupe", "director", ["src/a.txt"])
    run.raise_cue("director", BRIEF)
    run.approve_changes("director", at_end=True)
    run.pass_gate("troupe", "director", ["src/b.txt"])
    run.raise_cue("director", BRIEF)
    run.reject_changes("director", holder=True)
    assert names(run)[-1] == "Run.ChangesRejected"


def test_a_run_approved_to_keep_at_the_end_can_be_discarded_whole() -> None:
    run = writer()
    run.approve_changes("troupe", at_end=True)
    run.discard_changes(whole=True)
    assert names(run) == ["Run.ChangesApproved", "Run.ChangesDiscarded"]


def test_a_pass_after_an_approval_to_go_on_is_refused() -> None:
    run = writer()
    run.approve_changes("troupe")
    run.collect_events()
    assert refused(lambda: run.pass_gate("troupe", "director", ["a"])) == "run.out-of-sequence"


def test_a_second_approval_after_one_to_keep_at_the_end_is_refused() -> None:
    run = writer()
    run.approve_changes("troupe", at_end=True)
    run.collect_events()
    assert refused(lambda: run.approve_changes("troupe")) == "run.out-of-sequence"


def test_a_landing_settles_the_run_for_good() -> None:
    run = writer()
    run.approve_changes("troupe", at_end=True)
    run.accept_changes(DIFF, ["src/a.txt"], approved_as="troupe")
    run.collect_events()
    assert refused(lambda: run.discard_changes(whole=True)) == "run.changes-settled"


@pytest.mark.parametrize(
    "act",
    [
        lambda run: run.raise_cue("director", BRIEF),
        lambda run: run.pass_gate("troupe", "director", ["src/a.txt"]),
        lambda run: run.approve_changes("troupe"),
        lambda run: run.approve_changes("troupe", at_end=True),
        lambda run: run.reject_changes("director", holder=True),
        lambda run: run.accept_changes("sha256:" + "0" * 64, ["src/a.txt"]),
        lambda run: run.discard_changes(),
    ],
)
def test_an_ended_tool_run_reaches_no_gate_and_settles_nothing(act: Callable[[Run], None]) -> None:
    # A tool step changes no files (spec: flows, "A tool step passes the work before it on"):
    # the aggregate refuses a gate or a settling event on its run (#676 review).
    run = wait_run()
    run.end_tool(outcome("succeeded"), OUTPUT)
    run.collect_events()
    assert refused(lambda: act(run)) == "run.out-of-sequence"
    assert names(run) == []


# spec: questions, "The question and its answer are events with lineage"; questions design D6

QUESTION = {
    "headline": "Ship it?",
    "synopsis": "see the diff",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
ASKED = {"kind": "answer", "question": QUESTION}
YES = {"type": "yes-no", "value": "yes"}
ASK_OUTPUT = {
    "answer": {"shape": "https://troupe.run/protocol/value.schema.json#/$defs/value", "data": YES}
}


def asking() -> Run:
    run = Run(
        run_id=str(uuid4()),
        config=CONFIG,
        step="ask",
        seq=1,
        tool={"name": "ask", "inputs": {}},
    )
    run.pause(ASKED)
    run.collect_events()
    return run


def test_an_ask_pauses_is_answered_then_ends_with_its_output() -> None:
    run = asking()
    run.answer(YES, "director", holder=True, recommended=False)
    run.end_tool(outcome("succeeded"), ASK_OUTPUT)
    assert names(run) == ["Run.Answered", "Run.Ended", "Run.Exited"]


def test_an_answer_records_its_value_role_and_whether_it_was_the_recommendation() -> None:
    run = asking()
    run.answer(YES, "director", holder=True, recommended=True)
    (answered,) = run.collect_events()
    assert answered.answer == YES  # type: ignore[attr-defined]
    assert answered.role == "director"  # type: ignore[attr-defined]
    assert answered.recommended is True  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "before",
    [
        "no pause",
        "a time cue",
        "answered",
        "ended",
    ],
)
def test_an_answer_only_after_an_answer_cue_once_and_before_the_end(before: str) -> None:
    if before == "no pause":
        run = wait_run()
    elif before == "a time cue":
        run = wait_run()
        run.pause(CUE)
    else:
        run = asking()
        run.answer(YES, "director", holder=True, recommended=False)
        if before == "ended":
            run.end_tool(outcome("succeeded"), ASK_OUTPUT)
    run.collect_events()
    code = refused(lambda: run.answer(YES, "director", holder=True, recommended=False))
    assert code == "run.out-of-sequence"
    assert names(run) == []


def test_a_question_isnt_resumed() -> None:
    run = asking()
    assert refused(lambda: run.resume(early=False)) == "run.out-of-sequence"
    assert names(run) == []


def test_an_answer_never_comes_beside_a_resume() -> None:
    run = wait_run()
    run.pause(CUE)
    run.resume(early=False)
    run.collect_events()
    assert refused(lambda: run.answer(YES, "director", holder=True, recommended=False)) == (
        "run.out-of-sequence"
    )


def test_an_ask_still_waiting_for_its_answer_doesnt_end_but_is_cancelled() -> None:
    run = asking()
    assert refused(lambda: run.end_tool(outcome("succeeded"), ASK_OUTPUT)) == (
        "run.out-of-sequence"
    )
    run.end_tool(outcome("cancelled"), None)
    assert names(run) == ["Run.Ended"]


# spec: questions, "An answer comes after its question, at most once"; pauses, "A paused run
# records its pause and its resume"; question-timeouts design D8

TIMED_OUT = {
    "code": "question.timed-out",
    "problem": "No answer by its deadline.",
    "fix": "Accept or discard the work.",
    "details": {"until": "2026-12-07T09:00:00+11:00"},
}


def test_a_question_that_timed_out_ends_failed_after_its_notice_with_no_answer() -> None:
    run = asking()
    run.notice(TIMED_OUT)
    run.end_tool(outcome("failed"), None)
    assert names(run) == ["Run.Noticed", "Run.Ended", "Run.Exited"]


def test_a_question_ending_failed_with_no_timed_out_notice_is_refused() -> None:
    run = asking()
    assert refused(lambda: run.end_tool(outcome("failed"), None)) == "run.out-of-sequence"
    assert names(run) == []


def test_a_wait_ending_failed_with_no_resume_is_refused_even_after_a_timed_out_notice() -> None:
    run = wait_run()
    run.pause(CUE)
    run.notice(TIMED_OUT)
    run.collect_events()
    assert refused(lambda: run.end_tool(outcome("failed"), None)) == "run.out-of-sequence"
    assert names(run) == []


def test_a_question_that_timed_out_is_never_answered() -> None:
    run = asking()
    run.notice(TIMED_OUT)
    run.collect_events()
    assert refused(lambda: run.answer(YES, "director", holder=True, recommended=False)) == (
        "run.out-of-sequence"
    )


def test_a_question_that_timed_out_cant_end_succeeded() -> None:
    run = asking()
    run.notice(TIMED_OUT)
    run.collect_events()
    assert refused(lambda: run.end_tool(outcome("succeeded"), ASK_OUTPUT)) == (
        "run.out-of-sequence"
    )
