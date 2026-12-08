"""What the Anthropic runner writes as its conversation when a run pauses on a pausing tool's call,
and reads back to carry the run on (runner-resume design D6).

The conversation is the Messages API's ``messages``: every message the next request would send, the
reply's content as the service gave it and the user message holding each call's ``tool_result``,
apart from the paused call's, which troupe's resume brings. The Messages API needs every
``tool_use`` of a turn answered in the next user message, so the paused call's block goes back into
that last message at its place, ``pendingIndex``. Beside them go what spans the run: the requests
made (``maxTurns`` counts across every part), the tokens spent (so a pause can't reset
``maxTotalTokens``), the turn, and the tool results compaction may stub.
"""

from dataclasses import asdict, dataclass
from typing import Any

from troupe_plugin_sdk import conversation as saved
from troupe_runner_anthropic import NAME


@dataclass
class Result:
    """A tool_result in the conversation, for compaction."""

    message: int
    """The user message's position in the conversation."""
    block: int
    """Its position in that message's content."""
    tool: str
    size: int
    turn: int
    stubbed: bool = False


_RESULT_FIELDS = {
    "message": int,
    "block": int,
    "tool": str,
    "size": int,
    "turn": int,
    "stubbed": bool,
}
_FIELDS = {"messages", "requests", "tokens", "turn", "results", "pendingIndex"}


@dataclass(frozen=True)
class Carried:
    """A run's state at its pause: what its next part starts from."""

    messages: list[dict[str, Any]]
    requests: int
    """Requests made in every part so far."""
    tokens: int
    """Tokens spent in every part so far, as ``maxTotalTokens`` counts them."""
    turn: int
    results: list[Result]
    pending_index: int
    """Where the paused call's ``tool_result`` goes in the last message's content."""

    def write(self, path: str) -> None:
        saved.write(
            path,
            NAME,
            {
                "messages": self.messages,
                "requests": self.requests,
                "tokens": self.tokens,
                "turn": self.turn,
                "results": [asdict(result) for result in self.results],
                "pendingIndex": self.pending_index,
            },
        )

    @classmethod
    def read(cls, path: str) -> Carried:
        """The conversation at ``path``; raises ``ConversationError`` naming what's wrong."""
        data = saved.read(path, NAME)
        problem = _unreadable(data)
        if problem is not None or not isinstance(data, dict):
            raise saved.ConversationError(
                f"The Anthropic runner's conversation at {path} isn't one it wrote: {problem}."
            )
        return cls(
            data["messages"],
            data["requests"],
            data["tokens"],
            data["turn"],
            [Result(**result) for result in data["results"]],
            data["pendingIndex"],
        )

    def answered(self, block: dict[str, Any]) -> tuple[list[dict[str, Any]], list[Result]]:
        """The messages with the paused call's ``block`` in its place in the last one, and the
        compaction bookkeeping with the blocks after it moved along by one and ``block`` added."""
        last = len(self.messages) - 1
        content = list(self.messages[last]["content"])
        content.insert(self.pending_index, block)
        moved = [
            Result(
                r.message,
                r.block + 1 if r.message == last and r.block >= self.pending_index else r.block,
                r.tool,
                r.size,
                r.turn,
                r.stubbed,
            )
            for r in self.results
        ]
        return [*self.messages[:last], {**self.messages[last], "content": content}], moved


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _unreadable(data: object) -> str | None:
    """What ``data`` lacks to be a conversation this runner wrote; None when it's whole."""
    if not isinstance(data, dict) or set(data) != _FIELDS:
        return "it should hold exactly " + ", ".join(sorted(_FIELDS))
    messages, results = data["messages"], data["results"]
    if not isinstance(messages, list) or not all(_is_message(m) for m in messages):
        return "messages isn't a list of messages"
    if not all(_count(data[key]) for key in ("requests", "tokens", "turn", "pendingIndex")):
        return "requests, tokens, turn and pendingIndex aren't counts"
    last = messages[-1] if messages else None
    if (
        last is None
        or last["role"] != "user"
        or not isinstance(last["content"], list)
        or data["pendingIndex"] > len(last["content"])
    ):
        return "pendingIndex isn't a place in a last message holding tool results"
    if not isinstance(results, list) or not all(_is_result(r, messages) for r in results):
        return "results isn't a list of tool results in its messages"
    return None


def _is_message(message: object) -> bool:
    return (
        isinstance(message, dict)
        and message.get("role") in ("user", "assistant")
        and isinstance(message.get("content"), str | list)
    )


def _is_result(result: object, messages: list[dict[str, Any]]) -> bool:
    if not isinstance(result, dict) or set(result) != set(_RESULT_FIELDS):
        return False
    typed = all(
        isinstance(result[key], kind) and (kind is bool or not isinstance(result[key], bool))
        for key, kind in _RESULT_FIELDS.items()
    )
    if not typed or not 0 <= result["message"] < len(messages):
        return False
    content = messages[result["message"]]["content"]
    return isinstance(content, list) and 0 <= result["block"] < len(content)
