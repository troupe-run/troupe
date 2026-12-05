"""A stand-in for GitHub's GraphQL API, and canned answers about one pull request (spec:
github-source). It serves on a loopback port, records each request, and answers with whatever the
test set: a pull request's data, an HTTP status, a redirect, or raw bytes.
"""

import copy
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

CREATED = "2026-12-05T09:00:00Z"


def pull_request(**fields: Any) -> dict[str, Any]:  # noqa: ANN401 - GraphQL fields
    """An open pull request that was never a draft, as QUERY returns it, with ``fields`` set."""
    pull: dict[str, Any] = {
        "state": "OPEN",
        "isDraft": False,
        "merged": False,
        "createdAt": CREATED,
        "author": {"login": "grace"},
        "mergedAt": None,
        "mergedBy": None,
        "closedAt": None,
        "mergeable": "MERGEABLE",
        "reviewDecision": None,
        "commits": {"nodes": [{"commit": {"statusCheckRollup": None}}]},
        "readyEvents": {"nodes": []},
        "closeEvents": {"nodes": []},
    }
    pull.update(fields)
    return pull


def checks(*contexts: dict[str, Any]) -> dict[str, Any]:
    """The ``commits`` field for a last commit with these check contexts."""
    return checks_page(list(contexts), more=False)


def checks_page(contexts: list[dict[str, Any]], *, more: bool) -> dict[str, Any]:
    """The ``commits`` field for a last commit with these contexts, ``more`` on further pages."""
    page = {"pageInfo": {"hasNextPage": more}, "nodes": contexts}
    return {"nodes": [{"commit": {"statusCheckRollup": {"contexts": page}}}]}


def check_run(conclusion: str | None, *, required: bool) -> dict[str, Any]:
    return {"__typename": "CheckRun", "conclusion": conclusion, "isRequired": required}


def status(state: str, *, required: bool) -> dict[str, Any]:
    return {"__typename": "StatusContext", "state": state, "isRequired": required}


def event(at: str, login: str | None = "ada") -> dict[str, Any]:
    """A timeline item's nodes, holding one event at ``at`` by ``login``."""
    return {"nodes": [{"createdAt": at, "actor": {"login": login} if login else None}]}


def data(pull: dict[str, Any] | None, name_with_owner: str = "owner/repo") -> dict[str, Any]:
    """GraphQL's ``data`` for the query, holding ``pull`` (None: no such pull request)."""
    return {"repository": {"nameWithOwner": name_with_owner, "pullRequest": pull}}


@dataclass
class Answer:
    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Request:
    path: str
    headers: dict[str, str]
    body: dict[str, Any]


class StandIn:
    """The running stand-in: set ``answer`` (or ``pull``), read ``requests``."""

    def __init__(self) -> None:
        self.server: ThreadingHTTPServer | None = None
        self.requests: list[Request] = []
        self.answer = Answer(200, json.dumps({"data": data(pull_request())}).encode())

    @property
    def endpoint(self) -> str:
        if self.server is None:
            msg = "the stand-in isn't serving"
            raise RuntimeError(msg)
        host, port = self.server.server_address[:2]
        return f"http://{host!s}:{port}"

    def answer_data(self, graphql_data: object) -> None:
        self.answer = Answer(200, json.dumps({"data": graphql_data}).encode())

    def answer_pull(self, pull: dict[str, Any] | None) -> None:
        self.answer_data(data(copy.deepcopy(pull)))


def _handler(stand_in: StandIn) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            stand_in.requests.append(Request(self.path, dict(self.headers.items()), body))
            answer = stand_in.answer
            self.send_response(answer.status)
            for name, value in answer.headers.items():
                self.send_header(name, value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer.body)))
            self.end_headers()
            self.wfile.write(answer.body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: ANN401 - http.server's signature
            return

    return Handler


@contextmanager
def serving() -> Iterator[StandIn]:
    """A stand-in serving on 127.0.0.1, stopped when the block ends."""
    stand_in = StandIn()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(stand_in))
    stand_in.server = server
    thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    try:
        yield stand_in
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
