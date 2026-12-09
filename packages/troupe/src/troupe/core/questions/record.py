"""A question as recorded when it's asked, and read back (spec: questions, "Asking pauses the
performance on its question", "A question goes to a role through config's layers"; questions
design D1, D2, D5, D7).

A recorded question is whole: its role resolved through the layers with where it came from, each
troupe reference resolved to the asking performance, and its recommendation a typed value checked
against the answer type as of when it was asked. A reader on any machine can show it, and check an
answer against it, without config.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from troupe.core.questions import DEFAULT_ROLE, RECORDED, shape
from troupe.core.questions.limits import Limit
from troupe_plugin_sdk import values

Source = Literal["step", "call", "actor", "theatre", "default"]


@dataclass(frozen=True)
class Recommendation:
    """The answer recommended, typed, and why."""

    answer: values.Value
    rationale: str


@dataclass(frozen=True)
class Question:
    """A question as recorded."""

    headline: str
    synopsis: str | None
    detail: tuple[Mapping[str, str], ...]
    answer: values.Declaration
    recommendation: Recommendation | None
    to: str
    to_source: Source
    limit: Limit | None = None
    """Its time limit, resolved when it was asked; None when it has none (question-timeouts
    design D5)."""

    def to_data(self) -> dict[str, Any]:
        data: dict[str, Any] = {"headline": self.headline}
        if self.synopsis is not None:
            data["synopsis"] = self.synopsis
        if self.detail:
            data["detail"] = [dict(item) for item in self.detail]
        data["answer"] = self.answer.to_data()
        if self.recommendation is not None:
            data["recommendation"] = {
                "answer": self.recommendation.answer.to_data(),
                "rationale": self.recommendation.rationale,
            }
        data["to"] = self.to
        data["toSource"] = self.to_source
        if self.limit is not None:
            data["limit"] = self.limit.to_data()
        return data


@dataclass(frozen=True)
class Asker:
    """The actor whose agent asks a question mid-step, and its ``questions.to`` from config as at
    the performance's start, None when it sets none (mid-step-ask design D6)."""

    actor: str
    to: str | None = None


class NoLongerFits(ValueError):  # noqa: N818 - the spec's words: it no longer fits
    """A recommendation that fitted when the flow was set, but not when the question is asked
    (design D5): the question can't be asked as its author wrote it."""

    def __init__(self, problem: shape.Problem) -> None:
        self.problem = problem
        super().__init__(shape.first_line([problem]))


def resolve_role(
    step: object, theatre: object, *, asker: Asker | None = None
) -> tuple[str, Source]:
    """The role a question is for, and where it came from: the step's ``to`` (an agent's call's,
    when ``asker`` is given), else the asking actor's ``questions.to``, else the theatre's, else
    the built-in default (design D7; mid-step-ask design D6). Config has checked the step's, the
    actor's and the theatre's, and the SDK and troupe the call's."""
    if isinstance(step, str):
        return step, "step" if asker is None else "call"
    if asker is not None and asker.to is not None:
        return asker.to, "actor"
    if isinstance(theatre, str):
        return theatre, "theatre"
    return DEFAULT_ROLE, "default"


def asked(
    question: Mapping[str, Any],
    *,
    theatre_to: str | None,
    performance: str,
    recording: values.Recording,
    limit: Limit | None = None,
    asker: Asker | None = None,
) -> Question:
    """``question`` as a flow's step wrote it (or an agent's call gave it, from ``asker``),
    recorded as it's asked now, with ``limit``, its time
    limit resolved through the layers. Config checked its shape when the flow was set, and that a
    limit taking the recommendation has one (question-timeouts design D3): a limit that would take
    one it doesn't have raises ``ValueError``, a bug, rather than record a question resume can't
    act on. ``NoLongerFits`` when its recommendation has since fallen outside the answer type's
    bounds (a ``today`` bound moved past it)."""
    if (
        limit is not None
        and limit.settings.on_timeout == "recommendation"
        and "recommendation" not in question
    ):
        raise ValueError("a time limit takes the recommendation of a question that has none")
    declaration = values.read_declaration(question["answer"], field="answer")
    recommendation: Recommendation | None = None
    if "recommendation" in question:
        given = shape.given(question["recommendation"]["answer"])
        if given is None:  # config refuses it; a fault if it's recorded
            raise ValueError("a recommendation's answer isn't in a form an answer is given in")
        try:
            value = values.parse(
                declaration, given, field="recommendation.answer", recording=recording
            )
        except values.Refused as refusal:
            raise NoLongerFits(
                shape.Problem(refusal.field, refusal.problem, refusal.valid)
            ) from refusal
        recommendation = Recommendation(value, str(question["recommendation"]["rationale"]))
    to, source = resolve_role(question.get("to"), theatre_to, asker=asker)
    detail = tuple(
        {**item, "performance": performance} if "ref" in item else dict(item)
        for item in question.get("detail") or ()
    )
    synopsis = question.get("synopsis")
    return Question(
        headline=str(question["headline"]),
        synopsis=str(synopsis) if synopsis is not None else None,
        detail=detail,
        answer=declaration,
        recommendation=recommendation,
        to=to,
        to_source=source,
        limit=limit,
    )


def read(data: Mapping[str, Any]) -> Question:
    """A recorded question, checked against the schema's ``recorded`` and read whole.
    ``ValueError`` for one this troupe can't read."""
    from troupe.core import schemas

    errors = sorted(schemas.validator(RECORDED).iter_errors(data), key=str)
    if errors:
        first = errors[0]
        at = "/".join(str(part) for part in first.absolute_path) or "(top)"
        raise ValueError(f"a recorded question isn't valid at {at}: {first.message}")
    recommendation = data.get("recommendation")
    synopsis = data.get("synopsis")
    return Question(
        headline=str(data["headline"]),
        synopsis=str(synopsis) if synopsis is not None else None,
        detail=tuple(dict(item) for item in data.get("detail") or ()),
        answer=values.read_declaration(data["answer"], field="question.answer"),
        recommendation=(
            Recommendation(
                values.read_value(recommendation["answer"], field="recommendation.answer"),
                str(recommendation["rationale"]),
            )
            if recommendation is not None
            else None
        ),
        to=str(data["to"]),
        to_source=data["toSource"],
        limit=Limit.read(data["limit"]) if "limit" in data else None,
    )
