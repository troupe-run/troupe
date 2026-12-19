"""The question checker before mid-step-ask (mid-step-ask design, "What must stay the same",
item 1): an oracle for the property test that the checker, moved into the SDK, refuses exactly
what it refused, in the same words. A copy of core/questions/shape.py at 0347da25, kept as it is;
never change it to follow the checker.

Original docstring follows.

Checking a question as asked (spec: questions, "An ask step is checked when the flow is set or
swept"; questions design D3).

Each part of a question is checked against its own definition in the question schema, so the
schema stays the source of truth, but each refusal is worded here, by its field: a schema's own
message would repeat the value (spec: config, "A refused config value is repeated nowhere"). The
rules the schema can't say as a rule (a headline alone, a recommendation that isn't a valid
answer) are checked after the parts.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from troupe.core.questions import FIELDS, HEADLINE_MAX, SCHEMA
from troupe_plugin_sdk import values

if TYPE_CHECKING:  # loaded where a question is checked: it's slow to load (cli-starts-fast)
    import jsonschema

# The one change since 0347da25: troupe.core.questions no longer has ROLES, since a question's
# to names any declared role (questions-to-roles design D1). This was its value, imported from
# there.
ROLES = ("director",)


@dataclass(frozen=True)
class Problem:
    """Why a question isn't valid: the field (``with.headline``), what's wrong and what's valid.
    Neither ``problem`` nor ``valid`` repeats the value given."""

    field: str
    problem: str
    valid: str


_HEADLINE_VALID = (
    f"one line of 1 to {HEADLINE_MAX} characters, with no control character and no surrounding "
    "whitespace"
)
_TEXT_VALID = "text that isn't blank"
_ITEM_VALID = (
    "an object with exactly one of text (text that isn't blank), url (an http or https URL), "
    "path (a relative path in the worktree, with no .. part) or ref (performance or diff)"
)
_RECOMMENDATION_VALID = (
    "an object with answer, a valid answer, and rationale, text that isn't blank"
)


def _roles() -> str:
    return ", ".join(ROLES)


@cache
def _validator(definition: str) -> jsonschema.Draft202012Validator:
    from troupe.core import schemas

    return schemas.validator(f"{SCHEMA}#/$defs/{definition}")


def _fits(definition: str, data: object) -> bool:
    return bool(_validator(definition).is_valid(data))


def given(data: object) -> values.Given | None:
    """An answer in its given form (a recommendation's, or a flow's), as the SDK takes it: None
    when it's none of the forms an answer is given in."""
    if isinstance(data, bool):
        return None
    if isinstance(data, str | int | float):
        return data
    if isinstance(data, list) and all(isinstance(label, str) for label in data):
        return list(data)
    if isinstance(data, Mapping) and set(data) == {"other"} and isinstance(data["other"], str):
        return values.Other(data["other"])
    return None


def problems(
    question: Mapping[str, object], *, recording: values.Recording, prefix: str = "with."
) -> list[Problem]:
    """Every way ``question`` breaks the question's rules, each named by ``prefix`` plus its
    field. Empty: it's a valid question, as asked."""
    found: list[Problem] = []
    for key in question:
        if key not in FIELDS:
            found.append(
                Problem(
                    f"{prefix}{key}" if _named(key) else f"{prefix}(a field)",
                    "isn't a field a question has",
                    ", ".join(FIELDS),
                )
            )
    found.extend(_headline(question, prefix))
    if "synopsis" in question and not _fits("synopsis", question["synopsis"]):
        found.append(Problem(f"{prefix}synopsis", "isn't valid", _TEXT_VALID))
    found.extend(_detail(question, prefix))
    if "synopsis" not in question and "detail" not in question:
        found.append(
            Problem(
                f"{prefix}synopsis",
                "is missing, and so is detail: a question needs a synopsis or detail as well as "
                "its headline",
                "a synopsis, detail or both",
            )
        )
    declaration = _answer(question, prefix, found)
    found.extend(_recommendation(question, declaration, prefix, recording))
    if "to" in question and question["to"] not in ROLES:
        found.append(
            Problem(
                f"{prefix}to",
                f"isn't a role a question can be for: only {_roles()} can be asked in this troupe",
                _roles(),
            )
        )
    return found


_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")


def _named(key: str) -> bool:
    """Whether ``key`` is shaped like a field name, and so safe to repeat in a refusal."""
    return bool(_NAME.match(key))


def _headline(question: Mapping[str, object], prefix: str) -> list[Problem]:
    if "headline" not in question:
        return [Problem(f"{prefix}headline", "is required", _HEADLINE_VALID)]
    if not _fits("headline", question["headline"]):
        return [Problem(f"{prefix}headline", "isn't valid", _HEADLINE_VALID)]
    return []


def _detail(question: Mapping[str, object], prefix: str) -> list[Problem]:
    if "detail" not in question:
        return []
    detail = question["detail"]
    if not isinstance(detail, list) or not detail:
        valid = f"a list of one or more items, each {_ITEM_VALID}"
        return [Problem(f"{prefix}detail", "isn't valid", valid)]
    return [
        Problem(f"{prefix}detail[{index}]", "isn't valid", _ITEM_VALID)
        for index, item in enumerate(detail, start=1)
        if not _fits("askedItem", item)
    ]


def _answer(
    question: Mapping[str, object], prefix: str, found: list[Problem]
) -> values.Declaration | None:
    if "answer" not in question:
        found.append(
            Problem(f"{prefix}answer", "is required", "a type declaration, such as {type: yes-no}")
        )
        return None
    try:
        return values.read_declaration(question["answer"], field=f"{prefix}answer")
    except values.Refused as refusal:
        found.append(Problem(refusal.field, refusal.problem, refusal.valid))
        return None


def _recommendation(
    question: Mapping[str, object],
    declaration: values.Declaration | None,
    prefix: str,
    recording: values.Recording,
) -> list[Problem]:
    if "recommendation" not in question:
        return []
    field = f"{prefix}recommendation"
    recommendation = question["recommendation"]
    if not isinstance(recommendation, Mapping) or set(recommendation) != {"answer", "rationale"}:
        return [Problem(field, "isn't valid", _RECOMMENDATION_VALID)]
    found: list[Problem] = []
    if not _fits("rationale", recommendation["rationale"]):
        found.append(Problem(f"{field}.rationale", "isn't valid", _TEXT_VALID))
    answer = given(recommendation["answer"])
    if answer is None:
        found.append(
            Problem(
                f"{field}.answer",
                "isn't an answer as given",
                "a string, a number, a list of labels, or {other: text}",
            )
        )
    elif declaration is not None:
        try:
            values.parse(declaration, answer, field=f"{field}.answer", recording=recording)
        except values.Refused as refusal:
            found.append(Problem(refusal.field, refusal.problem, refusal.valid))
    return found


def first_line(found: Sequence[Problem]) -> str:
    """The first problem as one line, for an error's message."""
    first = found[0]
    return f"{first.field} {first.problem}; valid: {first.valid}"
