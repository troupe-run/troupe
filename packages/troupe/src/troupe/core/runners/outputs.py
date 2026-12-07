"""The end-of-run check of an actor's outputs, as ``expect`` is checked (spec: step-tools,
"Outputs travel in the result and are checked at the run's end"; agent-step-tools design D8).

The SDK checks each value when the agent sets it, so the agent can fix it. This checks again, here,
what the runner's result carries, so a runner can't record what the declaration refuses: each output
must be one the actor declares, read as a recorded typed value, and pass its declaration; every
required output must be there. It's judged only for an ok result.
"""

import zoneinfo
from collections.abc import Mapping
from datetime import datetime

from troupe.core.errors import TroupeError
from troupe_plugin_sdk import values
from troupe_plugin_sdk.outputs import Output


def output_error(
    actor: str,
    declared: Mapping[str, Output],
    sent: Mapping[str, object] | None,
    zone: str | None,
) -> TroupeError | None:
    """Why the outputs ``sent`` don't fit ``actor``'s ``declared`` ones, or None when they do.
    ``zone`` is the one run/start sent, which a today-relative bound is judged in."""
    sent = sent or {}
    for name, data in sent.items():
        output = declared.get(name)
        if output is None:
            listed = ", ".join(declared) or "none"
            return _refused(
                actor, name, "isn't an output the actor declares", f"the outputs: {listed}"
            )
        try:
            value = values.read_value(data, field=name)
            values.check(output.declaration, value, field=name, recording=_recording(zone))
        except values.Refused as refusal:
            return _refused(actor, name, refusal.problem, refusal.valid)
    for name, output in declared.items():
        if output.required and name not in sent:
            kind = output.declaration.TYPE
            return TroupeError(
                "run.output-missing",
                problem=f"{actor} didn't set output {name}, a required {kind}, so the run failed.",
                fix=f"Have {actor}'s direction or character say to set {name} with the Output "
                f"tool, or make it optional (required: false).",
                details={"actor": actor, "output": name, "type": kind},
            )
    return None


def _refused(actor: str, name: str, problem: str, valid: str) -> TroupeError:
    return TroupeError(
        "run.output-refused",
        problem=f"{actor}'s run ended with output {name}, which {problem}, so the run failed.",
        fix=f"It takes {valid}. A runner that sets outputs through troupe's SDK checks each "
        "value as it's set: report this to the runner's author.",
        details={"actor": actor, "output": name, "problem": problem, "valid": valid},
    )


def _recording(zone: str | None) -> values.Recording:
    where = zoneinfo.ZoneInfo(zone or "UTC")
    return values.Recording(now=datetime.now(where), zone=where)
