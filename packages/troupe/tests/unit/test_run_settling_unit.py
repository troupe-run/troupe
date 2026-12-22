"""diff, accept and discard of a worktree run's changes, in this process: runs recorded in a theatre
with no version control, the diff in an in-memory artifact store, and a stand-in for the git work
(checking and applying a diff, removing a worktree) that records what it's asked (spec:
run-workspaces; worktree-stage design D6, D7).

The theatre is settletesting.py's. The same commands against a git theatre are in
integration/test_run_changes.py, approve and reject in test_gate_answers_unit.py, and the schema
checks of a run's changes in test_run_changes_unit.py."""

import base64
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from runtesting import outcome
from settletesting import BASE, BRIEF, PATCH, Theatre
from settletesting import ref as _ref
from settletesting import refusal as _refusal
from settletesting import worktree as _worktree
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Emit
from troupe.core.identity import Identity
from troupe.core.runs import changes, flow, flow_refusals, handling
from troupe.core.runs.backends import lease_dir
from troupe.core.runs.queries import status
from troupe.core.workspaces import worktree_path


@pytest.fixture
def theatre(tmp_path: Path) -> Theatre:
    return Theatre(tmp_path)


# diff


def test_diff_shows_a_utf8_patch_as_text(theatre: Theatre) -> None:
    run = theatre.run()
    result = theatre.call(changes.diff, m.DiffRequest(_ref(run)))
    assert result.run == run.run_id
    assert result.base == BASE
    assert result.patch == PATCH.decode("utf-8")
    assert result.encoding == "utf-8"
    assert result.changes.to_data() == {
        "state": "pending",
        "diff": theatre.artifacts.put(PATCH),
        "added": 1,
        "modified": 1,
        "deleted": 0,
        "leftOut": 0,
        "worktree": _worktree(run),
    }
    assert theatre.sent == []


def test_diff_shows_a_patch_that_isnt_utf8_as_base64(theatre: Theatre) -> None:
    binary = b"\xff\xfe binary"
    run = theatre.run(patch=binary)
    result = theatre.call(changes.diff, m.DiffRequest(_ref(run)))
    assert result.encoding == "base64"
    assert result.patch == base64.b64encode(binary).decode("ascii")


def test_diff_of_a_run_that_changed_nothing_has_no_patch(theatre: Theatre) -> None:
    run = theatre.run({"added": 0, "modified": 0, "deleted": 0, "leftOut": 0})
    result = theatre.call(changes.diff, m.DiffRequest(_ref(run)))
    assert result.run == run.run_id
    assert result.base == BASE
    assert result.patch is None
    assert result.encoding is None
    assert result.changes.to_data()["state"] == "none"


def test_diff_of_accepted_changes_still_shows_them(theatre: Theatre) -> None:
    run = theatre.run()
    theatre.call(changes.accept, m.AcceptRequest(_ref(run)))
    result = theatre.call(changes.diff, m.DiffRequest(_ref(run)))
    assert result.patch == PATCH.decode("utf-8")
    assert result.changes.to_data()["state"] == "accepted"


def test_diff_of_an_interrupted_run_that_was_discarded_has_no_patch(theatre: Theatre) -> None:
    run = theatre.run(ended=False)
    lease_dir(theatre.path, run.run_id).mkdir(parents=True, exist_ok=True)
    theatre.call(changes.discard, m.DiscardRequest(_ref(run)))
    result = theatre.call(changes.diff, m.DiffRequest(_ref(run)))
    assert result.patch is None
    assert result.changes.to_data()["state"] == "discarded"


def test_diff_of_a_theatre_run_is_refused_as_not_a_worktree(theatre: Theatre) -> None:
    run = theatre.run(kind="theatre")
    error = _refusal(theatre, changes.diff, m.DiffRequest(_ref(run)))
    assert error.code == "run.not-a-worktree"
    assert error.problem == (
        f"Run {run.run_id} worked in the theatre, so its changes are already among your files: "
        "there is nothing to show, accept or discard."
    )
    assert error.fix == "Use git to see what it changed: git status, git diff."
    assert error.details == {"run": run.run_id}


def test_diff_of_a_run_with_no_end_is_refused_as_not_ended(theatre: Theatre) -> None:
    # Performed here, its perform gone: interrupted.
    run = theatre.run(ended=False)
    error = _refusal(theatre, changes.diff, m.DiffRequest(_ref(run)))
    assert error.code == "run.not-ended"
    assert error.problem == (
        f"Run {run.run_id} is interrupted: it has no recorded end, so its changes aren't captured."
    )
    assert error.fix == (
        f"Wait for it to end (troupe logs {_ref(run)} --follow), or discard it if it was "
        "interrupted."
    )
    assert error.details == {"run": run.run_id, "state": "interrupted"}


def test_diff_of_uncaptured_changes_is_refused_naming_the_worktree(theatre: Theatre) -> None:
    error_data = {
        "code": "vcs.failed",
        "problem": "p",
        "fix": "f",
        "details": {"command": "git diff", "exitStatus": 128},
    }
    run = theatre.run({"error": error_data})
    error = _refusal(theatre, changes.diff, m.DiffRequest(_ref(run)))
    assert error.code == "run.changes-uncaptured"
    assert (
        error.problem == f"Run {run.run_id}'s changes weren't captured, so they can't be accepted."
    )
    assert error.fix == (
        f"Look at what it wrote in {_worktree(run)}, then discard it: troupe discard {_ref(run)}"
    )
    assert error.path == _worktree(run)
    assert error.details == {"run": run.run_id, "worktree": _worktree(run), "error": error_data}


def _elsewhere_refused(theatre: Theatre) -> None:
    run = theatre.run(ended=False, here=False)
    error = _refusal(theatre, changes.diff, m.DiffRequest(_ref(run)))
    assert error.code == "performance.elsewhere"


def test_diff_of_a_run_with_no_end_pulled_from_another_clone_is_refused_as_elsewhere(
    theatre: Theatre,
) -> None:
    # Its lease isn't here: it was performed in another clone, which alone answers or settles it
    # (#553, owner decision 7, strict).
    _elsewhere_refused(theatre)


def test_the_elsewhere_check_fails_when_the_home_check_is_skipped(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A planted wrong decision (#587 design D1): no check that this clone is the run's home.
    monkeypatch.setattr(handling, "home_check", lambda command: lambda *_, **__: None)
    with pytest.raises((AssertionError, pytest.fail.Exception)):
        _elsewhere_refused(theatre)


def test_a_run_whose_performances_start_is_missing_is_refused_not_guessed(
    theatre: Theatre,
) -> None:
    # Its performance's start isn't in the store (an event file not pulled): what it performed,
    # and how many steps it has, can't be known, so it's refused rather than read as one step
    # (owner: a missing input is an error, never a fall-through).
    run = theatre.run(orphaned=True)
    error = _refusal(theatre, changes.diff, m.DiffRequest(_ref(run)))
    assert error.code == "performance.out-of-sequence"
    assert error.details == {"performance": theatre.performances[run.run_id]}


def test_status_lists_everything_else_beside_a_cued_run_whose_performances_start_is_missing(
    theatre: Theatre,
) -> None:
    # GitHub's review of 2c2d2bf1: a run waiting at its gate whose performance's start isn't here
    # has a cue no one can answer here; status lists the rest.
    other = theatre.run()
    other.raise_cue("director", BRIEF)
    theatre.record(other)
    orphan = theatre.run(orphaned=True, cue=True)
    result = theatre.call(status, m.StatusRequest())
    performances = [p.performance_id for p in result.performances or []]
    assert theatre.performances[other.run_id] in performances
    assert theatre.performances[orphan.run_id] not in performances
    assert [cue.run for cue in result.cues or []] == [other.run_id]


# accept


def test_accept_applies_the_diff_records_it_and_removes_the_worktree(theatre: Theatre) -> None:
    run = theatre.run()
    theatre.git.applied = ("a.txt", "c.txt")
    result = theatre.call(changes.accept, m.AcceptRequest(_ref(run), reason="looks right"))
    assert result == m.AcceptResult(
        run=run.run_id, files=["a.txt", "c.txt"], rehearsed=False, notices=[]
    )
    assert theatre.git.calls == [
        ("check_apply", PATCH),
        ("apply", PATCH),
        ("remove_worktree", worktree_path(theatre.path, run.run_id)),
    ]
    assert theatre.topics(run)[-1] == "Run.ChangesAccepted"
    accepted = theatre.last(run)
    assert accepted.lineage["reason"] == "looks right"
    assert accepted.lineage["via"] == "cli"
    actor = theatre.store.identify()
    assert isinstance(actor, Identity)
    assert accepted.lineage["actor"]["id"] == actor.id
    assert "approvals" not in accepted.lineage or accepted.lineage["approvals"] == []
    assert not list(worktree_path(theatre.path, run.run_id).parent.glob("*.accept.diff"))
    # The settle lock is kept apart from the lease (#553 review r5, R5-2).
    assert sorted(p.name for p in lease_dir(theatre.path, run.run_id).iterdir()) == ["perform.pid"]


def test_a_rehearsed_accept_checks_the_diff_and_changes_nothing(theatre: Theatre) -> None:
    run = theatre.run()
    result = theatre.call(changes.accept, m.AcceptRequest(_ref(run), rehearse=True))
    assert result == m.AcceptResult(
        run=run.run_id, files=["a.txt", "b.txt"], rehearsed=True, notices=[]
    )
    assert theatre.git.calls == [("check_apply", PATCH)]
    assert theatre.topics(run) == ["Run.Started", "Run.Ended", "Run.Exited"]
    assert not list(worktree_path(theatre.path, run.run_id).parent.glob("*.accept.diff"))


@pytest.mark.parametrize("rehearse", [False, True], ids=["for real", "rehearsed"])
def test_a_diff_that_doesnt_apply_is_refused_changing_nothing(
    theatre: Theatre, rehearse: bool
) -> None:
    run = theatre.run()
    theatre.git.failing = ("a.txt", "b.txt")
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run), rehearse=rehearse or None))
    assert error.code == "run.changes-conflict"
    assert error.problem == (
        f"Run {run.run_id}'s diff doesn't apply cleanly to your working tree: a.txt, b.txt changed "
        "since the run started. Nothing was changed."
    )
    assert error.fix == (
        f"See the diff with troupe diff {_ref(run)}, and the run's files in {_worktree(run)}. To "
        f"merge by hand: troupe diff {_ref(run)} | git apply --3way"
    )
    assert error.path == _worktree(run)
    assert error.details == {
        "run": run.run_id,
        "diff": theatre.artifacts.put(PATCH),
        "files": ["a.txt", "b.txt"],
        "worktree": _worktree(run),
    }
    # It isn't already in the files either, so nothing is recorded or applied (R5 [51]).
    assert theatre.git.calls == [("check_apply", PATCH), ("already_applied", PATCH)]
    assert theatre.topics(run) == ["Run.Started", "Run.Ended", "Run.Exited"]
    assert not list(worktree_path(theatre.path, run.run_id).parent.glob("*.accept.diff"))


def test_a_worktree_that_cant_be_removed_is_a_notice_after_accepting(theatre: Theatre) -> None:
    run = theatre.run()
    theatre.git.remove_error = TroupeError(
        "workspace.not-removed",
        problem="no",
        fix="f",
        details={"worktree": "/w", "reason": "Permission denied"},
    )
    result = theatre.call(changes.accept, m.AcceptRequest(_ref(run)))
    notice = m.NoticeData(
        code="workspace.not-removed",
        problem=f"Run {run.run_id}'s changes are settled, and its worktree at {_worktree(run)} "
        "couldn't be removed.",
        fix=f"Close any program that has a file in it open, then delete the directory "
        f"{_worktree(run)} and run git worktree prune. Nothing in it is needed now.",
        path=str(theatre.path / _worktree(run)),
        details={"worktree": _worktree(run)},
    )
    assert result.notices == [notice]
    assert theatre.sent == [m.NoticeUpdate(notice=notice)]
    assert theatre.topics(run)[-1] == "Run.ChangesAccepted"


def test_accept_of_a_theatre_run_is_refused(theatre: Theatre) -> None:
    run = theatre.run(kind="theatre")
    assert _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run))).code == (
        "run.not-a-worktree"
    )
    assert theatre.git.calls == []


def test_accept_of_a_run_with_no_end_is_refused(theatre: Theatre) -> None:
    run = theatre.run(ended=False)
    lease_dir(theatre.path, run.run_id).mkdir(parents=True, exist_ok=True)
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run)))
    assert error.code == "run.not-ended"
    assert error.details == {"run": run.run_id, "state": "interrupted"}


def test_accepting_twice_is_refused_naming_the_first(theatre: Theatre) -> None:
    run = theatre.run()
    theatre.call(changes.accept, m.AcceptRequest(_ref(run)))
    at = theatre.store.history(UUID(run.run_id))[-1]
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run)))
    assert error.code == "run.changes-settled"
    settled_at = error.details["at"]
    assert error.problem == f"Run {run.run_id}'s changes were already accepted, at {settled_at}."
    assert error.fix == "Nothing more can be done with them: settling a run's changes is final."
    assert error.details == {"run": run.run_id, "settled": "accepted", "at": settled_at}
    assert at.topic.endswith("Run.ChangesAccepted")


@pytest.mark.parametrize("rehearse", [False, True], ids=["for real", "rehearsed"])
def test_accept_of_a_run_waiting_at_its_gate_is_refused_naming_director_and_approve(
    theatre: Theatre, rehearse: bool
) -> None:
    run = theatre.run()
    run.raise_cue("director", BRIEF)
    theatre.record(run)
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run), rehearse=rehearse or None))
    assert error.code == "run.waiting-at-gate"
    assert error.details["role"] == "director"
    assert error.details["command"] == f"troupe approve {_ref(run)}"
    assert theatre.git.calls == []
    assert theatre.topics(run) == [
        "Run.Started",
        "Run.Ended",
        "Run.Exited",
        "Run.CueRaised",
    ]


def test_accept_of_a_run_that_changed_nothing_is_refused(theatre: Theatre) -> None:
    run = theatre.run({"added": 0, "modified": 0, "deleted": 0, "leftOut": 0})
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run)))
    assert error.code == "run.no-changes"
    assert error.problem == (
        f"Run {run.run_id} changed nothing in its worktree, so there is nothing to accept."
    )
    assert error.fix == f"Discard it to remove its worktree: troupe discard {_ref(run)}"
    assert error.details == {"run": run.run_id, "worktree": _worktree(run)}


def test_accept_of_uncaptured_changes_with_no_error_names_none(theatre: Theatre) -> None:
    run = theatre.run(ended=False)
    run.end(outcome("succeeded"), None, None)
    theatre.record(run)
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run)))
    assert error.code == "run.changes-uncaptured"
    assert error.details == {"run": run.run_id, "worktree": _worktree(run)}


def test_accept_of_uncaptured_changes_names_the_worktree_and_the_captures_error(
    theatre: Theatre,
) -> None:
    error_data = {
        "code": "vcs.failed",
        "problem": "p",
        "fix": "f",
        "details": {"command": "git diff", "exitStatus": 128},
    }
    run = theatre.run({"error": error_data})
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run)))
    assert error.code == "run.changes-uncaptured"
    assert error.details == {"run": run.run_id, "worktree": _worktree(run), "error": error_data}
    assert theatre.git.calls == []


def test_accepting_a_run_in_another_clone_whose_diff_isnt_here_is_refused(
    theatre: Theatre,
) -> None:
    missing = "sha256:" + "9" * 64
    counts = {"added": 1, "modified": 0, "deleted": 0, "leftOut": 0}
    run = theatre.run({"diff": missing, **counts})
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run)))
    assert error.code == "artifact.missing"
    assert "apply" not in [call for call, _ in theatre.git.calls]
    assert theatre.topics(run) == ["Run.Started", "Run.Ended", "Run.Exited"]


def test_accepting_after_a_discard_is_refused_naming_the_discard(theatre: Theatre) -> None:
    _accept_after_discard_refused(theatre)


def test_the_settled_check_fails_when_the_decider_names_the_wrong_refusal(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A planted wrong decision (#587 design D1): a settled run refused as changing nothing.
    def wrong(view: Any, changes: Any, fix: str | None = None) -> Any:  # noqa: ANN401
        return flow_refusals.no_changes_refusal(view, changes)

    monkeypatch.setattr(flow, "settled_refusal", wrong)
    with pytest.raises((AssertionError, pytest.fail.Exception)):
        _accept_after_discard_refused(theatre)


def _accept_after_discard_refused(theatre: Theatre) -> None:
    run = theatre.run()
    theatre.call(changes.discard, m.DiscardRequest(_ref(run)))
    theatre.git.calls.clear()
    error = _refusal(theatre, changes.accept, m.AcceptRequest(_ref(run)))
    assert error.code == "run.changes-settled"
    assert error.details["settled"] == "discarded"
    assert "at" in error.details
    assert theatre.git.calls == []


# discard


def test_discard_removes_the_worktree_and_records_it(theatre: Theatre) -> None:
    run = theatre.run()
    result = theatre.call(changes.discard, m.DiscardRequest(_ref(run), reason="not needed"))
    assert result == m.DiscardResult(
        run=run.run_id, worktree=_worktree(run), rehearsed=False, notices=[]
    )
    assert theatre.git.calls == [("remove_worktree", worktree_path(theatre.path, run.run_id))]
    assert theatre.topics(run)[-1] == "Run.ChangesDiscarded"
    assert theatre.last(run).lineage["reason"] == "not needed"
    # The settle lock is kept apart from the lease (#553 review r5, R5-2).
    assert sorted(p.name for p in lease_dir(theatre.path, run.run_id).iterdir()) == ["perform.pid"]


def test_a_rehearsed_discard_changes_nothing(theatre: Theatre) -> None:
    run = theatre.run()
    result = theatre.call(changes.discard, m.DiscardRequest(_ref(run), rehearse=True))
    assert result.rehearsed is True
    assert result.worktree == _worktree(run)
    assert theatre.git.calls == []
    assert theatre.topics(run) == ["Run.Started", "Run.Ended", "Run.Exited"]


def test_an_interrupted_run_can_be_discarded_ending_the_performance_its_perform_left_open(
    theatre: Theatre,
) -> None:
    run = theatre.run(ended=False)
    lease_dir(theatre.path, run.run_id).mkdir(parents=True, exist_ok=True)
    result = theatre.call(changes.discard, m.DiscardRequest(_ref(run)))
    assert result.worktree == _worktree(run)
    assert theatre.topics(run) == ["Run.Started", "Run.ChangesDiscarded"]
    # Nothing more will happen in its performance: the discard ends it (spec: performances,
    # "Settling a run ends a performance its perform left open").
    [*_, ended] = theatre.store.history(UUID(theatre.performances[run.run_id]))
    assert ended.topic.endswith("Performance.Ended")
    assert json.loads(ended.state)["outcome"] == "rejected"


def test_discard_of_a_run_unfinished_elsewhere_is_refused(theatre: Theatre) -> None:
    # Pulled from the clone that's running it: only its home settles it (#553, owner decision
    # 7, strict).
    run = theatre.run(ended=False, here=False)
    error = _refusal(theatre, changes.discard, m.DiscardRequest(_ref(run)))
    assert error.code == "performance.elsewhere"
    assert theatre.git.calls == []


def test_discarding_after_accepting_is_refused(theatre: Theatre) -> None:
    run = theatre.run()
    theatre.call(changes.accept, m.AcceptRequest(_ref(run)))
    error = _refusal(theatre, changes.discard, m.DiscardRequest(_ref(run)))
    assert error.code == "run.changes-settled"
    assert error.details["settled"] == "accepted"


def test_discard_of_a_run_waiting_at_its_gate_is_refused(theatre: Theatre) -> None:
    run = theatre.run()
    run.raise_cue("director", BRIEF)
    theatre.record(run)
    error = _refusal(theatre, changes.discard, m.DiscardRequest(_ref(run)))
    assert error.code == "run.waiting-at-gate"
    assert error.details["command"] == f"troupe reject {_ref(run)}"
    assert theatre.git.calls == []


def test_discard_of_a_theatre_run_is_refused(theatre: Theatre) -> None:
    run = theatre.run(kind="theatre")
    error = _refusal(theatre, changes.discard, m.DiscardRequest(_ref(run)))
    assert error.code == "run.not-a-worktree"


# Recording a settling


def test_a_settle_lock_an_earlier_settling_left_is_reused(theatre: Theatre) -> None:
    run = theatre.run()
    lease = lease_dir(theatre.path, run.run_id)
    lock = changes.settle_lock(theatre.path, run.run_id)
    theatre.call(changes.discard, m.DiscardRequest(_ref(run), rehearse=True))
    assert lock.is_dir()
    assert sorted(p.name for p in lease.iterdir()) == ["perform.pid"]
    theatre.call(changes.discard, m.DiscardRequest(_ref(run)))
    assert lock.is_dir()
    assert sorted(p.name for p in lease.iterdir()) == ["perform.pid"]
    assert theatre.topics(run)[-1] == "Run.ChangesDiscarded"


def test_accept_doesnt_mind_a_diff_file_already_gone(theatre: Theatre) -> None:
    run = theatre.run()
    theatre.git.consume = True
    result = theatre.call(changes.accept, m.AcceptRequest(_ref(run)))
    assert result.files == ["a.txt"]
    assert theatre.topics(run)[-1] == "Run.ChangesAccepted"


def test_keeping_at_a_gate_records_the_command_and_its_approval(theatre: Theatre) -> None:
    # The decider's emit carries the approval; recording puts it in that event's lineage only,
    # with the command's surface and reason (#553 decider).
    run = theatre.run()
    run.raise_cue("director", BRIEF)
    theatre.record(run)
    command = theatre.store.command(via="server", reason="approved at the gate")
    command = command.in_performance(theatre.performances[run.run_id])
    emit = Emit(
        UUID(run.run_id),
        "accept_changes",
        {
            "diff": "sha256:" + "a" * 64,
            "files": ["a.txt"],
            "approved_as": "director",
            "whole": False,
        },
        approved_as="director",
        approval_holder=True,
    )
    handling.record(theatre.store, [emit], {}, command)
    accepted = theatre.last(run)
    assert accepted.topic.endswith("Run.ChangesAccepted")
    assert accepted.lineage["via"] == "server"
    assert accepted.lineage["reason"] == "approved at the gate"
    assert [a["role"] for a in accepted.lineage["approvals"]] == ["director"]


def test_a_diff_already_in_the_files_is_recorded_kept_without_applying_it(theatre: Theatre) -> None:
    # #553 decider, R5 [51]: keeping work that's already there records it, and applies nothing.
    run = theatre.run()
    theatre.git.failing = ("a.txt",)
    theatre.git.already = True
    result = theatre.call(changes.accept, m.AcceptRequest(_ref(run)))
    assert result.files == ["a.txt", "b.txt"]
    assert "apply" not in [call for call, _ in theatre.git.calls]
    shown = theatre.call(changes.diff, m.DiffRequest(_ref(run)))
    assert shown.changes.to_data()["state"] == "accepted"
