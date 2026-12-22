"""A performance's inputs, in-process: parsed by the flow's declarations into typed values in
declared order, and each undeclared, missing, repeated or malformed input refused as
``performance.input-refused`` with its problem, fix and details, before anything is recorded
(spec: step-references, "Perform takes a flow's inputs by name", "A missing or malformed input is
refused before anything is recorded", "Only a flow takes inputs"; step-references design D4).
The CLI's end-to-end tests run the same code in a subprocess, which mutmut can't see (#715)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import pytest

from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.runs import inputs
from troupe_plugin_sdk import values

RECORDING = values.Recording(datetime(2026, 1, 2, 3, 4, tzinfo=UTC), ZoneInfo("Europe/London"))
AREAS = values.Choice((values.Option("cli"), values.Option("docs")), several=True)
DECLARED: dict[str, values.Declaration] = {
    "pr": values.Number(),
    "areas": AREAS,
    "note": values.Text(),
}
GOOD: dict[str, object] = {"pr": "12", "areas": ["cli", "docs"], "note": "ship it"}
NOT_A_NAME = "(a name that isn't one)"
BARE_NUMBER = "a number such as 12, -3 or 12.5, with no unit, + sign, exponent or separator"


def _refusal(
    given: dict[Any, object] | None, declared: dict[str, values.Declaration] = DECLARED
) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        inputs.parse("release", declared, given, RECORDING)
    assert caught.value.code == "performance.input-refused"
    return caught.value


def test_parse_gives_typed_values_keyed_in_the_flows_declared_order() -> None:
    given = {"note": "ship it", "areas": ["cli", "docs"], "pr": "12"}
    parsed = inputs.parse("release", DECLARED, given, RECORDING)
    assert list(parsed) == ["pr", "areas", "note"]
    assert parsed == {
        "pr": values.NumberValue(Decimal("12")),
        "areas": values.ChoiceValue(("cli", "docs")),
        "note": values.TextValue("ship it"),
    }


def test_a_one_item_list_for_an_input_that_takes_one_value_is_that_value() -> None:
    parsed = inputs.parse("release", DECLARED, {**GOOD, "note": ["only once"]}, RECORDING)
    assert parsed["note"] == values.TextValue("only once")


def test_a_choice_of_several_takes_the_list_as_given() -> None:
    parsed = inputs.parse("release", DECLARED, {**GOOD, "areas": ["docs"]}, RECORDING)
    assert parsed["areas"] == values.ChoiceValue(("docs",))


def test_a_datetime_input_without_an_offset_is_read_in_the_recordings_zone() -> None:
    recording = values.Recording(datetime(2026, 1, 2, tzinfo=UTC), ZoneInfo("Australia/Sydney"))
    declared: dict[str, values.Declaration] = {"at": values.DateTime()}
    parsed = inputs.parse("release", declared, {"at": "2026-03-04T05:06"}, recording)
    assert parsed["at"] == values.DateTimeValue(
        datetime(2026, 3, 4, 5, 6, tzinfo=ZoneInfo("Australia/Sydney"))
    )
    assert parsed["at"].to_data()["value"] == "2026-03-04T05:06:00+11:00"


def test_a_flow_with_no_inputs_given_none_parses_to_nothing() -> None:
    assert inputs.parse("release", {}, None, RECORDING) == {}


def test_an_undeclared_input_is_refused_listing_what_the_flow_takes() -> None:
    error = _refusal({**GOOD, "extra": "1"})
    assert error.problem == (
        "release's input extra isn't one release declares (it takes pr, areas, note). "
        "Nothing was recorded."
    )
    assert error.fix == (
        "Leave out --input extra, or declare it: troupe config set "
        "flows.release.inputs.extra.type=<type>"
    )
    assert error.details == {
        "flow": "release",
        "input": "extra",
        "problem": "isn't one release declares (it takes pr, areas, note)",
        "valid": "pr, areas, note",
    }


def test_an_input_given_to_a_flow_that_declares_none_says_it_takes_no_inputs() -> None:
    error = _refusal({"extra": "1"}, declared={})
    assert error.details["problem"] == "isn't one release declares (it takes no inputs)"
    assert error.details["valid"] == "no inputs"


def test_the_first_undeclared_input_by_name_is_the_one_refused() -> None:
    error = _refusal({**GOOD, "zeta": "1", "alpha": "2"})
    assert error.details["input"] == "alpha"


def test_an_undeclared_input_is_refused_before_a_missing_one() -> None:
    error = _refusal({"extra": "1"})
    assert error.details["input"] == "extra"


def test_an_undeclared_input_whose_name_isnt_a_name_is_never_shown() -> None:
    error = _refusal({**GOOD, "Not A Name": "1"})
    assert error.details["input"] == NOT_A_NAME
    assert "Not A Name" not in error.problem
    assert "Not A Name" not in error.fix
    assert error.fix == (
        f"Leave out --input {NOT_A_NAME}, or declare it: troupe config set "
        f"flows.release.inputs.{NOT_A_NAME}.type=<type>"
    )


def test_an_undeclared_input_whose_name_isnt_text_is_never_shown() -> None:
    error = _refusal({**GOOD, 7: "1"})
    assert error.details["input"] == NOT_A_NAME


def test_a_missing_input_is_refused_naming_its_type_and_how_to_give_it() -> None:
    error = _refusal({"areas": ["cli"], "note": "x"})
    assert error.problem == "release's input pr is required: it's a number. Nothing was recorded."
    assert error.fix == "Give it: troupe perform release --input pr=<value>"
    assert error.details == {
        "flow": "release",
        "input": "pr",
        "problem": "is required: it's a number",
        "valid": "a number",
        "type": "number",
    }


def test_missing_inputs_are_refused_in_the_declared_order() -> None:
    error = _refusal({"note": "x"})
    assert error.details["input"] == "pr"


def test_an_input_given_twice_that_isnt_a_choice_of_several_is_refused() -> None:
    error = _refusal({**GOOD, "pr": ["1", "2"]})
    assert error.problem == "release's input pr was given more than once. Nothing was recorded."
    assert error.fix == "Give --input pr=... once."
    assert error.details == {
        "flow": "release",
        "input": "pr",
        "problem": "was given more than once",
        "valid": "one value, a number",
        "type": "number",
    }


def test_a_choice_that_isnt_of_several_given_twice_is_refused() -> None:
    one = values.Choice((values.Option("cli"), values.Option("docs")))
    error = _refusal({"area": ["cli", "docs"]}, declared={"area": one})
    assert error.details["problem"] == "was given more than once"
    assert error.details["type"] == "choice"


def test_a_choice_whose_several_is_false_given_twice_is_refused() -> None:
    one = values.Choice((values.Option("cli"), values.Option("docs")), several=False)
    error = _refusal({"area": ["cli", "docs"]}, declared={"area": one})
    assert error.details["problem"] == "was given more than once"


def test_a_value_its_type_refuses_is_refused_with_what_the_type_takes() -> None:
    error = _refusal({**GOOD, "pr": "twelve"})
    assert error.problem == (
        f"release's input pr isn't a bare number: it takes {BARE_NUMBER}. Nothing was recorded."
    )
    assert error.fix == f"Give --input pr=<value>, where the value is {BARE_NUMBER}."
    assert error.details == {
        "flow": "release",
        "input": "pr",
        "problem": f"isn't a bare number: it takes {BARE_NUMBER}",
        "valid": BARE_NUMBER,
        "type": "number",
    }


def test_a_value_refusal_doesnt_chain_the_values_refusal() -> None:
    error = _refusal({**GOOD, "areas": ["nope"]})
    assert error.details["problem"] == "isn't an option: it takes cli, docs"
    assert error.__cause__ is None
    assert error.__suppress_context__ is True


def test_inputs_given_to_an_actor_are_refused_naming_the_first_by_name() -> None:
    with pytest.raises(TroupeError) as caught:
        inputs.refuse_for_actor("reviewer", {"b": "1", "a": "2"})
    error = caught.value
    assert error.code == "performance.input-refused"
    assert error.problem == (
        "reviewer's input a was given, and only a flow takes inputs. Nothing was recorded."
    )
    assert error.fix == "Perform reviewer without --input, or perform a flow that declares a."
    assert error.details == {
        "flow": "reviewer",
        "input": "a",
        "problem": "was given, and only a flow takes inputs",
        "valid": "no --input for an actor",
    }


def test_an_input_given_to_an_actor_whose_name_isnt_a_name_is_never_shown() -> None:
    with pytest.raises(TroupeError) as caught:
        inputs.refuse_for_actor("reviewer", {"Bad Name": "1"})
    assert caught.value.details["input"] == NOT_A_NAME


def test_inputs_given_to_an_actor_are_ordered_by_name_as_text_whatever_their_keys() -> None:
    given: dict[Any, object] = {"b": "1", 7: "2"}
    with pytest.raises(TroupeError) as caught:
        inputs.refuse_for_actor("reviewer", given)
    assert caught.value.details["input"] == NOT_A_NAME


@pytest.mark.parametrize("given", [None, {}])
def test_an_actor_given_no_inputs_is_not_refused(given: dict[str, object] | None) -> None:
    inputs.refuse_for_actor("reviewer", given)


def test_a_refusal_carries_the_type_and_step_only_when_given() -> None:
    bare = inputs.refused("release", "pr", "is odd", "even", "Fix it.")
    assert bare.details == {"flow": "release", "input": "pr", "problem": "is odd", "valid": "even"}
    full = inputs.refused(
        "release", "pr", "is odd", "even", "Fix it.", type_="number", step="review"
    )
    assert full.details == {
        "flow": "release",
        "input": "pr",
        "problem": "is odd",
        "valid": "even",
        "type": "number",
        "step": "review",
    }
    assert full.problem == "release's input pr is odd. Nothing was recorded."
    assert full.fix == "Fix it."


@dataclass(frozen=True)
class _Vowelled:
    """A declaration whose type starts with a vowel: no type troupe has today does."""

    TYPE: ClassVar[str] = "option"


@pytest.mark.parametrize(
    ("declaration", "kind"), [(values.Text(), "a text"), (_Vowelled(), "an option")]
)
def test_a_types_kind_takes_an_before_a_vowel_and_a_otherwise(
    declaration: object, kind: str
) -> None:
    assert inputs._kind(declaration) == kind  # type: ignore[arg-type]


def test_the_recording_is_the_sessions_clock_and_the_zone_its_provider_finds() -> None:
    now = datetime(2026, 5, 6, 7, 8, tzinfo=UTC)
    asked: list[object] = []

    def zone(env: object) -> ZoneInfo:
        asked.append(env)
        return ZoneInfo("Australia/Sydney")

    env = {"TZ": "Australia/Sydney"}
    session = Session(theatre=Path("/nowhere"), env=env, clock=lambda: now, zone=zone)
    recording = inputs.machine_recording(session)
    assert recording == values.Recording(now, ZoneInfo("Australia/Sydney"))
    assert asked == [env]


def test_recorded_inputs_read_back_as_the_values_parsed() -> None:
    parsed = inputs.parse("release", DECLARED, GOOD, RECORDING)
    recorded = inputs.data(parsed)
    assert recorded == {
        "pr": {"type": "number", "value": 12},
        "areas": {"type": "choice", "value": ["cli", "docs"]},
        "note": {"type": "text", "value": "ship it"},
    }
    assert inputs.read(recorded) == parsed


def test_a_recorded_input_that_isnt_a_typed_value_is_refused_naming_where() -> None:
    with pytest.raises(values.ValueRefused) as caught:
        inputs.read({"pr": "12"})
    assert caught.value.field == "inputs.pr"
