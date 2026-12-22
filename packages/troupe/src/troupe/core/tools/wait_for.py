"""The ``wait-for`` tool: wait for a pull request to be opened, ready, blocked, merged or closed,
then carry on (spec: wait-for; wait-for design D1-D8; owner, #641 Q11 part 1).

The step asks the source once when it starts, and once on each ``troupe resume``; nothing else
asks it. What the source answers is recorded as ``Run.Observed`` by the source's system actor, and
handed to ``start`` here as ``ToolContext.observed`` (design D3):

- reached: the step is done, with what troupe saw as its output;
- not yet: the run pauses on an event cue;
- the source couldn't answer: the run pauses too, with the notice ``wait-for.not-checked``;
- the pull request, its repository or the source isn't there: the step fails, with the notice
  ``wait-for.no-such-pr``.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from troupe.core import interim
from troupe.core.notices import WAIT_FOR_NO_SUCH_PR, Notice
from troupe.core.questions import limits
from troupe.core.sources.observe import Asked, CheckFailed, Observation
from troupe.core.tools import Recorded, cues
from troupe_plugin_sdk import source as s
from troupe_plugin_sdk import values

PHRASES: dict[str, str] = {
    "opened": "to open",
    "ready": "to be ready for review",
    "blocked": "to be blocked",
    "merged": "to merge",
    "closed": "to close",
}
"""What a run waits for, after "waiting for PR #12" (design D10)."""

SAID: dict[str, str] = {
    "opened": "opened",
    "ready": "marked ready",
    "blocked": "seen blocked",
    "merged": "merged",
    "closed": "closed",
}
"""What happened, after "PR #12" (design D6)."""


def problems(given: Mapping[str, Any]) -> list[cues.Problem]:
    """The rules on wait-for's inputs that its declaration can't say: ``source`` names a source
    troupe knows (spec: wait-for, "An unknown source"). The value isn't repeated."""
    source = given.get("source")
    if isinstance(source, str) and source not in interim.SOURCES:
        known = ", ".join(sorted(interim.SOURCES))
        return [
            cues.Problem(
                field="source",
                problem=f"isn't a source troupe knows: it knows {known}",
                fix=f"Set with.source to one of: {known}.",
            )
        ]
    return []


def asked(inputs: Mapping[str, Recorded], last: Mapping[str, Any] | None = None) -> Asked:
    """What the step's (or the call's) ``inputs`` ask the source, with the state ``last``
    recorded, if any."""
    source = inputs["source"]
    pr = inputs["pr"]
    transition = inputs["transition"]
    repo = inputs.get("repo")
    if not isinstance(source, values.TextValue) or not isinstance(pr, values.NumberValue):
        raise TypeError("wait-for's source is text and its pr a number")
    if not isinstance(transition, values.ChoiceValue) or len(transition.chosen) != 1:
        raise TypeError("wait-for's transition is one choice")
    if repo is not None and not isinstance(repo, values.TextValue):
        raise TypeError("wait-for's repo is text")
    return Asked(
        source=source.value,
        number=int(pr.value),
        transition=_transition(transition.chosen[0]),
        repo=repo.value if repo is not None else None,
        last=last,
    )


def asked_of(cue: cues.EventCue, last: Mapping[str, Any] | None = None) -> Asked:
    """What a resume asks the source for a run paused on ``cue``."""
    return Asked(cue.source, cue.number, _transition(cue.transition), cue.repo, last)


def cue_for(
    asked: Asked, observed: Observation | None, limit: limits.Limit | None = None
) -> cues.EventCue:
    """The cue a run waits on: the subject as the source resolved it once it has answered, until
    ``limit``'s deadline when it has one."""
    repo = observed.repo if observed is not None else asked.repo
    return cues.EventCue(asked.source, asked.number, asked.transition, repo, limit)


def limit_of(context: cues.ToolContext) -> limits.Limit | None:
    """The wait's time limit, when its layers give it one: from now, in the machine's zone, to
    the second, as a question's is (design D9; question-timeouts design D4)."""
    settings = context.limits.resolve()
    if settings is None:
        return None
    if settings.on_timeout not in (None, "fail"):
        # Refused at set (design D9), so a layer that takes the recommendation is a fault here. A
        # wait-for step's deadline takes its timeout exit, and resolves none (step-exits D9).
        raise ValueError("a wait-for's limit only fails the step")
    recording = context.recording
    started = recording.now.astimezone(recording.zone).replace(microsecond=0)
    return limits.Limit.starting(settings, started)


def start(
    inputs: Mapping[str, Recorded], context: cues.ToolContext
) -> cues.Done | cues.Pause | cues.Failed:
    """What a wait-for does as its step starts, or as an agent calls it, from what the source
    answered (design D3's table)."""
    question = asked(inputs)
    observed = context.observed
    if isinstance(observed, Observation):
        if observed.reached:
            return cues.Done(output(observed))
        return cues.Pause(cue_for(question, observed, limit_of(context)))
    if isinstance(observed, CheckFailed):
        if observed.kind == "subject":
            return cues.Failed(no_such_pr(question, observed))
        return cues.Pause(
            cue_for(question, None, limit_of(context)), notice=not_checked(question, observed)
        )
    raise ValueError("wait-for starts once the source has been asked")


def output(observed: Observation) -> cues.Output:
    """What troupe saw, as wait-for's output (design D6): ``at`` is when it happened as the host
    reported it, or, for ``blocked``, when the source saw it blocked; always in UTC."""
    event = observed.event
    if event is None:
        raise ValueError("an output is made only from a transition reached")
    found: dict[str, Recorded] = {
        "pr": values.NumberValue(Decimal(int(observed.subject["number"]))),
        "repo": values.TextValue(observed.repo),
        "transition": values.ChoiceValue((str(event["transition"]),)),
        "at": values.DateTimeValue(_instant(event.get("at") or observed.state["observedAt"])),
    }
    by = event.get("by")
    if isinstance(by, Mapping) and by.get("name"):
        found["by"] = values.TextValue(str(by["name"]))
    reasons = event.get("reasons")
    if reasons:
        found["reasons"] = values.ChoiceValue(tuple(str(reason) for reason in reasons))
    return found


def subject_text(number: int, repo: str | None) -> str:
    """The pull request, as troupe's lines name it."""
    return f"PR #{number}" + (f" in {repo}" if repo is not None else "")


def _details(question: Asked, failed: CheckFailed) -> dict[str, Any]:
    details: dict[str, Any] = {
        "source": question.source,
        "pr": question.number,
        "error": failed.error.code,
    }
    if question.repo is not None:
        details["repo"] = question.repo
    inner = (failed.error.details or {}).get("error")
    if isinstance(inner, Mapping) and isinstance(inner.get("code"), str):
        details["sourceError"] = inner["code"]
    return details


def no_such_pr(question: Asked, failed: CheckFailed) -> Notice:
    """The notice a step fails with when the subject isn't there: the source's problem and fix,
    never the credential (the source's errors never carry it)."""
    return Notice(
        code=WAIT_FOR_NO_SUCH_PR,
        problem=f"wait-for can't wait for {subject_text(question.number, question.repo)}: "
        f"{failed.error.problem}",
        fix=failed.error.fix,
        details=_details(question, failed),
    )


def not_checked(question: Asked, failed: CheckFailed) -> Notice:
    """The notice a step pauses with when the source couldn't answer: it waits, unchecked, and
    the next troupe resume asks again."""
    return Notice(
        code="wait-for.not-checked",
        problem=f"{question.source} couldn't be asked about "
        f"{subject_text(question.number, question.repo)}: {failed.error.problem}",
        fix=f"{failed.error.fix} Then troupe resume checks it again.",
        details=_details(question, failed),
    )


def _transition(name: str) -> s.Transition:
    for transition in PHRASES:
        if transition == name:
            return transition  # type: ignore[return-value]
    raise ValueError(f"{name!r} isn't a transition")


def _instant(text: object) -> datetime:
    """An instant as the source wrote it (RFC 3339, with Z or an offset), in UTC."""
    if not isinstance(text, str):
        raise ValueError("an instant is text")
    found = datetime.fromisoformat(text)
    if found.tzinfo is None:
        raise ValueError("an instant has an offset")
    return found.astimezone(UTC)
