"""The client protocol's schemas accept what they should and refuse what they shouldn't (spec:
client-protocol; perform-status-logs design D2)."""

import copy
from typing import Any

import pytest

from client_schemas import CLIENT_SCHEMAS, MESSAGES, is_valid

RUN_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
PASSING = {
    "names": ["VIRTUAL_ENV", "GITHUB_TOKEN"],
    "source": "actor",
    "setBy": "actors.tester.env",
    "env": ["VIRTUAL_ENV"],
    "unset": ["GITHUB_TOKEN"],
    "runner": [],
    "unmasked": [],
}
"""A rehearsal's pass-through list: names only, never a value (env-passthrough design D4)."""

HASH = "sha256:" + "ab" * 32
AT = "2026-10-12T03:04:05.678Z"
ENDS: dict[str, Any] = {"ends": "failed"}
VISITS = {"limit": 10, "source": "default"}
LANDS: dict[str, Any] = {"done": {"lands": True}, "failed": ENDS, "timeout": ENDS}
"""A last step's exits, as a rehearsal naming its id shows them (flow-steps-map design D5)."""
OUTSIDE: dict[str, Any] = {"path": "src/a.py", "change": "modified", "needs": "write"}
PERFORM: dict[str, Any] = {"actor": "tester", "direction": "say hello", "rehearse": False}
SUMMARY: dict[str, Any] = {
    "runId": RUN_ID,
    "performanceId": "7a1c0d2e-0000-4000-8000-00000000000a",
    "step": "tester",
    "seq": 1,
    "actor": "tester",
    "startedBy": {"kind": "human", "id": "ada@example.com", "source": "vcs"},
    "runner": {"requested": "scripted", "reported": {"name": "scripted", "version": "0.1.0"}},
    "stage": {
        "name": "local",
        "effects": "unenforced",
        "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
    },
    "effectCheck": {"kind": "none"},
    "workspace": {"kind": "theatre"},
    "state": "ended",
    "outcome": "failed",
    "error": {
        "code": "run.error-result",
        "problem": "It failed.",
        "fix": "Look.",
        "details": {"reason": "authentication", "message": "401"},
    },
    "events": 2,
    "startedAt": AT,
    "endedAt": AT,
    "transcript": HASH,
    "transcriptFormat": "native",
    "stderr": HASH,
    "audit": {"outside": []},
}
EVENT: dict[str, Any] = {
    "kind": "event",
    "runId": RUN_ID,
    "seq": 0,
    "at": AT,
    "event": {
        "runId": RUN_ID,
        "seq": 0,
        "type": "init",
        "runner": {"name": "scripted", "version": "0.1.0"},
        "effects": "checked",
        "tools": [],
    },
}
NOTICE = {
    "kind": "notice",
    "notice": {
        "code": "run.silent",
        "problem": "Quiet.",
        "fix": "Wait.",
        "details": {"seconds": 30},
    },
}
LOGGED_NOTICE: dict[str, Any] = {
    "kind": "run-notice",
    "runId": RUN_ID,
    "at": AT,
    "notice": NOTICE["notice"],
}
RUN_NOTICE: dict[str, Any] = {"at": AT, "notice": NOTICE["notice"]}
RECORDING_ERROR = {
    "code": "events.version-conflict",
    "problem": "p",
    "fix": "f",
    "details": {"reason": "another writer recorded first"},
}


def changed(data: dict[str, Any], **changes: object) -> dict[str, Any]:
    result = copy.deepcopy(data)
    for key, value in changes.items():
        if value is None and key.startswith("drop_"):
            del result[key.removeprefix("drop_")]
        else:
            result[key] = value
    return result


def test_each_method_has_exactly_its_message_schemas() -> None:
    files = {path.name for path in CLIENT_SCHEMAS.glob("*.schema.json")}
    expected = {name for parts in MESSAGES.values() for name in parts.values()}
    assert files == expected | {"run.schema.json", "config.schema.json", "exit-taken.schema.json"}


MARKED: dict[str, Any] = {
    "path": ".troupe/actors/tester.yaml",
    "action": "write",
    "reason": "git left it conflicted, from versions troupe wrote",
    "kept": HASH,
    "resolve": True,
}
"""A file sync rewrote from a conflicted merge and marked resolved (mark-config-resolved D6)."""

WORKTREE_SUMMARY: dict[str, Any] = changed(
    SUMMARY,
    workspace={
        "kind": "worktree",
        "path": ".troupe/local/worktrees/x",
        "base": "c" * 40,
        "dirty": False,
    },
    changes={"state": "pending", "diff": HASH, "worktree": ".troupe/local/worktrees/x"},
)
CONFLICTED: dict[str, Any] = {
    "state": "conflicted",
    "diff": HASH,
    "worktree": ".troupe/local/worktrees/x",
    "conflict": {"files": ["NOTES.md"], "role": "director", "at": AT},
}
"""A landing run's changes while its landing conflict is open (remove-gates design D3, D9)."""
SETTLED_CONFLICT: dict[str, Any] = {
    "outcome": "conflict",
    "files": ["NOTES.md"],
    "at": AT,
    "settled": {
        "by": "accepted",
        "actor": {"kind": "human", "id": "ada@example.com", "source": "vcs"},
        "role": "director",
        "holder": False,
        "at": AT,
    },
}
"""A landing run's landing, a conflict ada settled without holding director (design D5)."""


LANDING_CUE: dict[str, Any] = {
    "performanceId": "0f8fad5b-d9cb-469f-a165-70867728950e",
    "run": "1f8fad5b-d9cb-469f-a165-70867728950e",
    "performed": {"kind": "flow", "name": "review"},
    "role": "director",
    "files": ["NOTES.md"],
    "holders": [],
    "yours": True,
    "raisedAt": AT,
}
"""status's open landing conflict (remove-gates design D3)."""

LANDING_WAIT: dict[str, Any] = {
    "performanceId": "0f8fad5b-d9cb-469f-a165-70867728950e",
    "performed": {"kind": "flow", "name": "review"},
    "steps": 2,
    "state": "waiting",
    "step": "reviewer",
    "seq": 2,
    "runs": ["1f8fad5b-d9cb-469f-a165-70867728950e"],
    "cue": {
        "step": "reviewer",
        "seq": 2,
        "kind": "landing",
        "role": "director",
        "files": ["NOTES.md"],
    },
}
"""A performance waiting at its landing conflict, as status summarises it."""


STEP_WORKSPACE: dict[str, Any] = {
    **WORKTREE_SUMMARY["workspace"],
    "builtOn": "0f8fad5b-d9cb-469f-a165-70867728950e",
}
"""A flow's later step's worktree, built on the step before (actor-sequences design D3)."""


def PERF_ENDED_WITH(settle: list[str]) -> dict[str, Any]:  # noqa: N802 (a table's row maker)
    return {
        "performanceId": "0f8fad5b-d9cb-469f-a165-70867728950e",
        "performed": {"kind": "flow", "name": "review"},
        "steps": 2,
        "state": "ended",
        "step": "reviewer",
        "seq": 2,
        "runs": ["0f8fad5b-d9cb-469f-a165-70867728950e"],
        "outcome": "failed",
        "settle": settle,
    }


SPLIT_OPEN = {
    "performanceId": "0f8fad5b-d9cb-469f-a165-70867728950e",
    "performed": {"kind": "flow", "name": "review"},
    "steps": 3,
    "state": "split",
    "step": "reviewer",
    "seq": 2,
    "runs": ["0f8fad5b-d9cb-469f-a165-70867728950e"],
    "open": [
        {
            "run": "1f8fad5b-d9cb-469f-a165-70867728950e",
            "step": "reviewer",
            "seq": 2,
            "state": "conflicted",
        },
        {
            "run": "2f8fad5b-d9cb-469f-a165-70867728950e",
            "step": "reviewer",
            "seq": 2,
            "state": "conflicted",
        },
    ],
}


ACCEPTED = [
    ("perform-result.schema.json", {"run": WORKTREE_SUMMARY}, "a worktree run"),
    # A step's second visit and on (spec: flows, "A step's read-back names its visit")
    (
        "perform-result.schema.json",
        {"run": {**SUMMARY, "visit": 2}},
        "a run summary's second visit",
    ),
    # A flow's steps (spec: flows; actor-sequences design D3, D4; remove-gates design D7, D9)
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                workspace=STEP_WORKSPACE,
                changes={"state": "went-on", "diff": HASH, "sofar": HASH, "settledAt": AT},
            )
        },
        "a flow's step whose work went on, built on the step before",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                workspace=STEP_WORKSPACE,
                changes={
                    "state": "pending",
                    "sofar": HASH,
                    "worktree": ".troupe/local/worktrees/x",
                },
            )
        },
        "a last step that changed nothing itself, pending with the diff so far alone",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes=CONFLICTED,
                landing={"outcome": "conflict", "files": ["NOTES.md"], "at": AT},
            )
        },
        "a landing run waiting at its landing conflict",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes={"state": "accepted", "settledAt": AT, "files": ["NOTES.md"]},
                landing={"outcome": "clean", "at": AT},
            )
        },
        "a landing run troupe's check kept",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes={"state": "accepted", "settledAt": AT, "files": ["NOTES.md"]},
                landing=SETTLED_CONFLICT,
            )
        },
        "a landing conflict someone who doesn't hold director accepted",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [LANDING_CUE],
            "performances": [LANDING_WAIT],
            "runs": [],
            "notices": [],
        },
        "a performance waiting at its landing conflict, and its cue",
    ),
    ("perform-request.schema.json", PERFORM, "everything"),
    ("perform-request.schema.json", {"actor": "t"}, "only what's required"),
    (
        "perform-request.schema.json",
        {"actor": "release", "inputs": {"pr": "12", "areas": ["cli", "docs"]}},
        "a flow's inputs as given",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                "actor": "tester",
                "runner": "scripted",
                "stage": SUMMARY["stage"],
                "effectCheck": {"kind": "none"},
                "effects": {"write": ["out/**"], "delete": [], "move": []},
                "config": [HASH],
                "direction": {"hash": HASH, "length": 9},
                "workspace": {"kind": "worktree", "base": "c0ffee" + "0" * 34},
            }
        },
        "a rehearsal",
    ),
    (
        "perform-result.schema.json",
        {"rehearsal": {"tool": {"name": "wait", "inputs": {}}, "passthrough": PASSING}},
        "a rehearsal's pass-through list, by name",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                "tool": {"name": "wait", "inputs": {}},
                "passthrough": {
                    "names": [],
                    "source": "default",
                    "unset": [],
                    "runner": [],
                    "unmasked": [],
                },
            }
        },
        "an empty pass-through list, from the built-in default",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                **(
                    step := {
                        "actor": "writer",
                        "runner": "scripted",
                        "stage": SUMMARY["stage"],
                        "effectCheck": {"kind": "none"},
                        "effects": {"write": ["**"], "delete": [], "move": []},
                        "config": [HASH],
                        "workspace": {"kind": "worktree", "base": "c0ffee" + "0" * 34},
                    }
                ),
                "step": "writer",
                "next": "reviewer",
                "exits": {**LANDS, "done": {"step": "reviewer"}},
                "visits": VISITS,
                "flow": "review",
                "start": "writer",
                "steps": [
                    {
                        **step,
                        "step": "writer",
                        "next": "reviewer",
                        "exits": {**LANDS, "done": {"step": "reviewer"}},
                        "visits": VISITS,
                    },
                    {
                        **step,
                        "actor": "reviewer",
                        "step": "reviewer",
                        "exits": LANDS,
                        "visits": VISITS,
                    },
                ],
            }
        },
        "a flow's rehearsal",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                **(tool := {"tool": {"name": "wait", "inputs": {}}}),
                "references": {"for": {"step": "first", "output": "for"}},
                "step": "second",
                "exits": LANDS,
                "visits": VISITS,
                "flow": "release",
                "start": "second",
                "steps": [
                    {
                        **tool,
                        "references": {"for": {"step": "first", "output": "for"}},
                        "step": "second",
                        "exits": LANDS,
                        "visits": VISITS,
                    },
                ],
            }
        },
        "a tool step's rehearsal naming an earlier step's output",
    ),
    (
        "perform-update.schema.json",
        {
            "kind": "started",
            "runId": RUN_ID,
            "performanceId": RUN_ID,
            "step": "tester",
            "seq": 1,
            "visit": 1,
            "steps": 1,
            "actor": "tester",
        },
        "started",
    ),
    (
        "perform-update.schema.json",
        {
            "kind": "performance-started",
            "performanceId": RUN_ID,
            "performed": {"kind": "actor", "name": "tester"},
            "steps": 1,
        },
        "a performance started",
    ),
    ("perform-update.schema.json", EVENT, "an event"),
    (
        "perform-update.schema.json",
        changed(
            EVENT,
            event={
                "runId": RUN_ID,
                "seq": 0,
                "type": "oversized",
                "originalType": "turn",
                "bytes": 70000,
                "ref": HASH,
            },
        ),
        "an oversized event",
    ),
    ("perform-update.schema.json", NOTICE, "a notice"),
    ("perform-result.schema.json", {"run": SUMMARY}, "a failed run"),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                SUMMARY,
                runner={"requested": "scripted"},
                outcome="could-not-start",
                drop_transcript=None,
                drop_transcriptFormat=None,
                drop_stderr=None,
                drop_audit=None,
            )
        },
        "a run whose runner never started",
    ),
    ("status-request.schema.json", {}, "list with the default limit"),
    ("status-request.schema.json", {"limit": 5}, "list with a limit"),
    ("status-request.schema.json", {"run": "0f8fad5b"}, "an 8-digit prefix"),
    ("status-request.schema.json", {"run": RUN_ID}, "a full id"),
    (
        "status-result.schema.json",
        {"questions": [], "cues": [], "performances": [], "runs": [SUMMARY], "notices": []},
        "a list",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [
                {
                    "performanceId": SUMMARY["performanceId"],
                    "performed": {"kind": "flow", "name": "review"},
                    "steps": 2,
                    "state": "waiting",
                    "step": "tester",
                    "seq": 1,
                    "runs": [SUMMARY["runId"]],
                }
            ],
            "runs": [SUMMARY],
            "notices": [],
        },
        "a flow waiting at its first step",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [
                {
                    "performanceId": SUMMARY["performanceId"],
                    "performed": {"kind": "actor", "name": "tester"},
                    "steps": 1,
                    "state": "ended",
                    "outcome": "completed",
                    "step": "tester",
                    "seq": 1,
                    "runs": [SUMMARY["runId"]],
                }
            ],
            "runs": [SUMMARY],
            "notices": [],
        },
        "an actor's performance that ended",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, transcriptFormat="kinds")],
            "notices": [],
        },
        "a run whose transcript has kinds",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [
                changed(
                    SUMMARY,
                    state="running",
                    drop_outcome=None,
                    drop_error=None,
                    drop_endedAt=None,
                    drop_transcript=None,
                    drop_transcriptFormat=None,
                    drop_stderr=None,
                    drop_audit=None,
                )
            ],
            "notices": [NOTICE["notice"]],
        },
        "a running run",
    ),
    ("logs-request.schema.json", {"run": RUN_ID, "follow": True}, "follow"),
    ("logs-update.schema.json", EVENT, "an event"),
    ("logs-result.schema.json", {"run": SUMMARY, "log": [EVENT], "notices": []}, "a log"),
    # Requirement: The logs result holds the run's log
    (
        "logs-result.schema.json",
        {
            "run": changed(SUMMARY, notices=[RUN_NOTICE]),
            "log": [EVENT, LOGGED_NOTICE],
            "notices": [],
        },
        "a log with a recorded notice after an event",
    ),
    ("logs-update.schema.json", LOGGED_NOTICE, "a recorded notice while following"),
    # Requirement: A run summary carries its run's recorded notices
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, notices=[RUN_NOTICE])],
            "notices": [],
        },
        "a run that fell silent",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [
                changed(
                    SUMMARY,
                    state="interrupted",
                    drop_outcome=None,
                    drop_error=None,
                    drop_endedAt=None,
                    drop_transcript=None,
                    drop_transcriptFormat=None,
                    drop_stderr=None,
                    drop_audit=None,
                    notices=[RUN_NOTICE],
                )
            ],
            "notices": [],
        },
        "an interrupted run's recorded notice",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(SUMMARY, recording={"notice": "run.silent", "error": RECORDING_ERROR})},
        "a run whose recording failed at a notice",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                SUMMARY,
                recording={
                    "failedAt": 2,
                    "error": {
                        "code": "events.version-conflict",
                        "problem": "p",
                        "fix": "f",
                        "details": {"reason": "another writer recorded first"},
                    },
                },
            )
        },
        "a run whose recording failed",
    ),
    (
        "sync-result.schema.json",
        {"edits": [], "files": [MARKED], "notices": []},
        "a file marked resolved",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, audit={"outside": [OUTSIDE]})],
            "notices": [],
        },
        "a failed run's audit naming a change outside the declaration",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, audit={"outside": []})],
            "notices": [],
        },
        "an audit that found every change declared",
    ),
    # discard's result, as #553 left it (reviews r5 and r6)
    (
        "discard-result.schema.json",
        {"run": RUN_ID, "rehearsed": False, "notices": []},
        "a discard that found no worktree left",
    ),
    (
        "discard-result.schema.json",
        {
            "run": RUN_ID,
            "rehearsed": True,
            "notices": [],
            "discarded": [
                {"run": RUN_ID, "worktree": ".troupe/local/worktrees/x"},
                {"run": RUN_ID},
            ],
        },
        "a discard that settled several runs",
    ),
    # Split across branches (owner, 2026-11-30, "One idea: 'split'")
    (
        "status-result.schema.json",
        {"questions": [], "cues": [], "performances": [SPLIT_OPEN], "runs": [], "notices": []},
        "a split performance nothing ended, two step 2s waiting",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [{**SPLIT_OPEN, "outcome": "rejected"}],
            "runs": [],
            "notices": [],
        },
        "a split performance ended once, a later step waiting",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [
                {
                    **PERF_ENDED_WITH(["discard"]),
                    "state": "split",
                    "outcome": "split",
                    "ends": [
                        {
                            "outcome": "rejected",
                            "at": "2026-11-30T00:00:00Z",
                            "branch": "main",
                            "file": "e/a.jsonl",
                        },
                        {"outcome": "failed", "at": "2026-11-30T00:01:00Z", "file": "e/b.jsonl"},
                    ],
                    "open": [],
                }
            ],
            "runs": [],
            "notices": [],
        },
        "a performance ended on two branches, holding both ends",
    ),
    # What settles a stopped performance (#553 review of 1c3e55ad)
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [PERF_ENDED_WITH(["accept", "discard"])],
            "runs": [],
            "notices": [],
        },
        "a stopped performance settled by accept or discard",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [PERF_ENDED_WITH(["discard"])],
            "runs": [],
            "notices": [],
        },
        "a performance holding nothing, settled by discard alone",
    ),
]


@pytest.mark.parametrize(("schema", "value", "label"), ACCEPTED, ids=[a[2] for a in ACCEPTED])
def test_the_schema_accepts(schema: str, value: dict[str, Any], label: str) -> None:
    assert is_valid(value, schema), label


def files(*paths: str) -> dict[str, Any]:
    """A run summary whose effect check names ``paths``: the effect check's shape is shared by
    summaries and rehearsals."""
    return {"run": changed(SUMMARY, effectCheck={"kind": "files", "paths": list(paths)})}


REFUSED = [
    # Performances (spec: performances, runs; performances design D7)
    (
        "perform-result.schema.json",
        {"run": {k: v for k, v in SUMMARY.items() if k != "performanceId"}},
        "a run summary without its performance",
    ),
    (
        "perform-result.schema.json",
        {"run": {k: v for k, v in SUMMARY.items() if k != "step"}},
        "a run summary without its step",
    ),
    (
        "perform-result.schema.json",
        {"run": {k: v for k, v in SUMMARY.items() if k != "seq"}},
        "a run summary without its seq",
    ),
    (
        "perform-result.schema.json",
        {"run": {**SUMMARY, "seq": 0}},
        "a run summary with seq 0",
    ),
    (
        "perform-result.schema.json",
        {"run": {**SUMMARY, "step": 1}},
        "a run summary naming its step by number",
    ),
    (
        "perform-result.schema.json",
        {"run": {**SUMMARY, "visit": 1}},
        "a run summary naming its first visit, which it leaves out",
    ),
    *(
        (
            "perform-update.schema.json",
            {
                key: value
                for key, value in {
                    "kind": "started",
                    "runId": RUN_ID,
                    "performanceId": RUN_ID,
                    "step": "tester",
                    "seq": 1,
                    "visit": 1,
                    "steps": 2,
                    "actor": "tester",
                }.items()
                if key != missing
            },
            f"started without its {missing}",
        )
        for missing in ("performanceId", "step", "seq", "visit", "steps", "actor")
    ),
    (
        "perform-update.schema.json",
        {"kind": "performance-started", "performanceId": RUN_ID, "steps": 1},
        "performance-started without what was performed",
    ),
    (
        "perform-update.schema.json",
        {
            "kind": "performance-started",
            "performanceId": RUN_ID,
            "performed": {"kind": "flow", "name": "review"},
        },
        "performance-started without its step count",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes={"state": "pending", "worktree": ".troupe/local/worktrees/x"},
            )
        },
        "pending changes with neither a diff nor a diff so far",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes={"state": "none", "sofar": HASH, "worktree": ".troupe/local/worktrees/x"},
            )
        },
        "changes that are none with a diff so far",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes={
                    "state": "uncaptured",
                    "sofar": HASH,
                    "worktree": ".troupe/local/worktrees/x",
                },
            )
        },
        "uncaptured changes with a diff so far",
    ),
    # Each breaks one rule, so each pins it: a settled state has its time and no worktree.
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes={
                    "state": "went-on",
                    "diff": HASH,
                    "settledAt": AT,
                    "worktree": ".troupe/local/worktrees/x",
                },
            )
        },
        "changes that went on with a worktree",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(WORKTREE_SUMMARY, changes={"state": "went-on", "diff": HASH})},
        "changes that went on with no settling time",
    ),
    # Gates are gone (remove-gates design D4, D9)
    *(
        ("perform-result.schema.json", {"run": changed(WORKTREE_SUMMARY, changes=gone)}, said)
        for gone, said in (
            (CONFLICTED | {"state": "waiting"}, "changes waiting at a gate"),
            ({"state": "approved", "diff": HASH, "settledAt": AT}, "approved changes"),
            ({"state": "rejected", "settledAt": AT}, "rejected changes"),
        )
    ),
    (
        "perform-result.schema.json",
        {"run": changed(WORKTREE_SUMMARY, approvers={"value": ["troupe"], "source": "actor"})},
        "a worktree run with approvers",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(WORKTREE_SUMMARY, gate=[{"step": "cue", "role": "director", "at": AT}])},
        "a run with a gate",
    ),
    # A landing conflict (remove-gates design D3, D5)
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY, changes={k: v for k, v in CONFLICTED.items() if k != "conflict"}
            )
        },
        "conflicted changes without their conflict",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes={**WORKTREE_SUMMARY["changes"], "conflict": CONFLICTED["conflict"]},
            )
        },
        "a conflict on pending changes",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                WORKTREE_SUMMARY,
                changes=CONFLICTED | {"conflict": {**CONFLICTED["conflict"], "files": []}},
            )
        },
        "a conflict in no files",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(SUMMARY, landing={"outcome": "clean", "at": AT})},
        "a run in the theatre with a landing",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(WORKTREE_SUMMARY, landing={"outcome": "conflict", "at": AT})},
        "a landing conflict without its files",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(WORKTREE_SUMMARY, landing={**SETTLED_CONFLICT, "outcome": "clean"})},
        "a clean landing that names files and who settled it",
    ),
    *(
        (
            "perform-result.schema.json",
            {"run": changed(WORKTREE_SUMMARY, landing={**SETTLED_CONFLICT, "settled": settled})},
            said,
        )
        for settled, said in (
            (
                {k: v for k, v in SETTLED_CONFLICT["settled"].items() if k != "holder"},
                "a settled conflict that doesn't say if they held the role",
            ),
            (
                SETTLED_CONFLICT["settled"] | {"holder": "yes"},
                "a settled conflict whose holder isn't true or false",
            ),
            (
                SETTLED_CONFLICT["settled"] | {"by": "rejected"},
                "a conflict settled by a rejection",
            ),
        )
    ),
    *(
        (
            "status-result.schema.json",
            {"runs": [], "questions": [], "cues": [cue], "performances": [], "notices": []},
            said,
        )
        for cue, said in (
            ({k: v for k, v in LANDING_CUE.items() if k != "files"}, "a landing cue without files"),
            (LANDING_CUE | {"actor": "writer"}, "a gate's cue, naming its actor"),
        )
    ),
    (
        "status-result.schema.json",
        {
            "runs": [],
            "questions": [],
            "cues": [],
            "notices": [],
            "performances": [LANDING_WAIT | {"cue": LANDING_WAIT["cue"] | {"files": []}}],
        },
        "a performance waiting at a landing conflict in no files",
    ),
    (
        "status-result.schema.json",
        {"runs": [], "questions": [], "performances": [], "notices": []},
        "a status result without cues",
    ),
    (
        "status-result.schema.json",
        {"runs": [], "questions": [], "cues": [], "notices": []},
        "a status result without performances",
    ),
    (
        "status-result.schema.json",
        {
            "runs": [],
            "questions": [],
            "cues": [],
            "notices": [],
            "performances": [
                {
                    "performanceId": RUN_ID,
                    "performed": {"kind": "flow", "name": "review"},
                    "steps": 2,
                    "state": "ended",
                    "step": "reviewer",
                    "seq": 2,
                    "runs": [RUN_ID],
                }
            ],
        },
        "an ended performance with no outcome",
    ),
    (
        "status-result.schema.json",
        {
            "runs": [],
            "questions": [],
            "cues": [],
            "notices": [],
            "performances": [
                {
                    "performanceId": RUN_ID,
                    "performed": {"kind": "flow", "name": "review"},
                    "steps": 2,
                    "state": "waiting",
                    "outcome": "failed",
                    "step": "writer",
                    "seq": 1,
                    "runs": [RUN_ID],
                }
            ],
        },
        "a waiting performance with an outcome",
    ),
    (
        "logs-result.schema.json",
        {"run": SUMMARY, "log": [], "notices": [], "steps": [SUMMARY]},
        "logs naming one step as several",
    ),
    ("perform-result.schema.json", files("/etc/passwd"), "an absolute path"),
    ("perform-result.schema.json", files("C:/x.txt"), "a drive"),
    ("perform-result.schema.json", files("out\\x.txt"), "a backslash"),
    ("perform-result.schema.json", files("../outside.txt"), "a path that leaves with .."),
    ("perform-result.schema.json", files("a/../../b"), "a .. in the middle"),
    ("perform-result.schema.json", files(), "a files check with no paths"),
    ("perform-result.schema.json", files("a", "a"), "a repeated path"),
    (
        "perform-result.schema.json",
        {"run": changed(SUMMARY, effectCheck={"kind": "maybe"})},
        "an effect check that is neither none nor files",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(SUMMARY, effectCheck={"kind": "none", "paths": ["a"]})},
        "none with paths",
    ),
    (
        "sync-result.schema.json",
        {"edits": [], "files": [changed(MARKED, resolve="yes")], "notices": []},
        "resolve that isn't a boolean",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                **(
                    inner := {
                        "actor": "writer",
                        "runner": "scripted",
                        "stage": SUMMARY["stage"],
                        "effectCheck": {"kind": "none"},
                        "effects": {"write": [], "delete": [], "move": []},
                        "config": [HASH],
                        "workspace": {"kind": "theatre"},
                    }
                ),
                "step": "writer",
                "exits": LANDS,
                "visits": VISITS,
                "flow": "review",
                "start": "writer",
                "steps": [
                    {
                        **inner,
                        "step": "writer",
                        "exits": LANDS,
                        "visits": VISITS,
                        "flow": "nested",
                        "start": "writer",
                        "steps": [{**inner, "step": "writer", "exits": LANDS, "visits": VISITS}],
                    }
                ],
            }
        },
        "a step's rehearsal holding a flow of its own",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                **inner,
                "step": "writer",
                "exits": LANDS,
                "visits": VISITS,
                "flow": "review",
                "steps": [{**inner, "step": "writer", "exits": LANDS, "visits": VISITS}],
            }
        },
        "a flow's rehearsal that doesn't name its start",
    ),
    (
        "perform-result.schema.json",
        {"rehearsal": {"tool": {"name": "wait", "inputs": {}}, "references": {}}},
        "a tool's rehearsal with empty references",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                "tool": {"name": "wait", "inputs": {}},
                "references": {"for": {"input": "delay"}},
            }
        },
        "a rehearsal's reference to an input, which it shows resolved",
    ),
    (
        "perform-result.schema.json",
        {
            "rehearsal": {
                "tool": {"name": "wait", "inputs": {}},
                "step": "pause",
                "exits": LANDS,
                "role": "editor",
            }
        },
        "a tool step's rehearsal naming a role",
    ),
    (
        "perform-result.schema.json",
        {"rehearsal": {**inner, "role": "editor"}},
        "a rehearsal naming a role with no step",
    ),
    ("perform-request.schema.json", changed(PERFORM, actor="Tester"), "an actor in capitals"),
    ("perform-request.schema.json", changed(PERFORM, actor="1tester"), "an actor from a digit"),
    ("perform-request.schema.json", changed(PERFORM, actor="t" * 65), "an actor too long"),
    ("perform-request.schema.json", changed(PERFORM, runner="scripted"), "a runner: config's"),
    (
        "perform-request.schema.json",
        changed(PERFORM, options={"script": {"steps": []}}),
        "options: config's",
    ),
    (
        "perform-request.schema.json",
        changed(PERFORM, effectCheck={"kind": "none"}),
        "an effect check: config's",
    ),
    ("perform-request.schema.json", changed(PERFORM, instructions="x"), "instructions, renamed"),
    ("perform-request.schema.json", changed(PERFORM, argv=["sh"]), "an unknown field: argv"),
    (
        "perform-request.schema.json",
        changed(PERFORM, allow_unenforced_local_stage=True),
        "an unknown field: a policy value",
    ),
    ("perform-request.schema.json", changed(PERFORM, direction=None), "a null direction"),
    ("perform-result.schema.json", {}, "neither a run nor a rehearsal"),
    *(
        (
            "perform-result.schema.json",
            {"rehearsal": {"tool": {"name": "wait", "inputs": {}}, "passthrough": passing}},
            label,
        )
        for passing, label in (
            ({**PASSING, "names": ["1BAD"]}, "a pass-through name that isn't a variable's"),
            ({**PASSING, "names": ["A", "A"]}, "a pass-through name listed twice"),
            ({**PASSING, "set_by": "theatre.env"}, "a pass-through list's set_by, snake-cased"),
            ({**PASSING, "values": {"A": "x"}}, "a pass-through list holding values"),
            (
                {k: v for k, v in PASSING.items() if k != "unset"},
                "a pass-through list with no unset",
            ),
            (
                {k: v for k, v in PASSING.items() if k != "unmasked"},
                "a pass-through list with no unmasked",
            ),
            ({**PASSING, "source": "default"}, "a pass-through list's setBy on the default"),
            (
                {k: v for k, v in PASSING.items() if k != "setBy"},
                "a layer's pass-through list with no setBy",
            ),
        )
    ),
    (
        "perform-result.schema.json",
        {"run": SUMMARY, "rehearsal": {"actor": "tester"}},
        "both a run and a rehearsal",
    ),
    ("perform-update.schema.json", {"kind": "started"}, "started with no run id"),
    ("perform-update.schema.json", changed(EVENT, at="2026-10-12"), "an event with a bad time"),
    ("perform-update.schema.json", changed(EVENT, extra=1), "an unknown field in an update"),
    ("perform-result.schema.json", {"run": changed(SUMMARY, state="done")}, "an unknown state"),
    (
        "perform-result.schema.json",
        {"run": changed(SUMMARY, drop_startedAt=None)},
        "a summary missing a field",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [
                changed(
                    SUMMARY,
                    state="interrupted",
                    drop_endedAt=None,
                    drop_error=None,
                    drop_transcript=None,
                    drop_transcriptFormat=None,
                    drop_stderr=None,
                    drop_audit=None,
                )
            ],
            "notices": [],
        },
        "an interrupted run with an outcome",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, drop_endedAt=None)],
            "notices": [],
        },
        "an ended run without endedAt",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, drop_outcome=None)],
            "notices": [],
        },
        "an ended run without an outcome",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, drop_transcriptFormat=None)],
            "notices": [],
        },
        "a transcript without its format",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, drop_transcript=None)],
            "notices": [],
        },
        "a transcript format without a transcript",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, transcriptFormat="framed")],
            "notices": [],
        },
        "a transcript format the schema doesn't define",
    ),
    *[
        (
            "perform-result.schema.json",
            {"run": changed(SUMMARY, **{field: None})},
            f"a null {field}",
        )
        for field in (
            "outcome",
            "error",
            "endedAt",
            "transcript",
            "transcriptFormat",
            "stderr",
            "recording",
            "audit",
            "notices",
        )
    ],
    (
        "perform-result.schema.json",
        {"run": changed(SUMMARY, runner={"requested": "scripted", "reported": None})},
        "a null reported runner",
    ),
    ("status-request.schema.json", {"run": "0f8fad5"}, "a prefix shorter than 8"),
    ("status-request.schema.json", {"run": "0F8FAD5B"}, "a prefix in capitals"),
    ("status-request.schema.json", {"run": RUN_ID, "limit": 3}, "a run and a limit"),
    ("status-request.schema.json", {"limit": 0}, "a zero limit"),
    ("status-request.schema.json", {"verbose": True}, "an unknown field at the top"),
    ("logs-request.schema.json", {}, "logs with no run"),
    ("logs-request.schema.json", {"run": RUN_ID, "follow": "yes"}, "follow that isn't a boolean"),
    ("logs-result.schema.json", {"run": SUMMARY, "log": [{}], "notices": []}, "an empty event"),
    (
        "logs-result.schema.json",
        {"run": SUMMARY, "events": [EVENT], "notices": []},
        "the log under its old name, events",
    ),
    (
        "logs-result.schema.json",
        {"run": SUMMARY, "log": [{**LOGGED_NOTICE, "seq": 0}], "notices": []},
        "a logged notice with a seq",
    ),
    (
        "logs-update.schema.json",
        {**LOGGED_NOTICE, "kind": "notice"},
        "a recorded notice as a notice",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, notices=[])],
            "notices": [],
        },
        "a summary with an empty notices list",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [changed(SUMMARY, notices=[NOTICE["notice"]])],
            "notices": [],
        },
        "a recorded notice without its time",
    ),
    (
        "perform-result.schema.json",
        {
            "run": changed(
                SUMMARY,
                recording={"failedAt": 2, "notice": "run.silent", "error": RECORDING_ERROR},
            )
        },
        "a recording that names both a seq and a notice",
    ),
    (
        "perform-result.schema.json",
        {"run": changed(SUMMARY, recording={"error": RECORDING_ERROR})},
        "a recording that names neither",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [
                changed(
                    SUMMARY,
                    audit={
                        "outside": [OUTSIDE],
                        "error": {"code": "internal.unexpected", "problem": "p", "fix": "f"},
                    },
                )
            ],
            "notices": [],
        },
        "an audit with both findings and an error",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [],
            "runs": [
                changed(
                    SUMMARY,
                    state="running",
                    drop_outcome=None,
                    drop_error=None,
                    drop_endedAt=None,
                    drop_transcript=None,
                    drop_transcriptFormat=None,
                    drop_stderr=None,
                    audit={"outside": []},
                )
            ],
            "notices": [],
        },
        "a running run with an audit",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [PERF_ENDED_WITH(["keep"])],
            "runs": [],
            "notices": [],
        },
        "a settle naming a command that isn't accept or discard",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [{**SPLIT_OPEN, "outcome": "split"}],
            "runs": [],
            "notices": [],
        },
        "a split outcome with no ends",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [{k: v for k, v in SPLIT_OPEN.items() if k != "open"}],
            "runs": [],
            "notices": [],
        },
        "a split performance not saying what its branches left open",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [{**PERF_ENDED_WITH(["discard"]), "open": []}],
            "runs": [],
            "notices": [],
        },
        "open runs on a performance that isn't split",
    ),
    (
        "status-result.schema.json",
        {
            "questions": [],
            "cues": [],
            "performances": [
                {
                    **{
                        **PERF_ENDED_WITH(["discard"]),
                        "outcome": "split",
                        "ends": [
                            {
                                "outcome": "rejected",
                                "at": "2026-11-30T00:00:00Z",
                                "branch": "main",
                                "file": "e/a.jsonl",
                            },
                            {
                                "outcome": "failed",
                                "at": "2026-11-30T00:01:00Z",
                                "file": "e/b.jsonl",
                            },
                        ],
                    },
                    "outcome": "failed",
                }
            ],
            "runs": [],
            "notices": [],
        },
        "ends on a performance whose outcome isn't split",
    ),
    (
        "discard-result.schema.json",
        {"run": RUN_ID, "rehearsed": False, "notices": [], "discarded": [{"run": RUN_ID}]},
        "a discarded list of one run, which the run itself says",
    ),
]


@pytest.mark.parametrize(("schema", "value", "label"), REFUSED, ids=[r[2] for r in REFUSED])
def test_the_schema_refuses(schema: str, value: dict[str, Any], label: str) -> None:
    assert not is_valid(value, schema), label


ROLE_STARTED: dict[str, Any] = {
    "kind": "started",
    "runId": RUN_ID,
    "performanceId": RUN_ID,
    "step": "review",
    "seq": 2,
    "steps": 2,
    "actor": "claude-editor",
    "role": "editor",
}
"""A role's step starting: its agent and the role it holds (agent-roles design D5)."""


def test_a_role_steps_start_names_its_agent_and_role() -> None:
    assert is_valid(ROLE_STARTED, "perform-update.schema.json")


def test_a_tool_steps_start_names_no_role() -> None:
    started = {k: v for k, v in ROLE_STARTED.items() if k not in {"actor", "role"}}
    assert not is_valid({**started, "tool": "wait", "role": "editor"}, "perform-update.schema.json")


@pytest.mark.parametrize(
    ("taken", "valid"),
    [
        pytest.param(
            {"exit": "approve", "reason": "reads well", "by": "claude-editor", "role": "editor"},
            True,
            id="its agent took it, as the role",
        ),
        pytest.param({"exit": "timeout"}, True, id="troupe took it"),
        pytest.param({"exit": "approve", "by": "claude-editor"}, False, id="an agent with no role"),
        pytest.param({"exit": "approve", "role": "editor"}, False, id="a role with no agent"),
    ],
)
def test_an_exit_taken_names_its_agent_and_role_together(
    taken: dict[str, Any], valid: bool
) -> None:
    assert is_valid(taken, "exit-taken.schema.json") is valid
