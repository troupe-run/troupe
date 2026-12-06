"""Shaped fields in the tool contract (spec: tools, "The tool contract is a published schema", "A
tool step is a run with no runner"; questions design D4)."""

import json
from typing import Any

import pytest

from protocol_schemas import ROOT, validator_for
from troupe.core import tools
from troupe_plugin_sdk import values

DECLARATION = "https://troupe.run/protocol/tool/declaration.schema.json"
RECORDED = f"{DECLARATION}#/$defs/recorded"
HEADLINE = "https://troupe.run/protocol/question.schema.json#/$defs/headline"


def _declaration(**field: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "name": "probe",
        "description": "A probe.",
        "pauses": False,
        "inputs": {"thing": {"description": "A thing.", "required": True, **field}},
        "outputs": {},
    }


def test_a_shaped_field_validates_and_reads_with_its_shape() -> None:
    data = _declaration(shape=HEADLINE)
    assert validator_for(DECLARATION).is_valid(data)
    read = tools.read_declaration(data, where="probe.json")
    assert read.inputs["thing"] == tools.Field("A thing.", True, shape=HEADLINE)


def test_a_field_both_typed_and_shaped_is_refused_by_the_schema() -> None:
    assert not validator_for(DECLARATION).is_valid(
        _declaration(value={"type": "text"}, shape=HEADLINE)
    )


def test_a_shape_troupe_doesnt_carry_is_refused_naming_the_field_and_the_shape() -> None:
    unknown = "https://example.com/thing.schema.json"
    with pytest.raises(ValueError, match=r"probe\.json: inputs/thing/shape: .*example\.com"):
        tools.read_declaration(_declaration(shape=unknown), where="probe.json")


def test_every_shape_the_contract_names_resolves_to_a_schema_troupe_carries() -> None:
    for shape in tools.shapes():
        assert validator_for(shape).schema is not None
        tools.shape_fits(shape, "x")  # resolves, whatever the answer


def test_the_shapes_the_registry_reads_are_the_declaration_schemas() -> None:
    schema = json.loads((ROOT / "protocol/schemas/tool/declaration.schema.json").read_text())
    assert tools.shapes() == tuple(schema["$defs"]["shape"]["enum"])


def test_a_shaped_value_is_recorded_with_its_shape_and_reads_back() -> None:
    shaped = tools.Shaped(HEADLINE, "Ship it?")
    assert validator_for(RECORDED).is_valid(shaped.to_data())
    assert tools.read_recorded(shaped.to_data(), field="inputs.headline") == shaped


def test_a_typed_value_still_reads_as_a_typed_value() -> None:
    data = {"type": "duration", "value": 600}
    assert validator_for(RECORDED).is_valid(data)
    assert tools.read_recorded(data, field="inputs.for") == values.DurationValue(600)


@pytest.mark.parametrize(
    "data",
    [
        {"shape": HEADLINE, "data": "two\nlines"},
        {"shape": "https://example.com/x.schema.json", "data": "x"},
        {"shape": HEADLINE},
    ],
)
def test_a_shaped_value_that_doesnt_fit_its_shape_is_refused(data: dict[str, Any]) -> None:
    assert not validator_for(RECORDED).is_valid(data)
    with pytest.raises(values.ValueRefused):
        tools.read_recorded(data, field="inputs.headline")


def test_waits_declaration_still_reads_as_a_typed_field() -> None:
    wait = tools.declaration("wait")
    assert wait.inputs["for"].value == (values.Duration(),)
    assert wait.inputs["for"].shape is None
