"""The pure builders a perform calls between and around its steps, each by itself (#587's test
layers): what a step is told and the history files it can read (briefs), whether a run's end
reaches a gate and what its cue shows (gate), and the notices and records of a worktree's state
(workspaces). integration/test_flows_perform.py and test_run_workspaces.py check that perform
passes, writes and records what these make; these check what they make, case by case."""

import pytest

from troupe.core import defaults
from troupe.core.client import messages as m
from troupe.core.runs import gate
from troupe.core.runs.briefs import Earlier, direction_for, finishing, history_files, log_text
from troupe.core.vcs import Captured, SharedChange, SharedChanges
from troupe.core.workspaces import HISTORY, _counts, _uncommitted, shared_changed, shared_data

DIFF = b"diff --git a/src/a.txt b/src/a.txt\nnew file mode 100644\n--- /dev/null\n+++ b/src/a.txt\n"
"""One added file, as git writes its header block."""
TWO = (
    DIFF
    + b"diff --git a/src/b.txt b/src/b.txt\nindex 1..2 100644\n--- a/src/b.txt\n+++ b/src/b.txt\n"
)
"""One added, one modified."""


def _earlier(index: int, actor: str, files: tuple[str, ...], **fields: object) -> Earlier:
    data: dict[str, object] = {
        "outcome": "succeeded",
        "message": None,
        "diff": None,
        "log": (),
        **fields,
    }
    return Earlier(index=index, actor=actor, files=files, **data)  # type: ignore[arg-type]


# briefs: what a step is told


def test_a_first_step_is_told_the_performances_direction_alone() -> None:
    assert direction_for("Add the feature.", None, []) == "Add the feature."


def test_a_later_step_is_told_the_direction_its_own_the_step_before_and_a_line_for_each() -> None:
    writer = _earlier(1, "writer", ("src/a.txt",), message="Done.")
    reviewer = _earlier(2, "reviewer", ("src/a.txt", "src/b.txt"))
    told = direction_for("Add the feature.", "Review it.", [writer, reviewer])
    assert told.split("\n\n") == [
        "Add the feature.",
        "Review it.",
        "The step before this one:\nStep reviewer: succeeded.\n"
        "Files it changed: src/a.txt, src/b.txt.",
        "Earlier steps, each with its brief, diff and log in the folder named:\n"
        f"writer, succeeded, 1 file: {HISTORY}/1-writer/\n"
        f"reviewer, succeeded, 2 files: {HISTORY}/2-reviewer/",
    ]


def test_a_first_step_is_told_the_inputs_after_the_direction_and_before_its_own() -> None:
    # spec: step-references' flows delta, "A first step told the inputs" (design D9)
    inputs = {
        "pr": {"type": "number", "value": 12},
        "delay": {"type": "duration", "value": 600},
    }
    told = direction_for("Ship it.", "Write the notes.", [], inputs)
    assert told.split("\n\n") == [
        "Ship it.",
        "The performance's inputs:\ndelay: 10m\npr: 12",
        "Write the notes.",
    ]
    assert direction_for("", None, [], inputs) == "The performance's inputs:\ndelay: 10m\npr: 12"


@pytest.mark.parametrize("inputs", [None, {}])
def test_a_flow_with_no_inputs_tells_no_line_of_inputs(inputs: dict[str, object] | None) -> None:
    # spec: step-references' flows delta, "A flow with no inputs"
    assert direction_for("Ship it.", None, [], inputs) == "Ship it."
    writer = _earlier(1, "writer", ())
    assert "inputs" not in direction_for("Ship it.", "Review.", [writer], inputs)


def test_a_brief_says_what_the_step_said_last_and_nothing_when_it_changed_nothing() -> None:
    said = _earlier(1, "writer", (), message="Nothing needed.")
    assert said.brief() == (
        "Step writer: succeeded.\nFiles it changed: nothing.\nWhat it said last: Nothing needed."
    )
    assert said.line() == f"writer, succeeded, 0 files: {HISTORY}/1-writer/"


def test_the_history_files_are_each_steps_read_back_brief_diff_when_it_had_one_and_log() -> None:
    run = "0" * 8 + "-1111-4111-8111-111111111111"
    entry = m.LoggedEvent.from_data(
        {
            "kind": "event",
            "runId": run,
            "seq": 0,
            "at": "2026-12-02T00:00:00.000Z",
            "event": {"runId": run, "seq": 0, "type": "result", "status": "ok", "message": "Done."},
        }
    )
    writer = _earlier(1, "writer", ("src/a.txt",), diff=DIFF, log=(entry,))
    idle = _earlier(2, "idle", ())
    files = history_files([writer, idle])
    assert sorted(files) == [
        f"{HISTORY}/1-writer/brief.md",
        f"{HISTORY}/1-writer/changes.diff",
        f"{HISTORY}/1-writer/log.md",
        f"{HISTORY}/1-writer/step.json",
        f"{HISTORY}/2-idle/brief.md",
        f"{HISTORY}/2-idle/log.md",
        f"{HISTORY}/2-idle/step.json",
    ]
    assert files[f"{HISTORY}/1-writer/brief.md"] == (writer.brief() + "\n").encode()
    assert files[f"{HISTORY}/1-writer/changes.diff"] == DIFF
    assert files[f"{HISTORY}/1-writer/log.md"] == log_text([entry]).encode()
    assert files[f"{HISTORY}/2-idle/log.md"] == b""


def test_a_later_step_reads_an_earlier_step_s_pause_and_resume_in_its_log() -> None:
    # An actor's run's pause and resume are among its log's entries (runner-resume D12).
    run = "0f8fad5b-d9cb-469f-a165-70867728950e"
    paused = m.LoggedPause.from_data(
        {
            "kind": "run-paused",
            "runId": run,
            "at": "2026-12-08T10:00:00.000Z",
            "cue": {"kind": "time", "until": "2026-12-08T21:15:00+11:00"},
            "call": {"callId": "c7", "tool": "wait"},
        }
    )
    resumed = m.LoggedResume.from_data(
        {
            "kind": "run-resumed",
            "runId": run,
            "by": {"kind": "human", "id": "ada@example.com", "source": "env"},
            "at": "2026-12-08T10:15:00.000Z",
            "early": False,
        }
    )
    lines = log_text([paused, resumed]).splitlines()
    assert lines[0].startswith("2026-12-08T10:00:00.000Z paused on wait c7: ")
    assert "2026-12-08T21:15:00+11:00" in lines[0]
    assert lines[1].startswith("2026-12-08T10:15:00.000Z resumed by ")
    assert "ada@example.com" in lines[1]
    assert lines[1].endswith("early: False")


# gate: whether a run's end reaches one, and what its cue shows


@pytest.mark.parametrize(
    ("outcome", "changes", "last", "built", "reaches"),
    [
        ("failed", {"diff": "d"}, True, False, False),
        ("succeeded", None, True, False, False),
        ("succeeded", {"error": {"code": "vcs.failed"}}, True, False, False),
        ("succeeded", {"diff": "d"}, False, True, True),
        ("succeeded", {"sofar": "s"}, False, True, False),
        ("succeeded", {"diff": "d"}, True, False, True),
        ("succeeded", {}, True, False, False),
        ("succeeded", {"sofar": "s"}, True, True, True),
        ("succeeded", {"diff": "d"}, True, True, False),
    ],
    ids=[
        "failed",
        "uncaptured, none recorded",
        "uncaptured, an error",
        "a middle step with its own diff",
        "a middle step with only work before it",
        "a run with a diff",
        "a run with none",
        "a last step with work so far",
        "a last step that undid the work so far",
    ],
)
def test_a_runs_end_reaches_a_gate_when_it_has_work_to_let_through(
    outcome: str, changes: dict[str, object] | None, last: bool, built: bool, reaches: bool
) -> None:
    assert gate.reaches_gate(outcome, changes, last=last, built=built) is reaches


def test_a_cue_shows_the_work_approving_keeps_with_that_work_s_counts() -> None:
    own = {"diff": "sha256:own", "added": 0, "modified": 1, "deleted": 0}
    assert gate.cue_changes(own, None, None) == own
    assert gate.cue_changes(own, "sha256:own", TWO) == own
    shown = gate.cue_changes(own, "sha256:sofar", TWO)
    assert shown == {"diff": "sha256:sofar", "added": 1, "modified": 1, "deleted": 0}


# workspaces: what perform says and records of a worktree's state


def test_the_uncommitted_notice_counts_every_path_names_the_first_ones_and_the_base() -> None:
    dirty = tuple(f"f{n}.txt" for n in range(defaults.UNCOMMITTED_NOTICE_PATHS + 3))
    base = "c0ffee" + "1" * 34
    notice = _uncommitted(dirty, base)
    assert notice.code == "workspace.uncommitted-unseen"
    assert notice.problem.startswith(f"{len(dirty)} path(s) differ from HEAD (c0ffee111111)")
    assert notice.details == {
        "count": len(dirty),
        "paths": list(dirty[: defaults.UNCOMMITTED_NOTICE_PATHS]),
        "base": base,
    }


def test_the_shared_git_notice_names_hooks_first_and_warns_only_when_one_changed() -> None:
    refs = (SharedChange("refs/tags/v1", "added"),)
    hooks = (SharedChange("pre-commit", "added"),)
    notice = shared_changed(SharedChanges(refs=refs, hooks=hooks))
    assert "changed: hook pre-commit added, refs/tags/v1 added." in notice.problem
    assert "the next time git uses it" in notice.problem
    plain = shared_changed(SharedChanges(refs=refs))
    assert "git uses it" not in plain.problem
    assert plain.details == {"refs": [{"name": "refs/tags/v1", "change": "added"}]}


def test_shared_changes_are_recorded_by_kind_leaving_out_kinds_with_none() -> None:
    config = (SharedChange("config", "changed"),)
    assert shared_data(SharedChanges()) == {}
    assert shared_data(SharedChanges(config=config)) == {
        "config": [{"name": "config", "change": "changed"}]
    }


def test_a_captures_counts_leave_out_the_history_troupe_wrote_but_count_the_rest() -> None:
    captured = Captured(
        added=("a.txt", "b.txt"),
        modified=("c.txt",),
        deleted=(),
        left_out=(f"sub/{HISTORY}/1-writer/brief.md", "sub/.troupe/events/forged.jsonl"),
    )
    assert _counts(captured, "sub/") == {"added": 2, "modified": 1, "deleted": 0, "leftOut": 1}


def test_a_step_of_several_exits_is_told_them_and_to_call_finish_last() -> None:
    """step-exits design D3: even a first step with no inputs is told, after everything else."""
    told = direction_for("Review it.", None, [], {}, ("done", "rework", "reject"))
    assert told == "Review it.\n\n" + finishing(("done", "rework", "reject"))
    assert "by its exits: done, rework or reject." in told
    assert "call the Finish tool" in told
