"""Helpers that test_client_messages.py shares with other test modules."""

from typing import Any

from hypothesis import strategies as st

# A run summary carries what its state knows (spec: client-protocol; omit-nulls design D3).

ENDED_SUMMARY: dict[str, Any] = {
    "runId": "0f8fad5b-d9cb-469f-a165-70867728950e",
    "performanceId": "7a1c0d2e-0000-4000-8000-00000000000a",
    "step": "tester",
    "seq": 1,
    "actor": "tester",
    "startedBy": {"kind": "unknown"},
    "runner": {"requested": "scripted", "reported": {"name": "scripted", "version": "0"}},
    "stage": {"name": "docker", "effects": "enforced"},
    "effectCheck": {"kind": "none"},
    "workspace": {"kind": "theatre"},
    "state": "ended",
    "outcome": "failed",
    "error": {
        "code": "run.error-result",
        "problem": "p",
        "fix": "f",
        "details": {"reason": "other", "message": "m"},
    },
    "events": 1,
    "startedAt": "2026-10-13T00:00:00.000Z",
    "endedAt": "2026-10-13T00:00:01.000Z",
    "transcript": "sha256:" + "a" * 64,
    "transcriptFormat": "native",
    "stderr": "sha256:" + "b" * 64,
    "audit": {"outside": []},
    "recording": {
        "failedAt": 0,
        "error": {
            "code": "run.error-result",
            "problem": "p",
            "fix": "f",
            "details": {"reason": "other", "message": "m"},
        },
    },
}


HOLDERS: st.SearchStrategy[list[str]] = st.lists(
    st.sampled_from(["ada", "lee", "sam"]), unique=True, max_size=3
).map(sorted)
"""A role's holders, by handle in handle order (status-holders design D3)."""


def open_questions(
    ids: st.SearchStrategy[str], times: st.SearchStrategy[str]
) -> st.SearchStrategy[dict[str, Any]]:
    """Status's open question (spec: client-protocol, "Status and perform's updates carry an open
    question")."""
    asked = st.fixed_dictionaries(
        {
            "performance": ids,
            "run": ids,
            "performed": st.just({"kind": "flow", "name": "review"}),
            "step": st.sampled_from(["write", "review", "confirm"]),
            "seq": st.integers(1, 3),
            "steps": st.integers(3, 5),
            "to": st.just("director"),
            "holders": HOLDERS,
            "yours": st.booleans(),
            "headline": st.sampled_from(["Ship it?", "Keep the v1 flag?"]),
            "askedAt": times,
        }
    )
    # A question with a time limit carries its deadline, what happens then, and whether it's
    # overdue, all three together (spec: client-protocol, "Status's open question carries its
    # limit").
    limit: st.SearchStrategy[dict[str, Any]] = st.one_of(
        st.just({}),
        st.fixed_dictionaries(
            {
                "until": st.sampled_from(
                    ["2026-12-11T21:00:00+11:00", "2026-12-10T22:00:00+00:00"]
                ),
                "onTimeout": st.sampled_from(["recommendation", "fail"]),
                "overdue": st.booleans(),
            }
        ),
    )
    return st.builds(lambda a, b: {**a, **b}, asked, limit)
