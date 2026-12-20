"""Answering a question carries the performance on (spec: questions, "Answering carries the
performance on", "A question is answered once, in its home, by its role's holder", "Answering can
be rehearsed", "Ctrl-C before an answer is recorded leaves the question open"; questions design
D9, D10, D11).

``troupe answer`` names a performance that asks a question, with the answer as given: a value as
typed, labels of a choice, free text instead of a choice's options, or the recorded
recommendation. The flow decider reads it by the question's answer type, with the answering
machine's clock and zone, and refuses an agent, a recommendation there isn't, or a value the type
doesn't take. The rest is resume's order (``resume.carry_on_paused``): the home and driven checks,
decided again holding the performance's claim, one batch recorded as the person answering with
their reason (the run's ``Run.Answered``, its ``Run.Ended`` with the answer as output, and the
performance's end when that was its last step and nothing waits to land), then the remaining
steps driven with config as it was at the performance's start. Someone who doesn't hold the
question's role answers only with ``--override``, decided with config as it stood when they were
found (role-holders design D2, D3).
"""

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.runs import flow
from troupe.core.runs.backends import Backends
from troupe.core.runs.flow import Ref
from troupe.core.runs.resume import Answerer, Paused, carry_on_paused
from troupe.core.tools.context import machine_recording
from troupe_plugin_sdk import values


async def answer(
    request: m.AnswerRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.AnswerResult:
    """Answer the question the performance ``request.run`` names asks, and carry it on."""
    given = given_of(request)

    def command(ref: Ref, who: Answerer | None) -> flow.Command:
        if who is None:
            raise TypeError("an answer is decided knowing who gives it")
        recording = machine_recording(session)
        recommended = bool(request.recommended)
        return flow.Answer(
            ref,
            given,
            recommended,
            who.identity,
            recording,
            request.reason,
            who.config,
            bool(request.override),
        )

    done = await carry_on_paused(
        Paused(request.run, "answer", command, request.reason, bool(request.rehearse), True),
        session,
        send,
        backends or Backends(),
    )
    return m.AnswerResult(run=done.run, rehearsed=done.rehearsed, carried_on=done.carried_on)


def given_of(request: m.AnswerRequest) -> values.Given | None:
    """The answer as the request gives it (D10): the value as typed, a choice's labels, free
    text instead of its options, or None when it takes the recommendation."""
    if request.choices is not None:
        return list(request.choices)
    if request.other is not None:
        return values.Other(request.other)
    return request.value
