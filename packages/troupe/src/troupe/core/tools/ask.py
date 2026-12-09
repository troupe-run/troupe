"""The ``ask`` tool: ask a role a question, and carry on with its answer (spec: questions, "Asking
pauses the performance on its question", "A question goes to a role through config's layers";
questions design D5, D7).

Its start records the question whole: the role it's for and where that came from, each troupe
reference resolved to the asking performance, and its recommendation checked against the answer
type with the clock and zone it's asked with. It never ends at once: only an answer ends it. A
recommendation that fitted when the flow was set but has since fallen outside a ``today`` bound
can't be asked as its author wrote it, so the run fails with a notice naming the field and the
bounds, never the value.
"""

from collections.abc import Mapping
from typing import Any

from troupe.core.notices import Notice
from troupe.core.questions import limits, record
from troupe.core.tools import Shaped, cues

NO_LONGER_FITS = "question.no-longer-fits"


def question_of(inputs: Mapping[str, object]) -> dict[str, Any]:
    """The question an ask step's inputs hold, as its ``with`` gave it."""
    question: dict[str, Any] = {}
    for key, value in inputs.items():
        if not isinstance(value, Shaped):
            raise TypeError(f"ask's input {key} is a shaped value")
        question[key] = value.data
    return question


def start(inputs: Mapping[str, object], context: cues.ToolContext) -> cues.Pause | cues.Failed:
    """A pause on the question, or a failure when its recommendation no longer fits. Its time
    limit, when the layers give it one, runs from now in the machine's zone (question-timeouts
    design D4)."""
    settings = context.limits.resolve()
    recording = context.recording
    limit = None
    if settings is not None:
        # In the asking machine's zone, to the second, as a wait's due instant is.
        asked_at = recording.now.astimezone(recording.zone).replace(microsecond=0)
        limit = limits.Limit.starting(settings, asked_at)
    try:
        asked = record.asked(
            question_of(inputs),
            theatre_to=context.theatre_to,
            performance=context.performance,
            recording=recording,
            limit=limit,
            asker=context.asker,
        )
    except record.NoLongerFits as stale:
        problem = stale.problem
        details = {"field": problem.field, "valid": problem.valid}
        if context.asker is not None:
            # Fitted at the runner's check a moment before, across a day bound (mid-step-ask D5).
            return cues.Failed(
                Notice(
                    NO_LONGER_FITS,
                    problem=f"{context.asker.actor}'s question's {problem.field} "
                    f"{problem.problem}, as of when troupe recorded it: it takes {problem.valid}. "
                    "It fitted when its agent asked, a moment before, so the day changed between "
                    "the two, and the step failed rather than record a question its own "
                    "recommendation doesn't fit.",
                    fix="Perform it again: its agent asks with today's bounds.",
                    details=details,
                )
            )
        return cues.Failed(
            Notice(
                NO_LONGER_FITS,
                problem=f"The question's {problem.field} {problem.problem}, as of when it was "
                f"asked: it takes {problem.valid}. The question can't be asked as written, so "
                "the step failed.",
                fix="Change the step's recommendation (or its answer type's bounds) so it fits, "
                "then perform the flow again.",
                details=details,
            )
        )
    return cues.Pause(cues.AnswerCue(asked))
