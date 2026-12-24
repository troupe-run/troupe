"""What a performance runs: its steps, each an actor as config defines it, and what it's told
(spec: performances, flows; actor-sequences design D2).

A perform resolves its name to a plan before anything is recorded: an actor is a plan of one step,
and a flow a plan of its steps. Every check that can refuse runs over every step, so one refusal
refuses the whole performance. The driver in troupe.core.runs.perform then runs the steps from a
given index, which is how resume carries a waiting flow on.
"""

import dataclasses
import zoneinfo
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from troupe.core import defaults, interim
from troupe.core.client import messages as m
from troupe.core.config import references
from troupe.core.config.merge import Merged
from troupe.core.config.names import LAND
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
from troupe.core.runs.routes import DONE, FAILED, TIMEOUT, Reach, Route, Routes
from troupe.core.runs.visit_limits import VisitLimit, VisitStop, visit_limit
from troupe.core.settings import SettingCount
from troupe.core.workspaces import (
    Kind,
)
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk import values
from troupe_plugin_sdk.outputs import Output, read_outputs

if TYPE_CHECKING:  # the registry is loaded where a tool step is planned
    from troupe.core.tools import Recorded


@dataclass(frozen=True)
class Performed:
    """What a performance performs: an actor or a flow, by its name then."""

    kind: Literal["actor", "flow"]
    name: str

    def to_data(self) -> dict[str, str]:
        return {"kind": self.kind, "name": self.name}


@dataclass(frozen=True)
class StepPosition:
    """Where a run is in its performance: its run's seq, counting from 1, the count of its flow's
    steps, its step's id, and where each of its step's exits goes (step-exits design D2). The seq
    counts every run of the performance in the order they ran, a step's again round a loop
    included (step-loops design D6), given when the drive reaches the step: a plan's steps carry 0
    until then."""

    index: int
    """The run's seq: 1 for the performance's first run, else one after the run before it."""
    total: int
    """How many steps the flow has: more than one makes it a flow, as perform's lines show."""
    step: str = ""
    """The step's id: its key in the flow's steps, or for an actor's performance the actor's."""
    routes: Routes | None = None
    """Where every step's exits go; None for an actor performed alone, whose done lands."""
    visit: int = 1
    """The run's visit of its step, from 1: more than 1 when a loop brought the work back to it
    (step-loops design D6), given when the drive reaches it."""
    had: Mapping[str, int] = field(default_factory=dict)
    """The runs each step has had in the performance, this one included: a route to a step that
    has had its limit's visits doesn't run it (step-loops design D2, D3)."""

    @property
    def first(self) -> bool:
        return self.index == 1

    def all_routes(self) -> Routes:
        """Where every step's exits go, once each step has had the runs ``had``."""
        if self.routes is not None:
            return self.routes.having(self.had)
        return Routes(
            self.step,
            {self.step: {DONE: LAND, FAILED: None, TIMEOUT: None}},
            frozenset({self.step}),
            limits={self.step: VisitLimit(defaults.STEP_VISITS, "default")},
            had=self.had,
        )

    def route(self, exit_: str) -> Route:
        """Where the step's ``exit_`` goes: unrouted when that's a step past its visit limit."""
        return self.all_routes().route(self.step, exit_)

    def stop(self, exit_: str) -> VisitStop | None:
        """The visit limit the step's ``exit_`` meets, if any (step-loops design D2)."""
        return self.all_routes().stop(self.step, exit_)

    def taken(self, exit_: str) -> str:
        """The exit the step's run takes, having chosen ``exit_``: ``failed`` at a visit limit."""
        return self.all_routes().taken(self.step, exit_)

    def goes_on(self, exit_: str) -> str | None:
        """The step ``exit_`` goes on to; None when it ends the performance."""
        return self.all_routes().goes_on(self.step, exit_)

    def reach(self, exit_: str) -> Reach:
        """Where the step's run takes its work leaving by ``exit_`` (D8)."""
        return self.all_routes().reach(self.step, exit_)

    def ends(self, exit_: str) -> bool:
        """Whether leaving by ``exit_`` ends the performance: nothing runs after it."""
        return self.goes_on(exit_) is None

    def lands(self, exit_: str) -> bool:
        """Whether leaving the step by ``exit_`` lands the flow's work: at once when the exit lands,
        else when the flow lands (D8: ``lands`` or ``keeps``)."""
        return self.reach(exit_) in ("lands", "keeps")

    @property
    def choosable(self) -> list[str]:
        """The exits its run can choose: two or more, and its agent chooses with Finish (D3)."""
        return self.all_routes().choosable(self.step)

    @property
    def role(self) -> str | None:
        """The role its step's performer names; None for an actor or a tool (agent-roles D8)."""
        return self.all_routes().role(self.step)

    def at(self, seq: int, visit: int = 1, had: Mapping[str, int] | None = None) -> StepPosition:
        """The same step, reached as the performance's ``seq``th run and its ``visit``th, with
        the runs each step ``had`` (this one included; by default, this one alone)."""
        return dataclasses.replace(
            self, index=seq, visit=visit, had=dict(had) if had is not None else {self.step: visit}
        )


@dataclass
class PerformanceStart:
    """What the first step's run records with its start, in the same batch: the performance's
    own start (performances design D2)."""

    performance_id: str
    performed: Performed
    steps: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Each step as Performance.Started records it, by id: its performer or tool, and where its
    exits go."""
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
    performance, and what it's told (actor-sequences design D2)."""

    what: _What
    position: StepPosition
    own_direction: str | None = None
    """The step's own direction in its flow; None when it sets none."""

    @property
    def step_id(self) -> str:
        """The step's id (spec: step-references)."""
        return self.position.step

    @property
    def exits(self) -> tuple[str, ...]:
        """The exits its agent chooses among with Finish: its choosable exits when it has two or
        more, else none, as its single exit is taken without a choice (step-exits design D3)."""
        choosable = self.position.all_routes().choosable(self.step_id)
        return tuple(choosable) if len(choosable) > 1 else ()

    def recorded(self) -> dict[str, Any]:
        """The step as Performance.Started records it, by its id (flow-steps-map design D5): a
        role's step its role and the agent that held it (agent-roles design D1)."""
        role = self.position.role
        held = {"role": role, "actor": self.what.actor} if role is not None else {}
        return {"performer": role or self.what.actor, **held, **_routed(self.position)}


@dataclass(frozen=True)
class _ToolStepPlan:
    """A tool step: its tool, its inputs as typed values, and where it is in the performance
    (pause-and-resume D4, D7). It has no actor, runner or workspace. An input its flow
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


@dataclass(frozen=True)
class _PersonStepPlan:
    """A person's step: the role whose holders do it, where it is in the performance, what it's
    told, and how long it waits (person-steps design D8). It has no actor, runner or limits: the
    person works on its branch and finishes it with troupe done."""

    role: str
    position: StepPosition
    config: tuple[str, ...]
    """The config version the performance runs with: its run records it."""
    own_direction: str | None = None
    """The step's own direction in its flow; None when it sets none."""
    timeout: str | None = None
    """The step's ``timeout``, as config wrote it: how long it waits for troupe done before troupe
    resume takes its timeout exit (design D4). None: it waits however long it takes."""
    holders: tuple[str, ...] = ()
    """The handles of the people who held its role when the performance started; none with no
    people configured, when anyone may do it."""

    @property
    def step_id(self) -> str:
        """The step's id (spec: step-references)."""
        return self.position.step

    @property
    def exits(self) -> tuple[str, ...]:
        """The exits the person chooses among with troupe done --exit: its choosable exits when it
        has two or more, else none, as its single exit is taken without a choice."""
        choosable = self.position.all_routes().choosable(self.step_id)
        return tuple(choosable) if len(choosable) > 1 else ()

    def recorded(self) -> dict[str, Any]:
        """The step as Performance.Started records it: its role and no actor, which is how a
        reader tells a person's step (design D8)."""
        return {"performer": self.role, "role": self.role, **_routed(self.position)}


def _routed(position: StepPosition) -> dict[str, Any]:
    """A step's ``exits`` as Performance.Started records them: where each goes (step-exits design
    D11), and its visit limit with what set it (step-loops design D7). ``next`` is no longer
    written: it's an older troupe's record."""
    routes = position.all_routes()
    return {
        "exits": routes.recorded(position.step),
        "visits": routes.limits[position.step].to_data(),
    }


Step = _StepPlan | _ToolStepPlan | _PersonStepPlan
"""One step of a performance: an actor's, a tool's or a person's."""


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


@dataclass(frozen=True)
class Plan:
    """What a performance runs, by step (step-exits design D2): its first step's id, the steps
    planned, by id, and where each exit goes. The drive starts at ``start`` and follows each run's
    exit; a carried-on flow's plan holds only the steps reached from the one it carries on at."""

    start: str
    steps: dict[str, Step]
    routes: Routes

    def first(self) -> Step:
        """The step the plan starts at, as the performance's first run."""
        return placed(self.steps[self.start], 1)


def placed(step: Step, seq: int, visit: int = 1, had: Mapping[str, int] | None = None) -> Step:
    """``step`` reached as the performance's ``seq``th run, and its ``visit``th, with the runs
    each step ``had``."""
    return dataclasses.replace(step, position=step.position.at(seq, visit, had))


def plan_steps(
    merged: Merged,
    name: str,
    now: datetime,
    zone: Callable[[], zoneinfo.ZoneInfo],
    *,
    visits: SettingCount | Mapping[str, VisitLimit],
    at: str | None = None,
) -> tuple[Performed, Plan]:
    """What performing ``name`` runs: a flow's steps reached from its start, when config has a flow
    of that name; otherwise the actor ``name``, as one step named for it (spec: flows, "Performing
    a flow runs its steps in order"; flow-steps-map design D6; step-exits design D2). Actors, roles
    and flows share one set of names, so it's never both: a name config holds twice, or a reserved
    one, is refused before either is picked. A tool step's inputs are typed at ``now``, in the
    machine's ``zone`` when the tool reads one (asked only then, wait-until design D8). Carrying a
    flow on plans only the steps reached from ``at``, the step it carries on at: the ones that ran
    have their inputs recorded, so they're never typed again, and a tool step at ``at`` is planned
    only when a loop can bring it round again, for that later visit. ``visits`` is the setting
    each step's visit limit is resolved from, or, carrying on, the limits the performance's start
    recorded, which it keeps (step-loops design D1, D7)."""
    from troupe.core.config import flow_graph

    if at is None:
        # Config recorded before the shared and reserved names can break them: perform mustn't
        # pick a flow over an actor of the same name, or run a reserved one (shared-names D3).
        from troupe.core.config.names import check_performed

        check_performed(merged.config, name)
    flows = merged.config.get("flows", {})
    flow = flows.get(name) if isinstance(flows, dict) else None
    if not isinstance(flow, dict):
        what = _from_config(merged, name, performed=True)
        _refuse_cannot_pause(what)
        alone = Routes(
            name,
            {name: {DONE: LAND, FAILED: None, TIMEOUT: None}},
            frozenset({name}),
            limits={
                name: visit_limit({}, visits) if isinstance(visits, SettingCount) else visits[name]
            },
        )
        step = _StepPlan(what, StepPosition(0, 1, name, alone))
        return Performed("actor", name), Plan(name, {name: step}, alone)
    steps: dict[str, Any] = flow["steps"]
    start = flow_graph.start_of(flow)
    if start is None:  # config's checks refuse a flow of several steps with no start
        raise ValueError(f"flow {name} has no start")
    roles = _step_roles(merged.config, steps)
    routes = Routes.of_flow(flow, start, visits, roles)
    reached = routes.reached_from(at if at is not None else start)
    again = at is not None and any(
        at in routes.reached_from(to) for to in routes.exits.get(at, {}).values() if to
    )
    planned: dict[str, Step] = {}
    for sid in [sid for sid in flow_graph.order(flow) if sid in reached]:
        step = steps[sid]
        position = StepPosition(0, len(steps), sid, routes)
        if "tool" in step:
            if sid == at and not again:
                # A paused tool step carries on from what its start recorded, never planned again,
                # so carrying it on doesn't ask the machine's zone (wait-until design D8). Round a
                # loop it's planned, for its later visit (step-loops design D7).
                continue
            from troupe.core import tools

            name_ = str(step["tool"])
            given: dict[str, Any] = dict(step.get("with") or {})
            refs = {key: ref for key, value in given.items() if (ref := reference(value))}
            written = {key: value for key, value in given.items() if key not in refs}
            planned[sid] = _ToolStepPlan(
                name_,
                tools.inputs(name_, written, now, zone),
                position,
                merged.heads,
                refs,
                theatre_to=_theatre_to(merged.config),
                limits=_step_limits(name_, step, merged.config),
                sources={"sources": merged.config.get("sources", {})},
            )
            continue
        planned[sid] = _performer_plan(merged, name, sid, step, position, roles.get(sid))
    return Performed("flow", name), Plan(at if at is not None else start, planned, routes)


def _performer_plan(
    merged: Merged,
    flow: str,
    sid: str,
    step: Mapping[str, Any],
    position: StepPosition,
    role: str | None,
) -> _StepPlan | _PersonStepPlan:
    """A flow's step that a performer does: a person's, when its role is one only people hold
    (person-steps design D8), else the agent's that holds its role, or the actor it names."""
    from troupe.core import people
    from troupe.core.config.agent_roles import agent_for, performed_by

    if role is not None and performed_by(merged.config, role) == "people":
        return _PersonStepPlan(
            role,
            position,
            merged.heads,
            step.get("direction"),
            timeout=step.get("timeout"),
            holders=people.holders(merged.config, role),
        )
    performer = agent_for(merged.config, role) if role is not None else None
    what = _from_config(merged, performer or str(step["performer"]), step=(flow, sid, step))
    if "tools" in step:
        # A step's own list replaces its actor's, so [] offers nothing (#640 Q4).
        what = dataclasses.replace(what, tools=tuple(step["tools"]))
    _refuse_cannot_pause(what, sid, flow)
    return _StepPlan(what, position, step.get("direction"))


def _step_roles(config: Mapping[str, Any], steps: Mapping[str, Any]) -> dict[str, str]:
    """The role each step whose performer is a role names, by step id; ``agent_for`` then gives
    the one agent that holds it now, at the performance's start (agent-roles design D7), or it's
    a person's step (person-steps design D8). Config's checks guarantee one or the other; a config
    recorded before them that has neither is refused with config's problem, before anything is
    recorded."""
    from troupe.core import people
    from troupe.core.config.agent_roles import agent_for, holder_problems, performed_by
    from troupe.core.config.kinds import _refuse
    from troupe.core.roles import names

    actors = config.get("actors", {})
    declared = names(config)
    found: dict[str, str] = {}
    for sid, step in steps.items():
        performer = step.get("performer") if isinstance(step, Mapping) else None
        if not isinstance(performer, str) or performer in actors or performer not in declared:
            continue
        if performed_by(config, performer) == "agent":
            unheld = agent_for(config, performer) is None
        else:
            unheld = not people.holders(config, performer) and bool(people.declared(config))
        if unheld:
            _refuse(holder_problems(config))
        found[sid] = performer
    return found


def _step_limits(tool: str, step: Mapping[str, Any], config: Mapping[str, Any]) -> Layers:
    """A tool step's time-limit layers: its step's, and the theatre's ``questions`` for an ask or
    its ``waitFor`` for a wait-for, as a question's settings don't limit a wait for a pull
    request (wait-for design D9). Its deadline takes the step's ``timeout`` exit (step-exits D9)."""
    group = "waitFor" if tool == "wait-for" else "questions"
    return Layers(Layer.of(step), Layer.of(_theatre_group(config, group)), exits=True)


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
