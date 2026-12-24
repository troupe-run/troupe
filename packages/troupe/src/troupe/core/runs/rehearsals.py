"""What a perform or resume would run, shown and never started: each step as its run
would start, a tool step with its inputs, an input reference resolved and a step-output
reference shown as what it names (spec: flows, "Rehearsing a flow"; step-references design D7).
Split from perform."""

import hashlib
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from troupe.core import sources, tools
from troupe.core.client import messages as m
from troupe.core.client import rehearsal_messages as rm
from troupe.core.config import references
from troupe.core.errors import TroupeError
from troupe.core.questions import record
from troupe.core.runs.briefs import direction_for
from troupe.core.runs.inputs import data as inputs_data
from troupe.core.runs.passthrough import Passthrough
from troupe.core.runs.plan import (
    Performed,
    StepPosition,
    _PersonStepPlan,
    _routed,
    _ToolStepPlan,
)
from troupe.core.runtimes import read_variable
from troupe.core.sources.observe import CheckFailed
from troupe.core.tools import ask, wait_for
from troupe_plugin_sdk import values

if TYPE_CHECKING:
    from troupe.core.runs.perform import Ready, _Prepared, _Ready
    from troupe.core.runs.plan import PerformanceStart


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
        if isinstance(first, _ToolStepPlan | _PersonStepPlan):
            raise TypeError("an actor's performance has an actor's step")
        return _rehearsal(prepared, first, direction, base)
    each = [
        _tool_rehearsal(prepared, ready, given)
        if isinstance(ready, _ToolStepPlan)
        else _person_rehearsal(
            ready,
            direction_for(direction, ready.own_direction, [], inputs_data(given)),
        )
        if isinstance(ready, _PersonStepPlan)
        else _rehearsal(
            prepared,
            ready,
            direction_for(
                direction,
                ready.step.own_direction,
                [],
                inputs_data(given),
                ready.step.exits,
            ),
            base,
        )
        for ready in steps
    ]
    placed = [
        replace(
            rehearsal,
            step_id=_position(ready).step,
            role=_position(ready).role,
            next=_position(ready).goes_on("done") if "done" in _position(ready).choosable else None,
            exits={
                name: m.Route.from_data(route)
                for name, route in _routed(_position(ready))["exits"].items()
            },
            visits=m.VisitLimitData.from_data(_routed(_position(ready))["visits"]),
        )
        for rehearsal, ready in zip(each, steps, strict=True)
    ]
    return replace(placed[0], flow=performed.name, start=placed[0].step_id, steps=placed)


def _position(ready: Ready) -> StepPosition:
    """Where a step is on its flow's path."""
    if isinstance(ready, _ToolStepPlan | _PersonStepPlan):
        return ready.position
    return ready.step.position


def _person_rehearsal(step: _PersonStepPlan, told: str) -> m.Rehearsal:
    """A person's step as a rehearsal shows it: its role and who holds it, and what it's told,
    with no actor, runner or stage (person-steps design D8)."""
    from troupe.core.questions import limits

    seconds = limits.seconds(step.timeout, never=True) if step.timeout is not None else None
    timeout = (
        rm.RehearsedLimit.from_data({"timeout": seconds, "timeoutSource": "step"})
        if seconds is not None
        else None
    )
    return m.Rehearsal(
        config=list(step.config),
        direction=_summary(told),
        role=step.role,
        holders=list(step.holders),
        timeout=timeout,
    )


def _tool_rehearsal(
    prepared: _Prepared, step: _ToolStepPlan, given: Mapping[str, values.Value]
) -> m.Rehearsal:
    """A tool step as it would start: its tool and inputs (spec: tools, "Rehearsing a flow shows
    its tool steps"), an input reference resolved from ``given`` and a step-output reference shown
    as what it names (step-references design D7), and what its start would resolve: an ask's role
    and limit, a wait-for's limit and source, never asking the source (rehearse-every-cue design
    D1-D3)."""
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
        to=_to(step) if step.tool == "ask" else None,
        timeout=_limit(step) if step.tool in ("ask", "wait-for") else None,
        source=_source(prepared, step, inputs) if step.tool == "wait-for" else None,
    )


def _to(step: _ToolStepPlan) -> rm.RehearsedTo:
    """The role an ask's question would go to, as its start resolves it (questions design D7)."""
    role, source = record.resolve_role(ask.question_of(step.inputs).get("to"), step.theatre_to)
    return rm.RehearsedTo.from_data({"role": role, "source": source})


def _limit(step: _ToolStepPlan) -> rm.RehearsedLimit | None:
    """The step's time limit through its layers, as its start resolves it, with no deadline."""
    settings = step.limits.resolve()
    if settings is None:
        return None
    return rm.RehearsedLimit.from_data(
        {
            "timeout": settings.timeout,
            "timeoutSource": settings.timeout_source,
        }
    )


def _source(
    prepared: _Prepared, step: _ToolStepPlan, inputs: Mapping[str, tools.Recorded]
) -> rm.RehearsedSource:
    """What a wait-for's start would ask, as its checker resolves it (wait-for design D2), and the
    notice it would fail or pause with when that can't be used (rehearse-every-cue design D2):
    its source's settings, then its credential, then its subject, in the checker's order. An
    input an earlier step's output fills is resolved only when the step starts, so what depends
    on it isn't shown."""
    name = inputs.get("source")
    if not isinstance(name, values.TextValue):
        return rm.RehearsedSource()  # an earlier step's output names it
    data: dict[str, Any] = {"name": name.value}
    env = prepared.session.env
    try:
        found = sources.resolve(name.value, step.sources, env)
        data["endpoint"] = found.endpoint.to_data()
        credential = _credential(found, env)
        if credential:
            data["credential"] = credential
        if credential.get("set"):
            # The variable is set, so its value is read and gh is never asked (design D3).
            sources.credential(found, env)
        repo = inputs.get("repo")
        if isinstance(repo, values.TextValue):
            data["repository"] = {"value": repo.value, "source": "step"}
        elif "repo" not in step.references:
            remote = sources.default_remote(prepared.store.vcs.remote_url)
            data["repository"] = {"value": remote, "source": "remote"}
    except TroupeError as error:
        notice = _would(inputs, CheckFailed.of(error))
        if notice is not None:
            data["notice"] = notice
    return rm.RehearsedSource.from_data(data)


def _credential(found: sources.Resolved, env: Mapping[str, str]) -> dict[str, Any]:
    """Where the source's credential would come from: its variable, by name unless the
    environment named it, and whether it's set, and its login tool. Never a value."""
    shown: dict[str, Any] = {}
    variable = found.credential_env
    if variable is not None:
        if variable.source == "env":
            named_by = sources.env_name(found.name, "credential_env")
            shown["env"] = {"namedBy": named_by, "source": "env"}
        else:
            shown["env"] = variable.to_data()
        shown["set"] = bool(read_variable(env, variable.value))
    if found.credential_login is not None:
        shown["login"] = found.credential_login.to_data()
    return shown


def _would(inputs: Mapping[str, tools.Recorded], failed: CheckFailed) -> dict[str, Any] | None:
    """The notice the step's start would carry for ``failed``, as a real start makes it: a
    failure when the subject isn't there, else a pause unchecked. None when an input it names
    comes from an earlier step's output, which only the step's start resolves."""
    try:
        question = wait_for.asked(inputs)
    except KeyError, TypeError:
        return None
    if failed.kind == "subject":
        return {"would": "fail", "notice": wait_for.no_such_pr(question, failed).to_data()}
    return {"would": "pause", "notice": wait_for.not_checked(question, failed).to_data()}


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


def rehearse_start(prepared: _Prepared, first: Ready, begun: PerformanceStart) -> None:
    """Refuse, recording nothing, what the store would refuse of the performance's start and its
    first run's, as the decider gives them (#591; flow-steps-map design D12). The batch is built
    as perform would build it, in the theatre (a rehearsal plans no worktree) and with artifact
    references worked out, not stored: what the store refuses doesn't depend on either."""
    from uuid import uuid4

    from troupe.core import artifacts
    from troupe.core.runs.recording import actor_run_started, performance_began
    from troupe.core.runs.starting import Start, check_start
    from troupe.core.runs.tool_runs import tool_starting

    store = prepared.store
    person = store.command(
        via="cli", actor=prepared.person, stage=prepared.admission, performance=begun.performance_id
    )
    direction_ref = artifacts.reference(begun.direction.encode("utf-8"))
    begun.direction_ref = direction_ref
    run_id = str(uuid4())
    if isinstance(first, _ToolStepPlan):
        check_start(store, person, tool_starting(first, run_id, begun))
        return
    if isinstance(first, _PersonStepPlan):
        from troupe.core.runs.person_steps import rehearsed_start

        check_start(store, person, rehearsed_start(store, first, run_id, begun, direction_ref))
        return
    what = first.step.what
    run = actor_run_started(
        run_id=run_id,
        what=what,
        admission=prepared.admission.to_data(),
        direction_ref=direction_ref,
        workspace={"kind": "theatre"},
        context_full=first.context_full,
        passthrough=first.passthrough,
        limits=first.limits,
        step=first.step,
        came_from=None,
        runtime=first.runtime,
    )
    began = performance_began(begun, what.config, direction_ref)
    check_start(store, person, Start(run, tuple(what.config), began))
