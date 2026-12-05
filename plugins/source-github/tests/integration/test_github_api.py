"""The GitHub source's conversation with GitHub, against a stand-in for its GraphQL API (spec:
github-source, "The source talks to the endpoint's GraphQL API and nowhere else" and "GitHub's
failures map to the contract's errors"; signal-sources design D10)."""

import json
import socket
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from graphql_stand_in import (
    Answer,
    StandIn,
    check_run,
    checks_page,
    data,
    more_checks,
    pull_request,
    serving,
)
from troupe_plugin_sdk import source as s
from troupe_source_github import api
from troupe_source_github.repository import graphql_url
from troupe_source_github.transitions import MAX_CHECK_PAGES

TOKEN = "ghp-stand-in-token-0123456789"  # noqa: S105 - a stand-in value


@pytest.fixture
def github() -> Iterator[StandIn]:
    with serving() as stand_in:
        yield stand_in


def _query(github: StandIn, credential: str | None = TOKEN, endpoint: str | None = None) -> object:
    url = graphql_url(endpoint or github.endpoint)
    return api.query(url, "owner", "repo", 12, credential)


def _refusal(github: StandIn, answer: Answer) -> s.SourceError:
    github.answer = answer
    with pytest.raises(s.SourceError) as error:
        _query(github)
    return error.value


def test_one_query_goes_to_the_graphql_url_with_the_credential_as_a_bearer_token(
    github: StandIn,
) -> None:
    answered = _query(github)
    assert isinstance(answered, api.Answered)
    assert answered.data == data(pull_request())
    [request] = github.requests
    assert request.path == "/graphql"
    assert request.headers["Authorization"] == f"bearer {TOKEN}"
    assert request.headers["User-Agent"].startswith("troupe-source-github/")
    assert request.body["variables"] == {"owner": "owner", "name": "repo", "number": 12}
    assert "pullRequest(number: $number)" in request.body["query"]


def test_an_enterprise_endpoint_is_queried_at_api_graphql(github: StandIn) -> None:
    _query(github, endpoint=github.endpoint + "/api/v3")
    assert github.requests[0].path == "/api/graphql"


def test_with_no_credential_no_authorization_is_sent(github: StandIn) -> None:
    _query(github, credential=None)
    assert "Authorization" not in github.requests[0].headers


def test_a_refused_token_is_credential_refused(github: StandIn) -> None:
    error = _refusal(github, Answer(401, b"{}"))
    assert error.code == s.CREDENTIAL_REFUSED
    assert "refused the source's credential" in error.problem


def test_a_401_with_no_token_says_githubs_api_needs_one(github: StandIn) -> None:
    github.answer = Answer(401, b"{}")
    with pytest.raises(s.SourceError) as error:
        _query(github, credential=None)
    assert error.value.code == s.CREDENTIAL_REFUSED
    assert "needs a token" in error.value.problem


def test_the_answers_time_is_githubs_own(github: StandIn) -> None:
    answered = _query(github)
    assert isinstance(answered, api.Answered)
    assert s.INSTANT_PATTERN.match(answered.at)


@pytest.mark.parametrize(
    ("date", "at"),
    [
        ("Sat, 05 Dec 2026 10:31:07 GMT", "2026-12-05T10:31:07Z"),
        ("Sat, 05 Dec 2026 21:01:07 +1030", "2026-12-05T10:31:07Z"),
    ],
)
def test_githubs_date_header_is_the_answers_time(date: str, at: str) -> None:
    assert api.instant(date) == at


@pytest.mark.parametrize("date", [None, "", "not a date", "Sat, 05 Dec 2026 10:31:07"])
def test_with_no_usable_date_header_the_time_is_this_machines(date: str | None) -> None:
    assert s.INSTANT_PATTERN.match(api.instant(date))


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_a_redirect_isnt_followed_and_is_unavailable(github: StandIn, status: int) -> None:
    error = _refusal(github, Answer(status, b"", {"Location": github.endpoint + "/elsewhere"}))
    assert error.code == s.UNAVAILABLE
    assert error.details == {"status": status}
    assert [r.path for r in github.requests] == ["/graphql"]


@pytest.mark.parametrize("status", [403, 500, 502])
def test_another_status_is_unavailable_naming_it(github: StandIn, status: int) -> None:
    error = _refusal(github, Answer(status, b"{}"))
    assert error.code == s.UNAVAILABLE
    assert str(status) in error.problem
    assert error.details == {"status": status}


def test_a_not_found_error_is_not_found(github: StandIn) -> None:
    body = {"data": {"repository": None}, "errors": [{"type": "NOT_FOUND", "message": "no repo"}]}
    github.answer = Answer(200, json.dumps(body).encode())
    with pytest.raises(api.NotFound):
        _query(github)


def test_another_graphql_error_is_unavailable_with_its_message(github: StandIn) -> None:
    body = {"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]}
    error = _refusal(github, Answer(200, json.dumps(body).encode()))
    assert error.code == s.UNAVAILABLE
    assert "rate limit" in error.problem


@pytest.mark.parametrize("body", [b"not json", b"[]", b'{"nothing": 1}'])
def test_an_answer_that_isnt_graphqls_is_unavailable(github: StandIn, body: bytes) -> None:
    assert _refusal(github, Answer(200, body)).code == s.UNAVAILABLE


def test_an_answer_longer_than_the_limit_is_unavailable(github: StandIn) -> None:
    body = json.dumps({"data": {"x": "y" * api.MAX_ANSWER_BYTES}}).encode()
    assert _refusal(github, Answer(200, body)).code == s.UNAVAILABLE


def test_an_answer_that_isnt_http_is_unavailable() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]

        def answer_garbage() -> None:
            connection, _ = server.accept()
            with connection:
                connection.recv(65536)
                connection.sendall(b"garbage that isn't a status line\r\n\r\n")

        thread = threading.Thread(target=answer_garbage, daemon=True)
        thread.start()
        with pytest.raises(s.SourceError) as error:
            api.query(f"http://127.0.0.1:{port}/graphql", "owner", "repo", 12, None)
        thread.join()
    assert error.value.code == s.UNAVAILABLE


def test_an_answer_nested_too_deep_to_read_is_unavailable(github: StandIn) -> None:
    assert _refusal(github, Answer(200, b"[" * 200_000)).code == s.UNAVAILABLE


def test_no_answer_is_unavailable() -> None:
    with serving() as stand_in:
        endpoint = stand_in.endpoint
    with pytest.raises(s.SourceError) as error:
        api.query(graphql_url(endpoint), "owner", "repo", 12, None)
    assert error.value.code == s.UNAVAILABLE


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://localhost:8080",
        "http://LOCALHOST:8080",
        "http://127.0.0.1:8080",
        "http://127.0.0.2:8080",
        "http://[::1]:8080",
        "http://[0:0:0:0:0:0:0:1]:8080",
    ],
)
def test_a_loopback_endpoint_is_reached_without_the_proxy(endpoint: str) -> None:
    # spec: source-protocol, "An endpoint on the person's machine skips the proxy": any address
    # troupe accepts as loopback for plain http, not only the usual three.
    assert api.is_loopback(endpoint)
    assert api._opener(endpoint) is api._DIRECT


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://api.github.com",
        "http://10.0.0.1:8080",
        "http://localhost.example.com",
        "http://[::]:80",
    ],
)
def test_any_other_endpoint_uses_the_environments_proxy(endpoint: str) -> None:
    assert not api.is_loopback(endpoint)
    assert api._opener(endpoint) is api._OPENER


# Requirement: Every check on the last commit is read, up to a limit (spec: github-source)

PASSED = check_run("SUCCESS", required=True)
FAILED = check_run("FAILURE", required=True)


def _first_page(*, more: bool = True) -> object:
    return data(pull_request(commits=checks_page([PASSED], more=more, cursor="c1")))


def _contexts(answered: object) -> dict[str, Any]:
    pull = answered.data["repository"]["pullRequest"]  # type: ignore[attr-defined]
    contexts: dict[str, Any] = pull["commits"]["nodes"][0]["commit"]["statusCheckRollup"][
        "contexts"
    ]
    return contexts


def test_a_second_page_of_checks_is_read_after_the_first_pages_cursor(github: StandIn) -> None:
    github.answer_in_turn(_first_page(), more_checks([FAILED], more=False))
    contexts = _contexts(_query(github))
    assert contexts["nodes"] == [PASSED, FAILED]
    assert contexts["pageInfo"]["hasNextPage"] is False
    first, second = github.requests
    assert "after" not in first.body["variables"]
    assert second.body["variables"] == {
        "owner": "owner",
        "name": "repo",
        "number": 12,
        "after": "c1",
    }
    assert second.body["query"] == api.MORE_CONTEXTS
    assert second.headers["Authorization"] == f"bearer {TOKEN}"


def test_one_page_of_checks_is_one_request(github: StandIn) -> None:
    github.answer_in_turn(_first_page(more=False))
    _query(github)
    assert len(github.requests) == 1


def test_pages_stop_at_the_limit_still_saying_there_are_more(github: StandIn) -> None:
    pages = [
        more_checks([PASSED], more=True, cursor=f"c{n}") for n in range(2, MAX_CHECK_PAGES + 2)
    ]
    github.answer_in_turn(_first_page(), *pages)
    contexts = _contexts(_query(github))
    assert len(github.requests) == MAX_CHECK_PAGES
    assert len(contexts["nodes"]) == MAX_CHECK_PAGES
    assert contexts["pageInfo"]["hasNextPage"] is True


def test_a_last_commit_that_changes_between_pages_is_unavailable(github: StandIn) -> None:
    github.answer_in_turn(_first_page(), more_checks([FAILED], more=False, oid="def456"))
    with pytest.raises(s.SourceError) as error:
        _query(github)
    assert error.value.code == s.UNAVAILABLE
    assert "last commit changed while the source read its checks" in error.value.problem


def test_more_checks_with_no_cursor_is_unavailable(github: StandIn) -> None:
    github.answer_in_turn(data(pull_request(commits=checks_page([PASSED], more=True, cursor=""))))
    with pytest.raises(s.SourceError) as error:
        _query(github)
    assert "gave no cursor" in error.value.problem


def test_a_next_page_with_no_checks_is_unavailable(github: StandIn) -> None:
    github.answer_in_turn(
        _first_page(), {"repository": {"pullRequest": {"commits": {"nodes": []}}}}
    )
    with pytest.raises(s.SourceError) as error:
        _query(github)
    assert "next page of checks has no checks" in error.value.problem
