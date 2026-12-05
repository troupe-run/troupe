"""The GitHub source's entry point: serve the source contract with one check (spec: github-source;
signal-sources design D11)."""

import contextlib
import os
import sys
from importlib.metadata import version
from typing import NoReturn

from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.process import exit_now
from troupe_plugin_sdk.runner import Named
from troupe_source_github import NAME, api, transitions
from troupe_source_github.repository import graphql_url, repository


def check(params: s.CheckParams, connection: s.Connection, credential: str | None) -> s.CheckResult:
    """Ask GitHub about the subject once, and say whether it has reached the transition."""
    repo = repository(params.subject, connection.endpoint)
    try:
        answered = api.query(
            graphql_url(connection.endpoint),
            repo.owner,
            repo.name,
            params.subject.number,
            credential,
        )
    except api.NotFound:
        raise transitions.not_found(params, repo) from None
    return transitions.answer(params, repo, answered.data, answered.at)


def main() -> NoReturn:
    s.serve(
        Named(NAME, version("troupe-source-github")),
        s.TRANSITIONS,
        check,
        stdin=sys.stdin.buffer,
        stdout=sys.stdout.buffer,
        environ=os.environ,
    )
    with contextlib.suppress(OSError):
        sys.stdout.flush()
    exit_now(0)
