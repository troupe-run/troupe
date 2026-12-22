"""A performance settled only in its home, and split when its home settled it differently on two
branches then merged (spec: flows, performances; owner decision 7 on #124, 2026-11-29; owner,
2026-11-30, "One idea: 'split'"), at the store layer: each state is flowstates.py's, each command
runs through its real handler with git's work stood in for (#587's test layers).

What needs real git (a split made by real handlers on real branches and a git merge of their event
files, and a split discard removing worktrees on both) is in integration/test_flows_home.py."""

from pathlib import Path
from uuid import UUID

import pytest

from flowstates import COMMANDS, Built, F, S, built, not_home, split
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Emit
from troupe.core.runs import forks, handling

CONFLICTS: list[object] = [2, S, "work", F, F, S, "work", "conflict", F]
"""writer, then reviewer; the landing of their work conflicts, so it waits for director."""
DISCARD: list[object] = ["discard", "performance"]
ACCEPT: list[object] = ["accept", "performance", F]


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
    state = not_home(built(tmp_path, None, *CONFLICTS))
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
    state = built(tmp_path, "ended-unsettled", 2, S, "work", F, F, "failed", "work", F)
    assert state.summary().settle == ["accept", "discard"]
    assert not_home(state).summary().settle is None


def test_a_conflicted_flow_outside_its_home_is_unfinished_elsewhere_with_no_open_cue(
    tmp_path: Path,
) -> None:
    # Its conflict can be settled only in its home (#553 review r3, R3-2).
    state = built(tmp_path, "waiting", *CONFLICTS)
    assert len(state.status().cues) == 1
    not_home(state)
    status = state.status()
    [summary] = [p for p in status.performances if p.performance_id == state.performance]
    assert summary.state == "unfinished-elsewhere"
    assert status.cues == []


def test_a_one_step_conflict_outside_its_home_is_unfinished_elsewhere(
    tmp_path: Path,
) -> None:
    # The matrix's "pending after the last step, outside its home" builds that one (#587's
    # audit).
    state = built(tmp_path, "waiting", 1, S, "work", "conflict", F)
    assert not_home(state).summary().state == "unfinished-elsewhere"


@pytest.mark.parametrize("verb", ["accept", "discard"])
def test_a_settled_split_performance_refuses_every_settling_command(
    tmp_path: Path, verb: str
) -> None:
    # Its conflict discarded on one branch, accepted on another, then merged.
    state = split(tmp_path, "split", CONFLICTS, DISCARD, ACCEPT)
    error = refused(state, verb)
    assert error.code == "performance.split"
    assert "rejected on one" in error.problem
    assert "settling event" not in error.fix
    assert ends(state) == 2  # nothing recorded on the performance


def test_recording_on_a_forked_run_refuses_in_troupes_words_naming_the_run(
    tmp_path: Path,
) -> None:
    # Defence in depth: no decision lets a record on a forked run through, but if one did, the
    # store's fix (record a settling event) would reach a person (#572, design D5).
    state = _forked_landing(tmp_path)
    step_1 = state.runs()[-1]
    store = state.store()
    assert UUID(step_1) in store.forks()
    emit = Emit(UUID(step_1), "discard_changes", {})
    with pytest.raises(TroupeError) as caught:
        handling.plan_for(store, [emit], lambda _: state.performance)
    assert caught.value.code == "events.stream-forked"
    assert step_1 in caught.value.problem
    assert "settling event" not in f"{caught.value.problem} {caught.value.fix}"
    with pytest.raises(TroupeError) as loaded:
        forks.load_run(store, step_1)
    assert loaded.value.fix == caught.value.fix


def _forked_landing(tmp_path: Path) -> Built:
    """The landing run's conflict discarded on one branch and accepted on the other: its own
    stream forked."""
    return split(tmp_path, "split", CONFLICTS, DISCARD, ACCEPT)


def test_a_forked_runs_notice_names_every_end_and_gives_its_performances_fix(
    tmp_path: Path,
) -> None:
    # Its notice says each end, and what the performance's notice says can still be done (#572,
    # merge-fork-winner design D3).
    state = _forked_landing(tmp_path)
    step_1 = state.runs()[-1]
    status = state.status()
    [notice] = [n for n in status.notices if n.code == "run.forked"]
    [split_notice] = [n for n in status.notices if n.code == "performance.split"]
    # Settled on both branches: nothing is left to discard (#572).
    assert state.summary().settle is None
    assert notice.fix == m.split_fix(state.performance[:8], False, [])
    assert notice.fix == split_notice.fix
    start = f"Run {step_1}'s own history forked across branches whose histories were merged: "
    assert notice.problem.startswith(start)
    said = notice.problem.removeprefix(start).removesuffix(". troupe picks none of them.")
    assert sorted(said.split("; ")) == ["accepted on one", "discarded on one"]
    assert notice.details is not None
    assert notice.details["performance"] == state.performance
    ends = notice.details["ends"]
    assert isinstance(ends, list)
    assert sorted(end["state"] for end in ends) == ["accepted", "discarded"]


def test_a_forked_runs_notice_without_its_performance_says_nothing_more_can_be_done(
    tmp_path: Path,
) -> None:
    state = _forked_landing(tmp_path)
    [run] = [r for r in state.status().runs if r.run_id == state.runs()[-1]]
    notice = forks.forked_notice(run, None)
    assert (
        notice.fix == "Nothing more can be done with it: your files hold whatever your merge kept."
    )
    m.NoticeData.of(notice)  # its details are the protocol's


def test_recording_on_a_split_performances_stream_says_its_split_not_that_its_start_differs(
    tmp_path: Path,
) -> None:
    # Its stream forked because branches ended it differently (review of #666).
    state = split(tmp_path, "split", CONFLICTS, DISCARD, ACCEPT)
    store = state.store()
    assert UUID(state.performance) in store.forks()
    emit = Emit(UUID(state.performance), "end", {"outcome": "rejected"})
    with pytest.raises(TroupeError) as caught:
        handling.plan_for(store, [emit], lambda _: state.performance)
    assert caught.value.code == "events.stream-forked"
    assert caught.value.problem.startswith(f"Performance {state.performance} is split")
    assert "its start" not in caught.value.problem
    assert "settling event" not in f"{caught.value.problem} {caught.value.fix}"
