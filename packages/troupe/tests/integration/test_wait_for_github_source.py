"""The checker a wait-for uses, against the real GitHub source process and a stand-in for GitHub's
GraphQL API on this machine (wait-for design D2; task 2.3): what a performance's check sends and
records, reached and not yet, with the endpoint and the token from the environment as a person
would set them. Nothing reaches GitHub."""

import asyncio
import zoneinfo
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from graphql_stand_in import StandIn, data, event, pull_request, serving
from troupe.core.sources.observe import Asked, CheckFailed, Observation, checker

TOKEN = "ghp_" + "t" * 36
NOW = datetime(2026, 12, 5, 10, 42, tzinfo=UTC)
UTC_ZONE = zoneinfo.ZoneInfo("UTC")


@pytest.fixture
def stand_in() -> Iterator[StandIn]:
    with serving() as served:
        yield served


def _check(stand_in: StandIn, asked: Asked) -> Observation | CheckFailed:
    env = {"TROUPE_SOURCE_GITHUB_ENDPOINT": stand_in.endpoint, "GITHUB_TOKEN": TOKEN}
    # The stand-in's host is the source's web host, as github.com is for api.github.com.
    remotes = {"origin": "git@127.0.0.1:troupe-run/troupe.git"}
    return asyncio.run(checker({}, env, remotes.get)(asked))


def test_a_merged_pull_request_is_observed_reached_with_who_and_when(stand_in: StandIn) -> None:
    stand_in.answer_data(
        data(
            pull_request(
                state="MERGED",
                merged=True,
                mergedAt="2026-12-05T10:31:00Z",
                mergedBy={"login": "ada"},
            ),
            "troupe-run/troupe",
        )
    )
    found = _check(stand_in, Asked("github", 12, "merged", "troupe-run/troupe"))
    assert isinstance(found, Observation), found
    assert found.reached
    assert found.subject == {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"}
    assert found.event == {
        "transition": "merged",
        "at": "2026-12-05T10:31:00Z",
        "by": {"name": "ada"},
    }
    [request] = stand_in.requests
    assert request.headers["Authorization"] == f"bearer {TOKEN}"
    assert request.body["variables"]["number"] == 12


def test_an_open_pull_request_is_not_yet_and_the_origin_remote_names_the_repository(
    stand_in: StandIn,
) -> None:
    stand_in.answer_data(data(pull_request(closeEvents=event("2026-12-05T09:30:00Z")), "t/t"))
    found = _check(stand_in, Asked("github", 12, "merged"))
    assert isinstance(found, Observation), found
    assert (found.outcome, found.state["status"]) == ("not-yet", "open")
    [request] = stand_in.requests
    assert (request.body["variables"]["owner"], request.body["variables"]["name"]) == (
        "troupe-run",
        "troupe",
    )


def test_a_pull_request_that_isn_t_there_is_a_subject_failure(stand_in: StandIn) -> None:
    stand_in.answer_data(data(None))
    found = _check(stand_in, Asked("github", 999, "merged", "troupe-run/troupe"))
    assert isinstance(found, CheckFailed), found
    assert found.kind == "subject"
    assert found.error.details["error"]["code"] == "source.subject-not-found"


@pytest.mark.parametrize("status", [401, 502], ids=["refused", "unavailable"])
def test_a_github_error_body_holding_the_token_reaches_neither_the_error_nor_the_notice(
    stand_in: StandIn, status: int
) -> None:
    """GitHub's error body repeating the token reaches nothing a wait-for records or says: the
    source names the failure without the body, and the host masks the credential in all it
    reads from the source besides (signal-sources' tests; wait-for design D7; task 7.1)."""
    import json

    from graphql_stand_in import Answer
    from troupe.core.tools import inputs, wait_for

    stand_in.answer = Answer(status, json.dumps({"message": f"Bad credentials: {TOKEN}"}).encode())
    asked = Asked("github", 12, "merged", "troupe-run/troupe")
    found = _check(stand_in, asked)
    assert isinstance(found, CheckFailed), found
    assert found.kind == "operational"
    given = {"source": "github", "pr": 12, "transition": "merged", "repo": "troupe-run/troupe"}
    question = wait_for.asked(inputs("wait-for", given, NOW, lambda: UTC_ZONE))
    notice = wait_for.not_checked(question, found)
    assert TOKEN not in json.dumps(found.error.to_data())
    assert TOKEN not in json.dumps(notice.to_data())
