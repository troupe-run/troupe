"""A run's approvers name roles: the schema and the parser refuse the same ones (spec: gates;
questions-to-roles design D2). A list's items are decoded without its field's pattern, so
ApproversData checks each role itself."""

import pytest

from protocol_schemas import validator_for
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

APPROVERS_SCHEMA = "https://troupe.run/protocol/client/run.schema.json#/$defs/approvers"


@pytest.mark.parametrize("approvers", [["troupe", "qa"], ["director"], ["release-2"]])
def test_approvers_naming_roles_are_read_and_validate(approvers: list[str]) -> None:
    data = {"value": approvers, "source": "actor"}
    assert m.ApproversData.from_data(data).to_data() == data
    assert validator_for(APPROVERS_SCHEMA).is_valid(data)


@pytest.mark.parametrize("role", ["Reviewer", "", "2nd", "q_a", "a" * 65])
def test_an_approver_that_isnt_a_roles_name_is_refused_by_the_schema_and_the_parser(
    role: str,
) -> None:
    data = {"value": ["troupe", role], "source": "actor"}
    with pytest.raises(ProtocolError, match=r"ApproversData\.value\[1\]: .* doesn't match"):
        m.ApproversData.from_data(data)
    assert not validator_for(APPROVERS_SCHEMA).is_valid(data)
