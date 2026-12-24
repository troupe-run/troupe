"""The client protocol's rehearsal of a perform: each step as its run would start, an actor's,
a tool's or a person's (spec: flows, "Rehearsing a flow"). Split from ``messages``, which
re-exports every name here, so a caller still reads them as ``messages.X``; a module of its own
only to keep each small enough to review in one read."""

from dataclasses import dataclass

from troupe.core.client.messages import (
    ACTOR_NAME,
    RUNNER_NAME,
    EffectCheck,
    Exits,
    RehearsedLimit,
    RehearsedPassthrough,
    RehearsedSource,
    RehearsedTo,
    RehearsedWorkspace,
    ResolvedRuntime,
    StageData,
    StepReferenceData,
    TextSummary,
    ToolData,
    check_holders,
)
from troupe.core.client.rehearsal_messages import check_tool_parts
from troupe.core.client.visit_messages import VisitLimitData
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.messages import Message, fail, json_field

__all__ = ["Rehearsal"]


@dataclass(frozen=True, kw_only=True)
class Rehearsal(Message):
    """What a perform would run, after every check it makes before starting the runner."""

    actor: str | None = json_field("actor", default=None, pattern=ACTOR_NAME)
    """None for a tool's step, which names its ``tool`` instead."""
    runner: str | None = json_field("runner", default=None, pattern=RUNNER_NAME)
    stage: StageData | None = json_field("stage", default=None)
    effect_check: EffectCheck | None = json_field("effectCheck", default=None)
    effects: p.EffectsDeclaration | None = json_field("effects", default=None)
    config: list[str] | None = json_field("config", default=None, min_items=1)
    character: TextSummary | None = json_field("character", default=None)
    direction: TextSummary | None = json_field("direction", default=None)
    workspace: RehearsedWorkspace | None = json_field("workspace", default=None)
    tool: ToolData | None = json_field("tool", default=None)
    """A tool's step: its tool and inputs (pause-and-resume D10); None for an actor's."""
    references: dict[str, StepReferenceData] | None = json_field("references", default=None)
    """A tool step's inputs that name an earlier step's output, resolved only when the step
    starts (step-references design D7); None when none does."""
    step_id: str | None = json_field("step", default=None, pattern=ACTOR_NAME)
    """The step's id in its flow; None when an actor would be performed alone."""
    role: str | None = json_field("role", default=None, pattern=ACTOR_NAME)
    """The role the step's performer names, which its ``actor`` holds; None for an actor's or a
    tool's step (agent-roles design D5)."""
    next: str | None = json_field("next", default=None, pattern=ACTOR_NAME)
    """The step its done exit goes on to; None for a flow's last step, or an actor's."""
    exits: Exits | None = json_field("exits", default=None)
    """Each exit the step can take and where it goes, as the performance's start would record
    them (flow-steps-map design D5); None when an actor would be performed alone."""
    visits: VisitLimitData | None = json_field("visits", default=None)
    """The step's visit limit and what set it, as the performance's start would record it
    (step-loops design D7); None when an actor would be performed alone."""
    holders: list[str] | None = json_field("holders", default=None)
    """A person's step's role's holders, by handle (none when no people are configured, and
    anyone may do it); None for any other step (person-steps design D8)."""
    to: RehearsedTo | None = json_field("to", default=None)
    timeout: RehearsedLimit | None = json_field("timeout", default=None)
    source: RehearsedSource | None = json_field("source", default=None)
    """What a tool step would resolve as it starts (rehearse-every-cue design D5)."""
    runtime: ResolvedRuntime | None = json_field("runtime", default=None)
    passthrough: RehearsedPassthrough | None = json_field("passthrough", default=None)
    """The variables an actor's run would pass through; None for a tool's step."""
    flow: str | None = json_field("flow", default=None, pattern=ACTOR_NAME)
    """The flow that would be performed; None for an actor."""
    start: str | None = json_field("start", default=None, pattern=ACTOR_NAME)
    """The flow's first step's id; None for an actor (flow-steps-map design D5)."""
    steps: list[Rehearsal] | None = json_field("steps", default=None, min_items=1)
    """Each of a flow's steps as its run would start (spec: flows, "Performing a flow runs its
    steps in order"); None for an actor. The fields above are the first step's."""

    def _check(self, where: str) -> None:
        actors = (
            self.actor,
            self.runner,
            self.stage,
            self.effect_check,
            self.effects,
            self.config,
            self.workspace,
        )
        if self.holders is not None:
            # A person's step: its role and who holds it, its config, what it's told, and its
            # deadline; nothing an agent's run has (person-steps design D8).
            runs = (*actors[:5], self.workspace, self.character, self.runtime, self.passthrough)
            if self.tool is not None or any(value is not None for value in runs):
                raise fail(
                    where, "a person's step's rehearsal has no actor, runner, workspace or tool"
                )
            if self.role is None or self.config is None:
                raise fail(where, "a person's step's rehearsal names its role and its config")
            check_holders(self.holders, f"{where}.holders")
        elif self.tool is None and any(value is None for value in actors):
            raise fail(
                where,
                "an actor's rehearsal has its actor, runner, stage, effects, "
                "effectCheck, config and workspace",
            )
        extra = (self.character, self.direction, self.runtime, self.role)
        if self.tool is not None and any(value is not None for value in (*actors, *extra)):
            raise fail(where, "a tool's rehearsal has only its tool")
        if self.role is not None and self.step_id is None:
            raise fail(where, "a role is a flow step's, so a rehearsal with a role names its step")
        self._check_references(where)
        name = self.tool.name if self.tool is not None else None
        # A person's step's timeout is its deadline, as a tool step's is (person-steps D4).
        limit = self.timeout if self.holders is None else None
        check_tool_parts(name, self.to, limit, self.source, where)
        if (self.step_id is None) != (self.exits is None):
            raise fail(where, "a step's id and its exits are present together")
        if (self.step_id is None) != (self.visits is None):
            raise fail(where, "a step's id and its visit limit are present together")
        if not (self.flow is None) == (self.start is None) == (self.steps is None):
            raise fail(where, "flow, start and steps are present together")
        for step in self.steps or ():
            if step.flow is not None or step.start is not None or step.steps is not None:
                raise fail(where, "a step's rehearsal holds no flow or steps of its own")

    def _check_references(self, where: str) -> None:
        if self.references is None:
            return
        if self.tool is None:
            raise fail(where, "only a tool's rehearsal has references")
        if not self.references:
            raise fail(f"{where}.references", "names at least one input")
        for key in self.references:
            if not ACTOR_NAME.match(key):
                raise fail(
                    f"{where}.references",
                    "each name is lowercase letters, digits and -, starting with a letter",
                )
