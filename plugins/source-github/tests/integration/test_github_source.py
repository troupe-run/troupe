"""The GitHub source as troupe runs it: a process speaking the source contract on its standard
input and output, against a stand-in for GitHub's GraphQL API (spec: github-source,
source-protocol)."""

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from typing import Any

import pytest

from graphql_stand_in import StandIn, pull_request, serving
from troupe_plugin_sdk import source as s

TOKEN = "ghp-stand-in-token-0123456789"  # noqa: S105 - a stand-in value


@pytest.fixture
def github() -> Iterator[StandIn]:
    with serving() as stand_in:
        yield stand_in


def _converse(
    github: StandIn,
    check: dict[str, Any],
    credential: str | None = TOKEN,
    environment: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """initialize, one source/check and shutdown, sent at once; the answers, in order."""
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersions": [0],
                "host": {"name": "test", "version": "1"},
                "connection": {"endpoint": github.endpoint, "credential": credential is not None},
            },
        },
        {"jsonrpc": "2.0", "id": 2, "method": "source/check", "params": check},
        {"jsonrpc": "2.0", "id": 3, "method": "shutdown", "params": {}},
    ]
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
    env.update(environment or {})
    if credential is not None:
        env[s.CREDENTIAL_VARIABLE] = credential
    done = subprocess.run(
        [sys.executable, "-m", "troupe_source_github"],
        input="".join(json.dumps(r) + "\n" for r in requests).encode(),
        capture_output=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    return [json.loads(line) for line in done.stdout.splitlines()]


def test_the_handshake_names_every_transition(github: StandIn) -> None:
    [handshake, _, _] = _converse(
        github, {"subject": {"number": 12, "repo": "o/r"}, "transition": "opened"}
    )
    result = s.InitializeResult.from_data(handshake["result"])
    assert result.source.name == "github"
    assert result.transitions == list(s.TRANSITIONS)


def test_a_check_by_remote_is_answered_about_the_repository_it_names(github: StandIn) -> None:
    github.answer_pull(
        pull_request(
            state="MERGED", merged=True, mergedAt="2026-12-05T10:31:00Z", mergedBy={"login": "ada"}
        )
    )
    remote = "git@127.0.0.1:troupe-run/troupe.git"
    [_, answer, shutdown] = _converse(
        github, {"subject": {"number": 12, "remote": remote}, "transition": "merged"}
    )
    result = s.CheckResult.from_data(answer["result"])
    assert result.outcome == "reached"
    assert result.event is not None
    assert result.event.by == s.Actor("ada")
    assert github.requests[0].body["variables"] == {
        "owner": "troupe-run",
        "name": "troupe",
        "number": 12,
    }
    assert shutdown["result"] == {}


def test_a_remote_on_another_host_is_repo_unknown(github: StandIn) -> None:
    remote = "https://gitlab.com/troupe-run/troupe.git"
    [_, answer, _] = _converse(
        github, {"subject": {"number": 12, "remote": remote}, "transition": "merged"}
    )
    assert answer["error"]["data"]["code"] == s.REPO_UNKNOWN
    assert github.requests == []


def test_a_pull_request_that_doesnt_exist_is_subject_not_found(github: StandIn) -> None:
    github.answer_pull(None)
    [_, answer, _] = _converse(
        github,
        {"subject": {"number": 99999, "repo": "o/r"}, "transition": "merged"},
        credential=None,
    )
    assert answer["error"]["data"]["code"] == s.SUBJECT_NOT_FOUND
    assert "Authorization" not in github.requests[0].headers


def test_no_message_holds_the_credential(github: StandIn) -> None:
    answers = _converse(github, {"subject": {"number": 12, "repo": "o/r"}, "transition": "ready"})
    assert TOKEN not in json.dumps(answers)
    assert github.requests[0].headers["Authorization"] == f"bearer {TOKEN}"


def test_an_endpoint_on_this_machine_is_reached_without_the_proxy(github: StandIn) -> None:
    # spec: source-protocol, "An endpoint on the person's machine skips the proxy"
    with serving() as proxy:
        names = ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")
        [_, answer, _] = _converse(
            github,
            {
                "subject": {"kind": "pull-request", "number": 12, "repo": "owner/repo"},
                "transition": "opened",
            },
            environment=dict.fromkeys(names, proxy.endpoint),
        )
        assert answer["result"]["outcome"] == "reached"
        assert len(github.requests) == 1
        assert proxy.requests == []
