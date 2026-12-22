"""Claude Code's stream-json, mapped onto run events one line at a time (design D5).

The mapper is pure: a line of Claude Code's standard output goes in, and the transcript record and
run events it maps to come out, with no I/O. The runner and the fixture tests use the same mapper,
so the mapping the tests check is the mapping the runner runs. Events come out without ``runId``
and ``seq``: the runner numbers them as it sends them.

The mapping is contributing/runners.md's "Mapping an engine: Claude Code" table, plus what the
table leaves open: retries with no HTTP status, permission denials, records it doesn't name,
lines that aren't JSON, and summaries cut to fit the event limit.
"""

import base64
import json
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, TypeGuard

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import ServedModels
from troupe_runner_claude_code import NAME
from troupe_runner_claude_code.defaults import SUMMARY_MAX_BYTES
from troupe_runner_claude_code.pause_hook import PREFIX, PauseRecord

ENGINE = "claude-code"
"""The engine's name in the init event."""

EFFECTS_MODE = "translated"
"""How the runner applies the actor's declared effects, as init reports it: it translates them
into Claude Code's permission rules (declared-effects design D8)."""

SUBTYPE_REASONS = {
    "error_max_turns": "turn-limit",
    "error_max_budget_usd": "budget",
    "error_during_execution": "engine",
}
"""The failure reason for each result subtype other than success; any other is other
(failure-reason design D6)."""

TERMINAL_REASONS = {
    "prompt_too_long": "context-length",
    "blocking_limit": "context-length",
}
"""The failure reason for each terminal_reason that names why a failed run ended, checked before
the error code, the retry and the status: with compaction off, the API refusing a request as too
long is prompt_too_long, and Claude Code stopping before one that wouldn't fit is blocking_limit
(compaction-off design D2)."""

API_ERROR_REASONS = {
    "authentication_failed": "authentication",
    "billing_error": "quota",
    "rate_limit": "rate-limit",
    "max_output_tokens": "output-limit",
}
"""The failure reason for each of Claude Code's API error codes that names its cause outright. A
generic one (server_error, unknown) is left to the last retry or the HTTP status: Claude Code calls
a refused connection server_error (the network-retries fixture)."""

USAGE = {
    "input_tokens": "inputTokens",
    "output_tokens": "outputTokens",
    "cache_read_input_tokens": "cacheReadTokens",
    "cache_creation_input_tokens": "cacheWriteTokens",
}
"""Claude Code's usage counters, by the names the result event gives them."""

SYNTHETIC_MODEL = "<synthetic>"
"""The model Claude Code names on an assistant message it made itself, such as an API error's
text: no model answered it, so it's never a served model."""

SUMMARY_FIELDS = {
    "turn": "text",
    "tool_call": "inputSummary",
    "tool_result": "outputSummary",
    "retry": "message",
    "log": "message",
    "context": "message",
    "result": "message",
}
"""The one free-text field of each event type that may be cut to fit. An init has none: its tool
list can't be cut, and troupe stores an init too large to keep inline as an oversized event."""

_SIZING_RUN_ID = "00000000-0000-4000-8000-000000000000"
_SIZING_SEQ = 10**15
"""Stand-ins for the runId and seq the runner adds, at least as long as any real ones, so an
event that fits here fits when it is sent."""


@dataclass(frozen=True)
class Transcript:
    """One native line as a run/transcript record."""

    record: str
    encoding: str | None = None
    """None for UTF-8 text (the contract's default), or "base64"."""


@dataclass(frozen=True)
class Event:
    """One run event, without runId and seq."""

    event: dict[str, Any]


@dataclass(frozen=True)
class ResumedResult:
    """Where a resumed run's paused call's ``tool_result`` goes: right after ``init``. The runner
    sends the plugin SDK's (``ResumedNumbering.tool_result``), built from ``resume.result``
    (claude-code-resume design D6)."""


Out = Transcript | Event | ResumedResult


@dataclass(frozen=True)
class Pausing:
    """What the mapper needs for a run that can pause (claude-code-resume design D4, D6, D7)."""

    tools: frozenset[str]
    """The pausing tools' names, as troupe offered them."""
    read_pause: Callable[[], PauseRecord | None]
    """The call the runner's hook deferred in this part, if any: read at the result."""
    carried_cost: float = 0.0
    """The cost of the earlier parts, which Claude Code's total includes: 0 for the first."""
    resumed_call: str | None = None
    """The call a resumed part carries on, whose result troupe gave it."""


class NotJsonError(ValueError):
    """A line or message that isn't strict JSON."""


def _refuse_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise NotJsonError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _refuse_constant(name: str) -> object:
    raise NotJsonError(f"{name} isn't JSON")


def loads_strict(text: str) -> object:
    """``text`` as JSON, refusing duplicate keys, NaN and Infinity, as troupe's host does."""
    try:
        return json.loads(
            text, object_pairs_hook=_refuse_duplicates, parse_constant=_refuse_constant
        )
    except (json.JSONDecodeError, RecursionError) as error:
        raise NotJsonError(str(error)) from error


def _utf8_size(text: str) -> int:
    return len(text.encode("utf-8"))


def cut(text: str, limit: int) -> str:
    """``text`` in at most ``limit`` UTF-8 bytes. A cut text ends on a character boundary, with
    a suffix saying how many bytes were left out."""
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    kept = max(0, limit - len(f" … [{len(data)} bytes left out]".encode()))
    while True:
        head = data[:kept].decode("utf-8", errors="ignore")
        suffix = f" … [{len(data) - _utf8_size(head)} bytes left out]"
        if _utf8_size(head) + _utf8_size(suffix) <= limit or kept == 0:
            return head + suffix
        kept -= 1


def event_size(event: dict[str, Any]) -> int:
    """The bytes troupe's host counts for ``event`` once the runner has numbered it."""
    sized = {"runId": _SIZING_RUN_ID, "seq": _SIZING_SEQ, **event}
    return len(json.dumps(sized, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _add_counters(record: dict[str, Any], event: dict[str, Any]) -> None:
    """A result's turns, duration and token counts, each only when Claude Code gave it."""
    if _is_count(record.get("num_turns")):
        event["turns"] = record["num_turns"]
    if _is_count(record.get("duration_ms")):
        event["durationMs"] = record["duration_ms"]
    usage = record.get("usage")
    if isinstance(usage, dict):
        counters = {
            ours: usage[theirs] for theirs, ours in USAGE.items() if _is_count(usage.get(theirs))
        }
        if counters:
            event["usage"] = counters


def _is_count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, int | float) and not isinstance(value, bool)


class Mapper:
    """Maps one run's lines. Feed it every line Claude Code writes, in order."""

    def __init__(
        self,
        runner_version: str,
        event_max_bytes: int,
        summary_max_bytes: int = SUMMARY_MAX_BYTES,
        outputs: Callable[[], dict[str, object] | None] | None = None,
        pausing: Pausing | None = None,
        exit_: Callable[[], dict[str, str] | None] | None = None,
    ) -> None:
        self._runner_version = runner_version
        self._pausing = pausing
        self._resumed_pending = pausing is not None and pausing.resumed_call is not None
        """Whether the resumed call's tool_result is still to go, after init."""
        self._outputs = outputs
        """Reads the outputs the run's Output calls set, for its result (spec: step-tools)."""
        self._exit = exit_
        """Reads the exit the run's Finish calls chose, for its result (step-exits design D3)."""
        self._replaced = 0
        self._event_max_bytes = event_max_bytes
        self._summary_max_bytes = summary_max_bytes
        self._init_sent = False
        self._held: list[dict[str, Any]] = []
        """Logs about records before the init record, sent once init is."""
        self._calls: set[str] = (
            set() if pausing is None or pausing.resumed_call is None else {pausing.resumed_call}
        )
        self._noted: set[str] = set()
        self._served = ServedModels(None)
        """The models that answered, against system/init's (spec: claude-code-events, "An
        assistant message's other model is a served_model event")."""
        self._result_sent = False
        self._silenced = False
        self._api_error: str | None = None
        """The last assistant record's error code, Claude Code's own word for an API error; None
        when that record had none."""
        self._retry_reason: str | None = None
        """The reason of the last retry sent since the last assistant record without an error."""
        self.engine_version: str | None = None
        """Claude Code's version, as its init record said: a paused part keeps it."""
        self.total_cost_usd: float | None = None
        """Claude Code's total cost, every part included, as its result record said."""

    def hold_warnings(self, messages: Iterable[str]) -> None:
        """Warnings to send as logs once init is, so they come before the result."""
        self._held.extend(_log("warning", message) for message in messages)

    @property
    def init_sent(self) -> bool:
        return self._init_sent

    @property
    def result_sent(self) -> bool:
        return self._result_sent

    def take_replaced(self) -> int:
        """How many lone surrogates (escapes in Claude Code's JSON) ``feed`` has replaced with
        U+FFFD since it was last asked: the runner records them (host-robustness design D3b)."""
        replaced, self._replaced = self._replaced, 0
        return replaced

    def silence(self) -> None:
        """Send no more events, only transcript records: the run was cancelled."""
        self._silenced = True

    def feed(self, line: bytes) -> list[Out]:
        """The transcript record and events for one line of Claude Code's standard output,
        without its line ending."""
        out: list[Out] = [_transcript(line)]
        if self._silenced or self._result_sent:
            return out
        try:
            text = line.decode("utf-8")
            record, replaced = p.unicode_text_counted(loads_strict(text))
            self._replaced += replaced
        except UnicodeDecodeError, NotJsonError:
            record = None
        if not isinstance(record, dict):
            events = [_log("warning", "Claude Code wrote a line that isn't a JSON object")]
        else:
            events = self._map(record)
        return out + self._order(events)

    def finish(self, exit_status: int | None) -> list[Out]:
        """The events for Claude Code having ended with ``exit_status`` (None if unknown).

        A run that ended before Claude Code's init gets a synthetic init and a log naming the exit
        code, so the person can see why it went nowhere. Otherwise nothing: a missing result is
        troupe's to derive, and the runner never invents one.
        """
        if self._silenced or self._init_sent:
            return []
        how = "exit code unknown" if exit_status is None else f"exit code {exit_status}"
        return self._end_before_init(
            f"Claude Code ended ({how}) before it reported its init record"
        )

    def cannot_start(self, problem: str) -> list[Out]:
        """The events for Claude Code failing to start: a synthetic init and a log saying why."""
        return self._end_before_init(problem)

    def _end_before_init(self, problem: str) -> list[Out]:
        self._init_sent = True
        held, self._held = self._held, []
        ended = _log("error", problem)
        return [
            Event(self._synthetic_init()),
            *self._after_init(),
            *(self._fit(event) for event in [*held, ended]),
        ]

    def _after_init(self) -> list[Out]:
        """The resumed call's tool_result, once, right after init (design D6)."""
        if not self._resumed_pending:
            return []
        self._resumed_pending = False
        return [ResumedResult()]

    # Ordering init

    def _order(self, events: list[dict[str, Any]]) -> list[Out]:
        """``events`` with init first: logs before init are held for it, and any other event
        before init sends a synthetic one."""
        out: list[Out] = []
        for event in events:
            if event["type"] == "init":
                if self._init_sent:
                    engine = event.get("engine", {})
                    out.append(
                        self._fit(
                            _log(
                                "info",
                                "Claude Code reported its init record late: version "
                                f"{engine.get('version', 'unknown')}, model "
                                f"{engine.get('model', 'unknown')}",
                            )
                        )
                    )
                    continue
                self._init_sent = True
                out.append(self._fit(event))
                out.extend(self._after_init())
                out.extend(self._fit(held) for held in self._held)
                self._held = []
            elif not self._init_sent and event["type"] == "log":
                self._held.append(event)
            else:
                if not self._init_sent:
                    self._init_sent = True
                    out.append(Event(self._synthetic_init()))
                    out.extend(self._after_init())
                    out.extend(self._fit(held) for held in self._held)
                    self._held = []
                out.append(self._fit(event))
                if event["type"] == "result":
                    self._result_sent = True
        return out

    def _synthetic_init(self) -> dict[str, Any]:
        return {
            "type": "init",
            "runner": {"name": NAME, "version": self._runner_version},
            "effects": EFFECTS_MODE,
            "tools": [],
        }

    # Summaries

    def _fit(self, event: dict[str, Any]) -> Event:
        """``event`` with its summary field cut to the summary limit and, if it still doesn't
        fit, to the event limit."""
        field = SUMMARY_FIELDS.get(event["type"])
        if field is None or not isinstance(event.get(field), str):
            return Event(event)
        full = event[field]
        limit = self._summary_max_bytes
        fitted = {**event, field: cut(full, limit)}
        while (over := event_size(fitted) - self._event_max_bytes) > 0 and limit > 0:
            limit = max(0, min(limit, _utf8_size(fitted[field])) - over)
            fitted = {**event, field: cut(full, limit)}
        return Event(fitted)

    # The mapping

    def _note(self, kind: str) -> list[dict[str, Any]]:
        if kind in self._noted:
            return []
        self._noted.add(kind)
        return [_log("debug", f"Claude Code record type {kind} isn't mapped")]

    def _map(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        kind = record.get("type")
        if kind == "system":
            subtype = record.get("subtype")
            if subtype == "init":
                return self._init(record)
            if subtype == "api_retry":
                return self._retry(record)
            if subtype == "compact_boundary":
                return [_compacted(record)]
            if subtype == "status":
                return self._status(record)
            return self._note(f"system/{subtype}")
        if kind == "assistant":
            return self._assistant(record)
        if kind == "user":
            return self._user(record)
        if kind == "rate_limit_event":
            return self._rate_limit(record)
        if kind == "result":
            return self._result(record)
        return self._note(str(kind))

    def _status(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        """Claude Code's status records around a compaction, as debug logs: nothing is lost until
        its compact_boundary record (compaction-opt-in design D8). Any other status isn't
        mapped."""
        if record.get("status") == "compacting":
            return [_log("debug", "Claude Code is compacting its conversation")]
        if "compact_result" in record:
            result = record["compact_result"]
            said = result if isinstance(result, str) and result else repr(result)
            return [_log("debug", f"Claude Code's compaction ended: {said}")]
        return self._note("system/status")

    def _init(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        tools = record.get("tools", [])
        if not isinstance(tools, list) or not all(isinstance(t, str) and t for t in tools):
            return [_missing("system/init", "tools")]
        engine: dict[str, Any] = {"name": ENGINE}
        for theirs, ours in (("claude_code_version", "version"), ("model", "model")):
            if isinstance(record.get(theirs), str) and record[theirs]:
                engine[ours] = record[theirs]
        if not self._init_sent:  # a late init is only a log, and init has gone without a model
            self._served = ServedModels(engine.get("model"))
            self.engine_version = engine.get("version")
        return [
            {
                "type": "init",
                "runner": {"name": NAME, "version": self._runner_version},
                "effects": EFFECTS_MODE,
                "engine": engine,
                "tools": [self._tool_name(tool) for tool in tools],
            }
        ]

    def _tool_name(self, tool: str) -> str:
        """A pausing tool's troupe name for Claude Code's (``mcp__troupe__wait`` is ``wait``), so
        the host can match a pause to its call; every other name as Claude Code gives it."""
        if self._pausing is not None and tool.startswith(PREFIX):
            name = tool.removeprefix(PREFIX)
            if name in self._pausing.tools:
                return name
        return tool

    def _retry(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        attempt, delay = record.get("attempt"), record.get("retry_delay_ms")
        if not (_is_count(attempt) and attempt >= 1) or not _is_count(delay):
            return [_missing("system/api_retry", "attempt or retry_delay_ms")]
        error = record.get("error")
        status = record.get("error_status")
        error_text = error if isinstance(error, str) and error else "unknown"
        reason = "authentication" if error == "authentication_failed" else _status_reason(status)
        self._retry_reason = reason
        how = "no HTTP response" if status is None else f"HTTP {status}"
        event: dict[str, Any] = {"type": "retry", "attempt": attempt}
        maximum = record.get("max_retries")
        if _is_count(maximum) and maximum >= 1:
            event["maxAttempts"] = maximum
        event.update({"delayMs": delay, "reason": reason, "message": f"{error_text} ({how})"})
        return [event]

    def _assistant(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        error = record.get("error")
        if isinstance(error, str) and error:
            self._api_error = error
        else:
            # An assistant record without an error is a call that succeeded: the errors and
            # retries before it recovered, so neither can say why a later failure happened.
            self._api_error = None
            self._retry_reason = None
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(message, dict) or not isinstance(content, list):
            return [_missing("assistant", "message.content")]
        events = self._served_by(message.get("model"))
        texts = [
            block["text"]
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        text = "\n".join(texts)
        if text:
            events.append({"type": "turn", "role": "assistant", "text": text})
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            call_id, tool = block.get("id"), block.get("name")
            if not (isinstance(call_id, str) and call_id and isinstance(tool, str) and tool):
                events.append(_missing("assistant tool_use", "id or name"))
                continue
            self._calls.add(call_id)
            events.append(
                {
                    "type": "tool_call",
                    "callId": call_id,
                    "tool": self._tool_name(tool),
                    "inputSummary": _compact(block.get("input", {})),
                }
            )
        return events

    def _user(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str):
            return []
        if not isinstance(content, list):
            return [_missing("user", "message.content")]
        events: list[dict[str, Any]] = []
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            call_id = block.get("tool_use_id")
            if self._pausing is not None and call_id == self._pausing.resumed_call:
                # Claude Code's replay of the resumed call's result: troupe's tool_result, sent
                # after init, already stands for it (design D6).
                continue
            if not isinstance(call_id, str) or call_id not in self._calls:
                events.append(
                    _log(
                        "warning",
                        f"Claude Code reported a result for tool call {call_id!r}, which it never "
                        "reported calling",
                    )
                )
                continue
            text, size = _tool_output(block.get("content", ""))
            is_error = block.get("is_error", False)
            events.append(
                {
                    "type": "tool_result",
                    "callId": call_id,
                    "isError": is_error is True,
                    "outputSummary": text,
                    "outputBytes": size,
                }
            )
        return events

    def _rate_limit(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        info = record.get("rate_limit_info")
        status = info.get("status") if isinstance(info, dict) else None
        if not isinstance(status, str):
            return [_missing("rate_limit_event", "rate_limit_info.status")]
        if status == "allowed":
            return []
        kind = info.get("rateLimitType") if isinstance(info, dict) else None
        return [
            _log("warning", f"rate limit {status} ({kind if isinstance(kind, str) else 'unknown'})")
        ]

    def _served_by(self, model: object) -> list[dict[str, Any]]:
        """What to send for a model Claude Code says answered: nothing for one that isn't a
        string, for <synthetic> (Claude Code's mark on a message it made itself), or for one
        already sent or init's (served-model design D4)."""
        if not isinstance(model, str) or model == SYNTHETIC_MODEL:
            return []
        return self._served.note(model)

    def _add_outputs(self, event: dict[str, Any]) -> None:
        """The outputs the run's Output calls set, on its result, when it set any."""
        outputs = None if self._outputs is None else self._outputs()
        if outputs:
            event["outputs"] = outputs
        chosen = None if self._exit is None else self._exit()
        if chosen and event.get("status") != "paused":
            event["exit"] = chosen

    def _result(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        is_error, subtype = record.get("is_error"), record.get("subtype")
        if not isinstance(is_error, bool) or not isinstance(subtype, str):
            return [
                _log(
                    "error",
                    "Claude Code's result record has no boolean is_error and string subtype, so "
                    "the runner can't say how the run ended",
                )
            ]
        events = self._result_notes(record)
        text = record.get("result")
        failed = is_error or subtype != "success"
        event: dict[str, Any] = {
            "type": "result",
            "status": "error" if failed else "ok",
            "message": text if isinstance(text, str) and text else subtype,
        }
        if failed:
            event["reason"] = self._failure_reason(record, subtype)
        events.extend(self._pause_ending(record, event))
        _add_counters(record, event)
        cost = record.get("total_cost_usd")
        if _is_number(cost) and cost >= 0:
            self.total_cost_usd = float(cost)
            events.extend(self._part_cost(event, cost))
        self._add_outputs(event)
        events.append(event)
        return events

    def _result_notes(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        """The events a result brings before it: the models that served the run, and the
        tools whose permission was denied, each once with its count."""
        events: list[dict[str, Any]] = []
        used = record.get("modelUsage")
        if isinstance(used, dict):
            for model in used:
                events.extend(self._served_by(model))
        denials = record.get("permission_denials")
        if isinstance(denials, list):
            counts = Counter(
                str(denial.get("tool_name"))
                for denial in denials
                if isinstance(denial, dict) and isinstance(denial.get("tool_name"), str)
            )
            events.extend(
                _log("warning", f"permissions denied {tool}" + (f" ({n} times)" if n > 1 else ""))
                for tool, n in counts.items()
            )
        return events

    def _pause_ending(self, record: dict[str, Any], event: dict[str, Any]) -> list[dict[str, Any]]:
        """How a result's pausing reads: a deferred call ends the part, and a deferred call
        Claude Code ran anyway is a warning (design D4)."""
        if record.get("stop_reason") == "tool_deferred" or "deferred_tool_use" in record:
            return self._deferred(record, event)
        if self._pausing is not None and self._pausing.read_pause() is not None:
            # The hook deferred a call and Claude Code ran it anyway: the server answered it
            # couldn't pause, and the run went on (design D4).
            return [
                _log(
                    "warning",
                    "The run's hook deferred a pausing call, and Claude Code ran it instead of "
                    "ending the part, so the run didn't pause on it.",
                )
            ]
        return []

    def _part_cost(self, event: dict[str, Any], total: float) -> list[dict[str, Any]]:
        """This part's cost: Claude Code's total, which includes the earlier parts' since its
        cost state is restored on resume, less theirs (design D7)."""
        carried = 0.0 if self._pausing is None else self._pausing.carried_cost
        if not carried:
            event["costUsd"] = total
            return []
        part = total - carried
        if part >= 0:
            event["costUsd"] = round(part, 10)
            return []
        event["costUsd"] = 0
        return [
            _log(
                "warning",
                f"Claude Code reported a total cost of ${total:g}, less than the ${carried:g} "
                "the earlier parts cost, so this part's cost is reported as 0.",
            )
        ]

    def _deferred(self, record: dict[str, Any], event: dict[str, Any]) -> list[dict[str, Any]]:
        """A result that ended with a deferred call: ``paused`` when it's the call the runner's
        hook deferred, otherwise an error, never a pause (design D4)."""
        deferred = record.get("deferred_tool_use")
        call_id = deferred.get("id") if isinstance(deferred, dict) else None
        name = deferred.get("name") if isinstance(deferred, dict) else None
        pause = None if self._pausing is None else self._pausing.read_pause()
        if pause is not None and call_id == pause.call_id and event["status"] == "ok":
            event["status"] = "paused"
            event["message"] = f"paused on {pause.tool}"
            event["pause"] = {"callId": pause.call_id, "tool": pause.tool, "input": pause.input}
            return []
        shown = name if isinstance(name, str) else "a tool"
        why = (
            "its hook deferred another call"
            if pause is not None
            else "the runner's hook deferred no call"
        )
        event["status"] = "error"
        event["reason"] = "other"
        event["message"] = (
            f"Claude Code ended the run with its {shown} call {call_id!r} deferred, which the "
            "runner can't carry on: " + why + "."
        )
        return [
            _log(
                "error",
                f"Claude Code deferred {shown} call {call_id!r}, but {why}: a hook from a loaded "
                "setting source (settingSources) may have deferred it.",
            )
        ]

    def _failure_reason(self, record: dict[str, Any], subtype: str) -> str:
        """Why a failed result record failed, from Claude Code's own fields, never its text
        (failure-reason design D6)."""
        if subtype != "success":
            return SUBTYPE_REASONS.get(subtype, "other")
        terminal = record.get("terminal_reason")
        if isinstance(terminal, str) and terminal in TERMINAL_REASONS:
            return TERMINAL_REASONS[terminal]
        if self._api_error in API_ERROR_REASONS:
            return API_ERROR_REASONS[self._api_error]
        if self._retry_reason is not None:
            return self._retry_reason  # the run ends with its last retry's reason
        if record.get("terminal_reason") == "api_error":
            return _status_reason(record.get("api_error_status"))
        return "other"


def _status_reason(status: object) -> str:
    """The reason an API error's HTTP status gives, for a retry or a result: None is no response."""
    if status == 429:
        return "rate-limit"
    if _is_count(status) and 500 <= status <= 599:
        return "server"
    if status is None:
        return "network"
    return "other"


def _transcript(line: bytes) -> Transcript:
    try:
        return Transcript(line.decode("utf-8"))
    except UnicodeDecodeError:
        return Transcript(base64.b64encode(line).decode("ascii"), "base64")


def _log(level: str, message: str) -> dict[str, Any]:
    return {"type": "log", "level": level, "message": message}


def _compacted(record: dict[str, Any]) -> dict[str, Any]:
    """Claude Code's compact_boundary record as a context event: the engine replaced its earlier
    conversation with a summary (compaction-opt-in design D8). Claude Code 2.1.319 reports the
    tokens before (pre_tokens) and after (post_tokens); each is sent only when it's a count."""
    metadata = record.get("compact_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    trigger = metadata.get("trigger")
    how = f" ({trigger})" if isinstance(trigger, str) and trigger else ""
    event: dict[str, Any] = {
        "type": "context",
        "kind": "compacted",
        "by": "engine",
        "message": f"Claude Code compacted its conversation{how}, replacing the earlier turns "
        "with a summary of them.",
    }
    for field, name in (("pre_tokens", "tokensBefore"), ("post_tokens", "tokensAfter")):
        count = metadata.get(field)
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
            event[name] = count
    return event


def _missing(kind: str, field: str) -> dict[str, Any]:
    return _log("error", f"Claude Code's {kind} record has no usable {field}, so it isn't mapped")


def _tool_output(content: object) -> tuple[str, int]:
    """A tool result's text and its size in UTF-8 bytes. A list's text blocks are joined with
    newlines, and each other block counts as its compact JSON's bytes."""
    if isinstance(content, str):
        return content, _utf8_size(content)
    if not isinstance(content, list):
        text = _compact(content)
        return text, _utf8_size(text)
    texts: list[str] = []
    size = 0
    for block in content:
        if (
            isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ):
            texts.append(block["text"])
            size += _utf8_size(block["text"])
        else:
            size += _utf8_size(_compact(block))
    text = "\n".join(texts)
    return text, size + max(0, len(texts) - 1)


__all__ = [
    "Event",
    "Mapper",
    "NotJsonError",
    "Out",
    "Pausing",
    "ResumedResult",
    "Transcript",
    "cut",
    "event_size",
    "loads_strict",
]
