"""Runs: recording a run of an actor, reading runs back, and settling a worktree run's changes
(spec: runs, run-workspaces; perform-status-logs design D8 to D13; worktree-stage design D6)."""

from collections.abc import Mapping
from typing import Any

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Method, Send
from troupe.core.client.session import Session
from troupe_plugin_sdk.messages import Message

# Each handler's module is imported when it's called, so a query doesn't load perform, and with it
# config's handlers, which it syncs files with (cli-starts-fast design D5).


async def _perform(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.holding import carried_with_waits
    from troupe.core.runs.perform import perform

    return await carried_with_waits(await perform(request, session, send), session)


async def _status(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.queries import status

    return await status(request, session, send)


async def _logs(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.queries import logs

    return await logs(request, session, send)


async def _diff(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.changes import diff

    return await diff(request, session, send)


async def _accept(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.changes import accept

    return await accept(request, session, send)


async def _discard(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.changes import discard

    return await discard(request, session, send)


async def _approve(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.carry_on import approve
    from troupe.core.runs.holding import carried_with_waits

    return await carried_with_waits(await approve(request, session, send), session)


async def _reject(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.gate import reject

    return await reject(request, session, send)


async def _resume(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.holding import carried_with_waits
    from troupe.core.runs.resume import resume

    return await carried_with_waits(await resume(request, session, send), session)


async def _answer(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.answer import answer
    from troupe.core.runs.holding import carried_with_waits

    return await carried_with_waits(await answer(request, session, send), session)


async def _question(request: Any, session: Session, send: Send) -> Message:  # noqa: ANN401
    from troupe.core.runs.questions import question

    return await question(request, session, send)


def methods() -> Mapping[str, Method]:
    """The commands and queries runs offer through the client protocol, by name."""
    return {
        "perform": Method(m.PerformRequest, _perform),
        "status": Method(m.StatusRequest, _status),
        "logs": Method(m.LogsRequest, _logs),
        "diff": Method(m.DiffRequest, _diff),
        "accept": Method(m.AcceptRequest, _accept),
        "discard": Method(m.DiscardRequest, _discard),
        "approve": Method(m.ApproveRequest, _approve),
        "reject": Method(m.RejectRequest, _reject),
        "resume": Method(m.ResumeRequest, _resume),
        "answer": Method(m.AnswerRequest, _answer),
        "question": Method(m.QuestionRequest, _question),
    }
