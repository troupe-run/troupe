"""Tests for the tool contract, the registry and the wait tool (spec: tools)."""

import json
import zoneinfo
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from declarations import declared
from troupe.core import schemas, tools
from troupe.core.questions import record
from troupe.core.tools import cues, running
from troupe_plugin_sdk import values

WAIT_JSON = Path(tools.__file__).resolve().parent / "wait.json"
WAIT_UNTIL_JSON = Path(tools.__file__).resolve().parent / "wait-until.json"
SYDNEY = timezone(timedelta(hours=11))
START = datetime(2026, 12, 5, 14, 22, 0, 400000, tzinfo=SYDNEY)


def _context(now: datetime) -> cues.ToolContext:
    return cues.ToolContext(
        now,
        lambda: zoneinfo.ZoneInfo("Australia/Sydney"),
        None,
        "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f",
    )


# Requirement: The tool contract is a published schema


@pytest.mark.parametrize("path", [WAIT_JSON, WAIT_UNTIL_JSON], ids=lambda path: path.name)
def test_each_built_in_declaration_validates_against_the_published_schema(path: Path) -> None:
    validator = schemas.validator(tools.DECLARATION_SCHEMA)
    assert list(validator.iter_errors(json.loads(path.read_text(encoding="utf-8")))) == []


@pytest.mark.parametrize(
    "value",
    [
        [{"type": "time"}],
        [{"type": "time"}, {"type": "text"}],
        [{"type": "time"}, {"type": "zone"}],
        [],
    ],
    ids=["one type", "with text", "with zone", "empty"],
)
def test_the_schema_refuses_a_list_of_types_that_isnt_two_or_more_non_overlapping(
    value: list[dict[str, str]],
) -> None:
    data = json.loads(WAIT_UNTIL_JSON.read_text(encoding="utf-8"))
    data["inputs"]["until"]["value"] = value
    assert list(schemas.validator(tools.DECLARATION_SCHEMA).iter_errors(data))


def test_reading_a_declaration_listing_a_type_twice_is_refused_though_the_schema_allows_it() -> (
    None
):
    data = json.loads(WAIT_UNTIL_JSON.read_text(encoding="utf-8"))
    data["inputs"]["until"]["value"] = [{"type": "time"}, {"type": "time", "zone": "UTC"}]
    assert not list(schemas.validator(tools.DECLARATION_SCHEMA).iter_errors(data))
    with pytest.raises(ValueError, match="listed twice"):
        tools.read_declaration(data, where="wait-until.json")


def test_the_schema_refuses_an_input_whose_type_is_boolean() -> None:
    data = json.loads(WAIT_JSON.read_text(encoding="utf-8"))
    data["inputs"]["for"]["value"] = {"type": "boolean"}
    assert list(schemas.validator(tools.DECLARATION_SCHEMA).iter_errors(data))


def test_reading_a_declaration_without_required_on_a_field_is_refused_naming_it() -> None:
    data = json.loads(WAIT_JSON.read_text(encoding="utf-8"))
    del data["inputs"]["for"]["required"]
    with pytest.raises(ValueError, match=r"wait\.json: inputs/for: 'required' is a required"):
        tools.read_declaration(data, where="wait.json")


# Requirement: The built-in tools are declared in the contract's shape


def test_wait_has_one_required_duration_input_four_outputs_and_pauses() -> None:
    wait = tools.declaration("wait")
    assert wait.pauses is True
    assert list(wait.inputs) == ["for"]
    assert wait.inputs["for"].required is True
    assert wait.inputs["for"].value == (values.Duration(),)
    assert {name: field.value for name, field in wait.outputs.items()} == {
        "for": (values.Duration(),),
        "due": (values.DateTime(),),
        "resumed": (values.DateTime(),),
        "early": (values.YesNo(),),
    }


def test_wait_until_takes_until_as_a_time_or_a_datetime_and_an_optional_zone() -> None:
    declared = tools.declaration("wait-until")
    assert declared.pauses is True
    assert {name: (f.required, f.value) for name, f in declared.inputs.items()} == {
        "until": (True, (values.Time(), values.DateTime())),
        "zone": (False, (values.Zone(),)),
    }
    assert {name: (f.required, f.value) for name, f in declared.outputs.items()} == {
        "until": (True, (values.Time(), values.DateTime())),
        "due": (True, (values.DateTime(),)),
        "resumed": (True, (values.DateTime(),)),
        "early": (True, (values.YesNo(),)),
    }


# Requirement: There are four tool names, all available


def test_an_unknown_tool_is_refused_naming_the_four() -> None:
    assert tools.problem("run") == "no tool named run; tools are wait, wait-until, ask, wait-for"


def test_a_named_tool_not_built_yet_is_refused_naming_those_that_are(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with declared(tmp_path, monkeypatch, without=("wait-for",)):
        assert (
            tools.problem("wait-for")
            == "wait-for isn't available yet: this troupe has wait, wait-until, ask"
        )


def test_all_four_tools_are_available() -> None:
    assert tools.available() == ("wait", "wait-until", "ask", "wait-for")
    for name in tools.NAMES:
        assert tools.problem(name) is None


def test_asking_for_the_declaration_of_an_unavailable_tool_raises_its_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        declared(tmp_path, monkeypatch, without=("wait-for",)),
        pytest.raises(ValueError, match="wait-for isn't available yet"),
    ):
        tools.declaration("wait-for")


# Requirement: ask is declared in the contract's shape


def test_ask_has_two_required_inputs_four_outputs_and_pauses() -> None:
    ask = tools.declaration("ask")
    assert ask.pauses is True
    assert list(ask.inputs) == ["headline", "synopsis", "detail", "answer", "recommendation", "to"]
    assert [name for name, field in ask.inputs.items() if field.required] == ["headline", "answer"]
    assert all(field.shape is not None for field in ask.inputs.values())
    assert list(ask.outputs) == ["answer", "reason", "by", "role"]
    assert (
        ask.outputs["answer"].shape == "https://troupe.run/protocol/value.schema.json#/$defs/value"
    )
    assert {name: ask.outputs[name].value for name in ("reason", "by", "role")} == {
        "reason": (values.Text(),),
        "by": (values.Text(),),
        "role": (values.Text(),),
    }


def test_asks_declaration_validates_against_the_contract() -> None:
    data = json.loads((WAIT_JSON.parent / "ask.json").read_text(encoding="utf-8"))
    assert list(schemas.validator(tools.DECLARATION_SCHEMA).iter_errors(data)) == []


def test_asks_inputs_are_the_questions_fields_shaped_by_the_question_schema() -> None:
    from troupe.core.questions import FIELDS

    ask = tools.declaration("ask")
    assert tuple(ask.inputs) == FIELDS


# Requirement: A declaration says whether a tool can be called mid-step


def test_wait_mid_step_takes_one_required_duration_for() -> None:
    mid = tools.declaration("wait").mid_step
    assert mid is not None
    assert list(mid) == ["for"]
    assert mid["for"].required
    assert mid["for"].value == (values.Duration(),)


def test_wait_until_mid_step_takes_only_until_a_datetime_with_an_offset_required() -> None:
    mid = tools.declaration("wait-until").mid_step
    assert mid is not None
    assert list(mid) == ["until"]
    assert mid["until"].required
    assert mid["until"].value == (values.DateTime(offset="required"),)


def test_ask_is_callable_mid_step() -> None:
    assert tools.declaration("ask").mid_step is not None
    assert tools.mid_step() == ("wait", "wait-until", "ask", "wait-for")


@pytest.mark.parametrize("name", ["wait", "wait-until"])
def test_a_pausing_tool_is_offered_with_its_mid_step_inputs_as_declared(name: str) -> None:
    offered = tools.pausing_tool(name)
    declared = tools.declaration(name)
    assert (offered.name, offered.description) == (name, declared.description)
    assert declared.mid_step is not None
    assert {key: (given.description, given.required) for key, given in offered.inputs.items()} == {
        key: (field.description, field.required) for key, field in declared.mid_step.items()
    }
    assert {key: given.declared() for key, given in offered.inputs.items()} == {
        key: field.value for key, field in declared.mid_step.items()
    }


def test_a_tool_that_cant_be_called_mid_step_has_no_pausing_form(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        declared(tmp_path, monkeypatch, not_mid_step=("wait-for",)),
        pytest.raises(
            ValueError, match="wait-for can't be called mid-step yet; wait, wait-until, ask can"
        ),
    ):
        tools.pausing_tool("wait-for")


OFFERED = "tools an agent can be offered are wait, wait-until, ask, wait-for"


@pytest.mark.parametrize(
    ("names", "said"),
    [
        ([], []),
        (["wait", "wait-until"], []),
        (["wait", "wait", "wait"], ["wait is listed twice; list each tool once"]),
        (["ask", "wait"], []),
        (["wait-for", "ask"], []),
        (["run"], ["no tool named run; " + OFFERED]),
        (
            ["Not A Name", 3],
            ["an entry isn't a tool's name; " + OFFERED] * 2,
        ),
        ("wait", []),  # not a list: the schema's to refuse
    ],
)
def test_a_tools_list_is_checked_naming_each_tool(names: object, said: list[str]) -> None:
    assert tools.mid_step_problems(names) == said


def test_the_schema_refuses_mid_step_on_a_tool_that_doesnt_pause() -> None:
    data = json.loads(WAIT_JSON.read_text(encoding="utf-8"))
    data["pauses"] = False
    assert list(schemas.validator(tools.DECLARATION_SCHEMA).iter_errors(data))
    del data["midStep"]
    assert not list(schemas.validator(tools.DECLARATION_SCHEMA).iter_errors(data))


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("run", "no tool named run; " + OFFERED),
        ("ask", None),
        ("wait-for", None),
        ("wait", None),
        ("wait-until", None),
    ],
)
def test_a_name_that_cant_be_offered_mid_step_says_why_and_names_those_that_can(
    name: str, said: str | None
) -> None:
    assert tools.mid_step_problem(name) == said


def test_a_named_tool_without_mid_step_is_refused_naming_those_that_can(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with declared(tmp_path, monkeypatch, not_mid_step=("wait-for",)):
        assert tools.mid_step() == ("wait", "wait-until", "ask")
        assert (
            tools.mid_step_problem("wait-for")
            == "wait-for can't be called mid-step yet; wait, wait-until, ask can"
        )
        assert tools.mid_step_problems(["wait-for"]) == [
            "wait-for can't be called mid-step yet; wait, wait-until, ask can"
        ]


# Requirement: wait waits for a duration


def _for(seconds: int) -> dict[str, values.Value]:
    return {"for": values.DurationValue(seconds)}


def test_a_ten_minute_wait_pauses_until_its_start_plus_ten_minutes_in_the_local_offset() -> None:
    started = running.start("wait", _for(600), _context(START))
    assert isinstance(started, cues.Pause)
    assert isinstance(started.cue, cues.TimeCue)
    assert started.cue.until == datetime(2026, 12, 5, 14, 32, tzinfo=SYDNEY)
    assert started.cue.until.utcoffset() == START.astimezone().utcoffset()


def test_a_thirty_day_wait_pauses_thirty_days() -> None:
    started = running.start("wait", _for(30 * 86400), _context(START))
    assert isinstance(started, cues.Pause)
    assert isinstance(started.cue, cues.TimeCue)
    assert started.cue.until - START.replace(microsecond=0) == timedelta(days=30)


@pytest.mark.parametrize("seconds", [3_000_000 * 86400, 999_999_999 * 86400 + 23 * 3600])
def test_a_wait_past_the_calendars_end_is_due_at_its_last_day(seconds: int) -> None:
    # The largest durations the form allows would overflow the calendar (#676 review): due at
    # the last second of 30 December 9999, which still converts to every offset.
    started = running.start("wait", _for(seconds), _context(START))
    assert isinstance(started, cues.Pause)
    assert isinstance(started.cue, cues.TimeCue)
    assert started.cue.until.replace(tzinfo=None) == datetime(9999, 12, 30, 23, 59, 59)
    assert started.cue.until.astimezone(UTC).year == 9999
    assert not started.cue.due(START)


def test_a_wait_of_0s_is_done_at_once_with_its_output() -> None:
    started = running.start("wait", _for(0), _context(START))
    assert isinstance(started, cues.Done)
    assert running.output_data(started.output) == {
        "for": {"type": "duration", "value": 0},
        "due": values.DateTimeValue(START.astimezone().replace(microsecond=0)).to_data(),
        "resumed": values.DateTimeValue(START.astimezone().replace(microsecond=0)).to_data(),
        "early": {"type": "yes-no", "value": "no"},
    }


# Requirement: wait's output says when it was due and when it carried on


def test_a_wait_cut_short_says_its_due_time_when_it_resumed_and_early_yes() -> None:
    cue = cues.TimeCue(datetime(2026, 12, 5, 14, 32, tzinfo=SYDNEY))
    at = datetime(2026, 12, 5, 3, 25, tzinfo=UTC)  # 14:25 in Sydney
    output = running.resume("wait", _for(600), cue, at, early=True)
    assert output["due"] == values.DateTimeValue(cue.until)
    assert output["resumed"] == values.DateTimeValue(at)
    assert output["early"] == values.YesNoValue("yes")


def test_a_wait_resumed_with_now_once_due_is_not_early() -> None:
    cue = cues.TimeCue(datetime(2026, 12, 5, 14, 32, tzinfo=SYDNEY))
    output = running.resume("wait", _for(600), cue, cue.until + timedelta(minutes=1), early=True)
    assert output["early"] == values.YesNoValue("no")


def test_a_time_cue_reads_back_from_its_recorded_form() -> None:
    cue = cues.TimeCue(datetime(2026, 12, 5, 14, 32, tzinfo=SYDNEY))
    assert cue.to_data() == {"kind": "time", "until": "2026-12-05T14:32:00+11:00"}
    assert cues.read_cue(cue.to_data()) == cue


def test_a_cue_of_a_kind_this_troupe_doesnt_read_is_refused() -> None:
    with pytest.raises(ValueError, match="'signal'"):
        cues.read_cue({"kind": "signal"})


# spec: questions. Requirement: Asking pauses the performance on its question (design D5)

RUN_PAUSED = "https://troupe.run/protocol/events/run-paused.schema.json"
QUESTION = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags.",
    "detail": [{"ref": "diff"}],
    "answer": {"type": "yes-no"},
    "recommendation": {"answer": "yes", "rationale": "the tests pass"},
}


def _answer_cue() -> cues.AnswerCue:
    recording = values.Recording(START, zoneinfo.ZoneInfo("Australia/Sydney"))
    performance = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f"
    return cues.AnswerCue(
        record.asked(QUESTION, theatre_to=None, performance=performance, recording=recording)
    )


def test_an_answer_cue_is_recorded_whole_and_reads_back() -> None:
    cue = _answer_cue()
    data = cue.to_data()
    assert data["kind"] == "answer"
    assert data["question"]["to"] == "director"
    assert cues.read_cue(data) == cue


def test_a_recorded_answer_cue_is_valid_in_a_run_paused_event() -> None:
    validator = schemas.validator(f"{RUN_PAUSED}#/$defs/cue")
    assert list(validator.iter_errors(_answer_cue().to_data())) == []
    time = cues.TimeCue(datetime(2026, 12, 5, 14, 32, tzinfo=SYDNEY)).to_data()
    assert list(validator.iter_errors(time)) == []


@pytest.mark.parametrize("question", [None, "Ship it?", {"headline": "Ship it?"}])
def test_an_answer_cue_without_a_whole_question_isnt_read(question: object) -> None:
    data = {"kind": "answer", "question": question}
    assert not schemas.validator(f"{RUN_PAUSED}#/$defs/cue").is_valid(data)
    with pytest.raises(ValueError, match="question"):
        cues.read_cue(data)
