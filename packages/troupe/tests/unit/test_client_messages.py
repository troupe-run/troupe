"""The client protocol's types agree with its schemas, and read requests strictly (spec:
client-protocol; perform-status-logs design D2).

Like the runner contract's types (test_runner_protocol_types.py), messages are generated from
hand-written strategies of the schemas' shapes. Each generated message is first checked against its
schema, so the property covers exactly what the schema accepts that the strategies reach.
"""

import copy
import re
from datetime import UTC, datetime
from typing import Any, get_args

import jsonschema
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from client_messages_shared import ENDED_SUMMARY
from client_schemas import check, is_valid
from troupe.core.client import messages as m
from troupe.core.events.lineage import timestamp
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, ProtocolError
from troupe_plugin_sdk.runner import FAILURE_REASONS

RUN_IDS = st.uuids().map(str)
NAMES = st.from_regex(r"\A[a-z][a-z0-9-]{0,10}\Z")
TEXT = st.text(min_size=1, max_size=20)
TIMES = st.datetimes(
    min_value=datetime(1, 1, 2), max_value=datetime(9999, 12, 30), timezones=st.just(UTC)
).map(timestamp)
HASHES = st.binary(min_size=32, max_size=32).map(lambda b: "sha256:" + b.hex())
PATHS = st.lists(st.from_regex(r"\A[a-z][a-z0-9_.-]{0,8}\Z"), min_size=1, max_size=3).map("/".join)
EFFECT_CHECKS = st.just({"kind": "none"}) | st.fixed_dictionaries(
    {"kind": st.just("files"), "paths": st.lists(PATHS, min_size=1, max_size=3, unique=True)}
)
ERRORS = st.fixed_dictionaries(
    {
        "code": st.just("run.error-result"),
        "problem": TEXT,
        "fix": TEXT,
        "details": st.fixed_dictionaries(
            {"reason": st.sampled_from(FAILURE_REASONS), "message": TEXT}
        ),
    }
) | st.fixed_dictionaries(
    {
        "code": st.just("runner.crashed"),
        "problem": TEXT,
        "fix": TEXT,
        "details": st.just({"ending": "never-started"})
        | st.fixed_dictionaries(
            {"exitCode": st.integers(-9, 255), "ending": st.sampled_from(["exited", "killed"])}
        ),
    }
)
NOTICES = st.fixed_dictionaries(
    {
        "code": st.just("run.silent"),
        "problem": TEXT,
        "fix": TEXT,
        "details": st.fixed_dictionaries({"seconds": st.integers(0, 600)}),
    }
) | st.fixed_dictionaries(
    {
        "code": st.just("run.retrying"),
        "problem": TEXT,
        "fix": TEXT,
        "details": st.fixed_dictionaries(
            {
                "attempt": st.integers(1, 9),
                "delayMs": st.integers(0, 10**5),
                "reason": st.sampled_from(
                    ["authentication", "rate-limit", "network", "server", "other"]
                ),
            },
            optional={"maxAttempts": st.integers(1, 9)},
        ),
    }
)
ACTORS = st.just({"kind": "unknown"}) | st.fixed_dictionaries(
    {"kind": st.sampled_from(["human", "agent"]), "id": TEXT, "source": NAMES}
)
STAGES = st.just({"name": "docker", "effects": "enforced"}) | st.just(
    {
        "name": "local",
        "effects": "unenforced",
        "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
    }
)
COMMITS = st.text("0123456789abcdef", min_size=40, max_size=40)
WORKSPACES = st.just({"kind": "theatre"}) | st.fixed_dictionaries(
    {
        "kind": st.just("worktree"),
        "path": st.just(".troupe/local/worktrees/0f8fad5b-d9cb-469f-a165-70867728950e"),
        "base": COMMITS,
        "dirty": st.booleans(),
    },
    optional={
        "prefix": st.sampled_from(["apps/", "apps/web/"]),
        # A flow's later step was built on the step before (actor-sequences design D3).
        "builtOn": RUN_IDS,
        # Absent until the worktree is made (account-for-every-worktree design D4).
        "clones": st.lists(
            st.sampled_from(["clonefile", "ficlone", "copyfile2", "copy", "symlink"]),
            unique=True,
        ),
    },
)
SHARED_LISTS = st.lists(
    st.fixed_dictionaries(
        {"name": TEXT, "change": st.sampled_from(["added", "changed", "removed"])}
    ),
    min_size=1,
    max_size=3,
)
SHARED = st.fixed_dictionaries(
    {}, optional={"refs": SHARED_LISTS, "config": SHARED_LISTS, "hooks": SHARED_LISTS}
).filter(bool)


@st.composite
def run_changes(draw: st.DrawFn) -> dict[str, Any]:
    """A worktree run's changes, in each state, with what that state has."""
    state = draw(
        st.sampled_from(
            [
                "waiting",
                "pending",
                "approved",
                "accepted",
                "discarded",
                "rejected",
                "none",
                "uncaptured",
                "forked",
            ]
        )
    )
    data: dict[str, Any] = {"state": state}
    counts = {"added": 0, "modified": 0, "deleted": 0, "leftOut": draw(st.integers(0, 9))}
    if state == "uncaptured":
        if draw(st.booleans()):
            data["error"] = draw(ERRORS)
    elif state == "none":
        data.update(counts)
    else:
        # A flow's later step records the diff so far beside its own diff, or alone when it
        # changed nothing itself (actor-sequences design D4).
        work = draw(st.sampled_from(["diff", "sofar", "both"]))
        data.update(counts, added=draw(st.integers(1, 9)))
        if work in ("diff", "both"):
            data["diff"] = draw(HASHES)
        if work in ("sofar", "both"):
            data["sofar"] = draw(HASHES)
    if draw(st.booleans()):
        data["shared"] = draw(SHARED)
    if state in ("approved", "accepted", "discarded", "rejected"):
        data["settledAt"] = draw(TIMES)
    elif state == "forked":  # every end, none picked (#572)
        end = {"state": "accepted", "at": draw(TIMES), "file": "e.jsonl"}
        data["ends"] = [end, {**end, "state": "rejected", "branch": "b"}]
    else:
        data["worktree"] = ".troupe/local/worktrees/0f8fad5b-d9cb-469f-a165-70867728950e"
    if state == "waiting":
        data["cue"] = {"role": "director", "raisedAt": draw(TIMES)}
    return data


BRANCH_PHASES = (
    "in-step",
    "waiting",
    "gone-on",
    "pending-last",
    "ended-unsettled",
    "nothing-kept",
    "settled",
)


@st.composite
def performance_summaries(draw: st.DrawFn) -> dict[str, Any]:
    """A performance as status summarises it, in each state, with an outcome once ended."""
    steps = draw(st.integers(1, 4))
    state = draw(
        st.sampled_from(
            ["running", "waiting", "ended", "interrupted", "unfinished-elsewhere", "split"]
        )
    )
    data: dict[str, Any] = {
        "performanceId": draw(RUN_IDS),
        "performed": {"kind": "flow" if steps > 1 else "actor", "name": draw(NAMES)},
        "steps": steps,
        "state": state,
        "step": draw(st.integers(1, steps)),
        "runs": draw(st.lists(RUN_IDS, min_size=1, max_size=steps)),
    }
    if state == "split":
        # Its history isn't one line (owner, 2026-11-30): what its branches left open, and an
        # outcome when it has ended, split when more than once.
        opened = st.fixed_dictionaries(
            {
                "run": RUN_IDS,
                "step": st.integers(1, steps),
                "state": st.sampled_from(
                    [
                        "waiting",
                        "pending",
                        "none",
                        "uncaptured",
                        "running",
                        "interrupted",
                        "unfinished-elsewhere",
                    ]
                ),
            }
        )
        data["open"] = draw(st.lists(opened, max_size=3))
        line = st.fixed_dictionaries(
            {
                "phase": st.sampled_from(BRANCH_PHASES),
                "step": st.integers(1, steps),
            },
            optional={"outcome": st.sampled_from(["completed", "failed", "rejected", "cancelled"])},
        )
        if draw(st.booleans()):
            # Each branch as it alone reads (#553 review r8).
            data["lines"] = draw(st.lists(line, min_size=2, max_size=3))
        outcome = draw(st.sampled_from([None, "completed", "failed", "rejected", "split"]))
        if outcome is not None:
            data["outcome"] = outcome
    if state == "ended":
        data["outcome"] = draw(st.sampled_from(["completed", "failed", "rejected", "cancelled"]))
    if data.get("outcome") is not None:
        if data["outcome"] == "split":
            end = st.fixed_dictionaries(
                {
                    "outcome": st.sampled_from(["completed", "failed", "rejected", "cancelled"]),
                    "at": TIMES,
                    "file": st.just(".troupe/events/x.jsonl"),
                },
                optional={"branch": NAMES},
            )
            data["ends"] = draw(st.lists(end, min_size=2, max_size=3))
        if draw(st.booleans()):
            data["settle"] = draw(st.sampled_from([["accept", "discard"], ["discard"], ["accept"]]))
    return data


PERFORMANCE_SUMMARIES = performance_summaries()
ROLES = st.sampled_from(["troupe", "director"])
APPROVERS = st.fixed_dictionaries(
    {
        "value": st.sampled_from([["troupe", "director"], ["director"]]),
        "source": st.sampled_from(["step", "actor", "default"]),
    }
)
ANSWERERS = st.sampled_from(
    [
        {"kind": "system", "id": "core@build-01"},
        {"kind": "human", "id": "ada@example.com", "source": "vcs"},
    ]
)


@st.composite
def gate_steps(draw: st.DrawFn) -> list[dict[str, Any]]:
    """A run's gate steps, in an order a gate records them."""
    steps: list[dict[str, Any]] = []
    if draw(st.booleans()):
        steps.append(
            {
                "step": "passed",
                "approver": "troupe",
                "to": "director",
                "files": ["src/a.txt"],
                "at": draw(TIMES),
            }
        )
    cued: bool = draw(st.booleans())
    if steps or cued:
        steps.append({"step": "cue", "role": "director", "at": draw(TIMES)})
    answered: bool = draw(st.booleans())
    if answered:
        answer: dict[str, Any] = {
            "step": draw(st.sampled_from(["approved", "rejected"])),
            "role": draw(ROLES),
            "actor": draw(ANSWERERS),
            "at": draw(TIMES),
        }
        if draw(st.booleans()):
            answer["reason"] = "fine"
        steps.append(answer)
    return steps


RUN_CHANGES = run_changes()
OUTSIDE_CHANGES = st.fixed_dictionaries(
    {
        "path": PATHS,
        "change": st.sampled_from(["added", "modified", "removed"]),
        "needs": st.sampled_from(["write", "delete", "move"]),
    }
) | st.fixed_dictionaries(
    {"path": PATHS, "change": st.just("moved"), "needs": st.just("move"), "to": PATHS}
)
AUDITS = st.fixed_dictionaries(
    {"outside": st.lists(OUTSIDE_CHANGES, max_size=3)}
) | st.fixed_dictionaries({"error": ERRORS})
OUTCOMES = st.sampled_from(
    ["succeeded", "failed", "cancelled", "timed-out", "crashed", "could-not-start"]
)

RECORDINGS = st.fixed_dictionaries({"failedAt": st.integers(0, 99), "error": ERRORS}) | (
    st.fixed_dictionaries(
        {"notice": st.sampled_from(["run.silent", "run.retrying"]), "error": ERRORS}
    )
)

FROM_THE_END = st.fixed_dictionaries(
    {},
    optional={"error": ERRORS, "transcript": HASHES, "stderr": HASHES, "recording": RECORDINGS},
)
"""The fields troupe takes from a run's end, so only an ended summary carries them."""


@st.composite
def summaries(draw: st.DrawFn) -> dict[str, Any]:
    """A run summary: an ended run has an outcome and an end time, and only an ended one does;
    every other optional field may be absent (omit-nulls design D3)."""
    summary = draw(
        st.fixed_dictionaries(
            {
                "runId": RUN_IDS,
                "performanceId": RUN_IDS,
                "step": st.integers(min_value=1, max_value=10),
                "actor": NAMES,
                "startedBy": ACTORS,
                "runner": st.fixed_dictionaries(
                    {"requested": NAMES},
                    optional={"reported": st.fixed_dictionaries({"name": TEXT, "version": TEXT})},
                ),
                "stage": STAGES,
                "effectCheck": EFFECT_CHECKS,
                "workspace": WORKSPACES,
                "state": st.sampled_from(
                    ["running", "ended", "interrupted", "unfinished-elsewhere"]
                ),
                "events": st.integers(0, 10**6),
                "startedAt": TIMES,
            },
            optional={
                "notices": st.lists(
                    st.fixed_dictionaries({"at": TIMES, "notice": NOTICES}), min_size=1, max_size=2
                ),
            },
        )
    )
    if summary["state"] == "ended":
        summary["outcome"] = draw(OUTCOMES)
        summary["endedAt"] = draw(TIMES)
        # Only an ended run has what troupe takes from its end (client-protocol, #313).
        summary.update(draw(FROM_THE_END))
        if "transcript" in summary:
            summary["audit"] = draw(AUDITS)
            summary["transcriptFormat"] = draw(st.sampled_from(["native", "kinds"]))
    if summary["workspace"] != {"kind": "theatre"}:
        summary["changes"] = draw(RUN_CHANGES)
        summary["approvers"] = draw(APPROVERS)
        if steps := draw(gate_steps()):
            summary["gate"] = steps
    return summary


SUMMARIES = summaries()


@st.composite
def logged_events(draw: st.DrawFn) -> dict[str, Any]:
    run_id, seq = draw(RUN_IDS), draw(st.integers(0, 10**6))
    event: dict[str, Any] = draw(
        st.sampled_from(
            [
                {"type": "turn", "role": "assistant", "text": "hi"},
                {"type": "log", "level": "info", "message": "m"},
                {"type": "served_model", "model": "m-2026"},
                {
                    "type": "context",
                    "kind": "compacted",
                    "by": "engine",
                    "message": "m",
                    "tokensBefore": 41000,
                },
                {"type": "result", "status": "ok", "message": "done"},
                {"type": "result", "status": "error", "reason": "budget", "message": "spent"},
                {
                    "type": "oversized",
                    "originalType": "turn",
                    "bytes": 70000,
                    "ref": "sha256:" + "a" * 64,
                },
            ]
        )
    )
    return {
        "kind": "event",
        "runId": run_id,
        "seq": seq,
        "at": draw(TIMES),
        "event": {"runId": run_id, "seq": seq, **event},
    }


NOTICE_UPDATES = st.fixed_dictionaries({"kind": st.just("notice"), "notice": NOTICES})
LOGGED_NOTICES = st.fixed_dictionaries(
    {"kind": st.just("run-notice"), "runId": RUN_IDS, "at": TIMES, "notice": NOTICES}
)
CASES: list[tuple[object, str, st.SearchStrategy[Any]]] = [
    (
        m.PerformRequest,
        "perform-request.schema.json",
        st.fixed_dictionaries(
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
        ),
    ),
    (
        m.PerformUpdate,
        "perform-update.schema.json",
        st.fixed_dictionaries(
            {
                "kind": st.just("started"),
                "runId": RUN_IDS,
                "performanceId": RUN_IDS,
                "step": st.integers(min_value=1, max_value=10),
                "steps": st.integers(min_value=1, max_value=10),
                "actor": NAMES,
            },
            optional={"worktree": st.just(".troupe/local/worktrees/0f8fad5b")},
        )
        | st.fixed_dictionaries(
            {
                "kind": st.just("performance-started"),
                "performanceId": RUN_IDS,
                "performed": st.fixed_dictionaries(
                    {"kind": st.sampled_from(["actor", "flow"]), "name": NAMES}
                ),
                "steps": st.integers(min_value=1, max_value=10),
            }
        )
        | logged_events()
        | NOTICE_UPDATES,
    ),
    (
        m.PerformResult,
        "perform-result.schema.json",
        st.fixed_dictionaries({"run": SUMMARIES}, optional={"performance": PERFORMANCE_SUMMARIES}),
    ),
    (
        m.StatusRequest,
        "status-request.schema.json",
        st.just({})
        | st.fixed_dictionaries({"limit": st.integers(1, 10000)})
        | st.fixed_dictionaries({"run": RUN_IDS}),
    ),
    (
        m.StatusResult,
        "status-result.schema.json",
        st.fixed_dictionaries(
            {
                "runs": st.lists(SUMMARIES, max_size=2),
                "cues": st.lists(
                    st.fixed_dictionaries(
                        {
                            "run": RUN_IDS,
                            "actor": st.just("writer"),
                            "role": st.just("director"),
                            "raisedAt": TIMES,
                        }
                    ),
                    max_size=2,
                ),
                "notices": st.lists(NOTICES, max_size=2),
                "performances": st.lists(PERFORMANCE_SUMMARIES, max_size=2),
            }
        ),
    ),
    (
        m.LogsRequest,
        "logs-request.schema.json",
        st.fixed_dictionaries({"run": RUN_IDS}, optional={"follow": st.booleans()}),
    ),
    (
        m.LogsUpdate,
        "logs-update.schema.json",
        logged_events()
        | LOGGED_NOTICES
        | NOTICE_UPDATES
        # Following a flow's performance: each step's start (actor-sequences design D10).
        | st.fixed_dictionaries(
            {
                "kind": st.just("started"),
                "runId": RUN_IDS,
                "performanceId": RUN_IDS,
                "step": st.integers(min_value=1, max_value=10),
                "steps": st.integers(min_value=1, max_value=10),
                "actor": NAMES,
            }
        ),
    ),
    (
        m.LogsResult,
        "logs-result.schema.json",
        st.fixed_dictionaries(
            {
                "run": SUMMARIES,
                "log": st.lists(logged_events() | LOGGED_NOTICES, max_size=3),
                "notices": st.lists(NOTICES, max_size=2),
            },
            # A flow's performance named: every step's run (actor-sequences design D10).
            optional={"steps": st.lists(SUMMARIES, min_size=2, max_size=3)},
        ),
    ),
]

# Config's messages (config-model design D10).

KEYS = st.text(min_size=1, max_size=6)
CONFIG_PATHS = st.lists(KEYS, min_size=1, max_size=3)
JSON = st.recursive(
    st.booleans() | st.integers() | st.text(max_size=6),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(KEYS, inner, max_size=3),
    max_leaves=6,
)
VALUES = st.booleans() | st.integers() | st.text(max_size=6) | st.lists(JSON, max_size=3)
ULIDS = st.from_regex(r"\A[0-9A-HJKMNP-TV-Z]{26}\Z")
ENTRIES = st.fixed_dictionaries(
    {"path": CONFIG_PATHS}, optional={"before": HASHES, "after": VALUES}
).filter(lambda e: "before" in e or "after" in e)
FILES = st.fixed_dictionaries(
    {
        "path": st.sampled_from([".troupe/actors/tester.yaml", ".troupe/actors/tester.md"]),
        "action": st.sampled_from(["write", "remove", "finish", "discard"]),
        "reason": st.text(min_size=1, max_size=10),
    },
    optional={"kept": HASHES},
)
CHANGES = st.fixed_dictionaries(
    {"change": ULIDS, "actor": ACTORS, "at": TIMES, "entries": st.lists(ENTRIES, max_size=2)}
)
CONFLICTS = st.fixed_dictionaries(
    {
        "paths": st.lists(CONFIG_PATHS, min_size=1, max_size=2),
        "changes": st.lists(CHANGES, min_size=2, max_size=3),
    },
    optional={"rule": st.text(min_size=1, max_size=10)},
)
OPERATIONS = (
    st.fixed_dictionaries({"path": CONFIG_PATHS, "value": JSON})
    | st.fixed_dictionaries({"path": CONFIG_PATHS, "unset": st.just(True)})
    | st.fixed_dictionaries({"path": CONFIG_PATHS, "renamedFrom": CONFIG_PATHS})
)
NAMES = st.from_regex(r"\A[a-z][a-z0-9-]{0,10}\Z")
INIT_STEPS = (
    st.fixed_dictionaries(
        {"kind": st.just("commit"), "paths": st.lists(TEXT, min_size=1, max_size=2)}
    )
    | st.fixed_dictionaries({"kind": st.just("allow-local-stage"), "variable": TEXT, "value": TEXT})
    | st.fixed_dictionaries(
        {"kind": st.just("perform"), "name": NAMES, "runner": NAMES, "direction": TEXT}
    )
)
CASES += [
    (
        m.ConfigSetRequest,
        "config-set-request.schema.json",
        st.fixed_dictionaries(
            {"operations": st.lists(OPERATIONS, min_size=1, max_size=3)},
            optional={"reason": st.text(min_size=1, max_size=10), "rehearse": st.booleans()},
        ),
    ),
    (m.ConfigUpdate, "config-set-update.schema.json", NOTICE_UPDATES),
    (
        m.ConfigSetResult,
        "config-set-result.schema.json",
        st.fixed_dictionaries(
            {
                "entries": st.lists(ENTRIES, max_size=3),
                "files": st.lists(FILES, max_size=2),
                "notices": st.lists(NOTICES, max_size=2),
            },
            optional={"change": ULIDS},
        ),
    ),
    (
        m.ConfigGetRequest,
        "config-get-request.schema.json",
        st.fixed_dictionaries({}, optional={"path": CONFIG_PATHS}),
    ),
    (
        m.ConfigGetResult,
        "config-get-result.schema.json",
        st.fixed_dictionaries(
            {
                "conflicts": st.lists(CONFLICTS, max_size=2),
                "heads": st.lists(HASHES, max_size=2),
                "notices": st.lists(NOTICES, max_size=2),
            },
            optional={"value": JSON},
        ),
    ),
    (
        m.SyncRequest,
        "sync-request.schema.json",
        st.fixed_dictionaries({}, optional={"force": st.booleans(), "rehearse": st.booleans()}),
    ),
    (m.ConfigUpdate, "sync-update.schema.json", NOTICE_UPDATES),
    *(
        (
            request_type,
            f"{name}-request.schema.json",
            st.fixed_dictionaries({"change": ULIDS}, optional={"rehearse": st.booleans()}),
        )
        for request_type, name in (
            (m.ConfigDropRequest, "config-drop"),
            (m.ConfigKeepRequest, "config-keep"),
        )
    ),
    (m.ConfigUpdate, "config-drop-update.schema.json", NOTICE_UPDATES),
    (m.ConfigUpdate, "config-keep-update.schema.json", NOTICE_UPDATES),
    (
        m.ConfigDropResult,
        "config-drop-result.schema.json",
        st.fixed_dictionaries(
            {
                "change": ULIDS,
                "changes": st.lists(ULIDS, min_size=2, max_size=3),
                "segments": st.lists(PATHS, min_size=1, max_size=2),
                "rehearsed": st.booleans(),
                "notices": st.lists(NOTICES, max_size=2),
            }
        ),
    ),
    (
        m.ConfigKeepResult,
        "config-keep-result.schema.json",
        st.fixed_dictionaries(
            {"change": ULIDS, "rehearsed": st.booleans(), "notices": st.lists(NOTICES, max_size=2)}
        ),
    ),
    (m.DiffRequest, "diff-request.schema.json", st.fixed_dictionaries({"run": RUN_IDS})),
    (
        m.DiffResult,
        "diff-result.schema.json",
        st.fixed_dictionaries(
            {"run": RUN_IDS, "base": COMMITS, "changes": RUN_CHANGES},
        ).flatmap(
            lambda result: (
                st.just(result)
                | st.fixed_dictionaries(
                    {
                        "patch": st.text(max_size=40),
                        "encoding": st.sampled_from(["utf-8", "base64"]),
                    }
                ).map(lambda patch: {**result, **patch})
            )
        ),
    ),
    *(
        (
            request_type,
            f"{name}-request.schema.json",
            st.fixed_dictionaries(
                {"run": RUN_IDS}, optional={"reason": TEXT, "rehearse": st.booleans()}
            ),
        )
        for request_type, name in (
            (m.AcceptRequest, "accept"),
            (m.DiscardRequest, "discard"),
            (m.ApproveRequest, "approve"),
            (m.RejectRequest, "reject"),
        )
    ),
    (
        m.AcceptResult,
        "accept-result.schema.json",
        st.fixed_dictionaries(
            {
                "run": RUN_IDS,
                "files": st.lists(TEXT, min_size=1, max_size=3),
                "rehearsed": st.booleans(),
                "notices": st.lists(NOTICES, max_size=2),
            }
        ),
    ),
    (
        m.DiscardResult,
        "discard-result.schema.json",
        st.fixed_dictionaries(
            {
                "run": RUN_IDS,
                "rehearsed": st.booleans(),
                "notices": st.lists(NOTICES, max_size=2),
            },
            optional={
                # Absent when no worktree was left (#553 review r5); every run settled, when
                # more than one was (review r6).
                "worktree": st.just(".troupe/local/worktrees/0f8fad5b"),
                "discarded": st.lists(
                    st.fixed_dictionaries(
                        {"run": RUN_IDS},
                        optional={"worktree": st.just(".troupe/local/worktrees/1f8fad5b")},
                    ),
                    min_size=2,
                    max_size=3,
                ),
            },
        ),
    ),
    (
        m.ApproveResult,
        "approve-result.schema.json",
        st.fixed_dictionaries(
            {
                "run": RUN_IDS,
                "files": st.lists(TEXT, min_size=1, max_size=3),
                "rehearsed": st.booleans(),
                "notices": st.lists(NOTICES, max_size=2),
            },
            # Approving a flow's step before its last carries the flow on (actor-sequences D7).
            optional={
                "carriedOn": st.fixed_dictionaries(
                    {"run": SUMMARIES}, optional={"performance": PERFORMANCE_SUMMARIES}
                )
            },
        ),
    ),
    (
        m.DiscardResult,
        "reject-result.schema.json",
        st.fixed_dictionaries(
            {
                "run": RUN_IDS,
                "worktree": st.just(".troupe/local/worktrees/0f8fad5b"),
                "rehearsed": st.booleans(),
                "notices": st.lists(NOTICES, max_size=2),
            }
        ),
    ),
    (
        m.InitRequest,
        "init-request.schema.json",
        st.fixed_dictionaries(
            {},
            optional={
                "audition": st.fixed_dictionaries({}, optional={"runner": NAMES}),
                "rehearse": st.booleans(),
            },
        ),
    ),
    (
        m.InitResult,
        "init-result.schema.json",
        st.fixed_dictionaries(
            {
                "rehearsed": st.booleans(),
                "files": st.lists(FILES, max_size=2),
                "entries": st.lists(ENTRIES, max_size=3),
                "steps": st.lists(INIT_STEPS, max_size=3),
                "notices": st.lists(NOTICES, max_size=2),
            },
            optional={
                "actors": st.lists(
                    st.fixed_dictionaries({"name": NAMES, "runner": NAMES}), min_size=1, max_size=2
                ),
                "flow": st.fixed_dictionaries(
                    {
                        "name": NAMES,
                        "steps": st.lists(
                            st.fixed_dictionaries(
                                {
                                    "actor": NAMES,
                                    "approvers": st.lists(NAMES, min_size=1, max_size=2),
                                }
                            ),
                            min_size=1,
                            max_size=3,
                        ),
                    }
                ),
                "change": ULIDS,
            },
        ),
    ),
    (
        m.SyncResult,
        "sync-result.schema.json",
        st.fixed_dictionaries(
            {
                "edits": st.lists(
                    st.fixed_dictionaries(
                        {"path": PATHS, "entries": st.lists(ENTRIES, min_size=1, max_size=2)},
                        optional={"change": ULIDS},
                    ),
                    max_size=2,
                ),
                "files": st.lists(FILES, max_size=2),
                "notices": st.lists(NOTICES, max_size=2),
            }
        ),
    ),
]


def _parse(kind: object, data: object) -> Message:
    if isinstance(kind, type) and issubclass(kind, Message):
        return kind.from_data(data)
    return m.parse_update(kind, data)


@pytest.mark.parametrize(("kind", "schema", "strategy"), CASES, ids=[c[1] for c in CASES])
def test_messages_the_schema_accepts_parse_and_serialise_back_unchanged(
    kind: object, schema: str, strategy: st.SearchStrategy[Any]
) -> None:
    @settings(max_examples=60, deadline=None)
    @given(strategy)
    def round_trip(data: dict[str, Any]) -> None:
        check(data, schema)
        message = _parse(kind, data)
        assert message.to_data() == data
        check(message.to_data(), schema)

    round_trip()


def _refused(kind: object, data: object) -> str:
    with pytest.raises(ProtocolError) as caught:
        _parse(kind, data)
    return str(caught.value)


PERFORM = {"actor": "tester", "direction": "go"}


@pytest.mark.parametrize(
    ("data", "named"),
    [
        ({**PERFORM, "argv": ["sh"]}, "'argv'"),
        ({**PERFORM, "runner": "scripted"}, "'runner'"),
        ({**PERFORM, "effectCheck": {"kind": "none"}}, "'effectCheck'"),
        ({**PERFORM, "instructions": "x"}, "'instructions'"),
        ({"direction": "x"}, "'actor'"),
        ({**PERFORM, "actor": "Tester"}, "PerformRequest.actor"),
        ({**PERFORM, "direction": 7}, "PerformRequest.direction"),
        ({**PERFORM, "direction": None}, "PerformRequest.direction"),
        ({**PERFORM, "rehearse": "yes"}, "PerformRequest.rehearse"),
    ],
)
def test_a_malformed_perform_request_is_refused_naming_the_field(data: object, named: str) -> None:
    assert named in _refused(m.PerformRequest, data)


@pytest.mark.parametrize(
    ("data", "named"),
    [
        ({"run": "0f8fad5"}, "StatusRequest.run"),
        ({"run": "0f8fad5b", "limit": 2}, "not both"),
        ({"limit": 0}, "StatusRequest.limit"),
        ({"limit": 10001}, "StatusRequest.limit"),
        ({"limit": True}, "StatusRequest.limit"),
        ({"verbose": True}, "'verbose'"),
    ],
)
def test_a_malformed_status_request_is_refused_naming_the_field(data: object, named: str) -> None:
    assert named in _refused(m.StatusRequest, data)


def test_a_logged_context_event_round_trips_and_is_a_valid_logs_update() -> None:
    run_id = "0f8fad5b-d9cb-469f-a165-70867728950e"
    data = {
        "kind": "event",
        "runId": run_id,
        "seq": 1,
        "at": "2026-10-12T03:04:05.678Z",
        "event": {
            "runId": run_id,
            "seq": 1,
            "type": "context",
            "kind": "truncated",
            "by": "runner",
            "message": "dropped the oldest tool output",
            "messagesBefore": 120,
            "messagesAfter": 34,
        },
    }
    check(data, "logs-update.schema.json")
    update = _parse(m.LogsUpdate, data)
    assert isinstance(update, m.LoggedEvent)
    assert isinstance(update.event, p.ContextEvent)
    assert update.to_data() == data


def test_a_logged_event_whose_event_belongs_to_another_seq_is_refused() -> None:
    run_id = "0f8fad5b-d9cb-469f-a165-70867728950e"
    data = {
        "kind": "event",
        "runId": run_id,
        "seq": 1,
        "at": "2026-10-12T03:04:05.678Z",
        "event": {"runId": run_id, "seq": 2, "type": "log", "level": "info", "message": "m"},
    }
    assert "runId and seq" in _refused(m.LogsUpdate, data)


# Requirement: A recorded result keeps the same rule


def test_a_recorded_error_result_without_a_reason_is_refused_naming_reason() -> None:
    run_id = "0f8fad5b-d9cb-469f-a165-70867728950e"
    data = {
        "kind": "event",
        "runId": run_id,
        "seq": 3,
        "at": "2026-10-12T03:04:05.678Z",
        "event": {"runId": run_id, "seq": 3, "type": "result", "status": "error", "message": "m"},
    }
    assert "reason" in _refused(m.LogsUpdate, data)


def test_a_logged_init_without_effects_is_refused_naming_it() -> None:
    run_id = "0f8fad5b-d9cb-469f-a165-70867728950e"
    data = {
        "kind": "event",
        "runId": run_id,
        "seq": 0,
        "at": "2026-10-12T03:04:05.678Z",
        "event": {
            "runId": run_id,
            "seq": 0,
            "type": "init",
            "runner": {"name": "scripted", "version": "0.1.0"},
            "tools": [],
        },
    }
    assert "'effects'" in _refused(m.LogsUpdate, data)
    assert not is_valid(data, "logs-update.schema.json")


def test_an_unknown_notice_code_is_refused_when_turned_into_a_notice() -> None:
    data = m.NoticeData.from_data({"code": "run.made-up", "problem": "p", "fix": "f"})
    with pytest.raises(ProtocolError, match=r"run\.made-up"):
        data.to_notice()


@pytest.mark.parametrize(
    "field",
    [
        "outcome",
        "error",
        "audit",
        "endedAt",
        "transcript",
        "transcriptFormat",
        "stderr",
        "recording",
        "notices",
        "runner.reported",
    ],
)
def test_reading_a_summary_with_a_null_field_fails_naming_the_field(field: str) -> None:
    data = copy.deepcopy(ENDED_SUMMARY)
    if field == "runner.reported":
        data["runner"]["reported"] = None
    else:
        data[field] = None
    with pytest.raises(ProtocolError, match=rf"RunSummary\.{re.escape(field)}"):
        m.RunSummary.from_data(data)


def test_the_stage_s_allowance_null_is_refused_naming_it() -> None:
    data = copy.deepcopy(ENDED_SUMMARY)
    data["stage"]["allowedBy"] = None
    with pytest.raises(ProtocolError, match=r"RunSummary\.stage\.allowedBy"):
        m.RunSummary.from_data(data)


@pytest.mark.parametrize(
    ("changes", "label"),
    [
        ({"state": "interrupted"}, "a run that hasn't ended, with an outcome and end time"),
        ({"endedAt": None}, "an ended run without an end time"),
        ({"outcome": None}, "an ended run without an outcome"),
    ],
)
def test_a_summary_whose_outcome_and_end_disagree_with_its_state_is_refused(
    changes: dict[str, Any], label: str
) -> None:
    data = copy.deepcopy(ENDED_SUMMARY)
    for key, value in changes.items():
        if value is None:
            del data[key]
        else:
            data[key] = value
    with pytest.raises(ProtocolError, match="present exactly when state is ended"):
        m.RunSummary.from_data(data)


@pytest.mark.parametrize(
    "drop", ["transcript", "transcriptFormat"], ids=["format alone", "transcript alone"]
)
def test_a_summary_with_one_of_transcript_and_its_format_is_refused(drop: str) -> None:
    data = copy.deepcopy(ENDED_SUMMARY)
    del data[drop]
    with pytest.raises(ProtocolError, match="transcriptFormat is present exactly when transcript"):
        m.RunSummary.from_data(data)


def test_a_summary_with_a_transcript_format_the_schema_doesnt_define_is_refused() -> None:
    data = {**copy.deepcopy(ENDED_SUMMARY), "transcriptFormat": "framed"}
    with pytest.raises(ProtocolError, match=r"RunSummary\.transcriptFormat"):
        m.RunSummary.from_data(data)


def test_a_running_runs_summary_has_no_outcome_or_end_and_round_trips() -> None:
    data = {
        key: value
        for key, value in ENDED_SUMMARY.items()
        if key
        not in (
            "outcome",
            "endedAt",
            "error",
            "transcript",
            "transcriptFormat",
            "stderr",
            "audit",
            "recording",
        )
    }
    data["state"] = "running"
    summary = m.RunSummary.from_data(data)
    assert summary.outcome is None
    assert summary.ended_at is None
    assert summary.to_data() == data
    check({"run": data}, "perform-result.schema.json")


# Requirement: A run summary that hasn't ended carries nothing from the run's end (#313)

FROM_THE_END_VALUES: dict[str, Any] = {
    field: ENDED_SUMMARY[field] for field in ("transcript", "stderr", "error", "recording")
}
"""What troupe takes from a run's end, as an ended summary carries it."""


def _not_ended(state: str) -> dict[str, Any]:
    data = {
        key: value
        for key, value in ENDED_SUMMARY.items()
        if key not in ("outcome", "endedAt", *FROM_THE_END_VALUES, "transcriptFormat", "audit")
    }
    return {**data, "state": state}


def _with(data: dict[str, Any], field: str) -> dict[str, Any]:
    added = {**data, field: FROM_THE_END_VALUES[field]}
    if field == "transcript":
        added["transcriptFormat"] = "native"
    return added


NOT_ENDED = ["running", "interrupted", "unfinished-elsewhere"]


@pytest.mark.parametrize("state", NOT_ENDED)
@pytest.mark.parametrize("field", list(FROM_THE_END_VALUES))
def test_a_summary_that_hasnt_ended_with_a_field_from_the_end_is_refused_naming_it(
    state: str, field: str
) -> None:
    data = _with(_not_ended(state), field)
    with pytest.raises(ProtocolError, match=rf"RunSummary: {field} is present only when"):
        m.RunSummary.from_data(data)
    assert not is_valid({"run": data}, "perform-result.schema.json")


@pytest.mark.parametrize("state", NOT_ENDED)
def test_a_summary_that_hasnt_ended_without_them_is_read_and_validates(state: str) -> None:
    data = _not_ended(state)
    assert m.RunSummary.from_data(data).to_data() == data
    check({"run": data}, "perform-result.schema.json")


@settings(max_examples=100)
@given(SUMMARIES, st.sampled_from(NOT_ENDED), st.sampled_from(list(FROM_THE_END_VALUES)))
def test_the_schema_and_run_summary_both_refuse_a_field_from_the_end_on_a_run_that_hasnt_ended(
    summary: dict[str, Any], state: str, field: str
) -> None:
    data = {
        key: value
        for key, value in summary.items()
        if key not in ("outcome", "endedAt", *FROM_THE_END_VALUES, "transcriptFormat", "audit")
    }
    data = _with({**data, "state": state}, field)
    assert not is_valid({"run": data}, "perform-result.schema.json")
    with pytest.raises(ProtocolError, match=field):
        m.RunSummary.from_data(data)


# A run summary carries its run's audit (spec: client-protocol; failed-run-audit design D4).

OUTSIDE = {"path": "src/a.py", "change": "modified", "needs": "write"}


def test_an_ended_summary_with_a_transcript_and_no_audit_is_refused_naming_it() -> None:
    data = {key: value for key, value in ENDED_SUMMARY.items() if key != "audit"}
    assert "transcript" in data
    assert "audit" in _refused(m.RunSummary, data)
    assert not is_valid({"run": data}, "perform-result.schema.json")


def test_an_ended_summary_with_an_audit_and_no_transcript_is_refused() -> None:
    data = {
        key: value
        for key, value in ENDED_SUMMARY.items()
        if key not in ("transcript", "transcriptFormat", "stderr")
    }
    data["audit"] = {"outside": []}
    assert "audit" in _refused(m.RunSummary, data)
    assert not is_valid({"run": data}, "perform-result.schema.json")


def test_a_failed_runs_summary_with_its_audit_round_trips() -> None:
    data = {**copy.deepcopy(ENDED_SUMMARY), "audit": {"outside": [OUTSIDE]}}
    summary = m.RunSummary.from_data(data)
    assert summary.audit is not None
    assert summary.audit.outside is not None
    assert summary.audit.outside[0].path == "src/a.py"
    assert summary.to_data() == data
    check({"run": data}, "perform-result.schema.json")


@pytest.mark.parametrize(
    ("audit", "named"),
    [
        (
            {"outside": [OUTSIDE], "error": ENDED_SUMMARY["error"]},
            "either outside or error",
        ),
        ({}, "either outside or error"),
        (
            {"outside": [{"path": "a.md", "change": "moved", "needs": "move"}]},
            "to is present exactly when the change is moved",
        ),
    ],
    ids=["both", "neither", "a move with nowhere to go"],
)
def test_a_summary_whose_audit_contradicts_itself_is_refused_naming_it(
    audit: dict[str, Any], named: str
) -> None:
    data = {**copy.deepcopy(ENDED_SUMMARY), "audit": audit}
    with pytest.raises(ProtocolError, match=rf"RunSummary\.audit.*{named}"):
        m.RunSummary.from_data(data)


def test_a_running_runs_summary_with_an_audit_is_refused() -> None:
    data = {
        key: value
        for key, value in ENDED_SUMMARY.items()
        if key
        not in (
            "outcome",
            "endedAt",
            "error",
            "transcript",
            "transcriptFormat",
            "stderr",
            "audit",
            "recording",
        )
    }
    data["state"] = "running"
    data["audit"] = {"outside": []}
    with pytest.raises(ProtocolError, match="audit is present only when state is ended"):
        m.RunSummary.from_data(data)


# Requirement: A run summary carries what its state knows (a recording names exactly one thing)


@pytest.mark.parametrize(
    "recording",
    [{"failedAt": 0, "notice": "run.silent"}, {}],
    ids=["both a seq and a notice", "neither"],
)
def test_reading_a_recording_that_names_both_or_neither_fails(recording: dict[str, Any]) -> None:
    data = copy.deepcopy(ENDED_SUMMARY)
    data["recording"] = {**recording, "error": data["recording"]["error"]}
    with pytest.raises(ProtocolError, match=r"exactly one of failedAt and notice"):
        m.RunSummary.from_data(data)


def test_reading_a_summary_with_an_empty_notices_list_fails_naming_it() -> None:
    data = copy.deepcopy(ENDED_SUMMARY)
    data["notices"] = []
    with pytest.raises(ProtocolError, match=r"RunSummary\.notices"):
        m.RunSummary.from_data(data)


def test_a_logged_notice_reads_back_as_its_own_kind_not_a_notice_update() -> None:
    data = {
        "kind": "run-notice",
        "runId": ENDED_SUMMARY["runId"],
        "at": ENDED_SUMMARY["startedAt"],
        "notice": {"code": "run.silent", "problem": "p", "fix": "f", "details": {"seconds": 1}},
    }
    update = m.parse_update(m.LogsUpdate, data)
    assert isinstance(update, m.LoggedNotice)
    assert update.to_data() == data


def test_a_logged_event_holds_every_event_type_a_runner_sends_and_the_oversized_one() -> None:
    held = {cls.TYPE for cls in get_args(m.HostEvent)}
    assert held == {*p.EVENT_TYPES, "oversized"}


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


# A null in a free-form value is named by the value's place, never by the keys leading to it: they
# are the sender's data (config-set-json-redacts design D7; review of #384).

CANARY = "q7ZxW9pL4vR2canary"


@pytest.mark.parametrize(
    "value",
    [
        {f"https://user:{CANARY}@example.com": None},
        {f"https://user:{CANARY}@example.com": [None]},
        [{f"{CANARY}": {"deeper": None}}],
    ],
)
def test_a_null_inside_a_config_value_never_names_the_keys_leading_to_it(value: object) -> None:
    data = {"operations": [{"path": ["runtimes", "box"], "value": value}]}
    with pytest.raises(ProtocolError) as caught:
        m.ConfigSetRequest.from_data(data)
    message = str(caught.value)
    assert "operations[0].value" in message
    assert "holds a null under one of its keys" in message
    assert CANARY not in message


def test_a_null_in_a_list_inside_a_config_value_is_named_by_position() -> None:
    data = {"operations": [{"path": ["actors", "a", "expect"], "value": ["x", None]}]}
    with pytest.raises(ProtocolError, match=r"operations\[0\]\.value\[1\]: must not be null"):
        m.ConfigSetRequest.from_data(data)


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


# Requirement: A run summary carries its result's usage and cost (run-usage-display D1)

USAGE = {
    "inputTokens": 1204,
    "outputTokens": 9817,
    "cacheReadTokens": 182330,
    "cacheWriteTokens": 14022,
}


@pytest.mark.parametrize(
    "extra",
    [
        {"usage": USAGE, "cost": {"usd": 0.4213, "kind": "reported"}},
        {"usage": USAGE, "cost": {"usd": 0.0136, "kind": "estimated"}},
        {"usage": {"inputTokens": 3, "outputTokens": 4}},
        {"cost": {"usd": 0, "kind": "reported"}},
    ],
    ids=["reported", "estimated", "tokens only", "a cost only"],
)
def test_a_summary_with_usage_and_cost_round_trips_and_validates(extra: dict[str, Any]) -> None:
    data = {**copy.deepcopy(ENDED_SUMMARY), **extra}
    summary = m.RunSummary.from_data(data)
    assert summary.to_data() == data
    check({"run": data}, "perform-result.schema.json")


@pytest.mark.parametrize(
    "cost",
    [
        {"usd": 0.5, "kind": "guessed"},
        {"kind": "reported"},
        {"usd": 0.5},
        {"usd": -1, "kind": "reported"},
        {"usd": 0.5, "kind": "reported", "source": "x"},
    ],
    ids=["unknown kind", "no usd", "no kind", "negative", "an unknown field"],
)
def test_a_summary_with_a_malformed_cost_is_refused_naming_it(cost: dict[str, Any]) -> None:
    data = {**copy.deepcopy(ENDED_SUMMARY), "cost": cost}
    assert "cost" in _refused(m.RunSummary, data)
    assert not is_valid({"run": data}, "perform-result.schema.json")


def test_a_summary_whose_usage_has_a_counter_the_result_doesnt_define_is_refused() -> None:
    data = {**copy.deepcopy(ENDED_SUMMARY), "usage": {"inputTokens": 1, "totalTokens": 2}}
    assert "usage" in _refused(m.RunSummary, data)
    assert not is_valid({"run": data}, "perform-result.schema.json")


@pytest.mark.parametrize(
    "actor",
    [
        {"kind": "system", "id": "core@build-01"},
        {"kind": "human", "id": "ada@example.com", "source": "vcs"},
        {"kind": "unknown"},
    ],
    ids=["system", "human", "unknown"],
)
def test_an_actor_the_lineage_schema_accepts_parses_and_serialises_back(
    actor: dict[str, Any],
) -> None:
    assert m.ActorData.from_data(actor).to_data() == actor


@pytest.mark.parametrize(
    "actor",
    [
        {"kind": "system", "id": "core@build-01", "source": "troupe"},
        {"kind": "system"},
        {"kind": "human", "id": "ada@example.com"},
        {"kind": "unknown", "id": "ada"},
    ],
    ids=["system with a source", "system without an id", "human without a source", "unknown id"],
)
def test_an_actor_the_lineage_schema_refuses_is_refused(actor: dict[str, Any]) -> None:
    with pytest.raises(ProtocolError):
        m.ActorData.from_data(actor)
