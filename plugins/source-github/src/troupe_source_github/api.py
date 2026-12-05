"""The GitHub source's one conversation with GitHub: a GraphQL query, over urllib, with no redirect
followed (spec: github-source, "The source talks to the endpoint's GraphQL API and nowhere else";
signal-sources design D10).

This is the only module that does network I/O. The credential goes only to the endpoint's GraphQL
URL, in the Authorization header; a redirect could carry it elsewhere, so none is followed. A proxy
the environment names is used, except for an endpoint on the person's own machine, which is reached
directly so the token never goes to a proxy over plain http (spec: source-protocol). GitHub's
failures map to the contract's errors: 401 is source.credential-refused, a repository or pull
request GitHub can't find is source.subject-not-found, and anything else is source.unavailable,
naming the HTTP status when there is one.
"""

import http.client
import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from importlib.metadata import version
from typing import Any

from troupe_plugin_sdk import source as s

TIMEOUT_SECONDS = 30.0
"""How long one request to GitHub may take, inside troupe's limit for a check."""

MAX_ANSWER_BYTES = 1024 * 1024
"""The most of GitHub's answer the source reads: one pull request's answer is a few kilobytes."""

QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    pullRequest(number: $number) {
      state
      isDraft
      merged
      createdAt
      author { login }
      mergedAt
      mergedBy { login }
      closedAt
      mergeable
      reviewDecision
      commits(last: 1) {
        nodes {
          commit {
            statusCheckRollup {
              contexts(first: 100) {
                pageInfo { hasNextPage }
                nodes {
                  __typename
                  ... on CheckRun { conclusion isRequired(pullRequestNumber: $number) }
                  ... on StatusContext { state isRequired(pullRequestNumber: $number) }
                }
              }
            }
          }
        }
      }
      readyEvents: timelineItems(last: 1, itemTypes: [READY_FOR_REVIEW_EVENT]) {
        nodes { ... on ReadyForReviewEvent { createdAt actor { login } } }
      }
      closeEvents: timelineItems(last: 1, itemTypes: [CLOSED_EVENT]) {
        nodes { ... on ClosedEvent { createdAt actor { login } } }
      }
    }
  }
}
"""
"""One query per check: everything D4 and D5 need about one pull request (design D10)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: Any, **__: Any) -> None:  # noqa: ANN401 - urllib's own signature
        return None  # urllib then raises the redirect as an HTTPError


_OPENER = urllib.request.build_opener(_NoRedirect())
"""Uses the proxy the environment names, as urllib reads it (HTTPS_PROXY, NO_PROXY and the rest)."""

_DIRECT = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))
"""Uses no proxy, for an endpoint on the person's own machine."""


def is_loopback(url: str) -> bool:
    """Whether ``url``'s host is ``localhost`` or a literal loopback address, as troupe decides
    when it allows plain http with a credential (troupe.core.runtimes.is_loopback, which a plugin
    can't import). No name is looked up."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _opener(url: str) -> urllib.request.OpenerDirector:
    return _DIRECT if is_loopback(url) else _OPENER


def _unavailable(problem: str, status: int | None = None) -> s.SourceError:
    known = status is not None and 100 <= status <= 599  # the contract's range for an HTTP status
    return s.SourceError(
        s.UNAVAILABLE,
        problem,
        "Check that the source's endpoint is GitHub's API and reachable from here, then try again.",
        {"status": status} if known else None,
    )


def _refused(credential: str | None) -> s.SourceError:
    if credential:
        return s.SourceError(
            s.CREDENTIAL_REFUSED,
            "GitHub refused the source's credential (HTTP 401).",
            "Set GITHUB_TOKEN to a token that's still valid, or run gh auth login again.",
        )
    return s.SourceError(
        s.CREDENTIAL_REFUSED,
        "GitHub's GraphQL API needs a token, even for a public repository, and the source was "
        "given none (HTTP 401).",
        "Set GITHUB_TOKEN to a token, or run gh auth login.",
    )


@dataclass(frozen=True)
class Answered:
    data: object
    """GraphQL's ``data``."""
    at: str
    """When GitHub answered, by its own clock (its Date header), as the contract writes instants:
    the time GitHub's other times are compared with. This machine's clock when it sent none."""


def query(url: str, owner: str, name: str, number: int, credential: str | None) -> Answered:
    """GraphQL's answer to QUERY about ``owner/name``'s pull request ``number``, asked at
    ``url``. Raises SourceError for anything that isn't an answer."""
    body = json.dumps(
        {"query": QUERY, "variables": {"owner": owner, "name": name, "number": number}}
    ).encode()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"troupe-source-github/{version('troupe-source-github')}",
    }
    if credential:
        headers["Authorization"] = f"bearer {credential}"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310 - the endpoint is http or https, checked by troupe
    try:
        with _opener(url).open(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_ANSWER_BYTES + 1)
            date = response.headers.get("Date")
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        if status == 401:
            raise _refused(credential) from None
        if 300 <= status < 400:
            raise _unavailable(
                f"GitHub's API answered with a redirect (HTTP {status}), which the source doesn't "
                "follow: a redirect could carry its credential elsewhere.",
                status,
            ) from None
        raise _unavailable(f"GitHub's API answered HTTP {status}.", status) from None
    except http.client.HTTPException as error:
        raise _unavailable(f"GitHub's API sent an answer that isn't HTTP: {error!r}.") from None
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        reason = getattr(error, "reason", error)
        raise _unavailable(f"The source couldn't reach GitHub's API: {reason}.") from None
    if len(raw) > MAX_ANSWER_BYTES:
        raise _unavailable(f"GitHub's answer is longer than {MAX_ANSWER_BYTES} bytes.")
    return Answered(_data(raw), instant(date))


def instant(date: str | None) -> str:
    """GitHub's Date header as an instant, or this machine's clock when it's missing or can't be
    read."""
    when: datetime | None = None
    if date:
        try:
            when = parsedate_to_datetime(date)
        except TypeError, ValueError:
            when = None
    if when is None or when.tzinfo is None:
        when = datetime.now(UTC)
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _data(raw: bytes) -> object:
    try:
        answer = json.loads(raw)
    except ValueError, UnicodeDecodeError, RecursionError:
        raise _unavailable("GitHub's answer isn't JSON.") from None
    if not isinstance(answer, dict):
        raise _unavailable("GitHub's answer isn't a GraphQL response.")
    errors = answer.get("errors")
    if errors:
        types = (
            [e.get("type") for e in errors if isinstance(e, dict)]
            if isinstance(errors, list)
            else []
        )
        if "NOT_FOUND" in types:
            raise NotFound
        messages = [str(e.get("message")) for e in errors if isinstance(e, dict)][:3]
        raise _unavailable(f"GitHub's API refused the query: {'; '.join(messages) or errors}.")
    if "data" not in answer:
        raise _unavailable("GitHub's answer has no data.")
    return answer["data"]


class NotFound(Exception):  # noqa: N818 - GitHub's own word for it
    """GitHub said NOT_FOUND: the caller names the subject."""
