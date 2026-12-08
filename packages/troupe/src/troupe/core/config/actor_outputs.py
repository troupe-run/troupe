"""An actor's declared outputs, checked by ``kinds.actor_problems`` with the rest of config (spec:
step-tools, "An actor may declare outputs"; agent-step-tools design D1). Split from ``kinds`` to
keep each file readable in one go.
"""

from collections.abc import Mapping

from troupe.core.config.kinds import OUTPUTS, Problem
from troupe.core.config_paths import shown
from troupe_plugin_sdk import outputs as declared_outputs
from troupe_plugin_sdk import values


def output_problems(base: tuple[str, ...], outputs: Mapping[object, object]) -> list[Problem]:
    """The actor's declared outputs, each read with the SDK's ``read_output``: its name, then its
    declaration, refused in the SDK's words, naming the output and the field, never a value (spec:
    step-tools, "An actor may declare outputs")."""
    at = (*base, OUTPUTS)
    if not outputs:
        return [
            Problem(at, "it declares no outputs", f"Unset {shown(at)}, or declare one under it.")
        ]
    found: list[Problem] = []
    for name in sorted(outputs, key=str):
        if not isinstance(name, str) or not declared_outputs.NAME.match(name):
            found.append(
                Problem(
                    at,
                    f"an output's name isn't a name: {declared_outputs.NAME_RULE}",
                    "Unset it, and use a name that fits.",
                )
            )
            continue
        try:
            declared_outputs.read_output(outputs[name], field=name)
        except values.Refused as refusal:
            found.append(
                Problem(
                    (*at, name),
                    f"the output {name}'s {refusal.field} {refusal.problem}: it takes "
                    f"{refusal.valid}",
                    f"Set {shown((*at, *refusal.field.split('.')))} to {refusal.valid}.",
                )
            )
    return found
