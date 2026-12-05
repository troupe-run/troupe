"""Conformance checks any source can be run against (spec: source-protocol, "Any source can be
checked for conformance"; signal-sources design D12).

Each check starts the source afresh and talks to it directly, so it can send what troupe's host
never would: a second handshake, a check before one, a method the contract doesn't have. ``params``
is a check about a subject that exists, since only the caller knows one. When the source has a
credential, it's in the command's environment as TROUPE_SOURCE_CREDENTIAL, as the host gives it,
and masked in every check's problem. A check passes, or fails with a problem naming what the source
did.
"""

import asyncio
import contextlib
import json
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

from troupe.core.masking import Masker
from troupe.core.sources.host import SourceCommand, SourceLimits
from troupe.platform import processes
from troupe.platform.errors import LineTooLongError
from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.messages import Message, ProtocolError
from troupe_plugin_sdk.runner import Named, loads_strict

UNKNOWN_METHOD = "source/troupe-conformance-unknown"
"""A method the source contract doesn't have."""


@dataclass(frozen=True)
class ConformanceCheck:
    """One check's verdict: its name, and when it failed, what the source did."""

    name: str
    passed: bool
    problem: str | None = None


class _Failed(Exception):  # noqa: N818 - a check's verdict, not a Python failure
    pass


class _Driver:
    def __init__(self, child: processes.ChildProcess, limits: SourceLimits) -> None:
        self.child = child
        self.limits = limits
        self.next_id = 1

    async def send(self, method: str, params: Message | dict[str, Any]) -> int:
        id_ = self.next_id
        self.next_id += 1
        data = params if isinstance(params, dict) else params.to_data()
        message = {"jsonrpc": "2.0", "id": id_, "method": method, "params": data}
        self.child.stdin.write(json.dumps(message).encode() + b"\n")
        await self.child.stdin.drain()
        return id_

    async def answer(self, id_: int, seconds: float) -> dict[str, Any]:
        """The response to ``id_``. A source sends nothing else, so anything else fails."""
        line = await asyncio.wait_for(
            processes.read_line(self.child.stdout, self.limits.max_message_bytes), seconds
        )
        if not line:
            raise _Failed(f"it ended its output before answering request {id_}")
        try:
            data = loads_strict(line)
        except ProtocolError as error:
            raise _Failed(f"it wrote a line that isn't JSON: {error}") from error
        if (
            not isinstance(data, dict)
            or data.get("jsonrpc") != "2.0"
            or set(data) not in ({"jsonrpc", "id", "result"}, {"jsonrpc", "id", "error"})
        ):
            raise _Failed(f"it wrote a line that isn't a JSON-RPC 2.0 response: {line[:200]!r}")
        if data["id"] != id_:
            raise _Failed(f"it answered id {json.dumps(data['id'])} while troupe waited for {id_}")
        return data

    async def call(
        self, method: str, params: Message | dict[str, Any], seconds: float
    ) -> dict[str, Any]:
        return await self.answer(await self.send(method, params), seconds)

    async def initialize(self, endpoint: str, credential: bool) -> dict[str, Any]:
        params = s.InitializeParams(
            protocol_versions=list(s.PROTOCOL_VERSIONS),
            host=Named("troupe-conformance", version("troupe")),
            connection=s.Connection(endpoint=endpoint, credential=credential),
        )
        return await self.call(s.INITIALIZE, params, self.limits.start)

    async def exits(self) -> bool:
        try:
            await asyncio.wait_for(self.child.wait(), self.limits.shutdown)
        except TimeoutError:
            return False
        return True


def _error_data(answer: dict[str, Any]) -> dict[str, Any]:
    """The ``data`` of an error answer, or {} when it isn't an object."""
    error = answer.get("error")
    data = error.get("data") if isinstance(error, dict) else None
    return data if isinstance(data, dict) else {}


def _refused_with(answer: dict[str, Any], code: str, what: str) -> None:
    """Fail unless ``answer`` refuses ``what`` with ``code``."""
    if "error" not in answer:
        raise _Failed(f"it answered {what}, which it refuses with {code}")
    found = _error_data(answer).get("code")
    if found != code:
        raise _Failed(f"it refused {what} with {found}, not {code}")


def _result[M: Message](answer: dict[str, Any], kind: type[M], what: str) -> M:
    if "error" in answer:
        data = _error_data(answer)
        raise _Failed(f"it refused {what} ({data.get('code')}): {data.get('problem')}")
    try:
        return kind.from_data(answer["result"])
    except ProtocolError as error:
        raise _Failed(f"its answer to {what} breaks the contract: {error}") from error


async def _discard(stream: asyncio.StreamReader) -> None:
    while await stream.read(64 * 1024):
        pass


async def _with_source(
    command: SourceCommand,
    credential: str | None,
    limits: SourceLimits,
    body: Callable[[_Driver], Awaitable[None]],
) -> None:
    environment = dict(command.environment)
    environment.pop(s.CREDENTIAL_VARIABLE, None)
    if credential:
        environment[s.CREDENTIAL_VARIABLE] = credential
    scratch = Path(await asyncio.to_thread(tempfile.mkdtemp, prefix="troupe-source-conformance-"))
    try:
        child = await processes.start(
            command.argv,
            cwd=scratch,
            env=environment,
            line_limit=limits.max_message_bytes,
            search_path=command.environment.get("PATH"),
        )
        # Read its standard error, unread, so a source that writes much there can't block on it.
        draining = asyncio.get_running_loop().create_task(_discard(child.stderr))
        try:
            await body(_Driver(child, limits))
        finally:
            child.kill_tree()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(child.wait(), limits.shutdown)
            draining.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await draining
            child.release()
    finally:
        await asyncio.to_thread(shutil.rmtree, scratch, True)


async def check_source(
    command: SourceCommand,
    endpoint: str,
    params: s.CheckParams,
    *,
    credential: str | None = None,
    limits: SourceLimits | None = None,
) -> list[ConformanceCheck]:
    """Run every conformance check against the source ``command``, which talks to ``endpoint``.
    ``params`` asks about a subject that exists there."""
    limits = limits or SourceLimits()
    masker = Masker(credential)
    # An empty credential is passed as none, as _with_source does.
    has_credential = bool(credential)

    async def ready(driver: _Driver) -> s.InitializeResult:
        answer = await driver.initialize(endpoint, has_credential)
        return _result(answer, s.InitializeResult, "initialize")

    async def handshake(driver: _Driver) -> None:
        answer = await driver.initialize(endpoint, has_credential)
        result = answer.get("result")
        transitions = result.get("transitions") if isinstance(result, dict) else None
        if isinstance(transitions, list):
            repeated = sorted({str(t) for t in transitions if transitions.count(t) > 1})
            if repeated:
                raise _Failed(
                    f"its handshake's transitions name {', '.join(repeated)} more than once; "
                    "each is named once"
                )
        handshake = _result(answer, s.InitializeResult, "initialize")
        if handshake.protocol_version not in s.PROTOCOL_VERSIONS:
            raise _Failed(f"it chose version {handshake.protocol_version}, which wasn't offered")

    async def second_initialize(driver: _Driver) -> None:
        await ready(driver)
        _refused_with(
            await driver.initialize(endpoint, has_credential),
            s.ALREADY_INITIALIZED,
            "a second initialize",
        )

    async def before_initialize(driver: _Driver) -> None:
        _refused_with(
            await driver.call(s.CHECK, params, limits.start),
            s.NOT_INITIALIZED,
            "source/check before initialize",
        )

    async def unknown_method(driver: _Driver) -> None:
        await ready(driver)
        _refused_with(
            await driver.call(UNKNOWN_METHOD, {}, limits.start),
            s.UNKNOWN_METHOD,
            f"the method {UNKNOWN_METHOD}",
        )

    async def malformed_params(driver: _Driver) -> None:
        await ready(driver)
        _refused_with(
            await driver.call(s.CHECK, {"subject": {}, "transition": "merged"}, limits.start),
            s.INVALID_PARAMS,
            "source/check with a subject that has no number",
        )

    async def unnamed_transition(driver: _Driver) -> None:
        named = (await ready(driver)).transitions
        missing = [t for t in s.TRANSITIONS if t not in named]
        if not missing:
            return  # it emits every transition, so there's none to ask about
        asked = s.CheckParams(subject=params.subject, transition=missing[0])
        _refused_with(
            await driver.call(s.CHECK, asked, limits.check),
            s.UNSUPPORTED_TRANSITION,
            f"source/check about {missing[0]!r}, which its handshake doesn't name",
        )

    async def check(driver: _Driver) -> None:
        await ready(driver)
        result = _result(await driver.call(s.CHECK, params, limits.check), s.CheckResult, "check")
        if result.subject.number != params.subject.number:
            raise _Failed(
                f"it answered about pull request {result.subject.number} when asked about "
                f"{params.subject.number}"
            )
        if result.event is not None and result.event.transition != params.transition:
            raise _Failed(
                f"it answered a {result.event.transition!r} event when asked about "
                f"{params.transition!r}"
            )

    async def shutdown(driver: _Driver) -> None:
        await ready(driver)
        _result(await driver.call(s.SHUTDOWN, s.Empty(), limits.shutdown), s.Empty, "shutdown")
        if not await driver.exits():
            raise _Failed(f"it didn't exit within {limits.shutdown:g}s of answering shutdown")

    async def end_of_input(driver: _Driver) -> None:
        await ready(driver)
        driver.child.close_stdin()
        if not await driver.exits():
            raise _Failed(f"it didn't exit within {limits.shutdown:g}s of its input closing")

    checks: list[tuple[str, Callable[[_Driver], Awaitable[None]]]] = [
        ("handshake: a version offered, transitions each named once", handshake),
        ("second initialize refused", second_initialize),
        ("source/check before initialize refused", before_initialize),
        ("unknown method refused", unknown_method),
        ("malformed params refused", malformed_params),
        ("a transition the handshake doesn't name refused", unnamed_transition),
        ("a check's result", check),
        ("shutdown answered, then exit", shutdown),
        ("exit on end of input", end_of_input),
    ]
    results: list[ConformanceCheck] = []
    for name, body in checks:
        try:
            await _with_source(command, credential, limits, body)
        except LineTooLongError:
            problem = f"it wrote a line longer than {limits.max_message_bytes} bytes"
            results.append(ConformanceCheck(name, False, problem))
        except (_Failed, TimeoutError, OSError) as failure:
            problem = str(failure) or "it didn't answer within its limit"
            results.append(ConformanceCheck(name, False, masker.text(problem)))
        else:
            results.append(ConformanceCheck(name, True))
    return results
