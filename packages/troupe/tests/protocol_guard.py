"""A pytest plugin that checks every error, notice and recorded event against the protocol as tests
make them (spec: protocol; strict-schemas design D4).

Loaded for every test path through ``addopts`` in pyproject.toml. Each ``TroupeError`` and
``Notice`` is validated against its code's details schema the moment it's constructed, so a raise
site whose details drift from the schema fails the test that reached it. Each payload troupe's
event service records under a topic troupe defines is validated against that topic's schema the
same way. A test that builds an invalid one on purpose does so inside ``unchecked()``.

It also records every code troupe's own source constructs (not the tests). At the end of a full
run (every test path, no ``-k`` or ``-m``), a catalogued code nothing raised fails the session:
each code's schema has to be exercised by real code.

When the tests run in parallel (pytest-xdist, as scripts/check.py runs them), each worker records
only its own share. A worker doesn't check: it hands the codes it saw to the controller through
xdist's ``workeroutput``, and the controller checks once, on every worker's codes together
(parallel-tests design D4). A worker that ends without handing them over fails a run that
otherwise passed, by name, so a short tally can't blame codes another worker raised.
"""

import contextlib
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

import jsonschema
import pytest

from catalogues import flat_validator, positions
from protocol_schemas import PROTOCOL_BASE, SCHEMAS, SHIPPED, load, validator_for
from troupe.core import errors, notices
from troupe.core.events import EventStore

_checking = True
_seen: set[str] = set()
"""Codes troupe's own source constructed during the session: in this process, and on an xdist
controller, in every worker too."""
_silent: list[str] = []
"""Workers that ended without handing over the codes they saw."""
SOURCE = "src"
SEEN_KEY = "protocol_guard_seen"
"""Where a worker puts its codes in xdist's ``workeroutput``."""


class _Gateway(Protocol):
    @property
    def id(self) -> str: ...


class _Worker(Protocol):
    """What the guard reads of an xdist worker node. Its ``workeroutput`` exists only once the
    worker has finished cleanly, so it's read with getattr."""

    @property
    def gateway(self) -> _Gateway: ...


class ProtocolGuardError(AssertionError):
    """An error or notice that doesn't match its code's schema."""


@contextlib.contextmanager
def unchecked() -> Iterator[None]:
    """Construct errors and notices without checking them, for tests that build bad ones."""
    global _checking
    _checking = False
    try:
        yield
    finally:
        _checking = True


def _problems(
    validator: jsonschema.Draft202012Validator, data: object, branch: tuple[int, ...] | None
) -> list[str]:
    """What's wrong, from the catalogue branch for the code (``branch``, its position from
    ``catalogues.positions``: its index after the schema path's first ``oneOf``, then, in a family
    file, after the next) rather than every branch the data missed."""
    leaves = list(validator.iter_errors(data))
    while any(leaf.context for leaf in leaves):
        leaves = [child for leaf in leaves for child in (leaf.context or [leaf])]

    def in_branch(leaf: jsonschema.ValidationError) -> bool:
        path = list(leaf.absolute_schema_path)
        for index in branch or ():
            at = path.index("oneOf") if "oneOf" in path else len(path)
            if at + 1 >= len(path) or path[at + 1] != index:
                return False
            path = path[at + 2 :]
        return branch is not None

    chosen = [leaf for leaf in leaves if in_branch(leaf)] or leaves
    return sorted(
        {
            f"at {'/'.join(map(str, e.absolute_path)) or 'the top level'}: {e.message}"
            for e in chosen
        }
    )


def _guard(cls: type[Any], catalogue: str, runner: str | None) -> None:
    validator = validator_for(PROTOCOL_BASE + catalogue, runner)
    twin = flat_validator(catalogue, runner)
    index = positions(catalogue)
    original = cls.__post_init__

    def __post_init__(self: Any) -> None:  # noqa: ANN401, N807 - wraps the dataclass hook
        original(self)
        # The dataclass's __init__ called this; whoever called that constructed it. Only
        # troupe's own source counts as raising a code: a test that builds one proves nothing.
        caller = Path(sys._getframe(2).f_code.co_filename)
        if SOURCE in caller.parts:
            _seen.add(self.code)
        if not _checking:
            return
        data = self.to_data()
        valid = validator.is_valid(data)
        if valid != twin.is_valid(data):
            msg = (
                f"{cls.__name__} {self.code!r} is {'' if valid else 'in'}valid against "
                f"{catalogue} but not against the same branches in one oneOf: splitting the "
                "catalogue changed what validates. Fix the family file's references or its "
                "entry in the catalogue's oneOf (split-error-schema design D2)."
            )
            raise ProtocolGuardError(msg)
        if not valid:
            problems = "; ".join(_problems(validator, data, index.get(self.code)))
            msg = (
                f"{cls.__name__} {self.code!r} doesn't match its schema: {problems}. Fix the "
                "details at the raise site, or the code's schema."
            )
            raise ProtocolGuardError(msg) from None

    cls.__post_init__ = __post_init__


def _guard_recording() -> None:
    """Check each payload troupe's event service is about to record, for the topics troupe defines
    (design D4). The hook sits in troupe's service, not the text store, whose own tests run the
    event-sourcing library's recorder suite with topics of its own."""
    record = load(SCHEMAS / "event-record.schema.json")["$defs"]["troupeEvent"]["allOf"]
    schemas = {
        branch["if"]["properties"]["topic"]["const"]: validator_for(
            PROTOCOL_BASE + branch["then"]["properties"]["state"]["$ref"], SHIPPED
        )
        for branch in record
    }
    original = EventStore._stored

    def _stored(self: EventStore, event: Any, lineage: dict[str, Any]) -> Any:  # noqa: ANN401
        stored = original(self, event, lineage)
        validator = schemas.get(stored.topic)
        if validator is not None and _checking:
            state = json.loads(stored.state)
            if not validator.is_valid(state):
                problems = "; ".join(_problems(validator, state, None))
                msg = (
                    f"the payload of {stored.topic!r} doesn't match its schema: {problems}. Fix "
                    "what the aggregate records, or the topic's schema in protocol/schemas/events/."
                )
                raise ProtocolGuardError(msg)
        return stored

    EventStore._stored = _stored  # type: ignore[method-assign]


def pytest_configure(config: pytest.Config) -> None:
    _guard(errors.TroupeError, "error.schema.json", SHIPPED)
    _guard(notices.Notice, "notice.schema.json", None)
    _guard_recording()


def _is_full_run(session: pytest.Session) -> bool:
    option = session.config.option
    # `shard` is scripts/shard_pytest.py's `--shard K/N` (windows-legs design D4).
    selecting = ("keyword", "markexpr", "lf", "deselect", "shard")
    if any(getattr(option, name, None) for name in selecting):
        return False
    testpaths = session.config.getini("testpaths")
    args = [arg.rstrip("/") for arg in session.config.args]
    return sorted(args) == sorted(testpaths) or not session.config.args


def unraised() -> list[str]:
    """The catalogued codes nothing in troupe's source constructed, sorted."""
    return sorted((set(errors.CODES) | set(notices.CODES)) - _seen)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: _Worker, error: object) -> None:
    """On the controller, as each xdist worker ends: add the codes it saw."""
    codes = getattr(node, "workeroutput", {}).get(SEEN_KEY)
    if codes is None:
        _silent.append(node.gateway.id)
    else:
        _seen.update(codes)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    workeroutput = getattr(session.config, "workeroutput", None)
    if workeroutput is not None:  # an xdist worker: the controller checks
        workeroutput[SEEN_KEY] = sorted(_seen)
        return
    if not _is_full_run(session) or exitstatus != pytest.ExitCode.OK:
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if _silent:
        if reporter is not None:
            reporter.write_line(
                "protocol_guard: these workers ended without reporting the codes they raised, so "
                f"no code can be called unexercised: {', '.join(sorted(_silent))}",
                red=True,
            )
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        return
    missing = unraised()
    if missing:
        if reporter is not None:
            reporter.write_line(
                "protocol_guard: no test raised these codes, so their details schemas are "
                f"unexercised: {', '.join(missing)}",
                red=True,
            )
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
