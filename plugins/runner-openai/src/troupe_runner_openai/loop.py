"""The tool loop: from the direction to one result, over the Responses API (spec: openai-runner;
openai-style-runner design D6, D7, D9).

    instructions = runner instructions + character?
    input = [user(direction)]
    for turn in 1..maxTurns:
        reply = exchange(instructions, input)    # retries inside
        turn event for its text, if any
        a refusal, an incomplete or unknown status, a call without a call_id: error result
        a response in the wrong shape: error result, its usage counted when it can be read
        no function call: ok result with the text
        carry out each call in order through the SDK
        input += the reply's output items, unchanged, then one function_call_output per call
        the token budget spent: error result
        a pausing call among them: write the conversation, paused result
    the turn limit reached: error result

A resumed run starts from the conversation it wrote, with the paused call's function_call_output
added, and counts its turns and tokens on from where they were (runner-resume design D6).

A run told to compact (run/start's onContextFull) that the service refuses as too long
(``context_length_exceeded``) replaces its oldest function_call_outputs with the SDK's stub and
asks again, as the same turn (compaction-opt-in design D4, D6).

Every request is ``store: false`` and names no previous response, so the service keeps nothing of
the run and each request carries the whole conversation. The loop sends nothing itself: it hands
each event and transcript record to the runner, which masks and sends them. It returns the result
event, or None when the run was stopped.
"""

import json
from collections.abc import Callable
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
from troupe_runner_openai.defaults import INSTRUCTIONS, SUMMARY_MAX_BYTES
from troupe_runner_openai.exchange import (
    ExchangeFailedError,
    Open,
    Record,
    Retry,
    StoppedError,
    Wait,
    exchange,
)
from troupe_runner_openai.options import Options
from troupe_runner_openai.resumes import Carried, Output
from troupe_runner_openai.runtime import Runtime
from troupe_runner_openai.stream import Reply

INCOMPLETE: dict[str, tuple[str, FailureReason]] = {
    "max_output_tokens": (
        "The response reached the service's output limit before the model finished.",
        "output-limit",
    ),
    "content_filter": ("The service's content filter stopped the response.", "refused"),
}
"""What an incomplete response's reason means, in the result's words (design D8), and the
failure reason it ends the run with (failure-reason design D6). Any other is ``other``."""


def instructions(character: str | None) -> str:
    """The run's instructions: the runner's fixed instructions, then the actor's character."""
    return INSTRUCTIONS if character is None else f"{INSTRUCTIONS}\n\n{character}"


def request_params(
    runtime: Runtime, instructions_: str, input_: list[dict[str, Any]], tools: Tools
) -> dict[str, Any]:
    """One request's parameters, which the library sends as its body: the runtime's model, the
    instructions and the whole conversation, the SDK's tools (not strict, which the Responses API
    defaults to and the SDK's optional fields don't fit), streamed, and stored nowhere."""
    offered = [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.input_schema,
            "strict": False,
        }
        for tool in tools.offered()
    ]
    return {
        "model": runtime.model,
        "instructions": instructions_,
        "input": input_,
        "tools": offered,
        "stream": True,
        "store": False,
        "include": ["reasoning.encrypted_content"],
    }


def body_size(params: dict[str, Any]) -> int:
    """The UTF-8 bytes of ``params`` as a JSON body: what compaction estimates tokens from."""
    return len(json.dumps(params, ensure_ascii=False).encode("utf-8"))


@dataclass
class _Spend:
    """What the run's replies have used, and whether every one said."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    usage_known: bool = True
    reads_known: bool = True
    writes_known: bool = True
    cost_known: bool = True
    requests: int = 0

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def add(self, usage: dict[str, Any] | None) -> bool:
        """Add one reply's usage. False when it reported none, or a shape that can't be read."""
        self.requests += 1
        if usage is None:
            self.usage_known = self.reads_known = self.writes_known = self.cost_known = False
            return False
        given, made = usage.get("input_tokens"), usage.get("output_tokens")
        if not _count(given) or not _count(made):
            self.usage_known = self.reads_known = self.writes_known = self.cost_known = False
            return False
        details = usage.get("input_tokens_details")
        details = details if isinstance(details, dict) else {}
        read, written = details.get("cached_tokens"), details.get("cache_write_tokens")
        if _count(read):
            self.cache_read_tokens += min(read, given)
        else:
            self.reads_known = False
        if _count(written):
            self.cache_write_tokens += written
        else:
            self.writes_known = False
            written = 0
        self.input_tokens += given
        self.output_tokens += made
        cost = usage.get("cost")
        if isinstance(cost, int | float) and not isinstance(cost, bool) and cost >= 0:
            self.cost_usd += float(cost)
        else:
            self.cost_known = False
        return True

    def usage(self) -> Usage | None:
        """The four counters (design D9): the cache's reads and its writes, each only when every
        response reported it, and the input less whichever of them is reported."""
        if not self.usage_known or self.requests == 0:
            return None
        reads = self.cache_read_tokens if self.reads_known else 0
        writes = self.cache_write_tokens if self.writes_known else 0
        return Usage(
            input_tokens=max(0, self.input_tokens - reads - writes),
            output_tokens=self.output_tokens,
            cache_read_tokens=self.cache_read_tokens if self.reads_known else None,
            cache_write_tokens=self.cache_write_tokens if self.writes_known else None,
        )

    def cost(self) -> float | None:
        return round(self.cost_usd, 10) if self.cost_known and self.requests else None


def _count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass
class Loop:
    """One run's tool loop. ``open_`` sends one request through the service seam, ``send`` takes
    each event, ``record`` each transcript record, ``wait`` waits out a retry's delay (true when the
    run is stopping), and ``begin`` and ``end`` bracket each request in flight, ``begin`` returning
    False, so nothing is sent, when the run is stopping (openai-library design D8)."""

    runtime: Runtime
    options: Options
    tools: Tools
    numbering: EventNumbering
    send: Callable[[RunEvent], None]
    record: Record
    wait: Wait
    open_: Open
    begin: Callable[[], bool] = lambda: True
    end: Callable[[], None] = lambda: None
    stopping: Callable[[], bool] = lambda: False
    exchange_limits: dict[str, Any] = field(default_factory=dict)
    compact: bool = False
    """Whether run/start's onContextFull is compact: a refusal as too long then compacts the
    conversation and asks again, instead of ending the run."""
    pause_to: str | None = None
    """Where the conversation is written when the run pauses: run start's ``pausing`` path."""
    carried: Carried | None = None
    """A resumed run's state at its pause, with ``numbering`` a ``ResumedNumbering``."""
    _warned_usage: bool = False
    _outputs: list[Output] = field(default_factory=list)
    _turn: int = 0
    _estimate: Estimate = field(default_factory=Estimate)
    _accepted_tokens: int | None = None
    """The input tokens of the last request the service accepted: the best known size that fits."""
    _served: ServedModels | None = None
    _spend: _Spend = field(default_factory=_Spend)

    def run(self, direction: str, character: str | None) -> ResultEvent | None:
        """Run the loop to its result, or a paused part's. None when the run was stopped."""
        told = instructions(character)
        conversation: list[dict[str, Any]] = [{"role": "user", "content": direction}]
        before = (0, 0) if self.carried is None else self._carry_on(conversation, self.carried)
        spend = self._spend
        try:
            for turn in range(before[0] + 1, self.options.max_turns + 1):
                if self.stopping():
                    return None
                reply = self._reply(told, conversation)
                self._count(spend, reply)
                if reply.text:
                    self._send_turn(reply.text)
                ended = self._ended(reply, spend)
                if ended is not None:
                    return ended
                added, pause = self._carry_out(reply, len(conversation))
                conversation += added
                if self.stopping():
                    return None
                tokens = before[1] + spend.tokens
                if spend.usage_known and tokens >= self.options.max_total_tokens:
                    return self._failed(
                        "budget",
                        f"The token budget of {self.options.max_total_tokens} was spent: the run "
                        f"used {tokens} tokens over {turn} requests. Raise maxTotalTokens "
                        "in the actor's options to let it go further.",
                        spend,
                    )
                if pause is not None:
                    return self._pause(pause, conversation, turn, tokens)
            return self._failed(
                "turn-limit",
                f"The turn limit of {self.options.max_turns} was reached while the model was still "
                "calling tools. Raise maxTurns in the actor's options to let it go further.",
                spend,
            )
        except ExchangeFailedError as error:
            if error.answered:
                # A response the service finished in the wrong shape: it did the work, so its
                # usage counts when it can be read, and the result has none when it can't
                # (openai-wrong-shape-ends-run design D5).
                spend.add(error.usage)
            return self._failed(error.reason, error.message, spend)
        except StoppedError:
            return None

    def _carry_on(self, conversation: list[dict[str, Any]], carried: Carried) -> tuple[int, int]:
        """A resumed run's paused call: its ``tool_result`` event, then its
        ``function_call_output`` after every item the run had (runner-resume design D6). The
        requests and tokens of the parts before."""
        if not isinstance(self.numbering, ResumedNumbering):
            raise TypeError("a resumed run numbers its events from its resume")
        resume = self.numbering.resume
        self.send(self.numbering.tool_result(SUMMARY_MAX_BYTES))
        conversation[:] = carried.conversation
        self._outputs, self._turn = list(carried.outputs), carried.turn
        content = resume.result.content
        self._outputs.append(
            Output(len(conversation), resume.call.tool, utf8_size(content), self._turn)
        )
        conversation.append(
            {"type": "function_call_output", "call_id": resume.call.call_id, "output": content}
        )
        return carried.requests, carried.tokens

    def _pause(
        self, step: PauseStep, conversation: list[dict[str, Any]], requests: int, tokens: int
    ) -> ResultEvent:
        """Pause on ``step`` once its reply's other calls are done: write the conversation to run
        start's path, then the ``paused`` result with this part's counts (D6)."""
        if self.pause_to is None:  # Tools.call pauses only on a tool pausing offers
            raise RuntimeError("a pause with no pausing in run/start")
        Carried(conversation, requests, tokens, self._turn, self._outputs).write(self.pause_to)
        return self._result("paused", f"paused on {step.pause.tool}", self._spend, pause=step.pause)

    def failure(self, message: str) -> ResultEvent:
        """An error result for a failure of the runner's own, with what the run had used."""
        return self._failed("runner", message, self._spend)

    # One reply

    def _reply(self, told: str, conversation: list[dict[str, Any]]) -> Reply:
        """The reply to the next request. In a run told to compact, a refusal as too long
        compacts the conversation and asks again, as the same turn; with nothing left to remove,
        the refusal ends the run as it would have."""
        while True:
            params = request_params(self.runtime, told, conversation, self.tools)
            size = body_size(params)
            try:
                reply = self._exchange(params)
            except ExchangeFailedError as error:
                if not (self.compact and error.reason == "context-length" and not error.answered):
                    raise
                if not self._compact(conversation, size):
                    raise ExchangeFailedError(
                        f"{error.message} onContextFull is compact, and compaction found nothing "
                        "more to remove: the function outputs left are the latest turn's.",
                        "context-length",
                    ) from error
                continue
            given = (reply.usage or {}).get("input_tokens")
            if _count(given) and given > 0:
                self._estimate.calibrate(size, given)
                self._accepted_tokens = given
            return reply

    def _compact(self, conversation: list[dict[str, Any]], size: int) -> bool:
        """Replace the oldest function_call_outputs with the SDK's stub, down to a share of the
        last accepted request, and say so with a context event. False when nothing could be
        removed."""
        target = int(size * COMPACT_TO_SHARE)
        if self._accepted_tokens is not None:
            fits = self._estimate.bytes(int(self._accepted_tokens * COMPACT_TO_SHARE))
            target = min(target, fits)
        candidates = [
            Candidate(n, output.tool, output.size, output.turn == self._turn, output.stubbed)
            for n, output in enumerate(self._outputs)
        ]
        chosen = choose(candidates, size, target)
        if not chosen:
            return False
        removed = 0
        for n in chosen:
            output = self._outputs[n]
            text = stub(output.tool)
            conversation[output.index] = {**conversation[output.index], "output": text}
            removed += output.size - utf8_size(text)
            output.stubbed = True
        self.send(
            context_event(
                self.numbering,
                "truncated",
                "runner",
                f"Removed {len(chosen)} old tool output{'' if len(chosen) == 1 else 's'} "
                f"({removed} bytes) after the service "
                "refused the request as too long; the model can call each tool again.",
                messages_before=len(conversation),
                messages_after=len(conversation),
            )
        )
        return True

    def _exchange(self, params: dict[str, Any]) -> Reply:
        return exchange(
            self.open_,
            params,
            self.runtime.endpoint.responses_url,
            self._send_retry,
            self.record,
            self.wait,
            on_lost=self.numbering.lost,
            begin=self.begin,
            end=self.end,
            **self.exchange_limits,
        )

    def _count(self, spend: _Spend, reply: Reply) -> None:
        if not spend.add(reply.usage) and not self._warned_usage:
            self._warned_usage = True
            self._log(
                "warning",
                "The service reported no usage for a response, so the run's token budget can't "
                "be checked: only its turn limit bounds it, and its result has no usage.",
            )
        if self._served is None:
            self._served = ServedModels(self.runtime.model)
        for body in self._served.note(reply.model):
            if body["type"] == "served_model":
                data = self.numbering.numbered(body)
                self.send(ServedModelEvent.from_data(data))
            else:
                self._log(body["level"], body["message"])

    def _ended(self, reply: Reply, spend: _Spend) -> ResultEvent | None:
        """The result a reply ends the run with, or None when it asks for tools."""
        if reply.refusal is not None:
            return self._failed("refused", f"The model refused: {reply.refusal}", spend)
        if reply.status == "incomplete":
            reason = reply.incomplete_reason
            said, failure = INCOMPLETE.get(reason or "") or (
                f"The response was left incomplete ({reason or 'no reason given'}).",
                "other",
            )
            return self._failed(failure, said, spend)
        if reply.status != "completed":
            return self._failed(
                "other",
                f"The response ended with the status {reply.status!r}, which the runner doesn't "
                "know.",
                spend,
            )
        missing = [call.name or "(no name)" for call in reply.tool_calls if not call.call_id]
        if missing:
            return self._failed(
                "engine",
                f"The service sent a tool call it can't be answered for, since it has no call_id: "
                f"{', '.join(missing)}.",
                spend,
            )
        if not reply.tool_calls:
            return self._result("ok", reply.text or "The model finished without a reply.", spend)
        return None

    def _carry_out(self, reply: Reply, at: int) -> tuple[list[dict[str, Any]], PauseStep | None]:
        """Carry out the reply's calls in order; what the next request adds to its input, from
        position ``at``: the reply's output items unchanged, then each call's output. A pausing
        call has none: the run pauses on it once the others are done (runner-resume D6)."""
        self._turn += 1
        outputs: list[dict[str, Any]] = []
        first = at + len(reply.output)
        pending = PendingPause(self.tools)
        for call in reply.tool_calls:
            if self.stopping():
                break  # the run is stopping: carry out no more of its calls
            call_id = call.call_id or ""
            step = pending.call(call_id, call.name, call.arguments, self.numbering)
            for event in step.events:
                self.send(event)
            if isinstance(step, PauseStep):
                continue
            self._outputs.append(
                Output(first + len(outputs), call.name, utf8_size(step.output), self._turn)
            )
            outputs.append(
                {"type": "function_call_output", "call_id": call_id, "output": step.output}
            )
        return [*reply.output, *outputs], pending.pause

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

    def _failed(self, reason: FailureReason, message: str, spend: _Spend) -> ResultEvent:
        return self._result("error", message, spend, reason)

    def _result(
        self,
        status: str,
        message: str,
        spend: _Spend,
        reason: FailureReason | None = None,
        *,
        pause: PauseCall | None = None,
    ) -> ResultEvent:
        """The run's result, or a paused part's: its turns, usage and cost are this process's,
        and troupe adds a paused run's parts up (runner-resume D9). Outputs count only at the
        run's end (D14), so a paused result has none."""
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
        cost = spend.cost()
        if cost is not None:
            data["costUsd"] = cost
        else:
            # Nothing reported a cost: estimate one, but only from troupe's price (design D8).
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


__all__ = ["INCOMPLETE", "Loop", "body_size", "instructions", "request_params"]
