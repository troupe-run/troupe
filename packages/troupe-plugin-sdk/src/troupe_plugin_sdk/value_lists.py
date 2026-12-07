"""An input that takes a value of any of several types (spec: tools, "An input of several types
takes a value of any of them"; owner, 2026-12-06, troupe#648 A1): ``wait-until``'s ``until`` is a
time of day or a datetime.

- ``read_one_of`` reads a place's type: one declaration, or a list of two or more;
- ``parse_one_of`` parses a value as given as the one listed type whose form it's written in;
- ``given_schema`` is the JSON Schema a model is offered for an input of those types (runner-resume
  design D5).
"""

from collections.abc import Sequence
from typing import Any

from troupe_plugin_sdk.value_forms import (
    _DATE,
    _DATE_FORM,
    _DATETIME,
    _DATETIME_FORM,
    _DATETIME_OFFSET_FORM,
    _DURATION,
    _DURATION_FORM,
    _NUMBER,
    _NUMBER_FORM,
    _TIME,
    _TIME_FORM,
    _ZONE_FORM,
    _json_number,
    _labels_text,
)
from troupe_plugin_sdk.values import (
    Choice,
    Date,
    DateTime,
    Declaration,
    DeclarationRefused,
    Duration,
    Given,
    Number,
    Recording,
    Time,
    Value,
    ValueRefused,
    YesNo,
    _shown_given,
    parse,
    read_declaration,
)

ONE_OF_TYPES = ("number", "duration", "date", "time", "datetime", "yes-no")
"""The types a list of declarations may hold: those whose written forms never overlap, so at most
one of them takes a given value. ``text``, ``choice`` and ``zone`` take strings another type's
form takes too (any text, an option's label, a name such as ``UTC``)."""

_YES_NO_FORM = "yes or no"


def read_one_of(data: object, *, field: str) -> tuple[Declaration, ...]:
    """A place's type: one declaration, as ``read_declaration`` reads it, or a list of two or more
    of distinct types from ``ONE_OF_TYPES``, meaning a value of any one of them. A malformed list
    is refused whole, as a malformed declaration is."""
    if not isinstance(data, list):
        return (read_declaration(data, field=field),)
    if len(data) < 2:
        raise DeclarationRefused(
            field, data, "lists fewer than two types", "one declaration, or a list of two or more"
        )
    read: list[Declaration] = []
    for index, item in enumerate(data):
        declared = read_declaration(item, field=f"{field}[{index}]")
        if declared.TYPE not in ONE_OF_TYPES:
            raise DeclarationRefused(
                f"{field}[{index}].type",
                declared.TYPE,
                "can't be one of several types: its form overlaps other types'",
                _labels_text(ONE_OF_TYPES),
            )
        if any(earlier.TYPE == declared.TYPE for earlier in read):
            raise DeclarationRefused(
                f"{field}[{index}].type", declared.TYPE, "is listed twice", "each type once"
            )
        read.append(declared)
    return tuple(read)


def _fits(declaration: Declaration, given: Given) -> bool:
    """Whether ``given`` is written in ``declaration``'s form, right or wrong in its details."""
    if isinstance(declaration, Number) and not isinstance(given, str):
        return _json_number(given) is not None
    if not isinstance(given, str):
        return False
    match declaration:
        case Number():
            return bool(_NUMBER.match(given))
        case Duration():
            return bool(_DURATION.match(given))
        case Date():
            return bool(_DATE.match(given))
        case Time():
            return bool(_TIME.match(given))
        case DateTime():
            return bool(_DATETIME.match(given))
        case YesNo():
            return given in ("yes", "no")
        case _:
            raise ValueError(f"{declaration.TYPE} can't be one of several types")


_ONE_OF_FORMS: dict[str, str] = {
    "number": _NUMBER_FORM,
    "duration": _DURATION_FORM,
    "date": _DATE_FORM,
    "time": _TIME_FORM,
    "datetime": _DATETIME_FORM,
    "yes-no": _YES_NO_FORM,
}


def parse_one_of(
    declarations: Sequence[Declaration], given: Given, *, field: str, recording: Recording
) -> Value:
    """``given`` as a value of the one type in ``declarations`` whose form it's written in,
    parsed and checked as that type, whose refusal stands. A value in none of their forms is
    refused naming every form. A single declaration is parsed as ``parse`` does."""
    if len(declarations) == 1:
        return parse(declarations[0], given, field=field, recording=recording)
    for declaration in declarations:
        if _fits(declaration, given):
            return parse(declaration, given, field=field, recording=recording)
    forms = ", or ".join(_ONE_OF_FORMS[declaration.TYPE] for declaration in declarations)
    raise ValueRefused(field, _shown_given(given), "isn't in any of the forms it takes", forms)


def given_form(declaration: Declaration) -> str:
    """How a value of ``declaration``'s type is written, in the words a refusal uses."""
    match declaration:
        case DateTime(offset="required"):
            return _DATETIME_OFFSET_FORM
        case Number() | Duration() | Date() | Time() | DateTime() | YesNo():
            return _ONE_OF_FORMS[declaration.TYPE]
        case Choice():
            return f"one of {_labels_text(declaration.labels)}"
        case _ if declaration.TYPE == "zone":
            return _ZONE_FORM
        case _:
            return "text"


def given_schema(declarations: Sequence[Declaration], description: str) -> dict[str, Any]:
    """The JSON Schema of a value given for a place of ``declarations``' type, as a model is
    offered it: a number for a number, else a string, described with ``description`` and the
    form it's written in. A choice of one option offers its labels. Each value is still parsed
    with ``parse_one_of``: the schema guides the model, it doesn't check the call."""
    forms = "; or ".join(given_form(declaration) for declaration in declarations)
    schema: dict[str, Any] = {"description": f"{description} Written as {forms}."}
    numbers = [d for d in declarations if isinstance(d, Number)]
    if numbers and len(numbers) == len(declarations):
        schema["type"] = "number"
    elif numbers:
        schema["type"] = ["number", "string"]
    else:
        schema["type"] = "string"
    match declarations:
        case [Choice(several=several, other=other) as choice] if not several and other is None:
            schema["enum"] = list(choice.labels)
    return schema
