"""What a rehearsed tool step would resolve as it starts, on the wire: its step id, an ask's role
and time limit, a wait-for's source and time limit, accepted and refused alike by perform-result's
schema and by the client message (rehearse-every-cue design D5; flow-steps-map design D5)."""

from typing import Any

import pytest

from client_schemas import is_valid
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

ASK = {"name": "ask", "inputs": {}}
WAIT_FOR = {"name": "wait-for", "inputs": {}}
TO = {"role": "director", "source": "default"}
LIMIT = {"timeout": 7200, "timeoutSource": "step"}
"""A tool step's rehearsed limit: its deadline takes its timeout exit (step-exits design D9)."""
SOURCE: dict[str, Any] = {
    "name": "github",
    "endpoint": {"value": "https://api.github.com", "source": "default"},
    "repository": {"value": "https://github.com/troupe-run/troupe.git", "source": "remote"},
    "credential": {
        "env": {"value": "GITHUB_TOKEN", "source": "default"},
        "set": False,
        "login": {"value": "gh", "source": "default"},
    },
}
NOTICE = {
    "would": "fail",
    "notice": {
        "code": "wait-for.no-such-pr",
        "problem": "wait-for can't wait for PR #12: there's no origin.",
        "fix": "Add one.",
        "details": {"source": "github", "pr": 12, "error": "source.no-remote"},
    },
}
ACTOR: dict[str, Any] = {
    "actor": "writer",
    "runner": "scripted",
    "stage": {
        "name": "local",
        "effects": "unenforced",
        "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
    },
    "effectCheck": {"kind": "none"},
    "effects": {"write": [], "delete": [], "move": []},
    "config": ["sha256:" + "ab" * 32],
    "workspace": {"kind": "theatre"},
}

ENDS: dict[str, Any] = {"ends": "failed"}
LANDS: dict[str, Any] = {"done": {"lands": True}, "failed": ENDS, "timeout": ENDS}
"""A last step's exits, as its rehearsal names them with its id (flow-steps-map design D5)."""


VISITS: dict[str, Any] = {"limit": 10, "source": "default"}
"""A step's visit limit, as its rehearsal names it with its id (step-loops design D7)."""


PERSON: dict[str, Any] = {
    "role": "editor",
    "holders": ["sam"],
    "config": ["sha256:" + "ab" * 32],
    "step": "review",
    "exits": {"approve": {"lands": True}, "failed": ENDS, "timeout": ENDS},
    "visits": VISITS,
}
"""A person's step told nothing, with no deadline, as its rehearsal shows it (person-steps D8)."""


def goes_on(to: str) -> dict[str, Any]:
    """A step's exits when its done exit goes on to the step ``to``."""
    return {**LANDS, "done": {"step": to}}


ACCEPTED: list[tuple[dict[str, Any], str]] = [
    ({"tool": ASK, "to": TO}, "an ask with its role"),
    (
        {
            "tool": ASK,
            "to": TO,
            "timeout": LIMIT,
            "step": "check",
            "exits": LANDS,
            "visits": VISITS,
        },
        "an ask with a limit and an id",
    ),
    (
        {"tool": ASK, "to": {"role": "director", "source": "theatre"}, "timeout": LIMIT},
        "an ask's role from the theatre",
    ),
    ({"tool": WAIT_FOR, "source": SOURCE}, "a wait-for with its source"),
    ({"tool": WAIT_FOR, "source": SOURCE, "timeout": LIMIT}, "a wait-for with a limit"),
    (
        {"tool": WAIT_FOR, "source": {"name": "github", "notice": NOTICE}},
        "a wait-for whose settings can't be read, with the notice it would pause or fail with",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {
                **SOURCE,
                "credential": {
                    "env": {"namedBy": "TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV", "source": "env"},
                    "set": True,
                },
            },
        },
        "a credential variable the environment named, by the variable that named it",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {**SOURCE, "credential": {"login": SOURCE["credential"]["login"]}},
        },
        "a credential from a login alone",
    ),
    (
        {"tool": {"name": "wait", "inputs": {}}, "step": "pause", "exits": LANDS, "visits": VISITS},
        "a wait with its id",
    ),
    (
        {
            "tool": {"name": "wait", "inputs": {}},
            "step": "pause",
            "next": "write",
            "exits": goes_on("write"),
            "visits": VISITS,
        },
        "a wait with its id and the step it goes on to",
    ),
    (
        {"tool": WAIT_FOR, "source": {}},
        "a wait-for whose source an earlier step's output names, so nothing else is shown",
    ),
    (ACTOR, "an actor's step"),
    (
        {**ACTOR, "step": "write", "next": "review", "exits": goes_on("review"), "visits": VISITS},
        "an actor's step with its id and next",
    ),
    (PERSON, "a person's step told nothing"),
    ({**PERSON, "timeout": LIMIT}, "a person's step with its deadline"),
    (
        {**PERSON, "holders": [], "direction": {"hash": PERSON["config"][0], "length": 9}},
        "a person's step anyone may do, told something",
    ),
]

REFUSED: list[tuple[dict[str, Any], str]] = [
    ({"tool": ASK}, "an ask with no role"),
    ({"tool": WAIT_FOR}, "a wait-for with no source"),
    ({"tool": {"name": "wait", "inputs": {}}, "to": TO}, "a role on a wait"),
    ({"tool": {"name": "wait", "inputs": {}}, "source": SOURCE}, "a source on a wait"),
    ({"tool": {"name": "wait", "inputs": {}}, "timeout": LIMIT}, "a limit on a wait"),
    ({"tool": ASK, "to": TO, "source": SOURCE}, "a source on an ask"),
    ({"tool": WAIT_FOR, "source": SOURCE, "to": TO}, "a role on a wait-for"),
    ({"tool": {"name": "wait", "inputs": {}}, "id": "pause"}, "an id, which step replaced"),
    ({"tool": {"name": "wait", "inputs": {}}, "step": "pause"}, "a step's id without its exits"),
    ({"tool": {"name": "wait", "inputs": {}}, "exits": LANDS}, "exits without the step's id"),
    (
        {"tool": {"name": "wait", "inputs": {}}, "step": "pause", "exits": LANDS},
        "a step's id and exits without its visit limit",
    ),
    (
        {"tool": {"name": "wait", "inputs": {}}, "visits": VISITS},
        "a visit limit without the step's id",
    ),
    ({**ACTOR, "timeout": LIMIT}, "a limit on an actor's step"),
    ({"tool": ASK, "to": {"role": "director", "source": "call"}}, "a role from a call"),
    ({"tool": ASK, "to": TO, "timeout": {**LIMIT, "timeout": 0}}, "a limit of no time"),
    (
        {"tool": ASK, "to": TO, "timeout": {**LIMIT, "until": "2026-12-13T09:00:00+00:00"}},
        "a limit with a deadline",
    ),
    (
        {"tool": ASK, "to": TO, "timeout": {**LIMIT, "onTimeout": "fail"}},
        "a limit with an onTimeout",
    ),
    (
        {"tool": WAIT_FOR, "source": {**SOURCE, "credential": {}}},
        "a credential that names nothing",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {**SOURCE, "credential": {"env": SOURCE["credential"]["env"]}},
        },
        "a credential variable without whether it's set",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {
                **SOURCE,
                "credential": {"env": {"value": "GITHUB_TOKEN", "source": "env"}, "set": True},
            },
        },
        "a variable the environment named, shown by name",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {**SOURCE, "credential": {**SOURCE["credential"], "value": "ghp_x"}},
        },
        "a credential's value",
    ),
    (
        {"tool": WAIT_FOR, "source": {**SOURCE, "repository": {"value": "a/b", "source": "env"}}},
        "a repository from the environment",
    ),
    (
        {"tool": WAIT_FOR, "source": {**SOURCE, "notice": {**NOTICE, "would": "wait"}}},
        "a notice that would neither fail nor pause",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {
                **SOURCE,
                "credential": {"login": {"value": "git", "source": "default"}},
            },
        },
        "a login tool other than gh",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {
                **SOURCE,
                "credential": {
                    "env": {
                        "value": "GITHUB_TOKEN",
                        "namedBy": "TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV",
                        "source": "env",
                    },
                    "set": True,
                },
            },
        },
        "a credential variable shown both by name and by what named it",
    ),
    (
        {
            "tool": WAIT_FOR,
            "source": {**SOURCE, "credential": {"env": {"source": "default"}, "set": True}},
        },
        "a credential variable shown neither way",
    ),
    (
        {"tool": WAIT_FOR, "source": {"endpoint": SOURCE["endpoint"]}},
        "a source shown without its name",
    ),
    (
        {"tool": WAIT_FOR, "source": {"notice": NOTICE}},
        "a notice from a source with no name",
    ),
    ({**ACTOR, "workspace": {"kind": "theatre", "base": "ab" * 20}}, "a base on the theatre"),
    ({**PERSON, "workspace": {"kind": "theatre"}}, "a person's step with a workspace"),
    ({**PERSON, "character": {"hash": PERSON["config"][0], "length": 9}}, "a person's character"),
    ({k: v for k, v in PERSON.items() if k != "config"}, "a person's step with no config"),
    ({**PERSON, "holders": ["Sam"]}, "a holder who isn't a handle"),
    ({**PERSON, "to": TO}, "a role to ask on a person's step"),
]


SAYS: dict[str, str] = {
    "an ask with no role": "rehearsal: has to exactly when its tool is ask",
    "a wait-for with no source": "rehearsal: has source exactly when its tool is wait-for",
    "a role on a wait": "rehearsal: has to exactly when its tool is ask",
    "a source on a wait": "rehearsal: has source exactly when its tool is wait-for",
    "a limit on a wait": "rehearsal: has timeout only when its tool is ask or wait-for",
    "a source on an ask": "rehearsal: has source exactly when its tool is wait-for",
    "a role on a wait-for": "rehearsal: has to exactly when its tool is ask",
    "an id, which step replaced": "rehearsal: unknown field(s) 'id'",
    "a step's id without its exits": "rehearsal: a step's id and its exits are present together",
    "exits without the step's id": "rehearsal: a step's id and its exits are present together",
    "a step's id and exits without its visit limit": (
        "rehearsal: a step's id and its visit limit are present together"
    ),
    "a visit limit without the step's id": (
        "rehearsal: a step's id and its visit limit are present together"
    ),
    "a limit on an actor's step": "rehearsal: only a tool's rehearsal has to, timeout and source",
    "a role from a call": "rehearsal.to.source: must be one of",
    "a limit of no time": "rehearsal.timeout.timeout: must be at least 1",
    "a limit with a deadline": "rehearsal.timeout: unknown field(s) 'until'",
    "a limit with an onTimeout": "rehearsal.timeout: unknown field(s) 'onTimeout'",
    "a credential that names nothing": (
        "rehearsal.source.credential: names a variable, a login or both"
    ),
    "a credential variable without whether it's set": (
        "rehearsal.source.credential: holds set exactly when it holds env"
    ),
    "a variable the environment named, shown by name": (
        "rehearsal.source.credential.env: holds namedBy exactly when its source is env"
    ),
    "a credential's value": "rehearsal.source.credential: unknown field(s) 'value'",
    "a repository from the environment": "rehearsal.source.repository.source: must be one of",
    "a notice that would neither fail nor pause": "rehearsal.source.notice.would: must be one of",
    "a login tool other than gh": "rehearsal.source.credential.login: is gh",
    "a credential variable shown both by name and by what named it": (
        "rehearsal.source.credential.env: holds exactly one of value and namedBy"
    ),
    "a credential variable shown neither way": (
        "rehearsal.source.credential.env: holds exactly one of value and namedBy"
    ),
    "a source shown without its name": (
        "rehearsal.source: names its source when it shows anything else"
    ),
    "a notice from a source with no name": (
        "rehearsal.source: names its source when it shows anything else"
    ),
    "a base on the theatre": "rehearsal.workspace: base is present exactly when kind is worktree",
    "a person's step with a workspace": (
        "rehearsal: a person's step's rehearsal has no actor, runner, workspace or tool"
    ),
    "a person's character": (
        "rehearsal: a person's step's rehearsal has no actor, runner, workspace or tool"
    ),
    "a person's step with no config": (
        "rehearsal: a person's step's rehearsal names its role and its config"
    ),
    "a holder who isn't a handle": "rehearsal.holders[0]: must be a person's handle",
    "a role to ask on a person's step": "rehearsal: only a tool's rehearsal has to, timeout and",
}
"""What the message says when it refuses each, so a refusal for some other reason (a fixture that
was never valid) fails the test rather than passing it."""


@pytest.mark.parametrize(("rehearsal", "label"), ACCEPTED, ids=[label for _, label in ACCEPTED])
def test_the_schema_and_the_message_accept(rehearsal: dict[str, Any], label: str) -> None:
    data = {"rehearsal": rehearsal}
    assert is_valid(data, "perform-result.schema.json"), label
    assert m.PerformResult.from_data(data).to_data() == data


@pytest.mark.parametrize(("rehearsal", "label"), REFUSED, ids=[label for _, label in REFUSED])
def test_the_schema_and_the_message_refuse(rehearsal: dict[str, Any], label: str) -> None:
    data = {"rehearsal": rehearsal}
    assert not is_valid(data, "perform-result.schema.json"), label
    with pytest.raises(ProtocolError) as refused:
        m.PerformResult.from_data(data)
    assert str(refused.value).startswith("PerformResult." + SAYS[label]), str(refused.value)
