"""Checking a question as asked: the one checker for a flow's ``ask`` step and an agent's ``ask``
call (spec: plugin-sdk, "The SDK checks a question as troupe does"; questions, "An ask step's check
covers each field and the recommendation"; mid-step-ask design D2).

troupe's ``protocol/schemas/question.schema.json`` is the published shape. Each part is checked here
against the same rule its ``$defs`` entry states, in the standard library, so a runner checks an
agent's call in the same turn with the code config uses for a flow's step. The constants and
patterns below are the schema's own, which a test in troupe holds them to. Each refusal is worded by
its field and never repeats the value. The rules a schema can't state as a rule (a headline alone, a
recommendation that isn't a valid answer) come after the parts.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from troupe_plugin_sdk import values

FIELDS = ("headline", "synopsis", "detail", "answer", "recommendation", "to")
"""What a question as asked holds, in the schema's order."""

HEADLINE_MAX = 120
"""The longest a headline may be, in characters (owner, #126 Q7 rule 1): the schema's
``maxLength``."""

REF_KINDS = ("performance", "diff")
"""What a troupe reference in a question's detail can name: the schema's ``refKind``."""

HEADLINE_PATTERN = r"^(?![\s\S]*[\x00-\x1f\x7f])\S(?:[\s\S]*\S)?$"
NOT_BLANK_PATTERN = r"\S"
URL_PATTERN = r"^https?://[^\s/?#]+[^\s]*$"
PATH_PATTERN = (
    r"^(?![\s\S]*[\x00-\x1f\x7f])(?!/)(?![\s\S]*\\)(?:(?!\.\.?(?:/|$))[^/]+)"
    r"(?:/(?!\.\.?(?:/|$))[^/]+)*$"
)
"""The schema's patterns, matched as JSON Schema's ``pattern`` is: anywhere in the string."""

ITEM_KINDS = ("text", "url", "path", "ref")
"""What one item of detail is exactly one of, in the schema's order."""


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


def _matches(pattern: str, data: object) -> bool:
    """A string that ``pattern`` finds a match in, as JSON Schema's ``type: string`` with
    ``pattern`` accepts it."""
    return isinstance(data, str) and re.search(pattern, data) is not None


def headline_fits(data: object) -> bool:
    """Whether ``data`` is a headline: the schema's ``headline``."""
    return (
        isinstance(data, str)
        and 1 <= len(data) <= HEADLINE_MAX
        and _matches(HEADLINE_PATTERN, data)
    )


def text_fits(data: object) -> bool:
    """Whether ``data`` is text that isn't blank: the schema's ``synopsis`` and ``rationale``."""
    return _matches(NOT_BLANK_PATTERN, data)


def item_fits(data: object) -> bool:
    """Whether ``data`` is one item of detail as asked: the schema's ``askedItem``, exactly one of a
    text, a URL, a path or a troupe reference, each a closed object of its one field."""
    if not isinstance(data, Mapping) or len(data) != 1:
        return False
    [(key, value)] = data.items()
    if key == "text":
        return text_fits(value)
    if key == "url":
        return _matches(URL_PATTERN, value)
    if key == "path":
        return _matches(PATH_PATTERN, value)
    if key == "ref":
        return isinstance(value, str) and value in REF_KINDS
    return False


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
    question: Mapping[str, object],
    *,
    recording: values.Recording,
    roles: Collection[str],
    prefix: str = "with.",
    fit: bool = True,
) -> list[Problem]:
    """Every way ``question`` breaks the question's rules, each named by ``prefix`` plus its
    field. Empty: it's a valid question, as asked. ``roles`` are the roles its ``to`` may name:
    those the theatre declares, as config or run start's ``ask`` gives them (questions-to-roles
    design D1). ``fit=False`` leaves out whether the recommendation is a valid answer of the type,
    which ``recording``'s clock can change: troupe checks it again when it records the question
    (mid-step-ask design D5)."""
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
    if "synopsis" in question and not text_fits(question["synopsis"]):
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
    found.extend(_recommendation(question, declaration if fit else None, prefix, recording))
    if "to" in question and question["to"] not in roles:
        found.append(Problem(f"{prefix}to", "isn't a declared role", roles_valid(roles)))
    return found


def roles_valid(roles: Collection[str]) -> str:
    """What a ``to`` may be, for a refusal: one of the declared roles, named in order."""
    return f"one of the declared roles: {', '.join(roles)}"


_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")


def _named(key: str) -> bool:
    """Whether ``key`` is shaped like a field name, and so safe to repeat in a refusal."""
    return bool(_NAME.match(key))


def _headline(question: Mapping[str, object], prefix: str) -> list[Problem]:
    if "headline" not in question:
        return [Problem(f"{prefix}headline", "is required", _HEADLINE_VALID)]
    if not headline_fits(question["headline"]):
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
        if not item_fits(item)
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
    if not text_fits(recommendation["rationale"]):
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


LIMITS = ("timeout", "onTimeout")
"""A question's time limit, which config sets and an agent's call never does (#652)."""


def call_problems(
    question: Mapping[str, object], *, recording: values.Recording, roles: Collection[str]
) -> list[str]:
    """Every way an agent's ``ask`` call breaks the question's rules, one line each, naming the
    field without ``with.``, as the error result gives them (spec: agent-questions, "A malformed
    question from an agent is an error result"; mid-step-ask design D3). ``roles``: those run
    start's ``ask`` offers (``offered_roles``). An agent's question needs a recommendation, and
    can't set its own time limit. Empty: the call can be asked."""
    lines = [
        f"{problem.field} {problem.problem}; valid: {problem.valid}"
        for problem in problems(question, recording=recording, roles=roles, prefix="")
        if problem.field not in LIMITS
    ]
    if "recommendation" not in question:
        lines.append(
            "recommendation is required: an agent's question brings the answer it recommends, as "
            "it would be given, and its rationale"
        )
    for limit in LIMITS:
        if limit in question:
            lines.append(
                f"ask doesn't take {limit}: a question's time limit comes from config, the "
                "actor's or the theatre's questions.timeout and questions.onTimeout"
            )
    return lines
