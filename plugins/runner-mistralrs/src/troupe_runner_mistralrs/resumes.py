"""What the mistral.rs runner writes as its conversation when a run pauses on a pausing tool's call,
and reads back to carry the run on (runner-resume design D6).

The conversation is the chat request's ``messages``: every message the next request would send,
apart from the paused call's ``tool`` message, which troupe's resume brings. Beside them go each
message's token count (``counts``, as the runner keeps its context window with them), what spans the
run (the requests made, as ``maxTurns`` counts across every part, and the turn), and the tool
results compaction may stub.
"""

from dataclasses import asdict, dataclass
from typing import Any

from troupe_plugin_sdk import conversation as saved
from troupe_runner_mistralrs import NAME


@dataclass
class ToolResult:
    """A ``tool`` message in the conversation, for compaction (compaction-opt-in design D4)."""

    index: int
    """Its position in the conversation's messages."""
    tool: str
    call_id: str
    size: int
    turn: int
    stubbed: bool = False


_RESULT_FIELDS = {
    "index": int,
    "tool": str,
    "call_id": str,
    "size": int,
    "turn": int,
    "stubbed": bool,
}
_FIELDS = {"messages", "counts", "requests", "turn", "results"}
_ROLES = ("system", "user", "assistant", "tool")


@dataclass(frozen=True)
class Carried:
    """A run's state at its pause: what its next part starts from."""

    messages: list[dict[str, Any]]
    counts: list[int]
    """Each message's tokens, as the runner counted it."""
    requests: int
    """Requests made in every part so far."""
    turn: int
    results: list[ToolResult]

    def write(self, path: str) -> None:
        saved.write(
            path,
            NAME,
            {
                "messages": self.messages,
                "counts": self.counts,
                "requests": self.requests,
                "turn": self.turn,
                "results": [asdict(result) for result in self.results],
            },
        )

    @classmethod
    def read(cls, path: str) -> Carried:
        """The conversation at ``path``; raises ``ConversationError`` naming what's wrong."""
        data = saved.read(path, NAME)
        problem = _unreadable(data)
        if problem is not None or not isinstance(data, dict):
            raise saved.ConversationError(
                f"The mistral.rs runner's conversation at {path} isn't one it wrote: {problem}."
            )
        return cls(
            data["messages"],
            data["counts"],
            data["requests"],
            data["turn"],
            [ToolResult(**result) for result in data["results"]],
        )


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _unreadable(data: object) -> str | None:
    """What ``data`` lacks to be a conversation this runner wrote; None when it's whole."""
    if not isinstance(data, dict) or set(data) != _FIELDS:
        return "it should hold exactly " + ", ".join(sorted(_FIELDS))
    messages, counts, results = data["messages"], data["counts"], data["results"]
    if not isinstance(messages, list) or not all(
        isinstance(m, dict) and m.get("role") in _ROLES for m in messages
    ):
        return "messages isn't a list of chat messages"
    if (
        not isinstance(counts, list)
        or len(counts) != len(messages)
        or not all(_count(c) for c in counts)
    ):
        return "counts isn't a token count for each message"
    if not all(_count(data[key]) for key in ("requests", "turn")):
        return "requests and turn aren't counts"
    if not isinstance(results, list) or not all(_is_result(r, messages) for r in results):
        return "results isn't a list of tool messages in its conversation"
    return None


def _is_result(result: object, messages: list[dict[str, Any]]) -> bool:
    if not isinstance(result, dict) or set(result) != set(_RESULT_FIELDS):
        return False
    typed = all(
        isinstance(result[key], kind) and (kind is bool or not isinstance(result[key], bool))
        for key, kind in _RESULT_FIELDS.items()
    )
    return (
        typed
        and 0 <= result["index"] < len(messages)
        and messages[result["index"]]["role"] == "tool"
    )
