"""The outputs an actor declares: a type declaration each, with whether the run must set it and
what it holds (spec: step-tools, "An actor may declare outputs"; agent-step-tools design D1).

``protocol/schemas/value.schema.json#/$defs/output`` is the source of truth. Config, run start and
the step tools read a declaration with ``read_output`` (or a map of them with ``read_outputs``), so
they can't disagree::

    outputs = read_outputs({"pr": {"type": "number"}}, field="outputs")
    outputs["pr"].required       # True: an output is required unless it says otherwise
    outputs["pr"].to_data()      # {"type": "number", "required": True}
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from troupe_plugin_sdk.values import MISSING, Declaration, DeclarationRefused, read_declaration

NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
"""An output's name: the actor name rule (lowercase letters, digits and -, starting with a letter,
at most 64)."""

NAME_RULE = "lowercase letters, digits and -, starting with a letter, at most 64"

OWN_FIELDS = ("required", "description")
"""The fields an output adds to its type declaration."""


@dataclass(frozen=True)
class Output:
    """One declared output: its type, whether a run must set it, and what it holds."""

    declaration: Declaration
    required: bool = True
    description: str | None = None

    def to_data(self) -> dict[str, object]:
        """Its JSON form, ``required`` always written so a reader never has to know the
        default."""
        data = {**self.declaration.to_data(), "required": self.required}
        if self.description is not None:
            data["description"] = self.description
        return data


def read_output(data: object, *, field: str) -> Output:
    """One output declaration from its JSON (or YAML-loaded) form, or ``DeclarationRefused``
    naming the field."""
    if not isinstance(data, Mapping):
        raise DeclarationRefused(
            field, data, "isn't an output declaration", "an object with a type"
        )
    required = data.get("required", True)
    if not isinstance(required, bool):
        raise DeclarationRefused(
            f"{field}.required", required, "isn't true or false", "true or false"
        )
    description = data.get("description", MISSING)
    if description is not MISSING and (not isinstance(description, str) or not description):
        raise DeclarationRefused(
            f"{field}.description", description, "isn't text", "text that isn't empty"
        )
    declared = {key: value for key, value in data.items() if key not in OWN_FIELDS}
    return Output(
        read_declaration(declared, field=field),
        required,
        None if description is MISSING else str(description),
    )


def read_outputs(data: object, *, field: str) -> dict[str, Output]:
    """A map of output declarations by name, in the order given, or ``DeclarationRefused``
    naming the first that's refused."""
    if not isinstance(data, Mapping):
        raise DeclarationRefused(field, data, "isn't a map of outputs", "an object, by output name")
    outputs: dict[str, Output] = {}
    for name, declared in data.items():
        if not isinstance(name, str) or not NAME.match(name):
            raise DeclarationRefused(f"{field}", name, "isn't an output's name", NAME_RULE)
        outputs[name] = read_output(declared, field=f"{field}.{name}")
    return outputs


def outputs_data(outputs: Mapping[str, Output]) -> dict[str, dict[str, object]]:
    """``outputs`` as their JSON form, by name."""
    return {name: output.to_data() for name, output in outputs.items()}
