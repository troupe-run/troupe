"""Perform's request carries a flow's inputs as given, and a malformed one is refused naming
where, never parsed (spec: step-references' client-protocol delta, "Perform's request names an
actor and a direction"; step-references design D4). Each refused request is also one the schema
refuses, so the two can't disagree."""

import pytest

from client_schemas import is_valid
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

PERFORM = {"actor": "release", "direction": "go"}


def test_inputs_as_given_are_carried_unchanged() -> None:
    data = {**PERFORM, "inputs": {"pr": "12", "areas": ["cli", "docs"]}}
    assert m.PerformRequest.from_data(data).to_data() == data


@pytest.mark.parametrize(
    ("data", "named"),
    [
        ({**PERFORM, "inputs": {"pr": 12}}, "PerformRequest.inputs.pr"),
        ({**PERFORM, "inputs": {"pr": []}}, "PerformRequest.inputs.pr"),
        ({**PERFORM, "inputs": {"pr": [12]}}, "PerformRequest.inputs.pr"),
        ({**PERFORM, "inputs": {"Not A Name": "x"}}, "PerformRequest.inputs"),
        ({**PERFORM, "inputs": "pr=12"}, "PerformRequest.inputs"),
    ],
)
def test_malformed_inputs_are_refused_naming_where_and_the_schema_agrees(
    data: dict[str, object], named: str
) -> None:
    with pytest.raises(ProtocolError) as caught:
        m.PerformRequest.from_data(data)
    assert named in str(caught.value)
    assert not is_valid(data, "perform-request.schema.json")
