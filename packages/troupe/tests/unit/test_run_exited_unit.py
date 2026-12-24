"""The exit a step's run took: ``exit_of``'s table, the run aggregate's guards on recording it, and
that every end's batch holds the exit ``exit_of`` gives (spec: flows, "Every step's run records
the exit it took"; question-limits, "A question's deadline that fails its step exits timeout";
flow-steps-map design D3, D4)."""

from typing import Any
from uuid import uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE, outcome
from troupe.core.errors import TroupeError
from troupe.core.notices import QUESTION_TIMED_OUT
from troupe.core.runs.aggregate import Run
from troupe.core.runs.exits import Exited, exit_of

OUTCOMES = ["succeeded", "failed", "crashed", "could-not-start", "timed-out", "cancelled"]
CODES = ["run.error-result", "runner.crashed", "run.reference-refused"]
ANSWER_CUE: dict[str, Any] = {"kind": "answer", "role": "director"}


def _actor_run() -> Run:
    run = Run(
        run_id=str(uuid4()),
        actor="writer",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        workspace={"kind": "theatre"},
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step="write",
        seq=1,
    )
    run.collect_events()
    return run


def _tool_run(tool: str = "ask") -> Run:
    run = Run(
        run_id=str(uuid4()),
        config=["sha256:" + "b" * 64],
        step="confirm",
        seq=2,
        tool={"name": tool, "inputs": {}},
    )
    run.collect_events()
    return run


def _failed(kind: str, code: str | None) -> dict[str, Any]:
    ended = outcome(kind)
    if code is not None:
        ended["error"] = {"code": code, "problem": "It went wrong.", "fix": "Try again."}
    return ended


def _batch(run: Run) -> list[tuple[str, dict[str, Any]]]:
    """The events the run's last command collected, as one batch records them: each one's name
    and the fields it adds."""
    skip = {"originator_id", "originator_version", "timestamp"}
    unset = {"role", "holder"}  # an actor's step's exit records no role: left out when stored
    return [
        (
            type(e).__qualname__,
            {k: v for k, v in vars(e).items() if k not in skip and not (k in unset and v is None)},
        )
        for e in run.collect_events()
    ]


# exit_of: design D4's table


def test_a_succeeded_end_exits_done_with_no_reason() -> None:
    assert exit_of({"outcome": "succeeded"}) == Exited("done")
    assert Exited("done").to_data() == {"exit": "done"}


def test_a_timed_out_end_exits_timeout_with_no_reason() -> None:
    assert exit_of({"outcome": "timed-out"}) == Exited("timeout")
    assert Exited("timeout").to_data() == {"exit": "timeout"}


@pytest.mark.parametrize("kind", ["failed", "crashed", "could-not-start"])
def test_any_other_end_exits_failed_with_its_errors_code_as_the_reason(kind: str) -> None:
    exited = exit_of(_failed(kind, "run.error-result"))
    assert exited == Exited("failed", "run.error-result")
    assert exited is not None
    assert exited.to_data() == {"exit": "failed", "reason": "run.error-result"}


@pytest.mark.parametrize("kind", ["failed", "crashed", "could-not-start"])
def test_an_end_with_no_error_exits_failed_with_its_outcome_as_the_reason(kind: str) -> None:
    assert exit_of({"outcome": kind}) == Exited("failed", kind)


def test_a_cancelled_end_takes_no_exit() -> None:
    assert exit_of({"outcome": "cancelled"}) is None
    assert exit_of({"outcome": "cancelled"}, deadline_failed=True) is None


def test_a_deadline_that_failed_the_step_exits_timeout() -> None:
    # question-timeouts D8 and wait-for D9: resume fails the step, and its run ends failed.
    assert exit_of({"outcome": "failed"}, deadline_failed=True) == Exited("timeout")


def test_a_recommendation_taken_at_the_deadline_exits_done() -> None:
    assert exit_of({"outcome": "succeeded"}, deadline_failed=True) == Exited("done")


# The aggregate's guards


def test_an_end_records_its_exit_in_the_same_batch() -> None:
    run = _actor_run()
    run.end(_failed("failed", "run.error-result"), None)
    assert _batch(run) == [
        (
            "Run.Ended",
            {
                "outcome": _failed("failed", "run.error-result"),
                "recording": None,
                "changes": None,
                "output": None,
                "commit": None,
            },
        ),
        ("Run.Exited", {"exit": "failed", "reason": "run.error-result", "visitLimit": None}),
    ]
    assert run.exited == "failed"


def test_a_second_exit_is_refused() -> None:
    run = _actor_run()
    run.end(outcome("succeeded"), None)
    run.collect_events()
    with pytest.raises(TroupeError) as refused:
        run._exit(outcome("succeeded"), deadline_failed=False, choosable=None, chosen=None)
    assert refused.value.code == "run.out-of-sequence"
    assert "its exit is already recorded" in refused.value.problem
    assert _batch(run) == []
    assert run.exited == "done"


def test_an_exit_before_the_end_is_refused() -> None:
    # Design D4: "The aggregate refuses an exit before the end".
    run = _actor_run()
    with pytest.raises(TroupeError) as refused:
        run._exit(outcome("succeeded"), deadline_failed=False, choosable=None, chosen=None)
    assert refused.value.code == "run.out-of-sequence"
    assert _batch(run) == []
    assert run.exited is None


def test_a_cancelled_actor_run_records_its_end_and_no_exit() -> None:
    run = _actor_run()
    run.end(outcome("cancelled"), None)
    assert [name for name, _ in _batch(run)] == ["Run.Ended"]
    assert run.exited is None


def test_a_cancelled_tool_run_records_its_end_and_no_exit() -> None:
    run = _tool_run()
    run.pause(ANSWER_CUE)
    run.collect_events()
    run.end_tool({"outcome": "cancelled"}, None)
    assert [name for name, _ in _batch(run)] == ["Run.Ended"]
    assert run.exited is None


def test_a_second_end_is_refused_before_a_second_exit_is_recorded() -> None:
    run = _tool_run("wait")
    run.end_tool({"outcome": "succeeded"}, {"at": {"type": "datetime", "value": "x"}})
    run.collect_events()
    with pytest.raises(TroupeError) as refused:
        run.end_tool({"outcome": "failed"}, None)
    assert refused.value.code == "run.out-of-sequence"
    assert _batch(run) == []
    assert run.exited == "done"


def test_a_question_timed_out_and_failed_exits_timeout() -> None:
    run = _tool_run()
    run.pause(ANSWER_CUE)
    run.notice({"code": QUESTION_TIMED_OUT, "problem": "No answer.", "fix": "Resume."})
    run.collect_events()
    run.end_tool({"outcome": "failed"}, None)
    assert _batch(run)[-1] == (
        "Run.Exited",
        {"exit": "timeout", "reason": None, "visitLimit": None},
    )


def test_a_recommendation_troupe_took_at_the_deadline_exits_done() -> None:
    run = _tool_run()
    run.pause(ANSWER_CUE)
    run.answer({"type": "yes-no", "value": "yes"}, "director", holder=None, recommended=True)
    run.collect_events()
    run.end_tool({"outcome": "succeeded"}, {"answer": {"type": "yes-no", "value": "yes"}})
    assert _batch(run)[-1] == ("Run.Exited", {"exit": "done", "reason": None, "visitLimit": None})


# Property: the batch of every end holds the exit exit_of gives


@st.composite
def _ends(draw: st.DrawFn) -> tuple[bool, dict[str, Any]]:
    """An end: whether its question's deadline passed first (only a failed or cancelled end
    follows one), and the outcome."""
    deadline = draw(st.booleans())
    kinds = ["failed", "cancelled"] if deadline else OUTCOMES
    kind = draw(st.sampled_from(kinds))
    code = draw(st.none() | st.sampled_from(CODES)) if kind != "succeeded" else None
    return deadline, _failed(kind, code)


@settings(max_examples=60, deadline=None)
@given(end=_ends(), tool=st.booleans())
def test_every_ends_batch_holds_the_exit_exit_of_gives(
    end: tuple[bool, dict[str, Any]], tool: bool
) -> None:
    deadline, ended = end
    if deadline or tool:
        run = _tool_run()
        ended = {k: v for k, v in ended.items() if k in ("outcome", "error")}
        if deadline:
            run.pause(ANSWER_CUE)
            run.notice({"code": QUESTION_TIMED_OUT, "problem": "No answer.", "fix": "Resume."})
        run.collect_events()
        succeeded = ended["outcome"] == "succeeded"
        run.end_tool(ended, {"answer": {"type": "yes-no", "value": "yes"}} if succeeded else None)
    else:
        run = _actor_run()
        run.end(ended, None)
    batch = _batch(run)
    expected = exit_of(ended, deadline_failed=deadline)
    assert batch[0][0] == "Run.Ended"
    exited = [fields for name, fields in batch if name == "Run.Exited"]
    if expected is None:
        assert exited == []
        assert run.exited is None
    else:
        assert exited == [{"exit": expected.exit, "reason": expected.reason, "visitLimit": None}]
        assert [name for name, _ in batch] == ["Run.Ended", "Run.Exited"]
        assert run.exited == expected.exit


# exit_of at a step of named exits: design D4's table (step-exits)

THREE = ["approve", "amend", "reject"]


def _ok(chose: dict[str, str] | None = None) -> dict[str, Any]:
    """A succeeded end whose agent chose ``chose`` with Finish, in its result."""
    return {"outcome": "succeeded", **({"result": {"exit": chose}} if chose is not None else {})}


def test_a_success_at_a_step_of_one_named_exit_takes_it_with_finish_s_reason() -> None:
    assert exit_of(_ok(), choosable=["publish"]) == Exited("publish")
    assert exit_of(_ok({"exit": "publish", "reason": "ready"}), choosable=["publish"]) == Exited(
        "publish", "ready"
    )


def test_a_success_at_a_step_of_several_takes_the_exit_chosen_with_its_reason() -> None:
    chose = {"exit": "amend", "reason": "the intro is unclear"}
    assert exit_of(_ok(chose), choosable=THREE) == Exited("amend", "the intro is unclear")


def test_a_success_at_a_step_of_several_that_chose_none_exits_failed_not_chosen() -> None:
    assert exit_of(_ok(), choosable=THREE) == Exited("failed", "exit-not-chosen")
    assert exit_of(_ok(), choosable=["done", "reject"]) == Exited("failed", "exit-not-chosen")


def test_an_answer_s_choice_is_taken_over_the_result_s() -> None:
    chose = _ok({"exit": "approve", "reason": "agent"})
    answered = {"exit": "reject", "reason": "person"}
    assert exit_of(chose, choosable=THREE, chosen=answered) == Exited("reject", "person")


def test_a_failed_end_at_a_step_of_several_exits_failed_whatever_was_chosen() -> None:
    chose = {"outcome": "failed", "result": {"exit": {"exit": "approve", "reason": "x"}}}
    assert exit_of(chose, choosable=THREE) == Exited("failed", "failed")


def test_the_aggregate_refuses_an_exit_chosen_that_its_step_doesnt_record() -> None:
    run = _actor_run()
    chose = outcome("succeeded") | {"result": {"exit": {"exit": "publish", "reason": "x"}}}
    with pytest.raises(TroupeError) as refused:
        run.end(chose, None, choosable=THREE)
    assert refused.value.code == "run.out-of-sequence"
    assert "isn't one its step can choose" in refused.value.problem


def test_the_aggregate_records_the_exit_chosen_with_its_reason() -> None:
    run = _actor_run()
    ended = outcome("succeeded") | {"result": {"exit": {"exit": "reject", "reason": "it breaks"}}}
    run.end(ended, None, choosable=THREE)
    exited = [fields for name, fields in _batch(run) if name == "Run.Exited"]
    assert exited == [{"exit": "reject", "reason": "it breaks", "visitLimit": None}]


# Property: exit_of gives a recorded exit or none, and a choosable one only when it was chosen

NAMES = ["done", "approve", "amend", "reject", "publish"]


@settings(max_examples=200, deadline=None)
@given(
    kind=st.sampled_from(OUTCOMES),
    choosable=st.lists(st.sampled_from(NAMES), min_size=1, max_size=4, unique=True),
    chose=st.none() | st.sampled_from([*NAMES, "failed", "timeout"]),
    deadline=st.booleans(),
)
def test_exit_of_gives_a_recorded_exit_or_none_and_never_one_unchosen_of_several(
    kind: str, choosable: list[str], chose: str | None, deadline: bool
) -> None:
    ended: dict[str, Any] = {"outcome": kind}
    if chose is not None:
        ended["result"] = {"exit": {"exit": chose, "reason": "why"}}
    exited = exit_of(ended, choosable=choosable, deadline_failed=deadline)
    if kind == "cancelled":
        assert exited is None
        return
    assert exited is not None
    assert exited.exit in [*choosable, "failed", "timeout"]
    if len(choosable) > 1 and exited.exit in choosable:
        assert (kind, exited.exit) == ("succeeded", chose)
    if kind != "succeeded":
        assert exited.exit in ("failed", "timeout")


@settings(max_examples=60, deadline=None)
@given(end=_ends(), role=st.none() | st.just("editor"))
def test_a_roles_steps_exit_records_its_role_with_holder_true_whoever_took_it(
    end: tuple[bool, dict[str, Any]], role: str | None
) -> None:
    # agent-roles design D2: the agent's exit and troupe's failed or timeout alike.
    _, ended = end
    run = _actor_run()
    run.end(ended, None, role=role)
    exited = [fields for name, fields in _batch(run) if name == "Run.Exited"]
    if exit_of(ended) is None:
        assert exited == []
    elif role is None:
        assert "role" not in exited[0]
        assert "holder" not in exited[0]
    else:
        assert (exited[0]["role"], exited[0]["holder"]) == ("editor", True)


# step-loops design D2: an exit whose route met a visit limit


STOP = {"step": "write", "visit": 11, "limit": 10, "chose": "reject"}


def test_an_exit_that_met_a_visit_limit_is_recorded_failed_naming_it() -> None:
    run = _actor_run()
    ended = outcome("succeeded") | {"result": {"exit": {"exit": "reject", "reason": "it breaks"}}}
    run.end(ended, None, choosable=THREE, stop=STOP)
    exited = [fields for name, fields in _batch(run) if name == "Run.Exited"]
    assert exited == [{"exit": "failed", "reason": "visit-limit", "visitLimit": STOP}]
    assert run.exited == "failed"


def test_a_roles_step_that_met_a_visit_limit_records_its_role_with_holder_true() -> None:
    # troupe takes failed at a role's step, which records the role (agent-roles design D2)
    run = _actor_run()
    ended = outcome("succeeded") | {"result": {"exit": {"exit": "reject", "reason": "it breaks"}}}
    run.end(ended, None, choosable=THREE, role="editor", stop=STOP)
    exited = [fields for name, fields in _batch(run) if name == "Run.Exited"]
    assert exited == [
        {
            "exit": "failed",
            "reason": "visit-limit",
            "visitLimit": STOP,
            "role": "editor",
            "holder": True,
        }
    ]


def test_a_visit_limit_naming_another_exit_is_refused() -> None:
    run = _actor_run()
    ended = outcome("succeeded") | {"result": {"exit": {"exit": "amend", "reason": "fine"}}}
    with pytest.raises(TroupeError) as refused:
        run.end(ended, None, choosable=THREE, stop=STOP)
    assert "visit limit names an exit other" in refused.value.problem


def test_a_run_that_took_no_exit_meets_no_visit_limit() -> None:
    run = _actor_run()
    with pytest.raises(TroupeError) as refused:
        run.end(outcome("cancelled"), None, stop=STOP)
    assert refused.value.code == "run.out-of-sequence"
    assert "took no exit met a visit limit" in refused.value.problem
    assert not [name for name, _ in _batch(run) if name == "Run.Exited"]
