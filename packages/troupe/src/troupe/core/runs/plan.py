"""What a performance runs: its steps, each an actor as config defines it, with the approvers its
gate tries and what it's told (spec: performances, flows; actor-sequences design D2).

A perform resolves its name to a plan before anything is recorded: an actor is a plan of one step,
and a flow a plan of its steps. Every check that can refuse runs over every step, so one refusal
refuses the whole performance. The driver in troupe.core.runs.perform then runs the steps from a
given index, which is how approve carries a waiting flow on.
"""

import dataclasses
import zoneinfo
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from troupe.core import defaults, gates, interim
from troupe.core.client import messages as m
from troupe.core.config import references
from troupe.core.config.merge import Merged
from troupe.core.config.references import Reference, reference
from troupe.core.config.tool_steps import step_label
from troupe.core.config_paths import shown
from troupe.core.env_names import Listing
from troupe.core.errors import TroupeError
from troupe.core.policy import PolicyCompaction, env_name
from troupe.core.questions.limits import Layer, Layers
from troupe.core.roles import Role, declared
from troupe.core.runners import limit_layers
from troupe.core.runs import inputs
from troupe.core.runs.backends import Backends as Backends
from troupe.core.runs.backends import lease_dir as lease_dir
from troupe.core.workspaces import (
    Kind,
)
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk import values
from troupe_plugin_sdk.outputs import Output, read_outputs

if TYPE_CHECKING:  # the registry is loaded where a tool step is planned
    from troupe.core.tools import Recorded

ApproversSource = gates.ApproversSource


@dataclass(frozen=True)
class StepApprovers:
    """A step's approvers, in order, and where they came from: its actor, or troupe's default
    (spec: gates). A flow's step sets none of its own (flow-steps-map)."""

    value: tuple[str, ...]
    source: ApproversSource

    def to_data(self) -> dict[str, object]:
        return {"value": list(self.value), "source": self.source}


def step_approvers(actor: tuple[str, ...] | None) -> StepApprovers:
    """The approvers a step's gate tries: its actor's, else the default."""
    resolved = gates.resolve(actor)
    return StepApprovers(resolved.value, resolved.source)


@dataclass(frozen=True)
class Performed:
    """What a performance performs: an actor or a flow, by its name then."""

    kind: Literal["actor", "flow"]
    name: str

    def to_data(self) -> dict[str, str]:
        return {"kind": self.kind, "name": self.name}


@dataclass(frozen=True)
class StepPosition:
    """Where a run is in its performance: its place on the path from start, counting from 1, of
    how many, which step is its landing (the path's last actor step, whose gate lands the work,
    pause-and-resume D13), and its step's id and the id its done exit goes on to (flow-steps-map
    design D9). A step runs once in this slice, so its place is its run's seq."""

    index: int
    total: int
    landing: int | None = None
    """The landing step's index; None means the last step, as in a flow of actors alone."""
    step: str = ""
    """The step's id: its key in the flow's steps, or for an actor's performance the actor's."""
    next: str | None = None
    """The id of the step its done exit goes on to; None when it lands."""

    @property
    def first(self) -> bool:
        return self.index == 1

    @property
    def last(self) -> bool:
        """The performance's last step: nothing runs after it."""
        return self.index == self.total

    @property
    def lands(self) -> bool:
        """The landing step: its gate lands the flow's work, at once when it's the last step,
        else when the flow's last step ends."""
        return self.index == (self.landing if self.landing is not None else self.total)


@dataclass
class PerformanceStart:
    """What the first step's run records with its start, in the same batch: the performance's
    own start (performances design D2)."""

    performance_id: str
    performed: Performed
    steps: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Each step as Performance.Started records it, by id: its performer or tool, its ``next``,
    where its exits go, and its approvers with their source when it works in a worktree."""
    direction: str = ""
    """The performance's own direction, as given: a step's adds its own and the steps' before."""
    direction_ref: str | None = None
    """The direction's artifact reference, once stored; Performance.Started records it."""
    inputs: dict[str, values.Value] = field(default_factory=dict)
    """The performance's inputs, typed (step-references D5); Performance.Started records them."""
    timeout: float | None = None
    """perform's ``--timeout`` in seconds, None when it wasn't given: Performance.Started records
    it (run-limits design D4)."""
    start: str = ""
    """The first step's id (flow-steps-map design D5)."""

    def inputs_data(self) -> dict[str, dict[str, object]]:
        """The inputs as Performance.Started records them: each value's typed form."""
        return {name: value.to_data() for name, value in self.inputs.items()}


@dataclass(frozen=True)
class Asking:
    """What an agent's ``ask`` mid-step reads from config as at the performance's start: the
    actor's ``questions.to``, the theatre's, and the actor's and the theatre's time-limit settings
    (mid-step-ask design D6)."""

    to: str | None = None
    theatre_to: str | None = None
    limits: Layers = field(default_factory=Layers)
    waiting: Layers = field(default_factory=Layers)
    """A wait-for's limit layers: the actor's ``waitFor`` and the theatre's (wait-for design
    D9)."""
    roles: tuple[Role, ...] = field(default_factory=lambda: tuple(declared({}).values()))
    """The roles config declares, which run start's ``ask`` offers the agent with their
    descriptions (questions-to-roles design D3). With no config: ``director`` alone."""

    @staticmethod
    def of(config: Mapping[str, Any], actor: Mapping[str, Any]) -> Asking:
        own = actor.get("questions")
        to = own.get("to") if isinstance(own, Mapping) else None
        return Asking(
            to if isinstance(to, str) else None,
            _theatre_to(config),
            Layers(actor=Layer.of(own), theatre=Layer.of(_theatre_group(config, "questions"))),
            Layers(
                actor=Layer.of(actor.get("waitFor")),
                theatre=Layer.of(_theatre_group(config, "waitFor")),
            ),
            tuple(declared(config).values()),
        )


@dataclass(frozen=True)
class _What:
    """What a perform runs, as config defines the actor (config-model design D14)."""

    actor: str
    runner: str
    options: dict[str, object]
    effect_check: m.EffectCheck
    character: str | None
    config: tuple[str, ...]
    workspace: Kind
    effects: p.EffectsDeclaration = p.READ_ONLY_DECLARATION
    runtime: str | None = None
    model: str | None = None
    on_context_full: str | None = None
    """The actor's own onContextFull; None when it doesn't set one."""
    approvers: tuple[str, ...] | None = None
    """The actor's own approvers; None when it doesn't set any."""
    outputs: Mapping[str, Output] = field(default_factory=dict)
    """The actor's declared outputs, which its agent sets with Output (spec: step-tools)."""
    tools: tuple[str, ...] = ()
    """The pausing tools its runs are offered mid-step: the actor's ``tools``, or its flow step's
    when the step lists them (runner-resume design D3). Empty: none."""
    asking: Asking = field(default_factory=Asking)
    """What an ``ask`` its agent calls mid-step reads from config (mid-step-ask design D6)."""
    env: Listing | None = None
    """The actor's own pass-through list; None when it doesn't set one (env-passthrough D2)."""
    theatre_env: Listing | None = None
    """The theatre's pass-through list; None when it doesn't set one."""
    sources: Mapping[str, Any] = field(default_factory=dict, compare=False)
    """The theatre's ``sources`` as at the performance's start, which a wait-for called mid-step
    resolves its source from (wait-for design D2, D3)."""
    run_limits: limit_layers.Layers = field(default_factory=limit_layers.Layers)
    """Its runs' config layers of run limits, nearest first, as config was at the performance's
    start: its flow step's, when it's a flow's step, its own and the theatre's (run-limits design
    D3). Perform resolves them with the environment and its flag."""

    def resolved_approvers(self) -> gates.Approvers | None:
        """The approvers its runs' gate tries: None for a run in the theatre, which has none."""
        if self.workspace != "worktree":
            return None
        return gates.resolve(self.approvers)


@dataclass(frozen=True)
class ContextFull:
    """A run's onContextFull as perform resolved it, and where it came from (compaction-opt-in
    design D2, D3)."""

    value: p.OnContextFull
    source: Literal["default", "actor", "policy"]

    def to_data(self) -> dict[str, str]:
        return {"value": self.value, "source": self.source}


def resolve_context_full(actor: str, own: str | None, policy: PolicyCompaction) -> ContextFull:
    """The run's onContextFull from the actor's own value and the compaction policy: under actors,
    the actor's value, fail when it has none; under all, compact unless the actor says fail; under
    none, fail, and an actor that asks for compact is refused with policy.compaction-forbidden."""
    if own == "compact" and policy.value == "none":
        variable = env_name(policy.setting)
        raise TroupeError(
            "policy.compaction-forbidden",
            problem=f"The actor {actor} asks to compact when its context fills "
            f"(onContextFull: compact), and policy forbids compaction ({variable}=none).",
            fix=f"Set the actor's onContextFull to fail (troupe config set "
            f"{shown(('actors', actor, 'onContextFull'))}=fail), or change {variable}.",
            details={"actor": actor, "variable": variable},
        )
    if own == "compact":
        return ContextFull("compact", "actor")
    if own == "fail":
        return ContextFull("fail", "actor")
    if policy.value == "all":
        return ContextFull("compact", "policy")
    if policy.value == "none":
        return ContextFull("fail", "policy")
    return ContextFull("fail", "default")


def _from_config(
    merged: Merged,
    name: str,
    *,
    performed: bool = False,
    step: tuple[str, str, object] | None = None,
) -> _What:
    """The actor ``name`` as config defines it. Refused when config has no such actor; for the
    name perform was given (``performed``), the refusal names flows too, since it could have
    named one (#553, GitHub's review of 3d111b60). ``step`` is its flow's name, the step's id
    and the step, when it's a flow's step: its run limits are a layer of its runs'."""
    actors = merged.config.get("actors", {})
    actor = actors.get(name) if isinstance(actors, dict) else None
    if not isinstance(actor, dict):
        raise _unknown(merged, name, sorted(actors) if isinstance(actors, dict) else [], performed)
    paths = list(dict.fromkeys(actor["expect"]))
    check: m.EffectCheck = m.FilesEffectCheck(paths=paths) if paths else m.NoEffectCheck()
    character = actor.get("character")
    workspace = actor.get("workspace", defaults.WORKSPACE)
    declared = actor.get("effects") or {}
    effects = p.EffectsDeclaration(
        write=list(declared.get("write") or []),
        delete=list(declared.get("delete") or []),
        move=list(declared.get("move") or []),
    )
    return _What(
        actor=name,
        runner=str(actor["runner"]),
        options=dict(actor.get("options", {})),
        effect_check=check,
        character=character if isinstance(character, str) else None,
        config=merged.heads,
        workspace="theatre" if workspace == "theatre" else "worktree",
        effects=effects,
        runtime=actor.get("runtime"),
        model=actor.get("model"),
        on_context_full=actor.get("onContextFull"),
        approvers=tuple(actor["approvers"]) if "approvers" in actor else None,
        # Checked when config was set or read, so reading them again can't be refused.
        outputs=read_outputs(actor.get("outputs") or {}, field=shown(("actors", name, "outputs"))),
        tools=tuple(actor.get("tools") or ()),
        asking=Asking.of(merged.config, actor),
        env=Listing.of(actor["env"]) if "env" in actor else None,
        theatre_env=_theatre_env(merged.config),
        sources={"sources": merged.config.get("sources", {})},
        run_limits=limit_layers.config_layers(
            actor=name,
            actor_node=actor,
            theatre_node=merged.config.get("theatre"),
            step=step,
        ),
    )


@dataclass(frozen=True)
class _StepPlan:
    """One step of a performance: its actor as config defines it, where it is in the
    performance, the approvers its gate tries, and what it's told (actor-sequences design D2)."""

    what: _What
    position: StepPosition
    own_direction: str | None = None
    """The step's own direction in its flow; None when it sets none."""

    @property
    def step_id(self) -> str:
        """The step's id (spec: step-references)."""
        return self.position.step

    @property
    def approvers(self) -> StepApprovers | None:
        """The approvers its gate tries, its actor's or the default: None for a run in the
        theatre, which has none."""
        if self.what.workspace != "worktree":
            return None
        return step_approvers(self.what.approvers)

    def recorded(self) -> dict[str, Any]:
        """The step as Performance.Started records it, by its id (flow-steps-map design D5)."""
        data: dict[str, Any] = {"performer": self.what.actor, **_routed(self.position)}
        if self.approvers is not None:
            data["approvers"] = self.approvers.to_data()
        return data


@dataclass(frozen=True)
class _ToolStepPlan:
    """A tool step: its tool, its inputs as typed values, and where it is in the performance
    (pause-and-resume D4, D7). It has no actor, runner, workspace or gate. An input its flow
    fills by reference is in ``references``, resolved only when the step starts
    (step-references D6)."""

    tool: str
    inputs: dict[str, Recorded]
    position: StepPosition
    config: tuple[str, ...]
    """The config version the performance runs with: its run records it."""
    references: dict[str, Reference] = field(default_factory=dict)
    """Each input filled by a reference, by the input's name."""
    theatre_to: str | None = None
    """The theatre's ``questions.to`` in that config, which an ask takes when its step names no
    role (questions design D7)."""
    limits: Layers = field(default_factory=Layers)
    """The step's own ``timeout`` and ``onTimeout``, and the theatre's in that config, which an
    ask resolves when it starts (question-timeouts design D4)."""
    sources: Mapping[str, Any] = field(default_factory=dict, compare=False)
    """The theatre's ``sources`` in that config, which a wait-for's source is resolved from
    (wait-for design D2)."""

    @property
    def step_id(self) -> str:
        """The step's id (spec: step-references)."""
        return self.position.step

    def recorded(self) -> dict[str, Any]:
        """The step as Performance.Started records it, by its id (flow-steps-map design D5)."""
        return {"tool": self.tool, **_routed(self.position)}


def _routed(position: StepPosition) -> dict[str, Any]:
    """A step's ``next`` and ``exits`` as Performance.Started records them: done goes on to its
    next step or lands, and failed and timeout end the performance failed (flow-steps-map design
    D3, D5)."""
    done: dict[str, Any] = {"step": position.next} if position.next else {"lands": True}
    ends = {"ends": "failed"}
    exits = {"done": done, "failed": ends, "timeout": ends}
    return {"next": position.next, "exits": exits} if position.next else {"exits": exits}


Step = _StepPlan | _ToolStepPlan
"""One step of a performance: an actor's or a tool's."""


def _approvers_data(step: _StepPlan) -> dict[str, object] | None:
    resolved = step.approvers
    return resolved.to_data() if resolved is not None else None


def _rehearsed_approvers(step: _StepPlan) -> m.ApproversData | None:
    data = _approvers_data(step)
    return m.ApproversData.from_data(data) if data is not None else None


def _unknown(merged: Merged, name: str, known: list[str], performed: bool) -> TroupeError:
    """config.unknown-actor for ``name``: for a name perform was given, it lists config's flows
    as well as its actors, and follows a renamed flow as it does a renamed actor."""
    flows = merged.config.get("flows", {})
    flow_names = sorted(flows) if performed and isinstance(flows, dict) else []
    kinds = ("actors", "flows") if performed else ("actors",)
    names = merged.names
    renamed = next(
        (now for kind in kinds if names is not None and (now := names.renamed_to(kind, name))),
        None,
    )
    details: dict[str, object] = {"actor": name, "known": known}
    what = "actor or flow" if performed else "actor"
    listed = ", ".join(known) or "none yet"
    if performed:
        problem = (
            f"Config has no {what} named {name!r} (actors: {listed}; flows: "
            f"{', '.join(flow_names) or 'none yet'})."
        )
    else:
        problem = f"Config has no actor named {name!r} (it has: {listed})."
    if renamed is not None:
        details["renamedTo"] = renamed
        fix = f"{name} was renamed {renamed}: troupe perform {renamed}."
    else:
        fix = (
            f"Perform one of the {'actors or flows' if performed else 'actors'} config has, or "
            f"define {name} with troupe config set {shown(('actors', name, 'runner'))}=... "
            f"{shown(('actors', name, 'expect'))}=..."
        )
    return TroupeError("config.unknown-actor", problem=problem, fix=fix, details=details)


def _refuse_cannot_pause(what: _What, step: str | None = None, flow: str = "") -> None:
    """Refuse an actor offered pausing tools whose runner can't pause a run and carry it on, with
    actor.cannot-pause: at planning, which perform and perform --rehearse share, so nothing is
    recorded (spec: actors, "An actor offered tools runs on a runner that can resume"; runner-resume
    design D1, D3). A runner troupe doesn't know is refused elsewhere, as runner.unknown."""
    entry = interim.RUNNERS.get(what.runner)
    if not what.tools or entry is None or entry.resumes:
        return
    listed = ", ".join(what.tools)
    can = ", ".join(sorted(name for name, runner in interim.RUNNERS.items() if runner.resumes))
    where = f"step {step}'s actor {what.actor!r}" if step is not None else f"{what.actor!r}"
    take_off = (
        f"set {shown(('flows', flow, 'steps', step, 'tools'))} to []"
        if step is not None
        else f"unset {shown(('actors', what.actor, 'tools'))}"
    )
    details: dict[str, object] = {
        "actor": what.actor,
        "runner": what.runner,
        "tools": list(what.tools),
    }
    if step is not None:
        details["step"] = step
    raise TroupeError(
        "actor.cannot-pause",
        problem=f"{where} is offered {listed} mid-step, but its runner, {what.runner}, can't pause "
        "a run and carry it on.",
        fix=f"Run it on a runner that can ({can}), or {take_off}.",
        details=details,
    )


def plan_steps(
    merged: Merged,
    name: str,
    now: datetime,
    zone: Callable[[], zoneinfo.ZoneInfo],
    *,
    after: int = 0,
) -> tuple[Performed, list[Step]]:
    """What performing ``name`` runs: a flow's steps, on the path from its start, when config has a
    flow of that name; otherwise the actor ``name``, as one step named for it (spec: flows,
    "Performing a flow runs its steps in order"; flow-steps-map design D6, D9). Actors, roles and
    flows share one set of names, so it's never both: a name config holds twice, or a reserved
    one, is refused before either is picked. A tool step's inputs are typed at ``now``, in the
    machine's ``zone`` when the tool reads one (asked only then, wait-until design D8). Carrying a
    flow on plans only the steps after the ``after``th on the path, its run's seq: the ones before
    it have run, and their inputs are recorded, so they're never typed again."""
    from troupe.core.config import flow_graph

    if not after:
        # Config recorded before the shared and reserved names can break them: perform mustn't
        # pick a flow over an actor of the same name, or run a reserved one (shared-names D3).
        from troupe.core.config.names import check_performed

        check_performed(merged.config, name)
    flows = merged.config.get("flows", {})
    flow = flows.get(name) if isinstance(flows, dict) else None
    if not isinstance(flow, dict):
        what = _from_config(merged, name, performed=True)
        _refuse_cannot_pause(what)
        return Performed("actor", name), [_StepPlan(what, StepPosition(1, 1, step=name))]
    steps: dict[str, Any] = flow["steps"]
    order = flow_graph.path(flow)
    actors = [index for index, sid in enumerate(order, start=1) if "performer" in steps[sid]]
    landing = actors[-1] if actors else None
    planned: list[Step] = []
    for index, sid in enumerate(order, start=1):
        if index <= after:
            continue
        step = steps[sid]
        position = StepPosition(index, len(order), landing, sid, flow_graph.next_of(step))
        if "tool" in step:
            from troupe.core import tools

            name_ = str(step["tool"])
            given: dict[str, Any] = dict(step.get("with") or {})
            refs = {key: ref for key, value in given.items() if (ref := reference(value))}
            written = {key: value for key, value in given.items() if key not in refs}
            planned.append(
                _ToolStepPlan(
                    name_,
                    tools.inputs(name_, written, now, zone),
                    position,
                    merged.heads,
                    refs,
                    theatre_to=_theatre_to(merged.config),
                    limits=_step_limits(name_, step, merged.config),
                    sources={"sources": merged.config.get("sources", {})},
                )
            )
            continue
        what = _from_config(merged, str(step["performer"]), step=(name, sid, step))
        if "tools" in step:
            # A step's own list replaces its actor's, so [] offers nothing (#640 Q4).
            what = dataclasses.replace(what, tools=tuple(step["tools"]))
        _refuse_cannot_pause(what, sid, name)
        planned.append(_StepPlan(what, position, step.get("direction")))
    return Performed("flow", name), planned


def _step_limits(tool: str, step: Mapping[str, Any], config: Mapping[str, Any]) -> Layers:
    """A tool step's time-limit layers: its step's, and the theatre's ``questions`` for an ask or
    its ``waitFor`` for a wait-for, as a question's settings don't limit a wait for a pull
    request (wait-for design D9)."""
    group = "waitFor" if tool == "wait-for" else "questions"
    return Layers(Layer.of(step), Layer.of(_theatre_group(config, group)))


def declared_inputs(merged: Merged, name: str) -> dict[str, values.Declaration] | None:
    """The inputs the flow ``name`` declares, by name; None when ``name`` isn't a flow, which
    takes none (spec: step-references)."""
    flows = merged.config.get("flows", {})
    flow = flows.get(name) if isinstance(flows, dict) else None
    if not isinstance(flow, dict):
        return None
    return references.declared_inputs(flow)


def performance_inputs(
    merged: Merged,
    name: str,
    given: Mapping[str, object] | None,
    recording: Callable[[], values.Recording],
) -> dict[str, values.Value]:
    """What a perform of ``name`` was given, typed, or ``performance.input-refused`` (design
    D4): none for an actor, which takes none. ``recording`` is asked for only when the flow
    declares inputs, so a machine whose zone can't be told still performs everything else."""
    declared = declared_inputs(merged, name)
    if declared is None:
        inputs.refuse_for_actor(name, given)
        return {}
    if not declared:
        return inputs.parse(name, declared, given, _utc())
    return inputs.parse(name, declared, given, recording())


def refuse_inputs_out_of_bounds(
    name: str,
    planned: list[Step],
    given: Mapping[str, values.Value],
    recording: Callable[[], values.Recording],
) -> None:
    """Refuse a perform whose input, named by a tool step's reference, is a value that tool input
    refuses, as by its bounds, before anything is recorded (step-references D6)."""
    for step in planned:
        if not isinstance(step, _ToolStepPlan):
            continue
        named = {k: r for k, r in step.references.items() if isinstance(r, references.InputRef)}
        if not named:
            continue
        _, refusal = references.resolve(step.tool, named, given, {}, recording)
        if refusal is None:
            continue
        ref = named[refusal.input]
        raise inputs.refused(
            name,
            ref.input,
            f"fills {step_label(step.position.step, step.tool)}'s with.{refusal.input}, and the "
            f"value given {refusal.problem}: it takes {refusal.valid}",
            refusal.valid,
            f"Give --input {ref.input}=<value>, where the value is {refusal.valid}.",
            step=step.position.step,
        )


def _utc() -> values.Recording:
    import zoneinfo

    from troupe.core.client.session import utc_now

    return values.Recording(utc_now(), zoneinfo.ZoneInfo("UTC"))


def _theatre_env(config: Mapping[str, Any]) -> Listing | None:
    """The theatre's ``env`` in ``config``, which config has checked; None when it sets none."""
    theatre = config.get("theatre")
    env = theatre.get("env") if isinstance(theatre, Mapping) else None
    return Listing.of(env) if isinstance(env, list) else None


def _theatre_group(config: Mapping[str, Any], group: str) -> object:
    """The theatre's ``group`` (``questions`` or ``waitFor``) in ``config``, if it has one."""
    theatre = config.get("theatre")
    return theatre.get(group) if isinstance(theatre, Mapping) else None


def _theatre_to(config: Mapping[str, Any]) -> str | None:
    """The theatre's ``questions.to`` in ``config``, which config has checked is a role."""
    theatre = config.get("theatre")
    questions = theatre.get("questions") if isinstance(theatre, Mapping) else None
    to = questions.get("to") if isinstance(questions, Mapping) else None
    return to if isinstance(to, str) else None
