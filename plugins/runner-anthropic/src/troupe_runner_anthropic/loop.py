"""The tool loop: from the direction to one result, over the Messages API (spec: anthropic-runner;
anthropic-runner design D2, D5, D7, D8, D11).

    system = runner instructions + character?
    messages = [user(direction)]
    for turn in 1..maxTurns:
        reply = exchange(system, messages, tools)       # retries inside
        made from a cut conversation (context.py): not acted on; context-length, or compact
        served_model, then a turn event for its text, if any
        a stop reason that isn't tool_use: its result
        carry out each tool_use in order through the SDK
        messages += assistant(reply's content, unchanged), user(one tool_result per call)
        the token budget spent: error result
        the window the person named is full: context-length, or compact
        a pausing call among them: write the conversation, paused result
    the turn limit reached: error result

A resumed run starts from the conversation it wrote, with the paused call's tool_result put back in
its place in the last user message, and counts its turns and tokens on from where they were
(runner-resume design D6).

The loop sends nothing itself: it hands each event and transcript record to the runner, which masks
and sends them. It returns the result event, or None when the run was stopped.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from troupe_plugin_sdk.compaction import Candidate, Estimate, choose, stub
from troupe_plugin_sdk.cost import estimate
from troupe_plugin_sdk.defaults import COMPACT_TO_SHARE
from troupe_plugin_sdk.events import (
    EventNumbering,
    ResumedNumbering,
    ServedModels,
    context_event,
    fit,
    utf8_size,
)
from troupe_plugin_sdk.runner import (
    FailureReason,
    LogEvent,
    PauseCall,
    ResultEvent,
    RetryEvent,
    RunEvent,
    ServedModelEvent,
    TurnEvent,
    Usage,
)
from troupe_plugin_sdk.tools import PauseStep, PendingPause, Tools
from troupe_runner_anthropic.context import (
    CONTEXT_STOP_REASON,
    against_window,
    largest,
    prompt_readings,
    reads_in_input,
    shrank,
)
from troupe_runner_anthropic.defaults import INSTRUCTIONS, SUMMARY_MAX_BYTES
from troupe_runner_anthropic.exchange import (
    ExchangeFailedError,
    Open,
    Record,
    Retry,
    StoppedError,
    Wait,
    exchange,
)
from troupe_runner_anthropic.options import Options
from troupe_runner_anthropic.reply import Reply
from troupe_runner_anthropic.resumes import Carried, Result
from troupe_runner_anthropic.runtime import Runtime

STOP_REASONS: dict[str, tuple[str, FailureReason]] = {
    "max_tokens": (
        "The reply reached the output limit the runner asked for (maxOutputTokens) before the "
        "model finished; nothing in it was carried out. Raise maxOutputTokens in the actor's "
        "options.",
        "output-limit",
    ),
    CONTEXT_STOP_REASON: (
        "The reply reached the model's context window before the model finished.",
        "context-length",
    ),
}
"""What a stop reason that ends the run means, in the result's words, and its reason. A refusal,
and any stop reason not here but ``tool_use``, ``end_turn`` and ``stop_sequence``, are handled in
``_ended`` (design D7)."""


def system_prompt(character: str | None) -> str:
    """The run's system prompt: the runner's fixed instructions, then the actor's character."""
    return INSTRUCTIONS if character is None else f"{INSTRUCTIONS}\n\n{character}"


def request_params(
    runtime: Runtime,
    options: Options,
    system: str,
    messages: list[dict[str, Any]],
    tools: Tools,
) -> dict[str, Any]:
    """One request's parameters: the runtime's model, the output limit, the system prompt, the whole
    conversation and the SDK's tools as custom tools, unchanged (design D2). No ``tool_choice``, so
    it's ``auto``; no ``thinking``, so it's the model's default."""
    return {
        "model": runtime.model,
        "max_tokens": options.max_output_tokens,
        "system": system,
        "messages": messages,
        "tools": [
            {"name": tool.name, "description": tool.description, "input_schema": tool.input_schema}
            for tool in tools.offered()
        ],
    }


def _count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass
class _Spend:
    """What the run's replies have used, as the Messages API counts it: input excludes both cache
    counters (design D7). On an engine whose input_tokens holds its cache reads, they're taken out
    of it, so each token is counted once (local-engine-context design D4)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    usage_known: bool = True
    reads_known: bool = True
    writes_known: bool = True
    requests: int = 0

    @property
    def tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_read_tokens
            + self.cache_write_tokens
        )

    def add(self, usage: Mapping[str, Any] | None, reads_in_input: bool | None = False) -> bool:
        """Add one reply's usage, its cache reads taken out of its input when ``reads_in_input``.
        False when it reported none, or a shape that can't be read."""
        self.requests += 1
        given = None if usage is None else usage.get("input_tokens")
        made = None if usage is None else usage.get("output_tokens")
        if usage is None or not _count(given) or not _count(made):
            self.usage_known = self.reads_known = self.writes_known = False
            return False
        read, written = (
            usage.get("cache_read_input_tokens"),
            usage.get("cache_creation_input_tokens"),
        )
        if _count(read):
            self.cache_read_tokens += read
            if reads_in_input:
                # Clamped: a reply whose cache reads exceed its input would mean the engine changed
                # how it counts; its own counters stay in the transcript.
                given = max(given - read, 0)
        else:
            self.reads_known = False
        if _count(written):
            self.cache_write_tokens += written
        else:
            self.writes_known = False
        self.input_tokens += given
        self.output_tokens += made
        return True

    def usage(self) -> Usage | None:
        if not self.usage_known or self.requests == 0:
            return None
        return Usage(
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            cache_read_tokens=self.cache_read_tokens if self.reads_known else None,
            cache_write_tokens=self.cache_write_tokens if self.writes_known else None,
        )


class _Cut(Exception):  # noqa: N818 - control flow, not an error
    """A reply made from less than the conversation, or a window that's full: ends a run told to
    fail, and compacts one told to compact."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class Loop:
    """One run's tool loop. ``open`` sends one request through the service seam, ``send`` takes
    each event, ``record`` each transcript record, ``wait`` waits out a retry's delay (true when the
    run is stopping), and ``begin`` and ``end`` bracket each request in flight, ``begin`` returning
    False when the run is stopping."""

    runtime: Runtime
    options: Options
    tools: Tools
    numbering: EventNumbering
    open: Open
    send: Callable[[RunEvent], None]
    record: Record
    wait: Wait
    begin: Callable[[], bool] = lambda: True
    end: Callable[[], None] = lambda: None
    stopping: Callable[[], bool] = lambda: False
    exchange_limits: dict[str, Any] = field(default_factory=dict)
    compact: bool = False
    """Whether run/start's onContextFull is compact."""
    pause_to: str | None = None
    """Where the conversation is written when the run pauses: run start's ``pausing`` path."""
    carried: Carried | None = None
    """A resumed run's state at its pause, with ``numbering`` a ``ResumedNumbering``."""
    _warned_usage: bool = False
    _results: list[Result] = field(default_factory=list)
    _turn: int = 0
    _estimate: Estimate = field(default_factory=Estimate)
    _previous_prompt: tuple[int, ...] | None = None
    """The reported prompt of the last reply acted on, by each reading the engine allows, or None
    after a compaction, which shrinks the conversation on purpose (design D8, guard 2)."""
    _accepted_prompt: int | None = None
    _served: ServedModels | None = None
    _spend: _Spend = field(default_factory=_Spend)
    _warned_reads: bool = False

    @property
    def _reads(self) -> bool | None:
        """Whether the engine's input_tokens holds its cache reads; None when that isn't known."""
        return reads_in_input(self.runtime.engine)

    def _prompt(self, reply: Reply) -> tuple[int, ...] | None:
        return prompt_readings(reply.usage, self._reads)

    def run(self, direction: str, character: str | None) -> ResultEvent | None:
        """Run the loop to its result, or a paused part's. None when the run was stopped."""
        system = system_prompt(character)
        messages: list[dict[str, Any]] = [{"role": "user", "content": direction}]
        before = (0, 0) if self.carried is None else self._carry_on(messages, self.carried)
        spend = self._spend
        try:
            for turn in range(before[0] + 1, self.options.max_turns + 1):
                if self.stopping():
                    return None
                reply = self._reply(system, messages)
                self._note_model(reply)
                if reply.text:
                    self._send_turn(reply.text)
                ended = self._ended(reply)
                if ended is not None:
                    return ended
                added, pause = self._carry_out(reply, len(messages))
                messages += added
                if self.stopping():
                    return None
                tokens = before[1] + spend.tokens
                if spend.usage_known and tokens >= self.options.max_total_tokens:
                    return self._failed(
                        "budget",
                        f"The token budget of {self.options.max_total_tokens} was spent: the run "
                        f"used {tokens} tokens over {turn} requests. Raise maxTotalTokens "
                        "in the actor's options to let it go further.",
                    )
                window = against_window(
                    self.options.context_window,
                    largest(self._prompt(reply)),
                    (reply.usage or {}).get("output_tokens"),
                )
                if window.full:
                    said = (
                        f"The conversation has reached the context window of "
                        f"{self.options.context_window} tokens the actor's options name "
                        "(contextWindow), so the next request wouldn't fit."
                    )
                    if not self.compact:
                        return self._failed("context-length", said)
                    if not self._compact(messages, said):
                        return self._failed("context-length", self._nothing_left(said))
                if pause is not None:
                    # After the window check, as any turn: a full window ends the run, or is
                    # compacted, before the conversation is written (review of ed3b206e).
                    return self._pause(pause, messages, turn, tokens)
            return self._failed(
                "turn-limit",
                f"The turn limit of {self.options.max_turns} was reached while the model was still "
                "calling tools. Raise maxTurns in the actor's options to let it go further.",
            )
        except ExchangeFailedError as error:
            if error.usage is not None:
                spend.add(error.usage, self._reads)
            return self._failed(error.reason, error.message)
        except _Cut as cut:
            return self._failed("context-length", cut.message)
        except StoppedError:
            return None

    def _carry_on(self, messages: list[dict[str, Any]], carried: Carried) -> tuple[int, int]:
        """A resumed run's paused call: its ``tool_result`` event, then its ``tool_result`` block
        in its place in the last user message (runner-resume design D6). The requests and tokens
        of the parts before."""
        if not isinstance(self.numbering, ResumedNumbering):
            raise TypeError("a resumed run numbers its events from its resume")
        resume = self.numbering.resume
        self.send(self.numbering.tool_result(SUMMARY_MAX_BYTES))
        block: dict[str, Any] = {
            "type": "tool_result",
            "tool_use_id": resume.call.call_id,
            "content": resume.result.content,
        }
        if resume.result.is_error:
            block["is_error"] = True
        messages[:], self._results = carried.answered(block)
        self._turn = carried.turn
        self._results.append(
            Result(
                len(messages) - 1,
                carried.pending_index,
                resume.call.tool,
                utf8_size(resume.result.content),
                self._turn,
            )
        )
        return carried.requests, carried.tokens

    def _pause(
        self,
        pending: tuple[PauseStep, int],
        messages: list[dict[str, Any]],
        requests: int,
        tokens: int,
    ) -> ResultEvent:
        """Pause on the pending call once its reply's other calls are done: write the conversation
        to run start's path, then the ``paused`` result with this part's counts (D6)."""
        if self.pause_to is None:  # Tools.call pauses only on a tool pausing offers
            raise RuntimeError("a pause with no pausing in run/start")
        step, index = pending
        Carried(messages, requests, tokens, self._turn, self._results, index).write(self.pause_to)
        return self._result("paused", f"paused on {step.pause.tool}", pause=step.pause)

    def failure(self, message: str) -> ResultEvent:
        """An error result for a failure of the runner's own, with what the run had used."""
        return self._failed("runner", message)

    # One reply

    def _reply(self, system: str, messages: list[dict[str, Any]]) -> Reply:
        """The reply to the next request, made from the whole conversation (design D8). In a run
        told to compact, a context refusal, or a reply made from a cut conversation, compacts the
        conversation and asks again, as the same turn; with nothing left to remove, the run ends
        with context-length."""
        while True:
            params = request_params(self.runtime, self.options, system, messages, self.tools)
            size = len(json.dumps(params, ensure_ascii=False).encode("utf-8"))
            try:
                reply = self._exchange(params)
            except ExchangeFailedError as error:
                if not (self.compact and error.context):
                    raise
                if not self._compact(messages, error.message, size):
                    raise ExchangeFailedError(
                        self._nothing_left(error.message), "context-length"
                    ) from error
                continue
            self._count(reply)
            cut = self._cut(reply)
            if cut is None:
                readings = self._prompt(reply)
                prompt = largest(readings)
                if prompt is not None and prompt > 0:
                    self._estimate.calibrate(size, prompt)
                    self._accepted_prompt = prompt
                    self._previous_prompt = readings
                return reply
            if not self.compact:
                raise _Cut(cut)
            if not self._compact(messages, cut, size):
                raise _Cut(self._nothing_left(cut))

    def _cut(self, reply: Reply) -> str | None:
        """Why ``reply`` was made from less than the conversation, or None (guards 2 and 3)."""
        readings = self._prompt(reply)
        if shrank(self._previous_prompt, readings):
            before, now = next(
                pair
                for pair in zip(self._previous_prompt or (), readings or (), strict=True)
                if pair[1] < pair[0]
            )
            return (
                f"The engine answered from less of the conversation than it was sent: it reported "
                f"a prompt of {now} tokens, after {before} for the request "
                "before, though the conversation only grows. It cut the conversation to fit its "
                "context, so the reply wasn't acted on. Give the actor a smaller task, or a model "
                "with a longer context."
            )
        window = self.options.context_window
        prompt = largest(readings)
        if against_window(window, prompt, None).cut:
            return (
                f"The request's prompt was {prompt} tokens, reaching the context window of "
                f"{window} tokens the actor's options name (contextWindow), so the engine may have "
                "cut it; the reply wasn't acted on."
            )
        return None

    @staticmethod
    def _nothing_left(said: str) -> str:
        return (
            f"{said} onContextFull is compact, and compaction found nothing more to remove: the "
            "tool results left are the latest turn's."
        )

    def _compact(self, messages: list[dict[str, Any]], why: str, size: int | None = None) -> bool:
        """Replace the oldest tool results with the SDK's stub, down to a share of the last whole
        request, and say so with a context event. False when nothing could be removed."""
        if size is None:
            size = len(json.dumps(messages, ensure_ascii=False).encode("utf-8"))
        target = int(size * COMPACT_TO_SHARE)
        if self._accepted_prompt is not None:
            target = min(
                target, self._estimate.bytes(int(self._accepted_prompt * COMPACT_TO_SHARE))
            )
        candidates = [
            Candidate(n, result.tool, result.size, result.turn == self._turn, result.stubbed)
            for n, result in enumerate(self._results)
        ]
        chosen = choose(candidates, size, target)
        if not chosen:
            return False
        removed = 0
        for n in chosen:
            result = self._results[n]
            text = stub(result.tool)
            content = list(messages[result.message]["content"])
            content[result.block] = {**content[result.block], "content": text}
            messages[result.message] = {**messages[result.message], "content": content}
            removed += result.size - utf8_size(text)
            result.stubbed = True
        # The conversation shrank on purpose: the next reply's prompt isn't compared with the last.
        self._previous_prompt = None
        self.send(
            context_event(
                self.numbering,
                "truncated",
                "runner",
                f"Removed {len(chosen)} old tool result{'' if len(chosen) == 1 else 's'} "
                f"({removed} bytes) to make room in the context: {why} The model can call each "
                "tool again.",
                messages_before=len(messages),
                messages_after=len(messages),
            )
        )
        return True

    def _exchange(self, params: dict[str, Any]) -> Reply:
        return exchange(
            self.open,
            params,
            self.runtime.endpoint.messages_url,
            self._send_retry,
            self.record,
            self.wait,
            on_lost=self.numbering.lost,
            begin=self.begin,
            end=self.end,
            **self.exchange_limits,
        )

    def _count(self, reply: Reply) -> None:
        self._warn_reads(reply)
        if not self._spend.add(reply.usage, self._reads) and not self._warned_usage:
            self._warned_usage = True
            self._log(
                "warning",
                "The service reported no usage for a reply, so the run's token budget and its "
                "context can't be checked: only its turn limit bounds it, and its result has no "
                "usage.",
            )

    def _warn_reads(self, reply: Reply) -> None:
        """Warn, once, when a reply reports cache reads and how the engine counts them isn't known
        (local-engine-context design D5)."""
        read = (reply.usage or {}).get("cache_read_input_tokens")
        if self._warned_reads or self._reads is not None or not _count(read) or read == 0:
            return
        self._warned_reads = True
        if self.runtime.engine is None:
            where = (
                f"runtimes.{self.runtime.name}.engine"
                if self.runtime.name
                else "the runtime's engine field"
            )
            fix = (
                f"Name the engine that serves the runtime in {where} (such as lm-studio), so the "
                "runner counts them once."
            )
            doubt = (
                "The runtime names no engine, so the runner can't tell whether its input_tokens "
                "already holds them"
            )
        else:
            fix = "troupe will count them once when that engine's accounting is pinned."
            doubt = (
                f"troupe doesn't yet know whether {self.runtime.engine}'s input_tokens holds them"
            )
        self._log(
            "warning",
            f"A reply reported {read} cache-read tokens. {doubt} (LM Studio's does), so the run's "
            f"usage may count them twice; its context is guarded under both readings. {fix}",
        )

    def _note_model(self, reply: Reply) -> None:
        if self._served is None:
            self._served = ServedModels(self.runtime.model)
        for body in self._served.note(reply.model):
            if body["type"] == "served_model":
                data = self.numbering.numbered(body)
                self.send(ServedModelEvent.from_data(data))
            else:
                self._log(body["level"], body["message"])

    def _ended(self, reply: Reply) -> ResultEvent | None:
        """The result a reply ends the run with, or None when it asks for tools."""
        reason = reply.stop_reason
        if reason == "tool_use":
            if not reply.tool_uses:
                return self._failed(
                    "engine", "The reply stopped to use a tool, but asked for none."
                )
            return None
        if reason in ("end_turn", "stop_sequence"):
            return self._result("ok", reply.text or "The model finished without a reply.")
        if reason == "refusal":
            details = (
                f" ({json.dumps(reply.stop_details, ensure_ascii=False)})"
                if reply.stop_details is not None
                else ""
            )
            said = f": {reply.text}" if reply.text else ""
            return self._failed("refused", f"The model refused{details}{said}")
        if reason in STOP_REASONS:
            said, failure = STOP_REASONS[reason]
            return self._failed(failure, said)
        return self._failed(
            "engine",
            f"The reply stopped for a reason the runner doesn't act on: {reason!r}.",
        )

    def _carry_out(
        self, reply: Reply, at: int
    ) -> tuple[list[dict[str, Any]], tuple[PauseStep, int] | None]:
        """Carry out the reply's calls in order; what the next request adds, from position ``at``:
        the reply's content unchanged, then one user message holding each call's result. A pausing
        call has none yet: the run pauses on it once the others are done, with the place its
        result goes (runner-resume D6)."""
        self._turn += 1
        results: list[dict[str, Any]] = []
        pending = PendingPause(self.tools)
        place = 0
        for use in reply.tool_uses:
            if self.stopping():
                break  # the run is stopping: carry out no more of its calls
            step = pending.call(use.call_id, use.name, use.arguments, self.numbering)
            for event in step.events:
                self.send(event)
            if isinstance(step, PauseStep):
                place = len(results)
                continue
            self._results.append(
                Result(at + 1, len(results), use.name, utf8_size(step.output), self._turn)
            )
            result: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": use.call_id,
                "content": step.output,
            }
            if step.is_error:
                result["is_error"] = True
            results.append(result)
        added = [
            {"role": "assistant", "content": reply.content},
            {"role": "user", "content": results},
        ]
        return added, None if pending.pause is None else (pending.pause, place)

    # Events

    def _send_turn(self, text: str) -> None:
        data = {
            "type": "turn",
            "role": "assistant",
            "text": text,
        }
        self.send(TurnEvent.from_data(self._fit(data, "text")))

    def _send_retry(self, retry: Retry) -> None:
        data = {
            "type": "retry",
            "attempt": retry.attempt,
            "maxAttempts": retry.max_attempts,
            "delayMs": round(retry.delay_seconds * 1000),
            "reason": retry.reason,
            "message": retry.message,
        }
        self.send(RetryEvent.from_data(self._fit(data, "message")))

    def _log(self, level: str, message: str) -> None:
        data = {
            "type": "log",
            "level": level,
            "message": message,
        }
        self.send(LogEvent.from_data(self._fit(data, "message")))

    def _failed(self, reason: FailureReason, message: str) -> ResultEvent:
        return self._result("error", message, reason)

    def _result(
        self,
        status: str,
        message: str,
        reason: FailureReason | None = None,
        *,
        pause: PauseCall | None = None,
    ) -> ResultEvent:
        """The run's result, or a paused part's: its turns, usage and cost are this process's,
        and troupe adds a paused run's parts up (runner-resume D9). Outputs count only at the
        run's end (D14), so a paused result has none."""
        spend = self._spend
        data: dict[str, Any] = {
            "type": "result",
            "status": status,
            "message": message,
            "turns": spend.requests,
        }
        if reason is not None:
            data["reason"] = reason
        usage = spend.usage()
        if usage is not None:
            data["usage"] = usage.to_data()
        # The Messages API reports no cost: estimate one, only from troupe's price.
        estimated = estimate(usage, self.runtime.price)
        if estimated is not None:
            data["estimatedCostUsd"] = estimated
        if pause is not None:
            data["pause"] = pause.to_data()
        outputs = self.tools.outputs_data()
        if outputs is not None and pause is None:
            data["outputs"] = outputs
        chosen = self.tools.exit_data()
        if chosen is not None and pause is None:
            # The exit its agent chose with Finish (step-exits design D3).
            data["exit"] = chosen
        return ResultEvent.from_data(self._fit(data, "message"))

    def _fit(self, body: dict[str, Any], key: str) -> dict[str, Any]:
        """``body`` numbered, after recording any text in it that wasn't Unicode (host-robustness
        design D3b), then fitted: ``fit`` needs Unicode text."""
        limit = min(self.numbering.summary_max_bytes, SUMMARY_MAX_BYTES)
        return fit(self.numbering.numbered(body), key, limit, self.numbering.event_max_bytes)


__all__ = ["STOP_REASONS", "Loop", "request_params", "system_prompt"]
