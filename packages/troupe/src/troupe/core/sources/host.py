"""Checking a source in one call: start it, handshake, send one ``source/check``, shut it down
(spec: source-protocol, "troupe checks a source in one call"; signal-sources design D8).

The source is started with only the variables its table entry names and, when there is one, its
credential as TROUPE_SOURCE_CREDENTIAL, in a private directory of its own. Each step is bounded by
a named limit, and a source that passes one is stopped and refused with source.timeout. Every
message it sends is parsed with the SDK's strict types: one the contract doesn't allow is
source.protocol-violation, and an error answer is source.refused, carrying the source's error. The
credential is masked in everything troupe keeps from the source, its answers included.
"""

import asyncio
import contextlib
import functools
import json
import shutil
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from troupe.core import defaults, interim, schemas
from troupe.core.errors import TroupeError
from troupe.core.masking import Masker
from troupe.core.schemas import INSTALL_PAGE
from troupe.platform import processes
from troupe.platform.errors import CommandNotFoundError, LineTooLongError
from troupe_plugin_sdk import source as s
from troupe_plugin_sdk.messages import Message, ProtocolError
from troupe_plugin_sdk.runner import ErrorData, Named, loads_strict

if TYPE_CHECKING:
    import jsonschema

MessageCallback = Callable[[str, Mapping[str, Any]], None]
"""Receives ("sent" or "received", message) for every message, masked, for tracing and tests."""

STDERR_TAIL_BYTES = 2048
"""How much of the end of a source's standard error a protocol violation quotes when the source
ended its output early."""

ERROR_SCHEMA = "https://troupe.run/protocol/source/errors.schema.json"
"""The contract's errors, each code with the details it may carry."""


@functools.cache
def _error_schema() -> jsonschema.Draft202012Validator:
    return schemas.validator(ERROR_SCHEMA)


STDERR_DRAIN_SECONDS = 1.0
"""How long troupe waits for the rest of a source's standard error once it has exited."""

_FIX_SOURCE_BUG = (
    "This is a fault in the source. Report it to the source's author, with the problem above."
)


@dataclass(frozen=True)
class SourceLimits:
    """The limits one check runs under: each step's time, and the longest line troupe reads."""

    start: float = defaults.SOURCE_START_TIMEOUT_SECONDS
    check: float = defaults.SOURCE_CHECK_TIMEOUT_SECONDS
    shutdown: float = defaults.SOURCE_SHUTDOWN_TIMEOUT_SECONDS
    max_message_bytes: int = defaults.SOURCE_MAX_MESSAGE_BYTES


@dataclass(frozen=True)
class SourceCommand:
    """How to start a source: its command line, and the variables it's given (never the
    credential, which check adds)."""

    argv: tuple[str, ...]
    environment: Mapping[str, str] = field(default_factory=dict)
    package: str | None = None
    """The package that holds it, named when it can't be started."""


def command_for(name: str, environ: Mapping[str, str]) -> SourceCommand:
    """The command that starts the source ``name``, from troupe's table of sources, with the
    variables of ``environ`` its entry names. Refused with source.unknown or
    source.not-installed."""
    entry = interim.installed_source(name)
    return SourceCommand(
        argv=entry.command,
        environment=interim.source_environment(name, environ),
        package=entry.package,
    )


async def check(
    name: str,
    endpoint: str,
    params: s.CheckParams,
    *,
    command: SourceCommand,
    credential: str | None,
    limits: SourceLimits | None = None,
    on_message: MessageCallback | None = None,
) -> s.CheckResult:
    """Check the source ``name`` once, and return its answer with the credential masked in it.

    ``credential`` is the value troupe.core.sources.credential found, or None; the source gets it
    only in its environment, and the handshake says only whether it's there. Raises TroupeError:
    source.not-installed, source.timeout, source.protocol-violation or source.refused.
    """
    session = _Session(name, Masker(credential), limits or SourceLimits(), on_message)
    scratch = Path(await asyncio.to_thread(tempfile.mkdtemp, prefix="troupe-source-"))
    try:
        return await session.run(endpoint, params, command, credential, scratch)
    finally:
        await asyncio.to_thread(shutil.rmtree, scratch, True)


class _Session:
    def __init__(
        self, name: str, mask: Masker, limits: SourceLimits, on_message: MessageCallback | None
    ) -> None:
        self.name = name
        self.mask = mask
        self.limits = limits
        self.on_message = on_message
        self.child: processes.ChildProcess | None = None
        self.stderr_tail = bytearray()
        self.draining: asyncio.Task[None] | None = None
        self.stderr_cut = False
        self.next_id = 1

    async def run(
        self,
        endpoint: str,
        params: s.CheckParams,
        command: SourceCommand,
        credential: str | None,
        scratch: Path,
    ) -> s.CheckResult:
        environment = dict(command.environment)
        environment.pop(s.CREDENTIAL_VARIABLE, None)
        if credential:
            environment[s.CREDENTIAL_VARIABLE] = credential
        try:
            child = await processes.start(
                command.argv,
                cwd=scratch,
                env=environment,
                line_limit=self.limits.max_message_bytes,
                search_path=command.environment.get("PATH"),
            )
        except CommandNotFoundError as error:
            raise TroupeError(
                "source.not-installed",
                problem=f"The {self.name!r} source can't be started: its command, "
                f"{command.argv[0] if command.argv else '(none)'}, can't be found.",
                fix=f"Reinstall troupe with the install command at {INSTALL_PAGE}.",
                details={"source": self.name, "package": command.package or command.argv[0]},
            ) from error
        self.child = child
        draining = asyncio.get_running_loop().create_task(self._drain_stderr(child))
        self.draining = draining
        try:
            result = await self._converse(endpoint, params, credential)
        except BaseException:
            child.kill_tree()
            raise
        finally:
            await self._end(child)
            draining.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await draining
            child.release()
        return result

    async def _converse(
        self, endpoint: str, params: s.CheckParams, credential: str | None
    ) -> s.CheckResult:
        offered = s.InitializeParams(
            protocol_versions=list(s.PROTOCOL_VERSIONS),
            host=Named("troupe", version("troupe")),
            connection=s.Connection(endpoint=endpoint, credential=bool(credential)),
        )
        handshake = await self._call(s.INITIALIZE, offered, s.InitializeResult, self.limits.start)
        if handshake.protocol_version not in s.PROTOCOL_VERSIONS:
            self._violation(
                f"its handshake chose protocol version {handshake.protocol_version}, which troupe "
                f"didn't offer (it offered {', '.join(map(str, s.PROTOCOL_VERSIONS))})"
            )
        result = await self._call(s.CHECK, params, s.CheckResult, self.limits.check)
        if result.subject.number != params.subject.number:
            self._violation(
                f"it answered about pull request {result.subject.number} when asked about "
                f"{params.subject.number}"
            )
        if result.event is not None and result.event.transition != params.transition:
            self._violation(
                f"it answered with a {result.event.transition!r} event when asked whether "
                f"{params.transition!r} was reached"
            )
        await self._call(s.SHUTDOWN, s.Empty(), s.Empty, self.limits.shutdown, exits=True)
        return result

    async def _call[M: Message](
        self, method: str, params: Message, kind: type[M], seconds: float, *, exits: bool = False
    ) -> M:
        """Send one request and read its answer within ``seconds``; with ``exits``, the source
        must also have exited by then."""
        child = self._child()
        id_ = self.next_id
        self.next_id += 1
        message = s.request(id_, method, params)
        self._trace("sent", message)
        try:
            async with asyncio.timeout(seconds):
                child.stdin.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
                with contextlib.suppress(ConnectionError):
                    await child.stdin.drain()
                answer = await self._answer(id_, method, kind)
                if exits:
                    child.close_stdin()
                    await child.wait()
        except TimeoutError:
            raise TroupeError(
                "source.timeout",
                problem=f"The {self.name} source didn't "
                + ("answer shutdown and exit" if exits else f"answer {method}")
                + f" within {seconds:g} seconds, so troupe stopped it.",
                fix="Check that the source can reach its endpoint, then try again. A source "
                "that never answers is a fault to report to its author.",
                details={"source": self.name, "step": method, "seconds": seconds},
            ) from None
        return answer

    async def _answer[M: Message](self, id_: int, method: str, kind: type[M]) -> M:
        child = self._child()
        try:
            line = await processes.read_line(child.stdout, self.limits.max_message_bytes)
        except LineTooLongError:
            self._violation(
                f"its answer to {method} is a line longer than "
                f"{self.limits.max_message_bytes} bytes"
            )
        if line == b"":
            code = await child.wait()
            tail = (await self._stderr_end()).strip()
            ended = f" Its standard error ended with: {tail}" if tail else ""
            self._violation(
                f"it ended its output (exit code {code}) without answering {method}.{ended}"
            )
        try:
            data = self.mask.data(loads_strict(line))
        except ProtocolError as error:
            self._violation(f"its answer to {method} isn't JSON: {error}")
        if not isinstance(data, dict):
            self._violation(f"its answer to {method} isn't a JSON-RPC 2.0 response")
        self._trace("received", data)
        if "method" in data:
            self._violation(
                f"it sent a request or notification ({data['method']!r}) while troupe waited "
                f"for its answer to {method}; a source sends only answers"
            )
        if data.get("jsonrpc") != "2.0" or set(data) not in (
            {"jsonrpc", "id", "result"},
            {"jsonrpc", "id", "error"},
        ):
            self._violation(
                f"its answer to {method} isn't a JSON-RPC 2.0 response with an id and either a "
                "result or an error"
            )
        if data["id"] != id_ or isinstance(data["id"], bool):
            self._violation(
                f"it answered id {json.dumps(data['id'])} while troupe waited for id {id_} "
                f"({method})"
            )
        if "error" in data:
            self._refused(method, data["error"])
        try:
            return kind.from_data(data["result"])
        except ProtocolError as error:
            self._violation(f"its result for {method} isn't the contract's: {error}")

    def _refused(self, method: str, error: object) -> NoReturn:
        if not isinstance(error, dict) or set(error) != {"code", "message", "data"}:
            self._violation(f"its error answer to {method} has no code, message and data")
        try:
            data = ErrorData.from_data(error["data"])
        except ProtocolError as problem:
            self._violation(f"the data of its error answer to {method} isn't an error: {problem}")
        if data.code not in s.ERROR_CODES or data.path is not None:
            self._violation(
                f"its error answer to {method} has the code {data.code!r}, which isn't one of the "
                "source contract's"
            )
        if error["code"] != s.ERROR_CODES[data.code] or isinstance(error["code"], bool):
            self._violation(
                f"its error answer to {method} has the JSON-RPC code {json.dumps(error['code'])}, "
                f"but {data.code} has {s.ERROR_CODES[data.code]}"
            )
        problems = sorted(
            _error_schema().iter_errors(data.to_data()), key=lambda found: list(found.path)
        )
        if problems:
            where = "/".join(map(str, problems[0].absolute_path)) or "the error"
            self._violation(
                f"its {data.code} answer to {method} isn't one the contract allows, at {where}: "
                f"{problems[0].message}"
            )
        raise TroupeError(
            "source.refused",
            problem=f"The {self.name} source refused {method}: {data.problem}",
            fix=data.fix,
            details={"source": self.name, "error": data.to_data()},
        )

    def _violation(self, problem: str) -> NoReturn:
        raise TroupeError(
            "source.protocol-violation",
            problem=f"The {self.name} source broke the source contract: {self.mask.text(problem)}",
            fix=_FIX_SOURCE_BUG,
            details={"source": self.name},
        )

    def _trace(self, direction: str, message: Mapping[str, Any]) -> None:
        if self.on_message is not None:
            masked = self.mask.data(dict(message))
            self.on_message(direction, masked if isinstance(masked, dict) else {})

    async def _stderr_end(self) -> str:
        """The end of the source's standard error, masked, once it has all been read (the drain
        ends at end of file, soon after the source exits). The tail kept holds a credential's
        length more than is quoted: a credential in it is masked whole, and what's left of one
        the cut split is dropped."""
        if self.draining is not None:
            with contextlib.suppress(TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(self.draining), STDERR_DRAIN_SECONDS)
        masked = self.mask.text(bytes(self.stderr_tail).decode("utf-8", errors="replace"))
        if self.stderr_cut:
            # What the cut left of a credential it split is in the first credential's length.
            masked = masked[self.mask.longest :]
        return masked[-STDERR_TAIL_BYTES:]

    async def _drain_stderr(self, child: processes.ChildProcess) -> None:
        """Read the source's standard error as it comes, so it never fills its pipe, keeping only
        its end."""
        while chunk := await child.stderr.read(64 * 1024):
            self.stderr_tail.extend(chunk)
            cut = len(self.stderr_tail) - (STDERR_TAIL_BYTES + self.mask.longest)
            if cut > 0:
                del self.stderr_tail[:cut]
                self.stderr_cut = True

    async def _end(self, child: processes.ChildProcess) -> None:
        """Make sure the source has ended: close its input, give it the shutdown limit to exit,
        and stop it after that. Returns once it has been waited for."""
        child.close_stdin()
        try:
            await asyncio.wait_for(child.wait(), self.limits.shutdown)
        except TimeoutError:
            child.kill_tree()
            await child.wait()

    def _child(self) -> processes.ChildProcess:
        if self.child is None:
            msg = "the source hasn't been started"
            raise RuntimeError(msg)
        return self.child
