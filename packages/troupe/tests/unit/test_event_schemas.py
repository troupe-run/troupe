"""The lineage and event-record schemas accept what they should and refuse what they shouldn't
(spec: lineage, event-store; event-store design D3, D8)."""

import copy
from typing import Any

import pytest

from event_schemas import (
    AT,
    ENFORCED,
    HASH,
    LINEAGE,
    OTHER_HASH,
    ULID,
    UNENFORCED_LOCAL,
    is_valid,
    lineage,
    without,
)
from protocol_schemas import PROTOCOL_BASE, validator_for

AGENT = {"kind": "agent", "id": "editor", "source": "troupe"}
"""An agent's identity, as the exit it chose names it."""

EVENT: dict[str, Any] = {
    "format": 2,
    "id": HASH,
    "stream": "6c1e2a3b-0000-4000-8000-000000000001",
    "stream_type": "uuid",
    "version": 1,
    "topic": "troupe.core.runs.aggregate:Run.Reported",
    "parents": [],
    "after": [HASH],
    "state": {
        "lineage": lineage(performance="6c1e2a3b-0000-4000-8000-000000000002"),
        "timestamp": {"_type_": "datetime_iso", "_data_": "2026-10-12T03:04:05.678000+00:00"},
        "seq": 0,
        "event": {
            "runId": "6c1e2a3b-0000-4000-8000-000000000001",
            "seq": 0,
            "type": "init",
            "runner": {"name": "scripted", "version": "0"},
            "effects": "checked",
            "tools": [],
        },
    },
    "batch": {"id": ULID, "index": 0, "size": 1},
}


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(LINEAGE, id="human from the vcs source"),
        pytest.param(
            lineage(actor={"kind": "agent", "id": "tester", "source": "troupe"}, via="runner"),
            id="agent",
        ),
        pytest.param(
            lineage(
                actor={"kind": "unknown"},
                via="file",
                vcs={
                    "adapter": "git",
                    "branch": "main",
                    "source": {"path": "actors/tester.yaml", "before": HASH, "after": OTHER_HASH},
                },
            ),
            id="unknown actor from a file edit",
        ),
        pytest.param(lineage(cause={"kind": "event", "id": HASH}), id="event cause"),
        pytest.param(lineage(reason="tidy up"), id="a reason"),
        pytest.param(
            lineage(vcs={"adapter": "files"}),
            id="no version control",
        ),
        pytest.param(
            lineage(
                approvals=[
                    {"step": "write", "visit": 1, "exit": "done", "actor": AGENT, "at": AT},
                    {"step": "review", "visit": 1, "exit": "approve", "actor": AGENT, "at": AT},
                    {
                        "actor": {"kind": "system", "id": "core@build-01"},
                        "role": "troupe",
                        "landing": {"outcome": "clean"},
                        "at": AT,
                    },
                ]
            ),
            id="the exits on a landing's path, then troupe's landing check",
        ),
        pytest.param(
            lineage(
                approvals=[
                    {
                        "step": "review",
                        "visit": 2,
                        "exit": "amend",
                        "actor": LINEAGE["actor"],
                        "role": "editor",
                        "holder": True,
                        "at": AT,
                    }
                ]
            ),
            id="an exit taken as a role",
        ),
        pytest.param(
            lineage(
                vcs={
                    "adapter": "git",
                    "branch": "main",
                    "source": {"path": "new.yaml", "after": HASH},
                }
            ),
            id="a file that didn't exist before",
        ),
        pytest.param(
            lineage(
                actor={"kind": "agent", "id": "tester", "source": "troupe"},
                via="runner",
                stage=UNENFORCED_LOCAL,
            ),
            id="a run on a stage that doesn't enforce effects, and what allowed it",
        ),
        pytest.param(lineage(stage=ENFORCED), id="a run on a stage that enforces effects"),
        pytest.param(
            lineage(
                actor={"kind": "system", "id": "core@build-01"},
                approvals=[
                    {
                        "actor": {"kind": "system", "id": "core@build-01"},
                        "role": "troupe",
                        "landing": {"outcome": "clean"},
                        "at": AT,
                    }
                ],
            ),
            id="troupe's landing check, clean, with no holder",
        ),
        pytest.param(
            lineage(
                approvals=[
                    {"step": "review", "visit": 1, "exit": "approve", "actor": AGENT, "at": AT},
                    {
                        "actor": {"kind": "system", "id": "core@build-01"},
                        "role": "troupe",
                        "landing": {"outcome": "conflict", "files": ["NOTES.md"]},
                        "at": AT,
                    },
                ],
            ),
            id="an exit's approval, then troupe's landing check after a conflict",
        ),
        pytest.param(LINEAGE, id="an event recorded outside a stage, with no reason"),
        pytest.param(lineage(vcs={"adapter": "git", "head": "a" * 40}), id="a detached HEAD"),
        pytest.param(
            lineage(vcs={"adapter": "git", "source": {"path": "gone.yaml", "before": HASH}}),
            id="a file that no longer exists",
        ),
    ],
)
def test_lineage_the_schema_accepts(value: dict[str, Any]) -> None:
    assert is_valid(value, "lineage.schema.json")


@pytest.mark.parametrize(
    "value",
    [
        *(
            pytest.param(
                lineage(
                    approvals=[
                        {
                            "actor": {"kind": "system", "id": "core@build-01"},
                            "role": "troupe",
                            "at": AT,
                        }
                        | entry
                    ]
                ),
                id=said,
            )
            for entry, said in (
                (
                    {"landing": {"outcome": "clean"}, "holder": True},
                    "troupe's landing with a holder",
                ),
                ({"landing": {"outcome": "conflict"}}, "a landing conflict without its files"),
                (
                    {"landing": {"outcome": "clean", "files": ["NOTES.md"]}},
                    "a clean landing naming files",
                ),
                (
                    {"landing": {"outcome": "clean"}, "role": "director"},
                    "a landing in another role",
                ),
                ({"role": "director"}, "an approval with no holder and no landing"),
            )
        ),
        pytest.param(lineage(actor=None), id="null actor"),
        pytest.param(without(LINEAGE, "actor"), id="missing actor"),
        pytest.param(lineage(actor={"kind": "unknown", "id": "ada"}), id="unknown with an id"),
        pytest.param(lineage(actor={"kind": "human", "id": "", "source": "env"}), id="empty id"),
        pytest.param(lineage(actor={"kind": "human", "id": "ada"}), id="human without a source"),
        pytest.param(
            lineage(actor={"kind": "system", "id": "core@build-01", "source": "troupe"}),
            id="a system actor with a source",
        ),
        pytest.param(lineage(actor={"kind": "system"}), id="a system actor without an id"),
        pytest.param(
            lineage(actor={"kind": "system", "id": "build-01"}), id="a system id with no component"
        ),
        pytest.param(lineage(colour="blue"), id="an extra field"),
        pytest.param(lineage(via="email"), id="a via outside the closed set"),
        pytest.param(lineage(at="2026-10-12T03:04:05+10:00"), id="a time not in UTC"),
        pytest.param(lineage(at=float("nan")), id="NaN time"),
        pytest.param(lineage(reason=None), id="null reason"),
        pytest.param(lineage(cause=None), id="null cause"),
        pytest.param(without(LINEAGE, "cause"), id="missing cause"),
        pytest.param(lineage(cause={"kind": "timer", "id": ULID}), id="unknown cause kind"),
        pytest.param(lineage(cause={"kind": "event", "id": ULID}), id="event cause not a hash"),
        pytest.param(lineage(cause={"kind": "command", "id": HASH}), id="command cause not a ULID"),
        pytest.param(lineage(change="not-a-ulid"), id="change not a ULID"),
        pytest.param(
            lineage(
                vcs={
                    "adapter": "git",
                    "branch": "main",
                    "source": {"path": "/home/ada/theatre/x.yaml", "after": HASH},
                }
            ),
            id="an absolute host path",
        ),
        pytest.param(
            lineage(
                vcs={
                    "adapter": "git",
                    "branch": "main",
                    "source": {"path": "actors\\tester.yaml", "after": HASH},
                }
            ),
            id="a backslash path",
        ),
        pytest.param(
            lineage(
                vcs={
                    "adapter": "git",
                    "branch": "main",
                    "source": {"path": "../outside.yaml", "after": HASH},
                }
            ),
            id="a path outside the theatre",
        ),
        pytest.param(
            lineage(
                vcs={
                    "adapter": "git",
                    "branch": "main",
                    "source": {"path": "x.yaml", "before": "md5:abc", "after": HASH},
                }
            ),
            id="a hash that isn't sha256",
        ),
        pytest.param(
            lineage(
                approvals=[
                    {"step": "review", "visit": 0, "exit": "approve", "actor": AGENT, "at": AT}
                ]
            ),
            id="an exit approval's visit of 0",
        ),
        pytest.param(
            lineage(
                approvals=[
                    {
                        "step": "review",
                        "visit": 1,
                        "exit": "approve",
                        "actor": AGENT,
                        "role": "editor",
                        "at": AT,
                    }
                ]
            ),
            id="an exit approval's role without holder",
        ),
        pytest.param(
            lineage(
                approvals=[
                    {
                        "step": "review",
                        "visit": 1,
                        "exit": "approve",
                        "actor": AGENT,
                        "holder": True,
                        "role": "editor",
                        "at": AT,
                        "reason": "why",
                    }
                ]
            ),
            id="an exit approval with an unknown field",
        ),
        pytest.param(lineage(stage=None), id="null stage"),
        pytest.param(lineage(stage={**ENFORCED, "allowedBy": None}), id="null allowedBy"),
        pytest.param(lineage(vcs={"adapter": "git", "branch": None}), id="null branch"),
        pytest.param(lineage(vcs={"adapter": "git", "head": None}), id="null head"),
        pytest.param(lineage(vcs={"adapter": "git", "source": None}), id="null source"),
        pytest.param(
            lineage(vcs={"adapter": "git", "source": {"path": "x.yaml", "before": None}}),
            id="null before",
        ),
        pytest.param(
            lineage(stage={**UNENFORCED_LOCAL, "allowedBy": None}),
            id="an unenforced stage that names nothing that allowed it",
        ),
        pytest.param(
            lineage(stage={**ENFORCED, "allowedBy": UNENFORCED_LOCAL["allowedBy"]}),
            id="an enforced stage that names an allowance",
        ),
        pytest.param(lineage(stage={**ENFORCED, "effects": "partly"}), id="unknown effects"),
        pytest.param(
            lineage(stage={**ENFORCED, "name": "Local Stage"}), id="a stage name with spaces"
        ),
        pytest.param(
            lineage(stage={**UNENFORCED_LOCAL, "allowedBy": {"setting": "x"}}),
            id="an allowance without its source",
        ),
    ],
)
def test_lineage_the_schema_refuses(value: dict[str, Any]) -> None:
    assert not is_valid(value, "lineage.schema.json")


def test_a_header_line_and_an_event_line_are_both_records() -> None:
    header = {
        "format": 2,
        "segment": {"session": ULID, "vcs": "git", "branch": "main", "protocol": "0.2.0"},
    }
    assert is_valid(header, "event-record.schema.json")
    assert is_valid(EVENT, "event-record.schema.json")


def test_a_header_line_without_a_protocol_version_is_not_a_record() -> None:
    header = {"format": 2, "segment": {"session": ULID, "vcs": "git", "branch": "main"}}
    assert not is_valid(header, "event-record.schema.json")


def test_an_event_troupe_recorded_must_carry_valid_lineage() -> None:
    assert is_valid(EVENT, "event-record.schema.json#/$defs/troupeEvent")
    bare = copy.deepcopy(EVENT)
    del bare["state"]["lineage"]
    assert not is_valid(bare, "event-record.schema.json#/$defs/troupeEvent")
    bad = copy.deepcopy(EVENT)
    bad["state"]["lineage"]["actor"] = None
    assert not is_valid(bad, "event-record.schema.json#/$defs/troupeEvent")


def test_a_recorded_served_model_is_a_run_reported_payload() -> None:
    served = copy.deepcopy(EVENT)
    served["state"]["seq"] = 1
    served["state"]["event"] = {
        "runId": EVENT["stream"],
        "seq": 1,
        "type": "served_model",
        "model": "gpt-6-luna-2026-03-05",
    }
    assert is_valid(served, "event-record.schema.json#/$defs/troupeEvent")


def test_a_recorded_context_event_is_a_run_reported_payload_with_lineage() -> None:
    record = copy.deepcopy(EVENT)
    record["state"]["seq"] = 1
    record["state"]["event"] = {
        "runId": "6c1e2a3b-0000-4000-8000-000000000001",
        "seq": 1,
        "type": "context",
        "kind": "compacted",
        "by": "engine",
        "message": "Claude Code compacted the conversation",
        "tokensBefore": 41000,
    }
    assert is_valid(record, "event-record.schema.json#/$defs/troupeEvent")
    record["state"]["event"]["kind"] = "pruned"
    assert not is_valid(record, "event-record.schema.json#/$defs/troupeEvent")
    record["state"]["event"]["kind"] = "compacted"
    assert not is_valid(without(record["state"], "lineage"), "events/run-reported.schema.json")


def test_a_library_event_without_lineage_is_still_a_record() -> None:
    raw = without(EVENT, "state") | {"topic": "tests:Thing.Created", "state_b64": "c3RhdGUx"}
    assert is_valid(raw, "event-record.schema.json")


# Requirement: Each event troupe defines has a payload schema


def test_an_inline_payload_under_a_topic_troupe_does_not_define_is_refused() -> None:
    assert not is_valid(EVENT | {"topic": "tests:Thing.Created"}, "event-record.schema.json")


def test_a_troupe_topic_held_as_opaque_bytes_is_refused() -> None:
    raw = without(EVENT, "state") | {"state_b64": "c3RhdGUx"}
    assert not is_valid(raw, "event-record.schema.json")


def test_a_payload_field_its_topic_does_not_define_is_refused() -> None:
    changed = copy.deepcopy(EVENT)
    changed["state"]["colour"] = "blue"
    assert not is_valid(changed, "event-record.schema.json")


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"format": 3}, id="an unknown format"),
        pytest.param({"format": 1}, id="format 1, before chains"),
        pytest.param({"after": [HASH, HASH]}, id="a repeated chain parent"),
        pytest.param({"version": float("nan")}, id="NaN version"),
        pytest.param({"version": float("inf")}, id="infinite version"),
        pytest.param({"state_b64": "c3RhdGUx"}, id="both state and state_b64"),
        pytest.param({"parents": [HASH, HASH]}, id="a repeated parent"),
        pytest.param({"stream_type": "int"}, id="an unknown stream type"),
        pytest.param({"batch": {"id": ULID, "index": 0, "size": 0}}, id="an empty batch"),
        pytest.param({"id": "sha1:" + "a" * 40}, id="an id that isn't sha256"),
        pytest.param({"colour": "blue"}, id="an extra field"),
    ],
)
def test_event_records_the_schema_refuses(change: dict[str, Any]) -> None:
    assert not is_valid(EVENT | change, "event-record.schema.json")


# Requirement: A run's start records its runtime and where each value came from

RESOLVED = validator_for(PROTOCOL_BASE + "events/run-started.schema.json#/properties/runtime")
RECORDED_RUNTIME: dict[str, Any] = {
    "name": "openai",
    "endpoint": {"value": "https://gateway.example/v1", "source": "theatre"},
    "model": {"value": "gpt-test", "source": "actor"},
    "credential": {"env": {"value": "OPENAI_API_KEY", "source": "default"}, "set": True},
}


def test_a_recorded_runtime_names_its_credential_by_variable() -> None:
    RESOLVED.validate(RECORDED_RUNTIME)
    RESOLVED.validate({k: v for k, v in RECORDED_RUNTIME.items() if k != "credential"})


@pytest.mark.parametrize(
    "runtime",
    [
        pytest.param(
            {**RECORDED_RUNTIME, "credential": {**RECORDED_RUNTIME["credential"], "value": "sk"}},
            id="the credential's value",
        ),
        pytest.param(
            {**RECORDED_RUNTIME, "endpoint": {"value": "https://x.example", "source": "config"}},
            id="a source that isn't one",
        ),
        pytest.param(
            {**RECORDED_RUNTIME, "endpoint": "https://x.example"}, id="a value with no source"
        ),
        pytest.param({**RECORDED_RUNTIME, "secret": "sk"}, id="an unknown field"),
    ],
)
def test_a_recorded_runtime_refuses_anything_else(runtime: dict[str, Any]) -> None:
    assert not RESOLVED.is_valid(runtime)


# Requirement: A run's start records its pass-through list (env-passthrough design D9)

PASSTHROUGH = validator_for(
    PROTOCOL_BASE + "events/run-started.schema.json#/properties/passthrough"
)
RECORDED_PASSTHROUGH: dict[str, Any] = {
    "names": ["VIRTUAL_ENV", "GITHUB_TOKEN"],
    "source": "actor",
    "set_by": "actors.coder.env",
    "env": ["AWS_PROFILE"],
    "unset": ["GITHUB_TOKEN"],
    "runner": [],
    "unmasked": [],
}


def test_a_recorded_pass_through_list_holds_names_and_their_source() -> None:
    PASSTHROUGH.validate(RECORDED_PASSTHROUGH)
    PASSTHROUGH.validate(
        {"names": [], "source": "default", "unset": [], "runner": [], "unmasked": []}
    )


@pytest.mark.parametrize(
    "passthrough",
    [
        pytest.param({**RECORDED_PASSTHROUGH, "names": ["GITHUB_TOKEN=ghp_secret"]}, id="a value"),
        pytest.param({**RECORDED_PASSTHROUGH, "source": "flag"}, id="a source that isn't one"),
        pytest.param({**RECORDED_PASSTHROUGH, "values": {"A": "x"}}, id="an unknown field"),
        pytest.param(
            {k: v for k, v in RECORDED_PASSTHROUGH.items() if k != "unset"}, id="no unset"
        ),
        pytest.param({**RECORDED_PASSTHROUGH, "names": ["A", "A"]}, id="a name twice"),
        pytest.param(
            {k: v for k, v in RECORDED_PASSTHROUGH.items() if k != "unmasked"}, id="no unmasked"
        ),
        pytest.param({**RECORDED_PASSTHROUGH, "unmasked": ["CI=1"]}, id="an unmasked value"),
        pytest.param({**RECORDED_PASSTHROUGH, "source": "default"}, id="set_by on the default"),
        pytest.param(
            {k: v for k, v in RECORDED_PASSTHROUGH.items() if k != "set_by"},
            id="a layer's list with no set_by",
        ),
    ],
)
def test_a_recorded_pass_through_list_refuses_anything_else(passthrough: dict[str, Any]) -> None:
    assert not PASSTHROUGH.is_valid(passthrough)


# A question's answer says whether its actor held the role, except troupe's own after the deadline
# (spec: questions, "The question and its answer are events with lineage"; role-holders design D5).

TROUPE = {"kind": "system", "id": "core@build-01"}
PERFORMANCE = "6c1e2a3b-0000-4000-8000-000000000002"


def _answered(actor: dict[str, Any], **holder: bool) -> dict[str, Any]:
    return {
        "lineage": lineage(actor=actor, performance=PERFORMANCE, reason="looks fine"),
        "timestamp": EVENT["state"]["timestamp"],
        "answer": {"type": "yes-no", "value": "yes"},
        "role": "director",
        "recommended": True,
        **holder,
    }


@pytest.mark.parametrize(
    ("payload", "valid"),
    [
        (_answered(LINEAGE["actor"], holder=True), True),
        (_answered(LINEAGE["actor"], holder=False), True),
        (_answered(LINEAGE["actor"]), False),
        (_answered(TROUPE), True),
        (_answered(TROUPE, holder=True), False),
    ],
    ids=[
        "a holder's",
        "an override",
        "a person's without holder",
        "troupe's after the deadline, without holder",
        "troupe's with holder",
    ],
)
def test_an_answer_says_whether_it_was_a_holders_except_troupes_own(
    payload: dict[str, Any], *, valid: bool
) -> None:
    assert is_valid(payload, "events/run-answered.schema.json") is valid


def _settled(**fields: object) -> dict[str, Any]:
    return {
        "lineage": lineage(performance=PERFORMANCE, reason="fixed by hand"),
        "timestamp": EVENT["state"]["timestamp"],
        **fields,
    }


@pytest.mark.parametrize("schema", ["accepted", "discarded"])
@pytest.mark.parametrize(
    ("fields", "valid"),
    [
        ({}, True),
        ({"role": "director", "holder": True}, True),
        ({"role": "director", "holder": False}, True),
        ({"role": "director"}, False),
        ({"holder": True}, False),
        ({"role": "director", "holder": "yes"}, False),
    ],
    ids=[
        "settling no conflict",
        "a holder settling a conflict",
        "anyone else settling a conflict",
        "a role without holder",
        "holder without a role",
        "a holder that isn't true or false",
    ],
)
def test_a_settle_names_a_conflicts_role_and_holder_together_or_not_at_all(
    schema: str, fields: dict[str, Any], *, valid: bool
) -> None:
    payload = _settled(**fields)
    if schema == "accepted":
        payload |= {"diff": "sha256:" + "0" * 64, "files": ["NOTES.md"]}
    assert is_valid(payload, f"events/run-changes-{schema}.schema.json") is valid


@pytest.mark.parametrize(
    ("fields", "valid"),
    [
        ({"files": ["NOTES.md"], "role": "director"}, True),
        ({"files": [], "role": "director"}, False),
        ({"role": "director"}, False),
        ({"files": ["NOTES.md"]}, False),
        ({"files": ["NOTES.md"], "role": "director", "approver": "troupe"}, False),
    ],
    ids=["files and the role", "no files", "without files", "without a role", "a gate's approver"],
)
def test_a_landing_conflict_names_its_files_and_role(
    fields: dict[str, Any], *, valid: bool
) -> None:
    assert is_valid(_settled(**fields), "events/run-landing-conflicted.schema.json") is valid


# Requirement: A performance's start records where each exit routes (spec: performances)

STARTED_STEP = "events/performance-started.schema.json#/$defs/step"


@pytest.mark.parametrize(
    "step",
    [
        pytest.param(
            {
                "performer": "editor",
                "exits": {
                    "approve": {"lands": True},
                    "amend": {"step": "rewrite"},
                    "reject": {"end": "discard"},
                    "hold": {"end": "stop"},
                    "failed": {"step": "rewrite"},
                    "timeout": {"ends": "timed-out"},
                },
                "visits": {"limit": 3, "source": "step"},
            },
            id="named exits to a step, the landing and each end",
        ),
        pytest.param(
            {
                "tool": "wait",
                "next": "go",
                "exits": {
                    "done": {"step": "go"},
                    "failed": {"ends": "failed"},
                    "timeout": {"ends": "failed"},
                },
                "visits": {"limit": 10, "source": "default"},
            },
            id="a step with next beside its exits, as a troupe before named exits recorded it",
        ),
    ],
)
def test_a_performances_start_records_any_exit_with_its_route(step: dict[str, Any]) -> None:
    assert is_valid(step, STARTED_STEP)


@pytest.mark.parametrize(
    "exits",
    [
        pytest.param({"approve": {"lands": True}, "failed": {"ends": "failed"}}, id="no timeout"),
        pytest.param(
            {
                "done": {"end": "land"},
                "failed": {"ends": "failed"},
                "timeout": {"ends": "timed-out"},
            },
            id="land as an end, which is a landing",
        ),
        pytest.param(
            {
                "done": {"ends": "rejected"},
                "failed": {"ends": "failed"},
                "timeout": {"ends": "timed-out"},
            },
            id="an end outcome no exit takes",
        ),
        pytest.param(
            {
                "Done": {"lands": True},
                "failed": {"ends": "failed"},
                "timeout": {"ends": "timed-out"},
            },
            id="an exit name that doesn't fit",
        ),
    ],
)
def test_a_performances_start_refuses_a_malformed_exit(exits: dict[str, Any]) -> None:
    visits = {"limit": 10, "source": "default"}
    assert not is_valid({"performer": "editor", "exits": exits, "visits": visits}, STARTED_STEP)


@pytest.mark.parametrize("outcome", ["timed-out", "stopped"])
def test_a_performances_end_takes_the_new_outcomes(outcome: str) -> None:
    assert is_valid(outcome, "events/performance-ended.schema.json#/properties/outcome")


# Requirement: Every step has a visit limit (spec: step-visits; step-loops design D7)

EXITS = {"done": {"lands": True}, "failed": {"ends": "failed"}, "timeout": {"ends": "timed-out"}}


@pytest.mark.parametrize(
    ("visits", "valid"),
    [
        ({"limit": 1, "source": "step"}, True),
        ({"limit": 5, "source": "env"}, True),
        ({"limit": 10, "source": "default"}, True),
        ({"limit": 0, "source": "step"}, False),
        ({"limit": 3, "source": "policy"}, False),
        ({"limit": 3}, False),
        (None, False),
    ],
    ids=["step", "env", "default", "zero", "unknown-source", "no-source", "absent"],
)
def test_a_performances_start_records_each_steps_visit_limit_and_its_source(
    visits: dict[str, Any] | None, *, valid: bool
) -> None:
    step: dict[str, Any] = {"performer": "writer", "exits": EXITS}
    if visits is not None:
        step["visits"] = visits
    assert is_valid(step, STARTED_STEP) is valid


EXITED = "events/run-exited.schema.json"


def _exit_record(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "lineage": lineage(performance="6c1e2a3b-0000-4000-8000-000000000002"),
        "timestamp": {"_type_": "datetime_iso", "_data_": "2026-12-23T03:04:05.678000+00:00"},
        **payload,
    }


def test_a_visit_limit_stop_is_failed_with_its_reason_and_what_stopped_it() -> None:
    """spec: step-visits, "Ten amends"."""
    stop = {"step": "write", "visit": 11, "limit": 10, "chose": "amend"}
    schema = f"{EXITED}#/properties/visitLimit"
    assert is_valid(stop, schema)
    assert not is_valid({**stop, "visit": 1}, schema)
    assert not is_valid({k: v for k, v in stop.items() if k != "chose"}, schema)


@pytest.mark.parametrize(
    ("payload", "valid"),
    [
        ({"exit": "failed", "reason": "visit-limit", "visitLimit": "STOP"}, True),
        ({"exit": "failed", "reason": "visit-limit"}, False),
        ({"exit": "amend", "reason": "visit-limit", "visitLimit": "STOP"}, False),
        ({"exit": "failed", "reason": "boom", "visitLimit": "STOP"}, False),
        ({"exit": "failed", "visitLimit": "STOP"}, False),
        ({"exit": "amend", "reason": "it repeats"}, True),
    ],
    ids=[
        "stop",
        "reason-without-stop",
        "stop-not-failed",
        "stop-other-reason",
        "stop-no-reason",
        "chosen",
    ],
)
def test_a_stop_is_present_exactly_when_the_reason_is_visit_limit(
    payload: dict[str, Any], *, valid: bool
) -> None:
    stop = {"step": "write", "visit": 11, "limit": 10, "chose": "amend"}
    filled = {k: (stop if v == "STOP" else v) for k, v in payload.items()}
    assert is_valid(_exit_record(filled), EXITED) is valid


def test_an_exit_is_any_name() -> None:
    exit_ = "events/run-exited.schema.json#/$defs/exit"
    assert is_valid("amend", exit_)
    assert not is_valid("Amend", exit_)


ROUTES = {"done": {"lands": True}, "failed": {"ends": "failed"}, "timeout": {"ends": "timed-out"}}
"""A step's exits as the performance's start records them, for the role-step tests."""
VISITS = {"limit": 10, "source": "default"}
"""A step's visit limit as the start records it, which every step has (step-loops design D1)."""


def test_a_performances_start_records_a_role_steps_agent() -> None:
    step = {
        "performer": "editor",
        "role": "editor",
        "actor": "claude-editor",
        "exits": ROUTES,
        "visits": VISITS,
    }
    assert is_valid(step, STARTED_STEP)


def test_a_performances_start_records_a_person_step_as_its_role_with_no_agent() -> None:
    step = {"performer": "editor", "role": "editor", "exits": ROUTES, "visits": VISITS}
    assert is_valid(step, STARTED_STEP)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"performer": "editor", "actor": "claude-editor"}, id="an agent with no role"),
        pytest.param(
            {"tool": "wait", "role": "editor", "actor": "claude-editor"}, id="a tool step's role"
        ),
    ],
)
def test_a_performances_start_refuses_an_agent_without_its_role(fields: dict[str, Any]) -> None:
    assert not is_valid({**fields, "exits": ROUTES, "visits": VISITS}, STARTED_STEP)


def _exited(actor: dict[str, Any], **fields: object) -> dict[str, Any]:
    return {
        "lineage": lineage(actor=actor, performance=PERFORMANCE),
        "timestamp": EVENT["state"]["timestamp"],
        **fields,
    }


@pytest.mark.parametrize(
    "exited",
    [
        pytest.param(
            _exited(AGENT, exit="approve", reason="reads well", role="editor", holder=True),
            id="its agent chose it",
        ),
        pytest.param(
            _exited(TROUPE, exit="timeout", role="editor", holder=True), id="troupe took timeout"
        ),
        pytest.param(_exited(AGENT, exit="done"), id="an actor step's, with no role"),
    ],
)
def test_a_runs_exit_records_its_role_and_holder(exited: dict[str, Any]) -> None:
    assert is_valid(exited, "events/run-exited.schema.json")


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"role": "editor"}, id="a role with no holder"),
        pytest.param({"holder": True}, id="a holder with no role"),
    ],
)
def test_a_runs_exit_refuses_a_role_without_its_holder(fields: dict[str, Any]) -> None:
    assert not is_valid(_exited(AGENT, exit="approve", **fields), "events/run-exited.schema.json")


# A person's step (person-steps design D9, D10)

PERSON_RUN = "6c1e2a3b-0000-4000-8000-000000000007"
PERSON_START: dict[str, Any] = {
    "lineage": lineage(performance=PERFORMANCE),
    "timestamp": {"_type_": "datetime_iso", "_data_": "2026-12-24T10:00:00+00:00"},
    "originator_topic": "troupe.core.runs.aggregate:Run",
    "run_id": PERSON_RUN,
    "config": [HASH],
    "step": "review",
    "seq": 2,
    "person": {"role": "editor"},
    "direction": OTHER_HASH,
    "workspace": {
        "kind": "worktree",
        "path": f".troupe/local/worktrees/{PERSON_RUN}",
        "base": "a" * 40,
        "dirty": False,
        "branch": f"troupe/{PERFORMANCE}/review-1",
    },
}
RUN_STARTED = "events/run-started.schema.json"


def test_a_person_steps_start_validates() -> None:
    assert is_valid(PERSON_START, RUN_STARTED)


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param({"actor": "claude-editor"}, id="an actor"),
        pytest.param({"effect_check": "none"}, id="an effect check"),
        pytest.param({"tool": {"name": "wait", "inputs": {}}}, id="a tool"),
    ],
)
def test_a_person_steps_start_refuses_what_only_an_actors_or_tools_run_has(
    extra: dict[str, Any],
) -> None:
    assert not is_valid({**PERSON_START, **extra}, RUN_STARTED)


def test_a_person_steps_start_needs_its_branch() -> None:
    workspace = without(PERSON_START["workspace"], "branch")
    assert not is_valid({**PERSON_START, "workspace": workspace}, RUN_STARTED)


@pytest.mark.parametrize(
    "branch",
    [
        pytest.param(f"troupe/{PERFORMANCE}/review-0", id="visit 0"),
        pytest.param("troupe/6c1e2a3b/review-1", id="a short performance id"),
        pytest.param(f"main/{PERFORMANCE}/review-1", id="not under troupe/"),
    ],
)
def test_a_person_steps_branch_has_its_one_form(branch: str) -> None:
    workspace = {**PERSON_START["workspace"], "branch": branch}
    assert not is_valid({**PERSON_START, "workspace": workspace}, RUN_STARTED)


STEP_CUE = "events/run-paused.schema.json#/$defs/stepCue"


def test_a_step_cue_names_its_role_and_exits_and_may_have_a_deadline() -> None:
    cue = {"kind": "step", "role": "editor", "exits": ["approve", "reject"]}
    assert is_valid(cue, STEP_CUE)
    assert is_valid(cue | {"until": "2026-12-25T10:00:00+00:00"}, STEP_CUE)


def test_a_step_cue_with_no_role_or_no_exits_is_refused() -> None:
    assert not is_valid({"kind": "step", "exits": ["done"]}, STEP_CUE)
    assert not is_valid({"kind": "step", "role": "editor"}, STEP_CUE)
    assert not is_valid({"kind": "step", "role": "editor", "exits": []}, STEP_CUE)
