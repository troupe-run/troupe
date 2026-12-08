"""What the OpenAI runner writes as its conversation when a run pauses on a pausing tool's call,
and reads back to carry the run on (runner-resume design D6).

The conversation is the Responses API's ``input``: every item the next request would send, the
reply's output items as the service gave them and each call's ``function_call_output``, apart from
the paused call's, which troupe's resume brings. Beside it go what spans the run: the requests made
(``maxTurns`` counts across every part), the tokens spent (so a pause can't reset
``maxTotalTokens``), the turn, and the outputs compaction may stub.
"""

from dataclasses import asdict, dataclass
from typing import Any

from troupe_plugin_sdk import conversation as saved
from troupe_runner_openai import NAME


@dataclass
class Output:
    """A function_call_output in the conversation, for compaction (compaction-opt-in D4)."""

    index: int
    """Its position in the conversation's input."""
    tool: str
    size: int
    turn: int
    stubbed: bool = False


_OUTPUT_FIELDS = {"index": int, "tool": str, "size": int, "turn": int, "stubbed": bool}
_FIELDS = {"conversation", "requests", "tokens", "turn", "outputs"}


@dataclass(frozen=True)
class Carried:
    """A run's state at its pause: what its next part starts from."""

    conversation: list[dict[str, Any]]
    requests: int
    """Requests made in every part so far."""
    tokens: int
    """Tokens spent in every part so far, input and output."""
    turn: int
    outputs: list[Output]

    def write(self, path: str) -> None:
        saved.write(
            path,
            NAME,
            {
                "conversation": self.conversation,
                "requests": self.requests,
                "tokens": self.tokens,
                "turn": self.turn,
                "outputs": [asdict(output) for output in self.outputs],
            },
        )

    @classmethod
    def read(cls, path: str) -> Carried:
        """The conversation at ``path``; raises ``ConversationError`` naming what's wrong."""
        data = saved.read(path, NAME)
        problem = _unreadable(data)
        if problem is not None or not isinstance(data, dict):
            raise saved.ConversationError(
                f"The OpenAI runner's conversation at {path} isn't one it wrote: {problem}."
            )
        return cls(
            data["conversation"],
            data["requests"],
            data["tokens"],
            data["turn"],
            [Output(**output) for output in data["outputs"]],
        )


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _unreadable(data: object) -> str | None:
    """What ``data`` lacks to be a conversation this runner wrote; None when it's whole."""
    if not isinstance(data, dict) or set(data) != _FIELDS:
        return "it should hold exactly " + ", ".join(sorted(_FIELDS))
    items, outputs = data["conversation"], data["outputs"]
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        return "conversation isn't a list of input items"
    if not all(_count(data[key]) for key in ("requests", "tokens", "turn")):
        return "requests, tokens and turn aren't counts"
    if not isinstance(outputs, list) or not all(_is_output(o, len(items)) for o in outputs):
        return "outputs isn't a list of function outputs in its conversation"
    return None


def _is_output(output: object, items: int) -> bool:
    if not isinstance(output, dict) or set(output) != set(_OUTPUT_FIELDS):
        return False
    typed = all(
        isinstance(output[key], kind) and (kind is bool or not isinstance(output[key], bool))
        for key, kind in _OUTPUT_FIELDS.items()
    )
    return typed and 0 <= output["index"] < items
