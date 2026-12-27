"""Every client message a person's step makes, checked both ways against its schema (spec:
client-protocol; person-steps design D8, D9).

A person's step is performed, rehearsed, listed by status and logs, done (rehearsed and for real)
and discarded, with and without a direction, a deadline and people configured. Each message it
sends validates against its schema and decodes to itself; and each one changed in one place, in
a way its schema refuses, the client message refuses too, so the two can't drift apart."""

import asyncio
import dataclasses
import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from client_schemas import is_valid
from configrecording import record_change
from flowtesting import ADA, actor, run_flow, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.runs.changes import discard
from troupe.core.runs.done import done
from troupe.core.runs.perform import perform
from troupe.core.runs.queries import status
from troupe_plugin_sdk.messages import ProtocolError

SAM = {"TROUPE_ACTOR": "human:sam@example.com"}
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)

DECODERS: dict[str, Callable[[Any], Any]] = {
    "perform-update.schema.json": lambda data: m.parse_update(m.PerformUpdate, data),
    "perform-result.schema.json": m.PerformResult.from_data,
    "status-result.schema.json": m.StatusResult.from_data,
    "logs-result.schema.json": m.LogsResult.from_data,
    "done-request.schema.json": m.DoneRequest.from_data,
    "done-result.schema.json": m.DoneResult.from_data,
    "discard-request.schema.json": m.DiscardRequest.from_data,
    "discard-result.schema.json": m.DiscardResult.from_data,
}
"""Each schema a person's step's messages use, and the client message that decodes it."""


class _Clocked(Harness):
    """A harness whose sessions read ``now``."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = committed(tmp_path)
    made.git("config", "user.name", "Ada")
    made.git("config", "user.email", "ada@example.com")
    return made


def _publish(made: Harness, *, people: bool, review: dict[str, Any]) -> None:
    """``write`` by ``writer`` goes on to ``review``, done by a person who holds ``editor``."""
    actor(made, "writer", INIT, write("post.md", "# post\n"), OK)
    store = git_service(made.repo, env={**ADA, **made.env})
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}}
            | review,
        },
    }
    sam = [(["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]})]
    record_change(
        store,
        [
            (["roles"], {"editor": {"description": "Edits drafts"}}),
            *(sam if people else []),
            (["flows", "publish"], flow),
        ],
    )
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _sent(made: Harness, people: bool) -> list[tuple[str, dict[str, Any]]]:
    """Every message a person's step makes: perform's rehearsal, updates and result; status and
    logs while it waits; done's request and result, rehearsed and real; and discard's, rehearsed
    and real, of a second performance waiting there."""
    sent: list[tuple[str, dict[str, Any]]] = []
    rehearsal = asyncio.run(
        perform(
            m.PerformRequest.from_data({"actor": "publish", "rehearse": True}),
            made.session(),
            made.send,
            backends=made.backends(),
        )
    )
    sent.append(("perform-result.schema.json", rehearsal.to_data()))
    last = run_flow(made, "publish")  # the person's step's summary: it waits there
    performance = last.performance_id
    sent.append(("perform-result.schema.json", {"run": last.to_data()}))
    sent += [("perform-update.schema.json", update) for update in made.updates]
    if people:
        made.env = {**made.env, **SAM}
    sent.append(("status-result.schema.json", settle(made, status, m.StatusRequest()).to_data()))
    sent.append(("logs-result.schema.json", made.logs(run=performance).to_data()))
    for rehearse in (True, False):
        request = m.DoneRequest.from_data(
            {"run": performance, "message": "Reads well", "exit": "approve", "rehearse": rehearse}
        )
        sent.append(("done-request.schema.json", request.to_data()))
        sent.append(("done-result.schema.json", settle(made, done, request).to_data()))
    second = run_flow(made, "publish").performance_id
    for rehearse in (True, False):
        discarding = m.DiscardRequest.from_data({"run": second, "rehearse": rehearse})
        sent.append(("discard-request.schema.json", discarding.to_data()))
        sent.append(("discard-result.schema.json", settle(made, discard, discarding).to_data()))
    return sent


CASES = [
    pytest.param({}, True, id="told nothing, no deadline"),
    pytest.param({"direction": "Check it reads well"}, True, id="told something"),
    pytest.param({"timeout": "1d"}, True, id="with a deadline"),
    pytest.param(
        {"direction": "Check it reads well", "timeout": "1d"}, False, id="no people configured"
    ),
]


@pytest.mark.parametrize(("review", "people"), CASES)
def test_each_message_validates_and_decodes_to_itself(
    repo: Repo, review: dict[str, Any], people: bool
) -> None:
    made = _Clocked(repo)
    _publish(made, people=people, review=review)
    for schema, data in _sent(made, people):
        assert is_valid(data, schema), (schema, json.dumps(data))
        assert DECODERS[schema](data).to_data() == data, (schema, json.dumps(data))


def _changed(
    data: Any,  # noqa: ANN401
    path: tuple[Any, ...] = (),
) -> Iterator[tuple[tuple[Any, ...], str, Any]]:
    """``data`` changed in one place each way: a field dropped or added, a value of the wrong
    type, and an empty, malformed or out-of-range one, each with where and how."""
    if isinstance(data, dict):
        for key in data:
            yield (*path, key), "dropped", {k: v for k, v in data.items() if k != key}
            for where, how, value in _changed(data[key], (*path, key)):
                yield where, how, {**data, key: value}
        yield path, "with a field it doesn't have", {**data, "zz": 1}
    elif isinstance(data, list):
        yield path, "empty", []
        if data:
            yield path, "repeated", [*data, data[0]]
            for index, item in enumerate(data):
                for where, how, value in _changed(item, (*path, index)):
                    yield where, how, [*data[:index], value, *data[index + 1 :]]
    elif isinstance(data, bool):
        yield path, "not a boolean", "yes"
    elif isinstance(data, int | float):
        yield path, "negative", -1
        yield path, "zero", 0
        yield path, "not a number", "1"
    elif isinstance(data, str):
        yield path, "empty", ""
        yield path, "malformed", "Not a Name!"
        yield path, "not a string", 5


def _refuses(decode: Callable[[Any], Any], data: Any) -> bool:  # noqa: ANN401
    try:
        decode(data)
    except ProtocolError:
        return True
    return False


KNOWN_GAPS = (
    ("performance", "runs", "*"),
    ("performance", "settle"),
    ("performances", "*", "runs", "*"),
    ("performances", "*", "settle"),
    ("changes", "files", "*"),
    ("rehearsal", "config", "*"),
    ("rehearsal", "steps", "*", "config", "*"),
    ("rehearsal", "exits", "*"),
    ("rehearsal", "steps", "*", "exits", "*"),
    ("notice", "details"),
    ("notice", "details", "*"),
)
"""Where a client message lets through what its schema refuses, from before person steps: a
performance's runs and settle, a run's changed files, a rehearsal's config and exits, and a
notice's details, which only a loaded machine's notices, such as config.waiting, bring into these
messages (troupe#956, whose fix deletes this). Any other let-through fails."""


def _known(path: tuple[Any, ...]) -> bool:
    """Whether ``path`` ends in one of the known gaps, ``*`` matching any key or index."""
    return any(
        len(path) >= len(gap)
        and all(want in ("*", got) for want, got in zip(gap, path[-len(gap) :], strict=True))
        for gap in KNOWN_GAPS
    )


@pytest.mark.parametrize(("review", "people"), CASES)
def test_what_each_schema_refuses_the_client_message_refuses(
    repo: Repo, review: dict[str, Any], people: bool
) -> None:
    made = _Clocked(repo)
    _publish(made, people=people, review=review)
    let_through = [
        f"{schema}: {where} {how}"
        for schema, data in _sent(made, people)
        for where, how, changed in _changed(data)
        if not _known(where)
        and not is_valid(changed, schema)
        and not _refuses(DECODERS[schema], changed)
    ]
    assert let_through == [], "\n".join(sorted(set(let_through)))
