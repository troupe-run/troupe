"""An actor's run's pause and resume as entries of its log, in the logs result and in a follow's
updates (runner-resume design D12; spec: client-protocol, "The logs result holds the run's
log"), and its summary's parts (D9)."""

from typing import Any

import pytest

from client_messages_shared import ENDED_SUMMARY as _ENDED_SUMMARY
from client_schemas import check, is_valid
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"
AT = "2026-12-08T10:00:00.000Z"
# The shared summary still names its step by number: by id, with its seq (flow-steps-map D5).
ENDED_SUMMARY: dict[str, Any] = {**_ENDED_SUMMARY, "step": "tester", "seq": 1}
PAUSED = {
    "kind": "run-paused",
    "runId": RUN,
    "at": AT,
    "cue": {"kind": "time", "until": "2026-12-08T21:15:00+11:00"},
    "call": {"callId": "c7", "tool": "wait"},
}
RESUMED = {
    "kind": "run-resumed",
    "runId": RUN,
    "by": {"kind": "human", "id": "ada@example.com", "source": "env"},
    "at": AT,
    "early": True,
    "reason": "the build is done",
}


@pytest.mark.parametrize("data", [PAUSED, RESUMED], ids=["pause", "resume"])
def test_a_logged_pause_and_resume_read_back_as_the_schemas_shape_them(
    data: dict[str, Any],
) -> None:
    check(data, "logs-update.schema.json")
    check(data, "logs-result.schema.json#/properties/log/items")
    update = m.parse_update(m.LogsUpdate, data)
    assert isinstance(update, m.LoggedPause | m.LoggedResume)
    assert update.to_data() == data


@pytest.mark.parametrize(
    ("data", "extra"),
    [(PAUSED, {"seq": 3}), (RESUMED, {"seq": 3}), (PAUSED, {"by": RESUMED["by"]})],
    ids=["a pause with a seq", "a resume with a seq", "a pause with a resume's field"],
)
def test_a_logged_pause_or_resume_with_a_field_it_doesn_t_have_is_refused(
    data: dict[str, Any], extra: dict[str, Any]
) -> None:
    given = {**data, **extra}
    assert not is_valid(given, "logs-update.schema.json")
    with pytest.raises(ProtocolError):
        m.parse_update(m.LogsUpdate, given)


# A run carried on after a pause names each part's transcript and stderr (runner-resume D9).

PART = {
    "transcript": "sha256:" + "c" * 64,
    "transcriptFormat": "native",
    "stderr": "sha256:" + "d" * 64,
}
PAUSE = {
    "cue": {"kind": "time", "until": "2026-12-08T21:15:00+11:00"},
    "pausedAt": "2026-10-13T00:00:00.500Z",
    "resumed": {"by": {"kind": "unknown"}, "at": "2026-10-13T00:00:00.700Z", "early": False},
    "call": {"callId": "c7", "tool": "wait"},
}


def test_a_summary_with_each_part_s_files_reads_back_as_the_schema_shapes_it() -> None:
    last = {key: ENDED_SUMMARY[key] for key in ("transcript", "transcriptFormat", "stderr")}
    data = {**ENDED_SUMMARY, "pause": PAUSE, "parts": [PART, last]}
    check(data, "run.schema.json#/$defs/summary")
    assert m.RunSummary.from_data(data).to_data() == data


def test_a_summary_with_parts_and_no_pause_is_refused_by_both() -> None:
    data = {**ENDED_SUMMARY, "parts": [PART]}
    assert not is_valid(data, "run.schema.json#/$defs/summary")
    with pytest.raises(ProtocolError, match="only a run that paused has parts"):
        m.RunSummary.from_data(data)
