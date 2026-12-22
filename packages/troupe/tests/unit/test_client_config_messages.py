"""Config's client messages agree with their schemas: a resolved runtime's credential, and a
rename operation (spec: client-protocol; runtime-checks design D6; config-mv design D5). Split from
test_client_messages.py, to keep each file readable in one go."""

from typing import Any

import jsonschema
import pytest

from client_schemas import check, is_valid
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

# A credential's name or the variable that named it: exactly one (runtime-checks design D6)

RESOLVED_OPENAI: dict[str, Any] = {
    "name": "openai",
    "endpoint": {"value": "https://api.openai.com/v1", "source": "default"},
}
NAMED_BY = "TROUPE_RUNTIME_OPENAI_CREDENTIAL_ENV"


def _get_result(runtime: dict[str, Any]) -> dict[str, Any]:
    return {"conflicts": [], "heads": [], "notices": [], "runtimes": {"openai": runtime}}


@pytest.mark.parametrize(
    "env",
    [
        pytest.param({"value": "K", "namedBy": NAMED_BY, "source": "env"}, id="both"),
        pytest.param({"source": "env"}, id="neither"),
        pytest.param({"namedBy": NAMED_BY, "source": "theatre"}, id="namedBy from config"),
    ],
)
def test_a_credential_name_with_both_neither_or_a_namedby_not_from_env_is_refused(
    env: dict[str, Any],
) -> None:
    data = {**RESOLVED_OPENAI, "credential": {"env": env, "set": False}}
    with pytest.raises(jsonschema.ValidationError):
        check(_get_result(data), "config-get-result.schema.json")
    with pytest.raises(ProtocolError, match=r"credential\.env"):
        m.ResolvedRuntime.from_data(data)


@pytest.mark.parametrize(
    "env",
    [
        pytest.param({"value": "K", "source": "theatre"}, id="a name"),
        pytest.param({"namedBy": NAMED_BY, "source": "env"}, id="the variable that named it"),
    ],
)
def test_a_credential_name_or_the_variable_that_named_it_round_trips(
    env: dict[str, Any],
) -> None:
    data = {**RESOLVED_OPENAI, "credential": {"env": env, "set": True}}
    check(_get_result(data), "config-get-result.schema.json")
    assert m.ResolvedRuntime.from_data(data).to_data() == data


# Requirement: Config commands (config mv sends a rename operation; config-mv design D5)


def test_a_rename_operation_round_trips_with_its_old_name() -> None:
    data = {"operations": [{"path": ["actors", "qa"], "renamedFrom": ["actors", "tester"]}]}
    check(data, "config-set-request.schema.json")
    request = m.ConfigSetRequest.from_data(data)
    assert request.operations[0].renamed_from == ["actors", "tester"]
    assert request.to_data() == data


@pytest.mark.parametrize(
    "operation",
    [
        {"path": ["actors", "qa"], "renamedFrom": ["actors", "tester"], "unset": True},
        {"path": ["actors", "qa"], "renamedFrom": ["actors", "tester"], "value": "x"},
    ],
)
def test_a_rename_operation_with_a_value_or_an_unset_is_refused(operation: dict[str, Any]) -> None:
    data = {"operations": [operation]}
    assert not is_valid(data, "config-set-request.schema.json")
    with pytest.raises(ProtocolError, match="exactly one of value, unset and renamedFrom"):
        m.ConfigSetRequest.from_data(data)
