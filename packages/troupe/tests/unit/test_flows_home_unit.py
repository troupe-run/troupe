"""A performance answered and settled only in its home, and split when its home carried it on along
two branches then merged (spec: flows, performances; owner decision 7 on #124, 2026-11-29; owner,
2026-11-30, "One idea: 'split'"), at the store layer: each state is flowstates.py's, each command
runs through its real handler with git's work stood in for (#587's test layers).

What needs real git (a split made by real handlers on real branches and a git merge of their event
files, and a split discard removing worktrees on both) is in integration/test_flows_home.py."""

from pathlib import Path
from uuid import UUID

import pytest

from flowstates import COMMANDS, Built, F, S, T, built, not_home, split
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Emit
from troupe.core.runs import forks, handling

THREE_FIRST_WAITS: list[object] = [3, T, F, F, S, "work", F]
"""writer, a role first, waits at step 1; reviewer and tester after it."""
THREE_FIRST_TWO_WAIT: list[object] = [3, T, T, F, S, "work", F]
"""The same, with a role first at step 2 too."""
REJECT: list[object] = ["reject", "performance"]
APPROVE: list[object] = ["approve", "performance", F]


def refused(state: Built, verb: str) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        state.run(verb, state.performance, rehearse=False)
    return caught.value


def ends(state: Built) -> int:
    history = state.store().history(UUID(state.performance))
    return sum(event.topic.endswith("Performance.Ended") for event in history)


def removed(state: Built) -> list[str]:
    assert state.git is not None
    return [path.name for call, path in state.git.calls if call == "remove_worktree"]


def run_states(state: Built) -> dict[str, str | None]:
    return {view.run_id: (view.changes() or {}).get("state") for view in state.read()[0].runs}


@pytest.mark.parametrize("verb", COMMANDS)
def test_a_performance_outside_its_home_is_refused_whatever_is_asked(
    tmp_path: Path, verb: str
) -> None:
    state = not_home(built(tmp_path, None, *THREE_FIRST_WAITS))
    error = refused(state, verb)
    assert error.code == "performance.elsewhere"
    # If its home is gone, nothing needs doing, and no command is offered (troupe#571).
    assert "nothing needs doing" in error.fix
    assert "troupe#571" in error.fix
    assert "troupe discard" not in error.fix
    assert state.git is not None
    assert state.git.calls == []


def test_the_settle_field_outside_its_home_names_nothing(tmp_path: Path) -> None:
    # Asked of the decider, with this clone's checks: outside its home, nothing settles it here
    # (#553 review r2, R2-4).
    state = built(tmp_path, "ended-unsettled", 2, F, F, S, "work", F, F, "failed", "work", F)
    assert state.summary().settle == ["accept", "discard"]
    assert not_home(state).summary().settle is None


def test_a_waiting_flow_outside_its_home_is_unfinished_elsewhere_with_no_open_cue(
    tmp_path: Path,
) -> None:
    # Its gate can be answered only in its home (#553 review r3, R3-2).
    state = built(tmp_path, "waiting", *THREE_FIRST_WAITS)
    assert len(state.status().cues) == 1
    not_home(state)
    status = state.status()
    [summary] = [p for p in status.performances if p.performance_id == state.performance]
    assert summary.state == "unfinished-elsewhere"
    assert status.cues == []


def test_a_flow_waiting_at_its_last_step_outside_its_home_is_unfinished_elsewhere(
    tmp_path: Path,
) -> None:
    # Renamed from "pending after its last step", which it never built; the matrix's "pending
    # after the last step, outside its home" builds that (#587's audit).
    state = built(tmp_path, "waiting", 2, F, T, S, "work", F, F, S, "work", F)
    assert not_home(state).summary().state == "unfinished-elsewhere"


@pytest.mark.parametrize("verb", ["approve", "reject", "accept", "discard"])
def test_a_settled_split_performance_refuses_every_settling_command(
    tmp_path: Path, verb: str
) -> None:
    # Rejected on one branch, approved to completion on another, then merged.
    state = split(
        tmp_path,
        "split",
        THREE_FIRST_WAITS,
        REJECT,
        [*APPROVE, S, "work", F, F, S, "work", "keep", F],
    )
    error = refused(state, verb)
    assert error.code == "performance.split"
    assert "rejected on one" in error.problem
    assert "settling event" not in error.fix
    assert ends(state) == 2  # nothing recorded on the performance


def test_a_later_gate_waiting_on_one_branch_after_a_reject_on_another_is_split(
    tmp_path: Path,
) -> None:
    # S1 (#553 review r4): rejected on one branch; on the other, step 2 waits at its gate.
    state = split(tmp_path, "split", THREE_FIRST_TWO_WAIT, REJECT, [*APPROVE, S, "work", F])
    summary = state.summary()
    assert (summary.state, summary.outcome) == ("split", "rejected")
    assert [(part.step, part.seq, part.state) for part in summary.open or []] == [
        ("actor2", 2, "waiting")
    ]
    assert state.status().cues == []  # nobody can answer it
    for verb in ("approve", "reject", "accept"):
        assert refused(state, verb).code == "performance.split"
    [waiting] = [part.run for part in summary.open or []]
    state.run("discard", state.performance, rehearse=False)
    assert run_states(state)[waiting] == "discarded"
    assert removed(state) == [waiting]
    assert ends(state) == 1  # an ended performance records nothing more


def test_an_open_split_performance_is_answered_by_neither_branch_and_discarded_rejected(
    tmp_path: Path,
) -> None:
    # S4 (#553 review r4): both branches approved step 1, so each has a step 2 waiting at its
    # gate; the performance has no end. approve would answer one and sweep the other.
    second = [*APPROVE, S, "work", F]
    state = split(tmp_path, "split", THREE_FIRST_TWO_WAIT, second, second)
    summary = state.summary()
    assert (summary.state, summary.outcome) == ("split", None)
    waiting = [part.run for part in summary.open or []]
    assert [part.state for part in summary.open or []] == ["waiting", "waiting"]
    assert state.status().cues == []
    for verb in ("approve", "reject"):
        assert refused(state, verb).code == "performance.split"
    state.run("discard", state.performance, rehearse=False)
    assert [run_states(state)[run] for run in waiting] == ["discarded", "discarded"]
    assert sorted(removed(state)) == sorted(waiting)
    assert ends(state) == 1
    assert state.summary().outcome == "rejected"


def test_a_split_discard_settles_work_one_branch_let_go_on_and_never_landed(
    tmp_path: Path,
) -> None:
    # #553 review r8, shape C: on one branch step 2 was approved and perform died before step 3
    # (gone on, its work never landed); on the other, step 2 waits at its gate. Discard settles
    # both step 2s, asking git to remove each one's worktree.
    state = split(
        tmp_path,
        "split",
        THREE_FIRST_TWO_WAIT,
        [*APPROVE, S, "work", F, "approve", "performance", T],
        [*APPROVE, S, "work", F],
    )
    summary = state.summary()
    said = sorted((line.phase, line.step, line.seq) for line in summary.lines or [])
    assert said == [("gone-on", "actor2", 2), ("waiting", "actor2", 2)]
    step_2 = [run for run, s in run_states(state).items() if s in ("approved", "waiting")]
    step_2 = [run for run in step_2 if run != state.runs()[0]]
    assert len(step_2) == 2
    discarded = state.run("discard", state.performance, rehearse=False)
    assert sorted(each.run for each in discarded.discarded or []) == sorted(step_2)
    assert [run_states(state)[run] for run in step_2] == ["discarded", "discarded"]
    assert sorted(removed(state)) == sorted(step_2)


def test_recording_on_a_forked_run_refuses_in_troupes_words_naming_the_run(
    tmp_path: Path,
) -> None:
    # Defence in depth: no decision lets a record on a forked run through, but if one did, the
    # store's fix (record a settling event) would reach a person (#572, design D5).
    state = split(tmp_path, "split", THREE_FIRST_TWO_WAIT, REJECT, [*APPROVE, S, "work", F])
    step_1 = state.runs()[0]
    store = state.store()
    assert UUID(step_1) in store.forks()
    emit = Emit(UUID(step_1), "discard_changes", {"whole": False, "unanswered": False})
    with pytest.raises(TroupeError) as caught:
        handling.plan_for(store, [emit], lambda _: state.performance)
    assert caught.value.code == "events.stream-forked"
    assert step_1 in caught.value.problem
    assert "settling event" not in f"{caught.value.problem} {caught.value.fix}"
    with pytest.raises(TroupeError) as loaded:
        forks.load_run(store, step_1)
    assert loaded.value.fix == caught.value.fix


def _forked_step_1(tmp_path: Path) -> Built:
    """Rejected at step 1 on one branch; approved on the other, where step 2 waits: step 1's
    own stream forked."""
    return split(tmp_path, "split", THREE_FIRST_TWO_WAIT, REJECT, [*APPROVE, S, "work", F])


def test_a_forked_runs_notice_names_every_end_and_gives_its_performances_fix(
    tmp_path: Path,
) -> None:
    # Its notice says each end, and what the performance's notice says can still be done (#572,
    # merge-fork-winner design D3).
    state = _forked_step_1(tmp_path)
    step_1 = state.runs()[0]
    status = state.status()
    [notice] = [n for n in status.notices if n.code == "run.forked"]
    [split_notice] = [n for n in status.notices if n.code == "performance.split"]
    assert state.summary().settle == ["discard"]
    assert notice.fix == m.split_fix(state.performance[:8], False, ["discard"])
    assert notice.fix == split_notice.fix
    start = f"Run {step_1}'s own history forked across branches whose histories were merged: "
    assert notice.problem.startswith(start)
    said = notice.problem.removeprefix(start).removesuffix(". troupe picks none of them.")
    assert sorted(said.split("; ")) == ["approved on one", "rejected on one"]
    assert notice.details is not None
    assert notice.details["performance"] == state.performance
    ends = notice.details["ends"]
    assert isinstance(ends, list)
    assert sorted(end["state"] for end in ends) == ["approved", "rejected"]


def test_a_forked_runs_notice_without_its_performance_says_nothing_more_can_be_done(
    tmp_path: Path,
) -> None:
    state = _forked_step_1(tmp_path)
    [run] = [r for r in state.status().runs if r.run_id == state.runs()[0]]
    notice = forks.forked_notice(run, None)
    assert (
        notice.fix == "Nothing more can be done with it: your files hold whatever your merge kept."
    )
    m.NoticeData.of(notice)  # its details are the protocol's


def test_recording_on_a_split_performances_stream_says_its_split_not_that_its_start_differs(
    tmp_path: Path,
) -> None:
    # Its stream forked because branches ended it differently (review of #666).
    state = split(
        tmp_path,
        "split",
        THREE_FIRST_WAITS,
        REJECT,
        [*APPROVE, S, "work", F, F, S, "work", "keep", F],
    )
    store = state.store()
    assert UUID(state.performance) in store.forks()
    emit = Emit(UUID(state.performance), "end", {"outcome": "rejected"})
    with pytest.raises(TroupeError) as caught:
        handling.plan_for(store, [emit], lambda _: state.performance)
    assert caught.value.code == "events.stream-forked"
    assert caught.value.problem.startswith(f"Performance {state.performance} is split")
    assert "its start" not in caught.value.problem
    assert "settling event" not in f"{caught.value.problem} {caught.value.fix}"
