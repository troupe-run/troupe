"""What a perform, resume or approve would run, shown and never started: each step as its run
would start, a tool step with its inputs, an input reference resolved and a step-output
reference shown as what it names (spec: flows, "Rehearsing a flow"; step-references design D7).
Split from perform."""

import hashlib
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from troupe.core import tools
from troupe.core.client import messages as m
from troupe.core.config import references
from troupe.core.runs.briefs import direction_for
from troupe.core.runs.inputs import data as inputs_data
from troupe.core.runs.passthrough import Passthrough
from troupe.core.runs.plan import Performed, _rehearsed_approvers, _ToolStepPlan
from troupe_plugin_sdk import values

if TYPE_CHECKING:
    from troupe.core.runs.perform import Ready, _Prepared, _Ready


def _summary(text: str | None) -> m.TextSummary | None:
    if not text:
        return None
    digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
    return m.TextSummary(hash=digest, length=len(text))


def rehearsed(
    prepared: _Prepared,
    performed: Performed,
    steps: list[Ready],
    direction: str,
    base: tuple[str, str] | None,
    given: Mapping[str, values.Value],
) -> m.Rehearsal:
    """What performing would run: an actor's one run, or a flow's first step with every step
    beside it, each told the flow's direction and its own (earlier steps' briefs are added only
    when it runs, from what they did)."""
    if performed.kind == "actor":
        first = steps[0]
        if isinstance(first, _ToolStepPlan):
            raise TypeError("an actor's performance has an actor's step")
        return _rehearsal(prepared, first, direction, base)
    each = [
        _tool_rehearsal(ready, given)
        if isinstance(ready, _ToolStepPlan)
        else _rehearsal(
            prepared,
            ready,
            direction_for(direction, ready.step.own_direction, [], inputs_data(given)),
            base,
        )
        for ready in steps
    ]
    return replace(each[0], flow=performed.name, steps=each)


def _tool_rehearsal(step: _ToolStepPlan, given: Mapping[str, values.Value]) -> m.Rehearsal:
    """A tool step as it would start: its tool and inputs (spec: tools, "Rehearsing a flow shows
    its tool steps"), an input reference resolved from ``given`` and a step-output reference shown
    as what it names (step-references design D7)."""
    resolved = {
        key: value
        for key, value in step.references.items()
        if isinstance(value, references.InputRef)
    }
    named = {
        key: m.StepReferenceData(step=value.step, output=value.output)
        for key, value in step.references.items()
        if isinstance(value, references.StepRef)
    }
    inputs = {**step.inputs, **{key: given[ref.input] for key, ref in resolved.items()}}
    return m.Rehearsal(
        tool=m.ToolData(name=step.tool, inputs=dict(tools.inputs_data(inputs))),
        references=named or None,
    )


def _rehearsal(
    prepared: _Prepared, ready: _Ready, direction: str, base: tuple[str, str] | None
) -> m.Rehearsal:
    what, runtime = ready.step.what, ready.runtime
    return m.Rehearsal(
        actor=what.actor,
        runner=what.runner,
        stage=m.StageData.from_data(prepared.admission.to_data()),
        effect_check=what.effect_check,
        effects=what.effects,
        config=list(what.config),
        character=_summary(what.character),
        direction=_summary(direction),
        workspace=m.RehearsedWorkspace(
            kind=what.workspace,
            base=base[0] if base is not None and what.workspace == "worktree" else None,
        ),
        runtime=m.ResolvedRuntime.from_data(runtime.to_data()) if runtime is not None else None,
        passthrough=_passthrough(ready.passthrough),
        approvers=_rehearsed_approvers(ready.step),
    )


def _passthrough(passing: Passthrough) -> m.RehearsedPassthrough:
    """The names the run would pass through, as Run.Started would record them, and never a value
    (env-passthrough design D4)."""
    return m.RehearsedPassthrough(
        names=list(passing.names),
        source=passing.source,
        set_by=passing.set_by,
        env=list(passing.env) if passing.env is not None else None,
        unset=list(passing.unset),
        runner=list(passing.runner),
        unmasked=list(passing.unmasked),
    )
