"""A tool step's brief and history, as the step after it reads them (spec: tools, "A tool
step's output is its brief"; flows, "The step after a tool", "A tool step's history";
pause-and-resume design D12)."""

import json
from dataclasses import replace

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


def test_a_tool_steps_history_is_its_read_back_brief_output_and_log_with_no_diff() -> None:
    # spec: step-references' flows delta, "A tool step's folder"
    files = history_files([_writer(), _wait()])
    waits = sorted(path for path in files if path.startswith(".troupe/performance/2-wait/"))
    assert waits == [
        ".troupe/performance/2-wait/brief.md",
        ".troupe/performance/2-wait/log.md",
        ".troupe/performance/2-wait/output.json",
        ".troupe/performance/2-wait/step.json",
    ]
    assert json.loads(files[".troupe/performance/2-wait/output.json"]) == WAIT_OUTPUT


# spec: tools. Requirement: A timestamp already past carries on straight away


def _wait_until(until: dict[str, str], due: str, resumed: str) -> Earlier:
    return Earlier(
        2,
        "wait-until",
        "succeeded",
        (),
        None,
        None,
        (),
        tool=ToolBrief(
            inputs={"until": until},
            output={
                "until": until,
                "due": {"type": "datetime", "value": due},
                "resumed": {"type": "datetime", "value": resumed},
                "early": {"type": "yes-no", "value": "no"},
            },
        ),
    )


def test_a_past_timestamps_brief_says_it_was_already_due_when_it_started() -> None:
    until = {"type": "datetime", "value": "2026-12-01T09:00:00+00:00"}
    step = _wait_until(until, "2026-12-01T09:00:00+00:00", "2026-12-05T10:00:00+11:00")
    assert step.brief() == (
        "Step 2, wait-until until 2026-12-01T09:00:00+00:00: succeeded.\n"
        "Already due 2026-12-01T09:00:00+00:00 when it started; carried on "
        "2026-12-05T10:00:00+11:00."
    )


def test_a_time_of_day_reached_exactly_reads_as_due_not_already_due() -> None:
    until = {"type": "time", "value": "09:00:00", "zone": "Australia/Sydney"}
    step = _wait_until(until, "2026-12-06T09:00:00+11:00", "2026-12-06T09:00:00+11:00")
    assert step.brief() == (
        "Step 2, wait-until until 09:00:00 Australia/Sydney: succeeded.\n"
        "Due 2026-12-06T09:00:00+11:00, carried on 2026-12-06T09:00:00+11:00."
    )


def test_a_wait_of_0s_reads_as_due_not_already_due() -> None:
    step = Earlier(
        2,
        "wait",
        "succeeded",
        (),
        None,
        None,
        (),
        tool=ToolBrief(
            inputs={"for": {"type": "duration", "value": 0}},
            output={
                **WAIT_OUTPUT,
                "for": {"type": "duration", "value": 0},
                "due": {"type": "datetime", "value": "2026-12-05T14:22:00+11:00"},
                "resumed": {"type": "datetime", "value": "2026-12-05T14:22:00+11:00"},
            },
        ),
    )
    assert step.brief().endswith(
        "Due 2026-12-05T14:22:00+11:00, carried on 2026-12-05T14:22:00+11:00."
    )


def test_a_wait_until_that_paused_reads_as_due_even_when_resumed_long_after() -> None:
    until = {"type": "time", "value": "09:00:00", "zone": "Australia/Sydney"}
    step = _wait_until(until, "2026-12-07T09:00:00+11:00", "2026-12-09T10:00:00+11:00")
    assert step.tool is not None
    paused = replace(step, tool=replace(step.tool, pause={"cue": {}, "pausedAt": "x"}))
    assert "\nDue 2026-12-07T09:00:00+11:00, carried on" in paused.brief()
