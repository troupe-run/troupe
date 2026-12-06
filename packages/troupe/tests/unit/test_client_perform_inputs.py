"""Perform's request carries a flow's inputs as given, and a malformed one is refused naming
where, never parsed (spec: step-references' client-protocol delta, "Perform's request names an
actor and a direction"; step-references design D4). Each refused request is also one the schema
refuses, so the two can't disagree."""

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from client_schemas import check, is_valid
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

PERFORM = {"actor": "release", "direction": "go"}


def test_inputs_as_given_are_carried_unchanged() -> None:
    data = {**PERFORM, "inputs": {"pr": "12", "areas": ["cli", "docs"]}}
    assert m.PerformRequest.from_data(data).to_data() == data


NAMES = st.from_regex(r"\A[a-z][a-z0-9-]{0,10}\Z")
REQUESTS = st.fixed_dictionaries(
    {"actor": NAMES},
    optional={
        "direction": st.text(max_size=20),
        "rehearse": st.booleans(),
        "inputs": st.dictionaries(
            NAMES,
            st.text(max_size=10) | st.lists(st.text(max_size=10), min_size=1, max_size=3),
            max_size=3,
        ),
    },
)


@settings(max_examples=60, deadline=None)
@given(REQUESTS)
def test_requests_the_schema_accepts_parse_and_serialise_back_unchanged(
    data: dict[str, Any],
) -> None:
    """Any request the schema accepts, inputs included, parses and comes back unchanged."""
    check(data, "perform-request.schema.json")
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
