"""The runner contract's messages as Python types (spec: runner-protocol, plugin-sdk;
runner-contract design D2, D3, D11).

Core and every runner plugin use these, so the contract has one definition in Python (runner-sdk
design D2).

The JSON Schemas in protocol/schemas/runner/ are the source of truth (decision #7). These types
mirror them by hand until a generator is chosen, and the tests check every type against the
schemas.

``from_data`` is strict, like the schemas: an unknown field, a missing required field, a wrong type
or a value out of range raises ProtocolError, which the host treats as a protocol violation.
``to_data`` produces the JSON shape, leaving out optional fields that are absent.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, ClassVar, Literal, get_args

from troupe_plugin_sdk.effects import PatternError, pattern_regex

# Message and ProtocolError are re-exported: callers know them as part of the runner contract.
from troupe_plugin_sdk.messages import Message as Message
from troupe_plugin_sdk.messages import ProtocolError as ProtocolError
from troupe_plugin_sdk.messages import fail, json_field
from troupe_plugin_sdk.value_lists import read_one_of
from troupe_plugin_sdk.values import Declaration, DeclarationRefused

PROTOCOL_VERSION = 0
"""The protocol version this troupe speaks. Version 0 is the draft contract: it changes in place,
with no compatibility promise, until troupe commits to version 1 (strict-schemas design D9)."""
PROTOCOL_VERSIONS: tuple[int, ...] = (PROTOCOL_VERSION,)
"""The protocol versions a runner built on this SDK speaks, for its answer to initialize (spec:
plugin-sdk, "The runner contract's types have one definition")."""

RUN_ID_PATTERN = re.compile(r"\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
"""Run ids are UUIDs in canonical lowercase form (design D11)."""
REF_PATTERN = re.compile(r"\Asha256:[0-9a-f]{64}\Z")
RUNTIME_NAME_PATTERN = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""A runtime's name, as config names it (protocol/schemas/runtime.schema.json)."""
ENDPOINT_PATTERN = re.compile(
    r"\Ahttps?://(?:[A-Za-z0-9._~-]+|\[[0-9A-Fa-f:.]+\])(?::[0-9]{1,5})?(?:/[^?#\\\x00-\x20\x7f]*)?\Z"
)
"""An endpoint: http or https, a host, an optional port and path, and no user info, query, fragment,
whitespace or control character (protocol/schemas/runtime.schema.json)."""
ENDPOINT_ACCEPTED = (
    "an endpoint: an http or https URL with a host, and no user info, query, fragment, whitespace "
    "or control character"
)
"""What an endpoint must be, in words: a refusal says this, never the value (runtime-checks design
D8)."""
MODEL_PATTERN = re.compile(r"\A[^\x00-\x1f\x7f]{1,256}\Z")
NAME_PATTERN = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""A tool's name, and an input's: lowercase letters, digits and -, starting with a letter, at most
64 (tool/declaration.schema.json's ``name`` and ``fieldName``)."""

Capability = Literal["transcript-kinds", "step-tools", "resume"]
"""A capability of the contract (initialize.schema.json's ``capability``)."""
TRANSCRIPT_KINDS_CAPABILITY: Capability = "transcript-kinds"
"""Every transcript record of the run says what kind it is, and troupe stores each with its kind."""
STEP_TOOLS_CAPABILITY: Capability = "step-tools"
"""The runner offers its agent troupe's step tools, and ``Tools`` offers them only when the runner
took this capability: Steps on every run, and Output when run/start carries outputs. Its result
carries the outputs set (spec: step-tools)."""
RESUME_CAPABILITY: Capability = "resume"
"""The runner can pause a run on a pausing tool's call and carry it on from its conversation: it
takes run start's ``pausing`` and ``resume``, and may end part of a run with a ``paused``
result."""
CAPABILITIES: tuple[Capability, ...] = (
    TRANSCRIPT_KINDS_CAPABILITY,
    STEP_TOOLS_CAPABILITY,
    RESUME_CAPABILITY,
)
"""Every capability the contract defines; a name not listed here is refused."""
TranscriptKind = Literal["sent", "received", "note"]
"""What kind of record a transcript record is (run-transcript.schema.json's ``kind``)."""
TRANSCRIPT_KINDS: tuple[TranscriptKind, ...] = ("sent", "received", "note")

JSONRPC_PARSE_ERROR = -32700
JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_REFUSED = -32000
"""The application error code for a valid request the runner refuses (design D2)."""

ALREADY_INITIALIZED = "runner.already-initialized"
"""The contract's code for an initialize after the handshake a runner already answered (spec:
runner-protocol, "A second initialize is refused"; host-robustness design D4). JSON-RPC code
JSONRPC_REFUSED."""


def already_initialized(runner: str) -> tuple[str, str]:
    """The problem and fix a runner named ``runner`` refuses a second initialize with. The first
    handshake's answer stands: its protocol version and capabilities stay the run's."""
    return (
        f"The {runner} runner already answered initialize; that handshake stands, with the "
        "protocol version and capabilities it named.",
        "Send initialize once, as the first message to each runner process.",
    )


# The handshake


@dataclass(frozen=True)
class Named(Message):
    name: str = json_field("name", min_length=1)
    version: str = json_field("version", min_length=1)


@dataclass(frozen=True)
class InitializeParams(Message):
    protocol_versions: list[int] = json_field("protocolVersions", min_items=1, unique=True)
    host: Named = json_field("host")
    capabilities: list[Capability] = json_field("capabilities", unique=True)

    def _check(self, where: str) -> None:
        if any(version < 0 for version in self.protocol_versions):
            raise fail(where, "protocol versions start at 0")


@dataclass(frozen=True)
class InitializeResult(Message):
    protocol_version: int = json_field("protocolVersion", minimum=0)
    runner: Named = json_field("runner")
    capabilities: list[Capability] = json_field("capabilities", unique=True)


# Starting, cancelling and shutting down


@dataclass(frozen=True)
class StartLimits(Message):
    event_max_bytes: int = json_field("eventMaxBytes", minimum=1)


@dataclass(frozen=True)
class EffectsDeclaration(Message):
    """The actor's declared effects as run start carries them: all three lists, always present."""

    write: list[str] = json_field("write")
    delete: list[str] = json_field("delete")
    move: list[str] = json_field("move")

    def _check(self, where: str) -> None:
        for effect, patterns in (
            ("write", self.write),
            ("delete", self.delete),
            ("move", self.move),
        ):
            for pattern in patterns:
                try:
                    pattern_regex(pattern, effect)
                except PatternError as error:
                    raise fail(where, str(error)) from error


READ_ONLY_DECLARATION = EffectsDeclaration(write=[], delete=[], move=[])
"""What run start carries for an actor that declares nothing."""


@dataclass(frozen=True)
class Price(Message):
    """What a model costs, in US dollars per million tokens of each kind, as troupe resolved it
    from the runtime's prices (protocol/schemas/runtime.schema.json#/$defs/price). A rate that's
    absent is unknown, not zero."""

    input: float = json_field("input", minimum=0)
    output: float = json_field("output", minimum=0)
    cache_read: float | None = json_field("cacheRead", default=None, minimum=0)
    cache_write: float | None = json_field("cacheWrite", default=None, minimum=0)


RuntimeEngine = Literal["claude", "lm-studio", "ollama", "llama.cpp"]
"""What serves a runtime's endpoint, when the runtime names it
(protocol/schemas/runtime.schema.json#/$defs/engine). Not the init event's ``Engine``, which is
what the runner reports driving."""

RUNTIME_ENGINES: tuple[str, ...] = get_args(RuntimeEngine)
"""Every engine a runtime may name, in the schema's order."""


@dataclass(frozen=True)
class RunStartRuntime(Message):
    """The service a run talks to, as troupe resolved it. The credential's value is never here:
    when ``credential`` is true, it's in the runner's environment as ``TROUPE_RUNTIME_CREDENTIAL``
    (read it with ``troupe_plugin_sdk.credential.runtime_credential``)."""

    name: str = json_field("name", pattern=RUNTIME_NAME_PATTERN)
    model: str = json_field("model", pattern=MODEL_PATTERN)
    credential: bool = json_field("credential")
    endpoint: str | None = json_field(
        "endpoint", default=None, pattern=ENDPOINT_PATTERN, unquoted=ENDPOINT_ACCEPTED
    )
    """The base URL the runner's API is served under. None for an in-process runtime, which has
    no endpoint: its runner loads the model in its own process (in-process-runner design D5). A
    runner that talks to a service refuses a runtime without one."""
    price: Price | None = json_field("price", default=None)
    """The run's model's price, when the theatre prices it: the only price a runner may estimate
    a cost from (``troupe_plugin_sdk.cost.estimate``)."""
    engine: RuntimeEngine | None = json_field("engine", default=None)
    """What serves the endpoint, when the runtime names it; None when it names none, and the runner
    then assumes nothing about the service."""


OnContextFull = Literal["fail", "compact"]
"""What a run does when its engine's context fills: end with ``context-length``, or compact and
carry on, reporting each compaction with a ``context`` event (compaction-opt-in design D3)."""


ASK = "ask"
"""The pausing tool that asks a role a question, whose recommendation is read in run start's
``zone``."""
ASK_TO = "to"
"""``ask``'s input naming the role asked, whose schema lists the roles it may name."""


@dataclass(frozen=True)
class PausingInput(Message):
    """One input of a pausing tool, as its declaration's ``midStep`` gives it: a typed field
    (``value``), or a shaped one (``shape``, with its JSON Schema in full as ``schema``), never
    both (mid-step-ask design D3)."""

    description: str = json_field("description", min_length=1)
    required: bool = json_field("required")
    value: object = json_field("value", default=None)
    """Its type, for a typed input: one declaration, or a list of two or more
    (``value_lists.read_one_of``). None for a shaped input."""
    shape: str | None = json_field("shape", default=None, min_length=1)
    """The ``$id`` of the shape a shaped input's JSON is. None for a typed input."""
    schema: dict[str, object] | None = json_field("schema", default=None)
    """The shape's JSON Schema, every reference resolved: what a model is told the input is."""

    def _check(self, where: str) -> None:
        if self.shape is None and self.schema is None:
            if self.value is None:
                raise fail(where, "an input is typed, with value, or shaped, with shape and schema")
            self.declared(where)
            return
        if self.value is not None or self.shape is None or self.schema is None:
            raise fail(where, "a shaped input has shape and schema, and no value")

    @property
    def shaped(self) -> bool:
        """Whether the input is shaped: JSON of a published shape, not a typed value."""
        return self.shape is not None

    def declared(self, where: str = "PausingInput") -> tuple[Declaration, ...]:
        """The input's type, read: one declaration, or the several its value may be one of."""
        if self.value is None:
            raise fail(where, "a shaped input has no type to read")
        try:
            return read_one_of(self.value, field="value")
        except DeclarationRefused as refused:
            problem = f"{refused.problem}; valid: {refused.valid}"
            raise fail(f"{where}.{refused.field}", problem) from None


@dataclass(frozen=True)
class PausingTool(Message):
    """A pausing tool the actor is offered mid-step, in its mid-step form."""

    name: str = json_field("name", pattern=NAME_PATTERN)
    description: str = json_field("description", min_length=1)
    inputs: dict[str, PausingInput] = json_field("inputs")

    def _check(self, where: str) -> None:
        for name in self.inputs:
            if not NAME_PATTERN.match(name):
                raise fail(f"{where}.inputs", f"{name!r} doesn't match {NAME_PATTERN.pattern}")
        if self.name == ASK:
            self._roles(where)

    def roles(self) -> tuple[str, ...]:
        """The roles an ``ask`` call's ``to`` may name: its ``to`` input's schema's ``enum``, the
        roles the performance's config declares (questions-to-roles design D3, D4)."""
        return self._roles("PausingTool")

    def _roles(self, where: str) -> tuple[str, ...]:
        to = self.inputs.get(ASK_TO)
        schema = to.schema if to is not None else None
        enum = schema.get("enum") if schema is not None else None
        if (
            not isinstance(enum, list)
            or not enum
            or not all(isinstance(role, str) and NAME_PATTERN.match(role) for role in enum)
        ):
            raise fail(
                f"{where}.inputs.{ASK_TO}",
                "ask's to is shaped, with the roles it may name as its schema's enum: a list of "
                "one or more role names",
            )
        return tuple(enum)


@dataclass(frozen=True)
class Pausing(Message):
    """The pausing tools a run offers, and the file its runner writes its conversation to when it
    pauses. Only for a runner that accepted ``resume``."""

    tools: list[PausingTool] = json_field("tools", min_items=1)
    conversation: str = json_field("conversation", min_length=1)

    def _check(self, where: str) -> None:
        names = [tool.name for tool in self.tools]
        repeated = sorted({name for name in names if names.count(name) > 1})
        if repeated:
            raise fail(f"{where}.tools", f"offers {', '.join(repeated)} more than once")


@dataclass(frozen=True)
class ResumedCall(Message):
    """The call a run paused on."""

    call_id: str = json_field("callId", min_length=1)
    tool: str = json_field("tool", pattern=NAME_PATTERN)


@dataclass(frozen=True)
class CallResult(Message):
    """A paused call's result, which the runner gives the model as the call's output."""

    content: str = json_field("content")
    """The result as text: for a tool that ended, its outputs as compact JSON."""
    is_error: bool = json_field("isError")


@dataclass(frozen=True)
class Resume(Message):
    """What a run carried on after a pause starts from: the conversation the runner wrote, the
    call it paused on and its result, and the seq its events carry on from (init has it)."""

    conversation: str = json_field("conversation", min_length=1)
    call: ResumedCall = json_field("call")
    result: CallResult = json_field("result")
    seq: int = json_field("seq", minimum=1)


@dataclass(frozen=True)
class RunStartParams(Message):
    run_id: str = json_field("runId", pattern=RUN_ID_PATTERN)
    direction: str = json_field("direction")
    workspace: str = json_field("workspace", min_length=1)
    options: dict[str, object] = json_field("options")
    limits: StartLimits = json_field("limits")
    effects: EffectsDeclaration = json_field("effects")
    scratch: str = json_field("scratch", min_length=1)
    on_context_full: OnContextFull = json_field("onContextFull")
    character: str | None = json_field("character", default=None)
    runtime: RunStartRuntime | None = json_field("runtime", default=None)
    outputs: dict[str, object] | None = json_field("outputs", default=None)
    """The actor's declared outputs, by name (value.schema.json#/$defs/output; read them with
    ``troupe_plugin_sdk.outputs.read_outputs``). Only to a runner that accepted step-tools, for an
    actor that declares outputs; None otherwise."""
    zone: str | None = json_field("zone", default=None, min_length=1)
    """The recording machine's zone, an IANA name, which Output reads a value in, and an ``ask``
    call's recommendation is read in: present when ``outputs`` is, and when ``pausing`` offers
    ``ask`` (mid-step-ask design D4)."""
    pausing: Pausing | None = json_field("pausing", default=None)
    """The pausing tools the actor is offered. None: the run offers none, and never pauses."""
    exits: list[str] | None = json_field("exits", default=None, min_items=2, unique=True)
    """The exits the run's step can take, which Finish chooses among (step-exits design D3). Only
    to a runner that accepted step-tools, for a step of two or more; None otherwise, and the run
    takes its step's one exit."""
    resume: Resume | None = json_field("resume", default=None)
    """Present when troupe carries a paused run on. None: the run starts from its direction."""

    def _check(self, where: str) -> None:
        if self.outputs is not None and self.zone is None:
            raise fail(where, "outputs come with zone: outputs without one")
        asks = self.pausing is not None and ASK in [tool.name for tool in self.pausing.tools]
        if asks and self.zone is None:
            raise fail(where, "ask is offered with zone, which its recommendation is read in")
        if self.zone is not None and self.outputs is None and not asks:
            raise fail(where, "zone comes with outputs, or with ask offered: zone without either")
        if self.outputs is not None and not self.outputs:
            raise fail(where, "outputs, when present, names at least one output")
        for name in self.exits or ():
            if not EXIT_NAME.fullmatch(name):
                raise fail(f"{where}.exits", f"{name!r} isn't an exit's name")


@dataclass(frozen=True)
class RunStartResult(Message):
    run_id: str = json_field("runId", pattern=RUN_ID_PATTERN)


@dataclass(frozen=True)
class RunCancelParams(Message):
    run_id: str = json_field("runId", pattern=RUN_ID_PATTERN)


@dataclass(frozen=True)
class Empty(Message):
    """The params of shutdown, and the result of run/cancel and shutdown."""


# Run events


@dataclass(frozen=True)
class Engine(Message):
    name: str = json_field("name", min_length=1)
    version: str | None = json_field("version", default=None, min_length=1)
    model: str | None = json_field("model", default=None, min_length=1)


@dataclass(frozen=True)
class Usage(Message):
    """Token counts, where the engine reports them.

    ``input_tokens``, ``cache_read_tokens`` and ``cache_write_tokens`` add up to the run's whole
    input: ``input_tokens`` leaves out what the two cache counters count, so subtract whatever the
    engine's input count includes of the cache's reads and writes. Leave a cache counter out (None)
    when you can't report it, never estimate one; input you can't separate into a cache counter
    stays in ``input_tokens``.
    """

    input_tokens: int | None = json_field("inputTokens", default=None, minimum=0)
    output_tokens: int | None = json_field("outputTokens", default=None, minimum=0)
    cache_read_tokens: int | None = json_field("cacheReadTokens", default=None, minimum=0)
    cache_write_tokens: int | None = json_field("cacheWriteTokens", default=None, minimum=0)


@dataclass(frozen=True)
class RunEvent(Message):
    """Every run event: the run id, its seq, and (as TYPE) its type."""

    run_id: str = json_field("runId", pattern=RUN_ID_PATTERN)
    seq: int = json_field("seq", minimum=0)


@dataclass(frozen=True)
class InitEvent(RunEvent):
    TYPE: ClassVar[str | None] = "init"
    runner: Named = json_field("runner")
    tools: list[str] = json_field("tools")
    effects: Literal["checked", "translated"] = json_field("effects")
    """How the runner applies the declared effects."""
    engine: Engine | None = json_field("engine", default=None)

    def _check(self, where: str) -> None:
        # Its seq is 0, or a carried-on run's resume.seq: the host checks which (runner-resume
        # design D4).
        if any(not tool for tool in self.tools):
            raise fail(where, "tool names must not be empty")


@dataclass(frozen=True)
class TurnEvent(RunEvent):
    TYPE: ClassVar[str | None] = "turn"
    role: Literal["assistant", "user"] = json_field("role")
    text: str = json_field("text")


@dataclass(frozen=True)
class ToolCallEvent(RunEvent):
    TYPE: ClassVar[str | None] = "tool_call"
    call_id: str = json_field("callId", min_length=1)
    tool: str = json_field("tool", min_length=1)
    input_summary: str = json_field("inputSummary")


@dataclass(frozen=True)
class ToolResultEvent(RunEvent):
    TYPE: ClassVar[str | None] = "tool_result"
    call_id: str = json_field("callId", min_length=1)
    is_error: bool = json_field("isError")
    output_summary: str = json_field("outputSummary")
    output_bytes: int = json_field("outputBytes", minimum=0)


RetryReason = Literal["authentication", "rate-limit", "network", "server", "other"]
"""Why the engine or runner is retrying, or would have retried: the contract's closed list
(run-event.schema.json ``$defs/retryReason``). Each means the same as the failure reason of the same
name."""

RETRY_REASONS: tuple[RetryReason, ...] = get_args(RetryReason)


@dataclass(frozen=True)
class RetryEvent(RunEvent):
    TYPE: ClassVar[str | None] = "retry"
    attempt: int = json_field("attempt", minimum=1)
    delay_ms: int = json_field("delayMs", minimum=0)
    reason: RetryReason = json_field("reason")
    max_attempts: int | None = json_field("maxAttempts", default=None, minimum=1)
    message: str | None = json_field("message", default=None)


ContextKind = Literal["compacted", "truncated", "other"]
"""What a ``context`` event says happened: earlier content summarised, dropped outright, or a
loss neither names (the message then says what)."""

ContextBy = Literal["engine", "runner"]
"""Who reduced the conversation: the engine on its own, or the runner in the conversation it
holds."""


@dataclass(frozen=True)
class ContextEvent(RunEvent):
    """Content of the run's conversation was compacted or dropped and the run carries on. Each
    count is None when the engine or runner doesn't know it, and is then left out."""

    TYPE: ClassVar[str | None] = "context"
    kind: ContextKind = json_field("kind")
    by: ContextBy = json_field("by")
    message: str = json_field("message")
    tokens_before: int | None = json_field("tokensBefore", default=None, minimum=0)
    tokens_after: int | None = json_field("tokensAfter", default=None, minimum=0)
    messages_before: int | None = json_field("messagesBefore", default=None, minimum=0)
    messages_after: int | None = json_field("messagesAfter", default=None, minimum=0)


@dataclass(frozen=True)
class LogEvent(RunEvent):
    TYPE: ClassVar[str | None] = "log"
    level: Literal["debug", "info", "warning", "error"] = json_field("level")
    message: str = json_field("message")


FailureReason = Literal[
    "authentication",
    "quota",
    "rate-limit",
    "network",
    "server",
    "configuration",
    "context-length",
    "output-limit",
    "refused",
    "turn-limit",
    "budget",
    "cancelled",
    "engine",
    "runner",
    "other",
]
"""Why a run failed: the contract's closed list (run-event.schema.json ``$defs/failureReason``,
which says what each means). A failure the list has no entry for is ``other``."""

FAILURE_REASONS: tuple[FailureReason, ...] = get_args(FailureReason)

NotRetried = Literal["side-effect"]
"""Why a runner didn't retry a failure it would otherwise have retried: the contract's closed list
(run-event.schema.json ``$defs/notRetried``). ``side-effect``: a tool call had already been carried
out or answered, and a retry could carry it out again."""

NOT_RETRIED: tuple[NotRetried, ...] = get_args(NotRetried)


@dataclass(frozen=True)
class ServedModelEvent(RunEvent):
    """A model other than the one init named answered part of the run: sent the first time each
    such model answers, never for init's model, never twice for one model (``ServedModels``
    decides)."""

    TYPE: ClassVar[str | None] = "served_model"
    model: str = json_field("model", pattern=MODEL_PATTERN)


@dataclass(frozen=True)
class PauseCall(Message):
    """The pausing call a ``paused`` result stopped on: its id, as its ``tool_call`` named it, the
    tool, and its inputs as written, already checked against the tool's inputs: a string or a
    number for a typed input, the JSON the model gave for a shaped one."""

    call_id: str = json_field("callId", min_length=1)
    tool: str = json_field("tool", pattern=NAME_PATTERN)
    input: dict[str, object] = json_field("input")

    def _check(self, where: str) -> None:
        for name in self.input:
            if not NAME_PATTERN.match(name):
                raise fail(f"{where}.input", f"{name!r} doesn't match {NAME_PATTERN.pattern}")


ResultStatus = Literal["ok", "error", "paused"]
"""How a run's part ended: ``ok`` and ``error`` end the run, ``paused`` stops it on a pausing
call, to be carried on."""


EXIT_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""An exit's name, as a flow's step names it."""


@dataclass(frozen=True)
class ExitChosen(Message):
    """The exit a run's agent chose with Finish, and why (step-exits design D3)."""

    exit: str = json_field("exit", pattern=EXIT_NAME)
    reason: str = json_field("reason", min_length=1)


@dataclass(frozen=True)
class ResultEvent(RunEvent):
    TYPE: ClassVar[str | None] = "result"
    status: ResultStatus = json_field("status")
    message: str = json_field("message")
    reason: FailureReason | None = json_field("reason", default=None)
    """Why the run failed: present exactly when status is error, wherever a result appears."""
    not_retried: NotRetried | None = json_field("notRetried", default=None)
    """Why the runner held back from retrying this failure: only on an error result whose reason is
    a retry reason. None: it retried until its attempts ran out, or doesn't retry this failure."""
    turns: int | None = json_field("turns", default=None, minimum=0)
    duration_ms: int | None = json_field("durationMs", default=None, minimum=0)
    usage: Usage | None = json_field("usage", default=None)
    cost_usd: float | None = json_field("costUsd", default=None, minimum=0)
    """What the engine or its service reported. Never a number the runner worked out."""
    estimated_cost_usd: float | None = json_field("estimatedCostUsd", default=None, minimum=0)
    """An estimate from run/start's price, sent only when nothing reported a cost."""
    outputs: dict[str, object] | None = json_field("outputs", default=None)
    """Each output the agent set, by name, as a recorded typed value
    (value.schema.json#/$defs/value; ``Tools.outputs_data()`` gives them). Only when run/start
    carried outputs."""
    exit: ExitChosen | None = json_field("exit", default=None)
    """The exit the agent last chose with Finish (``Tools.exit_data()`` gives it). Only when
    run/start carried exits; None when it chose none."""
    pause: PauseCall | None = json_field("pause", default=None)
    """The call the run paused on: present exactly when status is paused."""

    def _check(self, where: str) -> None:
        if self.cost_usd is not None and self.estimated_cost_usd is not None:
            raise fail(where, "a result carries costUsd or estimatedCostUsd, never both")

    def __post_init__(self) -> None:
        if self.status == "paused" and self.pause is None:
            raise fail("ResultEvent", "a paused result needs a pause, naming the call")
        if self.status != "paused" and self.pause is not None:
            raise fail("ResultEvent", f"only a paused result has a pause, not an {self.status} one")
        if self.status == "paused" and self.reason is not None:
            raise fail("ResultEvent", f"a paused result has no reason, not {self.reason!r}")
        if self.status == "paused" and self.not_retried is not None:
            raise fail(
                "ResultEvent", f"a paused result has no notRetried, not {self.not_retried!r}"
            )
        if self.status == "error" and self.reason is None:
            raise fail("ResultEvent", "an error result needs a reason")
        if self.status == "ok" and self.reason is not None:
            raise fail("ResultEvent", f"an ok result has no reason, not {self.reason!r}")
        if self.status == "ok" and self.not_retried is not None:
            raise fail("ResultEvent", f"an ok result has no notRetried, not {self.not_retried!r}")
        if self.not_retried is not None and self.reason not in RETRY_REASONS:
            raise fail(
                "ResultEvent",
                "notRetried is only on an error result whose reason a retry can name, not "
                f"beside {self.reason!r}",
            )


EventType = Literal[
    "init", "turn", "tool_call", "tool_result", "retry", "context", "log", "served_model", "result"
]


@dataclass(frozen=True)
class OversizedEvent(RunEvent):
    """Written by troupe in place of an event over the maximum size; never sent by a runner."""

    TYPE: ClassVar[str | None] = "oversized"
    original_type: EventType = json_field("originalType")
    bytes: int = json_field("bytes", minimum=1)
    ref: str = json_field("ref", pattern=REF_PATTERN)


EVENT_TYPES: dict[str, type[RunEvent]] = {
    cls.TYPE: cls
    for cls in (
        InitEvent,
        TurnEvent,
        ToolCallEvent,
        ToolResultEvent,
        RetryEvent,
        ContextEvent,
        LogEvent,
        ServedModelEvent,
        ResultEvent,
    )
    if cls.TYPE is not None
}
"""The event types a runner may send, by their ``type``."""


def parse_event(data: object) -> RunEvent:
    """A run event sent by a runner. ``oversized`` is troupe's own and is refused here."""
    if not isinstance(data, dict):
        raise fail("run event", "must be an object")
    kind = data.get("type")
    if not isinstance(kind, str) or kind not in EVENT_TYPES:
        raise fail("run event", f"unknown event type {kind!r}")
    return EVENT_TYPES[kind].from_data(data)


@dataclass(frozen=True)
class TranscriptRecord(Message):
    run_id: str = json_field("runId", pattern=RUN_ID_PATTERN)
    record: str = json_field("record")
    encoding: Literal["utf-8", "base64"] | None = json_field("encoding", default=None)
    kind: TranscriptKind | None = json_field("kind", default=None)


# Errors and JSON-RPC envelopes


@dataclass(frozen=True)
class ErrorData(Message):
    """troupe's structured error (protocol/schemas/error.schema.json) carried in an error's data."""

    code: str = json_field("code", pattern=re.compile(r"\A[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+\Z"))
    problem: str = json_field("problem", min_length=1)
    fix: str = json_field("fix", min_length=1)
    path: str | None = json_field("path", default=None, min_length=1)
    details: dict[str, object] | None = json_field("details", default=None)


@dataclass(frozen=True)
class RpcError(Message):
    code: int = json_field("code")
    message: str = json_field("message", min_length=1)
    data: ErrorData = json_field("data")


def request(id_: int, method: str, params: Message) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params.to_data()}


def notification(method: str, params: Message) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "method": method, "params": params.to_data()}


def success(id_: int | str, result: Message) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "result": result.to_data()}


@dataclass(frozen=True)
class Incoming:
    """One message from a runner, sorted by kind. Exactly one of the three groups is set."""

    method: str | None = None
    params: object = None
    id: int | str | None = None
    result: dict[str, Any] | None = None
    error: RpcError | None = None


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data: dict[str, object] = {}
    for key, value in pairs:
        if key in data:
            raise ProtocolError(f"ambiguous JSON: the key {key!r} appears more than once")
        data[key] = value
    return data


def _no_non_finite(constant: str) -> object:
    raise ProtocolError(f"not JSON: {constant} isn't a JSON number")


def loads_strict(line: bytes) -> object:
    """Parse one line of JSON, refusing what Python's reader would quietly accept (design D1a):
    a duplicated key (it would keep the last value) and NaN or Infinity (not JSON)."""
    try:
        return json.loads(line, object_pairs_hook=_no_duplicate_keys, parse_constant=_no_non_finite)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProtocolError(f"not JSON: {error}") from error


REPLACEMENT = "\ufffd"
"""What a lone surrogate becomes in a runner's text: U+FFFD, Unicode's replacement character."""


def unicode_text(value: Any) -> Any:  # noqa: ANN401 - a JSON value
    """``value`` with each lone surrogate in its strings, keys included, replaced by U+FFFD. JSON
    can escape one (``\\ud800``) and ``json.loads`` decodes it, but it isn't Unicode text: it
    can't be UTF-8, and the contract refuses it (spec: runner-protocol, "A message's strings are
    Unicode text"). A runner records each replacement (``unicode_text_counted``; host-robustness
    design D3b), so none is silent."""
    return unicode_text_counted(value)[0]


def unicode_text_counted(value: Any) -> tuple[Any, int]:  # noqa: ANN401 - a JSON value
    """``unicode_text(value)``, and how many lone surrogates it replaced. Walked without recursion,
    so a value nested as deep as ``json.loads`` reads is never a RecursionError (review of #437)."""
    count = 0

    def text(string: str) -> str:
        nonlocal count
        found = sum(1 for char in string if "\ud800" <= char <= "\udfff")
        if not found:
            return string
        count += found
        return "".join(REPLACEMENT if "\ud800" <= char <= "\udfff" else char for char in string)

    root: list[Any] = [None]
    waiting: list[tuple[Any, Any, Any]] = [(value, root, 0)]  # (value, its container, its key)
    while waiting:
        item, container, key = waiting.pop()
        if isinstance(item, str):
            container[key] = text(item)
        elif isinstance(item, list):
            copied: list[Any] = [None] * len(item)
            container[key] = copied
            waiting.extend((child, copied, index) for index, child in enumerate(item))
        elif isinstance(item, dict):
            mapping: dict[Any, Any] = {}
            container[key] = mapping
            for child_key, child in item.items():
                clean_key = text(child_key) if isinstance(child_key, str) else child_key
                mapping[clean_key] = None  # keeps the keys' order; the value is filled in below
                waiting.append((child, mapping, clean_key))
        else:
            container[key] = item
    return root[0], count


def encode_line(message: object) -> tuple[bytes, int]:
    """One message as the line a runner writes, compact JSON, UTF-8, ended by a line feed, and how
    many lone surrogates in its strings were written as U+FFFD (``unicode_text``), so the line never
    holds one and writing it never fails. A runner says so on standard error when the count isn't
    0: an event's were already recorded by ``EventNumbering.numbered`` (design D3b)."""
    clean, replaced = unicode_text_counted(message)
    text = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))
    return text.encode("utf-8") + b"\n", replaced


def replaced_note(runner: str, message: object, replaced: int) -> bytes:
    """The line a runner writes to standard error when ``encode_line`` replaced ``replaced`` lone
    surrogates in ``message``: where no event could record it, such as an error answer to
    run/start (host-robustness design D3b). The host keeps standard error with the run."""
    what = "a message"
    if isinstance(message, dict):
        if isinstance(message.get("method"), str):
            what = f"a {message['method']} message"
        elif "id" in message:
            what = f"the answer to request {message['id']!r}"
    many = replaced != 1
    return (
        f"{runner} runner: the engine's text wasn't Unicode: {replaced} lone "
        f"surrogate{'s' if many else ''} in {what} {'were' if many else 'was'} written as "
        "U+FFFD\n"
    ).encode()


def surrogate_paths(value: object, path: str = "") -> list[str]:
    """The dotted path of every string, or object whose key, holds a lone surrogate, in order."""
    return [where for where, _ in _surrogates(value, path)]


def lone_surrogate(value: object, path: str = "") -> tuple[str, str] | None:
    """Where in a parsed message a string, key or value, holds a lone surrogate, and which: JSON can
    escape one (``\\ud800``) but it isn't Unicode text, so the contract refuses it (spec:
    runner-protocol, "A message's strings are Unicode text"). The place is a dotted path to the
    string (``params.record``), or to the object whose key holds it; None when there's none."""
    return next(_surrogates(value, path), None)


def _surrogates(value: object, path: str) -> Iterator[tuple[str, str]]:
    """Each lone surrogate's place and character, first to last, walked without recursion."""
    waiting: list[tuple[object, str]] = [(value, path)]
    while waiting:
        item, where = waiting.pop()
        if isinstance(item, str):
            found = _surrogate_in(item, where)
            if found is not None:
                yield found
        elif isinstance(item, dict):
            children: list[tuple[object, str]] = []
            for key, child in item.items():
                in_key = _surrogate_in(str(key), where)
                if in_key is not None:
                    children.append((in_key[1], in_key[0]))  # a key's own surrogate: its object
                children.append((child, _join(where, str(key))))
            waiting.extend(reversed(children))
        elif isinstance(item, list):
            waiting.extend(reversed([(child, f"{where}[{n}]") for n, child in enumerate(item)]))


def _surrogate_in(text: str, path: str) -> tuple[str, str] | None:
    for char in text:
        if "\ud800" <= char <= "\udfff":
            return path or "the message", char
    return None


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def parse_line(line: bytes) -> Incoming:
    """Read one line a runner wrote: a notification, a success response or an error response."""
    return parse_message(loads_strict(line))


def parse_message(data: object) -> Incoming:
    """Read one message a runner wrote, already parsed from its line (``loads_strict``), so that a
    host can mask its strings between the two (host-robustness design D1)."""
    if not isinstance(data, dict) or data.get("jsonrpc") != "2.0":
        raise ProtocolError("not a JSON-RPC 2.0 message")
    keys = set(data) - {"jsonrpc"}
    if keys == {"method", "params"}:
        if not isinstance(data["method"], str):
            raise ProtocolError("a notification's method must be a string")
        return Incoming(method=data["method"], params=data["params"])
    if keys == {"id", "result"}:
        if not isinstance(data["id"], int | str) or isinstance(data["id"], bool):
            raise ProtocolError("a response's id must be an integer or a string")
        if not isinstance(data["result"], dict):
            raise ProtocolError("a response's result must be an object")
        return Incoming(id=data["id"], result=data["result"])
    if keys == {"id", "error"}:
        id_ = data["id"]
        if id_ is not None and (not isinstance(id_, int | str) or isinstance(id_, bool)):
            raise ProtocolError("an error response's id must be an integer, a string or null")
        return Incoming(id=id_, error=RpcError.from_data(data["error"]))
    raise ProtocolError(
        "not a notification or a response that a runner may send "
        f"(fields: {', '.join(sorted(keys))})"
    )
