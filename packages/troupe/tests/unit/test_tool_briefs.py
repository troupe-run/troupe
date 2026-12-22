"""A tool step's brief and history, as the step after it reads them (spec: tools, "A tool
step's output is its brief"; flows, "The step after a tool", "A tool step's history";
pause-and-resume design D12)."""

import json
from dataclasses import replace

from protocol_schemas import PROTOCOL_BASE, SCRIPTED, validator_for
from troupe.core.runs.briefs import Earlier, ToolBrief, direction_for, history_files

STEP = validator_for(PROTOCOL_BASE + "performance/step.schema.json", SCRIPTED)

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
        step_id="wait",
    )


def _writer() -> Earlier:
    return Earlier(
        1,
        "writer",
        "succeeded",
        ("src/a.txt",),
        "done",
        b"diff --git a/x b/x\n",
        (),
        step_id="writer",
    )


def test_a_waits_brief_names_its_input_due_time_and_resume() -> None:
    assert _wait().brief() == (
        "Step wait for 10m: succeeded.\n"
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
    assert "The step before this one:\nStep wait for 10m: succeeded." in told
    assert "writer, succeeded, 1 file: .troupe/performance/1-writer/" in told
    assert "wait, succeeded: .troupe/performance/2-wait/" in told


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
        step_id="pause",
    )


def test_a_past_timestamps_brief_says_it_was_already_due_when_it_started() -> None:
    until = {"type": "datetime", "value": "2026-12-01T09:00:00+00:00"}
    step = _wait_until(until, "2026-12-01T09:00:00+00:00", "2026-12-05T10:00:00+11:00")
    assert step.brief() == (
        "Step pause (wait-until) until 2026-12-01T09:00:00+00:00: succeeded.\n"
        "Already due 2026-12-01T09:00:00+00:00 when it started; carried on "
        "2026-12-05T10:00:00+11:00."
    )


def test_a_time_of_day_reached_exactly_reads_as_due_not_already_due() -> None:
    until = {"type": "time", "value": "09:00:00", "zone": "Australia/Sydney"}
    step = _wait_until(until, "2026-12-06T09:00:00+11:00", "2026-12-06T09:00:00+11:00")
    assert step.brief() == (
        "Step pause (wait-until) until 09:00:00 Australia/Sydney: succeeded.\n"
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


QUESTION = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags.",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
VALUE = "https://troupe.run/protocol/value.schema.json#/$defs/value"


QUESTIONS = "https://troupe.run/protocol/question.schema.json#/$defs/"
DECLARATION = "https://troupe.run/protocol/value.schema.json#/$defs/declaration"
CHOICE: dict[str, object] = {"type": "choice", "options": [{"label": "ship"}, {"label": "hold"}]}


def _asked(
    declaration: dict[str, object], recommended: object | None = None
) -> dict[str, dict[str, object]]:
    """An ask's inputs as its run's start records them: shaped, as ask.json declares them."""
    inputs: dict[str, dict[str, object]] = {
        "headline": {"shape": QUESTIONS + "headline", "data": QUESTION["headline"]},
        "answer": {"shape": DECLARATION, "data": declaration},
    }
    if recommended is not None:
        inputs["recommendation"] = {
            "shape": QUESTIONS + "recommendation",
            "data": {"answer": recommended, "rationale": "it's one line"},
        }
    return inputs


def _ask(answer: dict[str, object], inputs: dict[str, dict[str, object]] | None = None) -> Earlier:
    output = {
        "answer": {"shape": VALUE, "data": answer},
        "reason": {"type": "text", "value": "looks fine"},
        "by": {"type": "text", "value": "human:ada@example.com"},
        "role": {"type": "text", "value": "director"},
    }
    return Earlier(
        1,
        "ask",
        "succeeded",
        (),
        None,
        None,
        (),
        tool=ToolBrief(
            inputs=inputs if inputs is not None else _asked({"type": "yes-no"}),
            output=output,
            pause={"cue": {"kind": "answer", "question": QUESTION}, "pausedAt": "x"},
        ),
        step_id="ask",
    )


def test_an_asks_brief_names_the_role_the_question_and_who_answered_what_and_why() -> None:
    # questions D12: the step after is told the question, the answer, who, in which role, why.
    assert _ask({"type": "yes-no", "value": "yes"}).brief() == (
        'Step ask director "Ship the writer\'s change to reviewers?": succeeded.\n'
        "It asked for yes-no.\n"
        "Answered yes by human:ada@example.com, as director: looks fine."
    )


def test_an_asks_brief_says_what_it_asked_for_and_recommended_before_its_answer() -> None:
    # spec: tools, "An ask's brief says what it asked for"; ask-inputs-text design D6.
    asked = _ask({"type": "choice", "value": ["ship"]}, _asked(CHOICE, "ship"))
    assert asked.brief().split("\n")[1:] == [
        "It asked for choice: ship, hold, recommending ship (it's one line).",
        "Answered ship by human:ada@example.com, as director: looks fine.",
    ]


def test_an_ask_that_ended_before_it_paused_names_its_inputs_as_given() -> None:
    # No question was recorded, so its brief is a tool's: its inputs, none of them None (#767).
    failed = Earlier(
        1,
        "ask",
        "failed",
        (),
        None,
        None,
        (),
        tool=ToolBrief(inputs=_asked(CHOICE, ["ship"]), output={}),
        step_id="ask",
    )
    assert failed.brief() == (
        "Step ask headline Ship the writer's change to reviewers?, answer choice: ship, hold, "
        "recommendation ship (it's one line): failed.\nIt had no output."
    )


def test_a_choices_answer_is_told_as_its_labels_or_its_free_text() -> None:
    several = _ask({"type": "choice", "value": ["Linux", "macOS"]}).brief()
    assert "Answered Linux, macOS by" in several
    other = _ask({"type": "choice", "other": "wait for the release"}).brief()
    assert 'Answered other: "wait for the release" by' in other


def test_an_asks_history_holds_its_question_and_output_as_recorded() -> None:
    ask = _ask({"type": "yes-no", "value": "yes"})
    files = history_files([ask])
    assert sorted(files) == [
        ".troupe/performance/1-ask/brief.md",
        ".troupe/performance/1-ask/log.md",
        ".troupe/performance/1-ask/output.json",
        ".troupe/performance/1-ask/question.json",
        ".troupe/performance/1-ask/step.json",
    ]
    assert json.loads(files[".troupe/performance/1-ask/question.json"]) == QUESTION
    step = json.loads(files[".troupe/performance/1-ask/step.json"])
    assert step["outputs"]["answer"] == {"shape": VALUE, "data": {"type": "yes-no", "value": "yes"}}
    assert list(STEP.iter_errors(step)) == []  # a shaped output reads back in the step's shape
    output = json.loads(files[".troupe/performance/1-ask/output.json"])
    assert output["answer"] == {"shape": VALUE, "data": {"type": "yes-no", "value": "yes"}}
    assert output["by"] == {"type": "text", "value": "human:ada@example.com"}


def test_a_waits_history_has_no_question() -> None:
    assert ".troupe/performance/2-wait/question.json" not in history_files([_wait()])
