"""A tool step's brief and history, as the step after it reads them (spec: tools, "A tool
step's output is its brief"; flows, "The step after a tool", "A tool step's history";
pause-and-resume design D12)."""

import json

from troupe.core.runs.briefs import Earlier, ToolBrief, direction_for, history_files

WAIT_OUTPUT = {
    "for": {"type": "duration", "value": 600},
    "due": {"type": "datetime", "value": "2026-12-05T14:32:00+11:00"},
    "resumed": {"type": "datetime", "value": "2026-12-05T14:35:10+11:00"},
    "early": {"type": "yes-no", "value": "no"},
}


def _wait(*, early: bool = False) -> Earlier:
    resumed = {"by": {"kind": "human", "id": "ada@example.com", "source": "env"}, "early": early}
    if early:
        resumed["reason"] = "the build is green"
    return Earlier(
        2,
        "wait",
        "succeeded",
        (),
        None,
        None,
        (),
        tool=ToolBrief(
            inputs={"for": {"type": "duration", "value": 600}},
            output={**WAIT_OUTPUT, "early": {"type": "yes-no", "value": "yes" if early else "no"}},
            pause={"cue": {}, "pausedAt": "x", "resumed": resumed},
        ),
    )


def _writer() -> Earlier:
    return Earlier(1, "writer", "succeeded", ("src/a.txt",), "done", b"diff --git a/x b/x\n", ())


def test_a_waits_brief_names_its_input_due_time_and_resume() -> None:
    assert _wait().brief() == (
        "Step 2, wait for 10m: succeeded.\n"
        "Due 2026-12-05T14:32:00+11:00, carried on 2026-12-05T14:35:10+11:00."
    )


def test_a_wait_cut_short_names_who_and_why() -> None:
    assert (
        _wait(early=True)
        .brief()
        .endswith(
            "carried on 2026-12-05T14:35:10+11:00, cut short by ada@example.com: "
            "the build is green."
        )
    )


def test_the_step_after_a_wait_is_told_its_brief_in_full_and_a_line_each() -> None:
    told = direction_for("add a --json flag", None, [_writer(), _wait()])
    assert "The step before this one:\nStep 2, wait for 10m: succeeded." in told
    assert "1 writer, succeeded, 1 file: .troupe/performance/1-writer/" in told
    assert "2 wait, succeeded: .troupe/performance/2-wait/" in told


def test_a_tool_steps_history_is_its_brief_output_and_log_with_no_diff() -> None:
    files = history_files([_writer(), _wait()])
    waits = sorted(path for path in files if path.startswith(".troupe/performance/2-wait/"))
    assert waits == [
        ".troupe/performance/2-wait/brief.md",
        ".troupe/performance/2-wait/log.md",
        ".troupe/performance/2-wait/output.json",
    ]
    assert json.loads(files[".troupe/performance/2-wait/output.json"]) == WAIT_OUTPUT
