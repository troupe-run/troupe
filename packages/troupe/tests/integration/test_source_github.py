"""The GitHub source through core, pointed at a stand-in for GitHub's GraphQL API: the conformance
suite, and a check from config to answer (spec: source-protocol, "Any source can be checked for
conformance"; github-source, "The GitHub source passes the conformance suite"; sources)."""

import asyncio
from collections.abc import Iterator

import pytest

from graphql_stand_in import StandIn, pull_request, serving
from troupe.core import sources
from troupe.core.sources import conformance, host
from troupe_plugin_sdk import source as s

TOKEN = "ghp-stand-in-token-0123456789"  # noqa: S105 - a stand-in value, checked for where it goes
MERGED = s.CheckParams(subject=s.Subject(number=12, repo="owner/repo"), transition="merged")


@pytest.fixture
def github() -> Iterator[StandIn]:
    with serving() as stand_in:
        yield stand_in


def test_the_github_source_conforms(github: StandIn) -> None:
    command = host.command_for("github", {})
    checks = asyncio.run(
        conformance.check_source(command, github.endpoint, MERGED, credential=TOKEN)
    )
    assert {check.name: check.problem for check in checks if not check.passed} == {}
    assert len(checks) == 9


def test_a_check_from_config_to_answer(github: StandIn) -> None:
    github.answer_pull(
        pull_request(
            state="MERGED", merged=True, mergedAt="2026-12-05T10:31:00Z", mergedBy={"login": "ada"}
        )
    )
    env = {"TROUPE_SOURCE_GITHUB_ENDPOINT": github.endpoint, "GITHUB_TOKEN": TOKEN}
    resolved = sources.resolve("github", {}, env)
    credential = sources.credential(resolved, env)
    sent: list[dict[str, object]] = []
    result = asyncio.run(
        host.check(
            resolved.name,
            resolved.endpoint.value,
            MERGED,
            command=host.command_for(resolved.name, env),
            credential=credential,
            on_message=lambda direction, message: sent.append(dict(message)),
        )
    )
    assert result.outcome == "reached"
    assert result.event == s.Event(
        transition="merged", at="2026-12-05T10:31:00Z", by=s.Actor("ada")
    )
    assert github.requests[0].headers["Authorization"] == f"bearer {TOKEN}"
    assert TOKEN not in repr(sent)
