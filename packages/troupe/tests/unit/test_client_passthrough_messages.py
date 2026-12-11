"""A rehearsal's pass-through list as the client protocol carries it: names only, with setBy
exactly when a layer set it (env-passthrough design D4, D8a). Split from test_client_messages.py
for the size gate."""

from typing import Any

import pytest

from client_schemas import check
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

# A rehearsal's pass-through list: names only, set_by exactly when a layer set it (env-passthrough
# design D4)

PASSING: dict[str, Any] = {
    "names": ["VIRTUAL_ENV", "GITHUB_TOKEN"],
    "source": "theatre",
    "setBy": "theatre.env",
    "env": ["VIRTUAL_ENV"],
    "unset": ["GITHUB_TOKEN"],
    "runner": [],
    "unmasked": [],
}


@pytest.mark.parametrize(
    "passing",
    [
        pytest.param(PASSING, id="a layer's list"),
        pytest.param(
            {"names": [], "source": "default", "unset": [], "runner": [], "unmasked": []},
            id="the default",
        ),
    ],
)
def test_a_pass_through_list_round_trips(passing: dict[str, Any]) -> None:
    result = {"rehearsal": {"tool": {"name": "wait", "inputs": {}}, "passthrough": passing}}
    check(result, "perform-result.schema.json")
    assert m.RehearsedPassthrough.from_data(passing).to_data() == passing


@pytest.mark.parametrize(
    ("passing", "where"),
    [
        pytest.param(
            {**PASSING, "names": ["1BAD"]}, r"RehearsedPassthrough\.names", id="a bad name"
        ),
        pytest.param(
            {**PASSING, "unset": ["A-B"]}, r"RehearsedPassthrough\.unset", id="a bad unset name"
        ),
        pytest.param(
            {**PASSING, "names": [f"N{i}" for i in range(65)]},
            r"RehearsedPassthrough\.names",
            id="too many names",
        ),
        pytest.param({**PASSING, "source": "default"}, r"setBy", id="setBy on the default"),
        pytest.param(
            {k: v for k, v in PASSING.items() if k != "setBy"}, r"setBy", id="no setBy on a layer"
        ),
    ],
)
def test_a_malformed_pass_through_list_is_refused(passing: dict[str, Any], where: str) -> None:
    with pytest.raises(ProtocolError, match=where):
        m.RehearsedPassthrough.from_data(passing)
