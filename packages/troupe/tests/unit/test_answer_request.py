"""The answer request: exactly one form of answer, always with a reason, and the schema and the
message agree on each (spec: client-protocol, "Question and answer are protocol calls"; questions
design D10, D14)."""

from typing import Any

import pytest

from client_schemas import check, is_valid
from troupe.core.client import messages as m
from troupe.core.runs.answer import given_of
from troupe_plugin_sdk import values
from troupe_plugin_sdk.messages import ProtocolError

RUN = "5e1c2a3b"


@pytest.mark.parametrize(
    ("form", "given"),
    [
        ({"value": "yes"}, "yes"),
        ({"value": "12.5"}, "12.5"),
        ({"choices": ["Linux", "macOS"]}, ["Linux", "macOS"]),
        ({"other": "wait for the release"}, values.Other("wait for the release")),
        ({"recommended": True}, None),
    ],
)
def test_each_form_of_answer_validates_round_trips_and_is_given_as_typed(
    form: dict[str, Any], given: values.Given | None
) -> None:
    data = {"run": RUN, **form, "reason": "looks fine", "rehearse": True, "override": True}
    check(data, "answer-request.schema.json")
    request = m.AnswerRequest.from_data(data)
    assert request.to_data() == data
    assert given_of(request) == given


@pytest.mark.parametrize(
    ("data", "said"),
    [
        ({"run": RUN, "value": "yes"}, "reason"),
        ({"run": RUN, "reason": "fine"}, "exactly one"),
        ({"run": RUN, "value": "yes", "other": "later", "reason": "fine"}, "exactly one"),
        ({"run": RUN, "choices": ["a"], "recommended": True, "reason": "fine"}, "exactly one"),
        ({"run": RUN, "recommended": False, "reason": "fine"}, "recommended"),
        ({"run": RUN, "choices": [], "reason": "fine"}, "item"),
        ({"run": RUN, "value": "yes", "reason": ""}, "reason"),
        ({"run": RUN, "value": "yes", "reason": "fine", "override": "yes"}, "override"),
    ],
)
def test_an_answer_request_the_schema_refuses_the_message_refuses_too(
    data: dict[str, Any], said: str
) -> None:
    assert not is_valid(data, "answer-request.schema.json")
    with pytest.raises(ProtocolError, match=said):
        m.AnswerRequest.from_data(data)
