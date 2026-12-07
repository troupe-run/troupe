"""Output declarations: the value schema's ``output``, and the SDK's reader for it (spec:
step-tools, "An actor may declare outputs"; agent-step-tools design D1)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sdk_values import declaration_validator, declarations, output_validator
from troupe_plugin_sdk.outputs import Output, outputs_data, read_output, read_outputs
from troupe_plugin_sdk.values import Declaration, DeclarationRefused, Number, Text

DOCUMENTS: list[tuple[object, bool]] = [
    ({"type": "text"}, True),
    ({"type": "text", "unit": "x"}, False),
    ({"type": "number", "precision": 0, "min": 1, "max": 9, "unit": "files"}, True),
    ({"type": "number", "required": True}, False),
    ({"type": "number", "description": "the PR"}, False),
    ({"type": "duration", "min": "1m"}, True),
    ({"type": "date", "min": "today"}, True),
    ({"type": "time", "zone": "UTC"}, True),
    ({"type": "datetime", "max": "today+7d"}, True),
    ({"type": "zone", "min": "UTC"}, False),
    ({"type": "yes-no", "consequences": {"yes": "ships"}}, True),
    ({"type": "choice", "options": [{"label": "a"}, {"label": "b"}], "several": True}, True),
    ({"type": "choice"}, False),
    ({"type": "boolean"}, False),
    ({}, False),
    ("number", False),
]
"""Declarations, each with whether value.schema.json accepted it before agent-step-tools split
its variants into open fields and closed declarations (read from the schema at f245e959)."""


@pytest.mark.parametrize(("document", "accepted"), DOCUMENTS)
def test_a_declaration_is_accepted_or_refused_exactly_as_before_the_variants_were_split(
    document: object, accepted: bool
) -> None:
    assert declaration_validator().is_valid(document) is accepted


@given(declarations, st.booleans(), st.none() | st.text(min_size=1, max_size=20))
def test_every_declaration_with_required_and_a_description_is_a_valid_output(
    declaration: Declaration, required: bool, description: str | None
) -> None:
    output = Output(declaration, required, description)
    output_validator().validate(output.to_data())
    assert read_output(output.to_data(), field="outputs.x") == output


@pytest.mark.parametrize(
    "document",
    [
        {"type": "number", "bogus": 1},
        {"type": "number", "required": "yes"},
        {"type": "number", "description": ""},
        {"type": "text", "precision": 0},
        {"required": False},
    ],
)
def test_an_output_with_a_field_neither_its_type_nor_an_output_takes_is_refused_by_both(
    document: dict[str, Any],
) -> None:
    assert not output_validator().is_valid(document)
    with pytest.raises(DeclarationRefused):
        read_output(document, field="outputs.x")


def test_an_output_is_required_unless_it_says_otherwise() -> None:
    outputs = read_outputs(
        {"pr": {"type": "number"}, "summary": {"type": "text", "required": False}},
        field="outputs",
    )
    assert outputs == {"pr": Output(Number()), "summary": Output(Text(), required=False)}
    assert outputs_data(outputs) == {
        "pr": {"type": "number", "required": True},
        "summary": {"type": "text", "required": False},
    }


def test_a_refused_output_names_the_output_and_the_field() -> None:
    with pytest.raises(DeclarationRefused) as caught:
        read_outputs({"pr": {"type": "integer"}}, field="actors.writer.outputs")
    assert caught.value.field == "actors.writer.outputs.pr.type"
    assert "number" in caught.value.valid


def test_an_outputs_name_follows_the_actor_name_rule() -> None:
    with pytest.raises(DeclarationRefused) as caught:
        read_outputs({"Open PR": {"type": "number"}}, field="outputs")
    assert caught.value.field == "outputs"
    assert caught.value.value == "Open PR"
