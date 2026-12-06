"""A performance's inputs: given with ``troupe perform <flow> --input <name>=<value>``, parsed by
the flow's declarations when the perform starts, and refused before anything is recorded (spec:
step-references, "Perform takes a flow's inputs by name", "A missing or malformed input is
refused before anything is recorded", "Only a flow takes inputs"; step-references design D4).

The CLI sends each input as given: a string, or a list of strings when a name was given more than
once. Everything else is decided here, so every surface refuses the same inputs the same way. A
refusal is ``performance.input-refused``, and never repeats a value.
"""

from collections.abc import Mapping
from typing import Any

from troupe.core.client.session import Session
from troupe.core.config.references import NAME
from troupe.core.errors import TroupeError
from troupe_plugin_sdk import values


def refused(
    performed: str,
    input_: str,
    problem: str,
    valid: str,
    fix: str,
    *,
    type_: str | None = None,
    step: int | None = None,
) -> TroupeError:
    details: dict[str, object] = {
        "flow": performed,
        "input": input_,
        "problem": problem,
        "valid": valid,
    }
    if type_ is not None:
        details["type"] = type_
    if step is not None:
        details["step"] = step
    return TroupeError(
        "performance.input-refused",
        problem=f"{performed}'s input {input_} {problem}. Nothing was recorded.",
        fix=fix,
        details=details,
    )


def _shown(name: object) -> str:
    """An input's name as given, when it's shaped as a name; never another value."""
    return str(name) if isinstance(name, str) and NAME.match(name) else "(a name that isn't one)"


def _kind(declaration: values.Declaration) -> str:
    article = "an" if declaration.TYPE[0] in "aeiou" else "a"
    return f"{article} {declaration.TYPE}"


def _several(declaration: values.Declaration) -> bool:
    return isinstance(declaration, values.Choice) and bool(declaration.several)


def refuse_for_actor(actor: str, given: Mapping[str, object] | None) -> None:
    """Refuse inputs given for an actor: only a flow takes inputs."""
    if not given:
        return
    first = _shown(sorted(given, key=str)[0])
    raise refused(
        actor,
        first,
        "was given, and only a flow takes inputs",
        "no --input for an actor",
        f"Perform {actor} without --input, or perform a flow that declares {first}.",
    )


def parse(
    flow: str,
    declared: Mapping[str, values.Declaration],
    given: Mapping[str, object] | None,
    recording: values.Recording,
) -> dict[str, values.Value]:
    """The flow's inputs as typed values, in its declared order, or ``performance.input-refused``
    for the first input that's undeclared, missing, given twice when it isn't a choice of several,
    or of a value its type refuses."""
    given = given or {}
    takes = ", ".join(declared) or "no inputs"
    for name in sorted(given, key=str):
        if name not in declared:
            shown = _shown(name)
            raise refused(
                flow,
                shown,
                f"isn't one {flow} declares (it takes {takes})",
                takes,
                f"Leave out --input {shown}, or declare it: troupe config set "
                f"flows.{flow}.inputs.{shown}.type=<type>",
            )
    parsed: dict[str, values.Value] = {}
    for name, declaration in declared.items():
        kind = _kind(declaration)
        if name not in given:
            raise refused(
                flow,
                name,
                f"is required: it's {kind}",
                kind,
                f"Give it: troupe perform {flow} --input {name}=<value>",
                type_=declaration.TYPE,
            )
        value: Any = given[name]
        if isinstance(value, list) and not _several(declaration):
            if len(value) != 1:
                raise refused(
                    flow,
                    name,
                    "was given more than once",
                    f"one value, {kind}",
                    f"Give --input {name}=... once.",
                    type_=declaration.TYPE,
                )
            value = value[0]
        try:
            parsed[name] = values.parse(declaration, value, field=name, recording=recording)
        except values.Refused as refusal:
            raise refused(
                flow,
                name,
                f"{refusal.problem}: it takes {refusal.valid}",
                refusal.valid,
                f"Give --input {name}=<value>, where the value is {refusal.valid}.",
                type_=declaration.TYPE,
            ) from None
    return parsed


def machine_recording(session: Session) -> values.Recording:
    """The recording inputs are parsed in: the session's ``now`` and the machine's zone, found by
    the session's zone provider (value-types design D4; wait-until design D8), so a datetime
    without an offset, a time with no declared zone and a ``today`` bound mean what they mean
    where the person typed them. ``environment.zone-unknown`` when the zone can't be named."""
    from troupe.core.zones import machine_zone

    return values.Recording(session.clock(), machine_zone(session))


def read(data: Mapping[str, Any]) -> dict[str, values.Value]:
    """The inputs as Performance.Started recorded them."""
    return {name: values.read_value(value, field=f"inputs.{name}") for name, value in data.items()}


def data(parsed: Mapping[str, values.Value]) -> dict[str, dict[str, object]]:
    """Typed inputs as recorded: each value's typed form."""
    return {name: value.to_data() for name, value in parsed.items()}
