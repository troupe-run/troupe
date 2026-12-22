"""The client protocol's question query (spec: client-protocol, "Question and answer are protocol
calls"; questions design D13). Split from ``messages``, which re-exports every name here, so a
caller still reads them as ``messages.X``; a module of its own only to keep each small enough to
review in one read."""

from dataclasses import dataclass

from troupe.core.client.messages import (
    ACTOR_NAME,
    RUN_REF,
    TIME,
    Performed,
    Route,
    check_holders,
)
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, fail, json_field


@dataclass(frozen=True)
class QuestionRequest(Message):
    """Show the open question the performance ``run`` names asks, whole."""

    run: str = json_field("run", pattern=RUN_REF)


@dataclass(frozen=True, kw_only=True)
class QuestionResult(Message):
    """The open question as it was recorded, with where it was asked and when."""

    question: dict[str, object] = json_field("question")
    performance: str = json_field("performance", pattern=p.RUN_ID_PATTERN)
    run: str = json_field("run", pattern=p.RUN_ID_PATTERN)
    performed: Performed = json_field("performed")
    step: str = json_field("step", pattern=ACTOR_NAME)
    seq: int = json_field("seq", minimum=1)
    steps: int = json_field("steps", minimum=1)
    holders: list[str] = json_field("holders", unique=True)
    """The handles of the holders of the role it's for (status-holders design D3)."""
    yours: bool = json_field("yours")
    """Whether whoever asked holds the role it's for."""
    asked_at: str = json_field("askedAt", pattern=TIME)
    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    """The actor whose agent asked it mid-step; None for a flow's ask step (mid-step-ask D10)."""
    you: str | None = json_field("you", default=None, pattern=ACTOR_NAME)
    """The handle of the person whoever asked maps to; None when they map to none."""
    timeout_route: Route | None = json_field("timeoutRoute", default=None)
    """Where an ask step's timeout exit goes after its deadline (step-exits design D9); None
    with no limit, or a limit whose onTimeout says what resume does (an agent's question)."""

    def _check(self, where: str) -> None:
        check_holders(self.holders, f"{where}.holders")
        limit = self.question.get("limit")
        routed = isinstance(limit, dict) and "onTimeout" not in limit
        if routed != (self.timeout_route is not None):
            raise fail(
                f"{where}.timeoutRoute",
                "is present exactly when the question's limit has no onTimeout",
            )
        from troupe.core.questions import record

        try:
            record.read(self.question)
        except ValueError as error:
            raise fail(f"{where}.question", str(error)) from None
