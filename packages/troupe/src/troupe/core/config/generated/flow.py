"""Config's Flow models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field, RootModel, StringConstraints

from troupe.core.config.base import StrictModel
from troupe.core.config.generated.actor import ActorRunLimits
from troupe.core.config.generated.shared import Tool


class FlowInputReference(StrictModel):
    """
    The whole value of one of the flow's inputs, as the performance's start recorded it.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    input: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Input")]
    """
    The flow input's name.
    """


class FlowStepReference(StrictModel):
    """
    The whole value of one output of an earlier step, a tool's or one its actor declares, as its run's end recorded it.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    step: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Step")]
    """
    The id of a step before this one on the path from start.
    """
    output: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Output")]
    """
    The output's name, as the step's tool or actor declares it.
    """


class FlowRoute(RootModel[str]):
    root: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Route")]
    """
    Where an exit goes: the id of a step of the same flow, or a built-in end: land lands the work, discard ends the performance rejected and discards its work, and stop ends it stopped with its work held.
    """


class FlowExits(
    RootModel[
        dict[
            Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")],
            FlowRoute,
        ]
    ]
):
    root: Annotated[
        dict[
            Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")],
            FlowRoute,
        ],
        Field(min_length=1, title="Exits"),
    ]
    """
    A step's exits, by name, each routed to a step's id or a built-in end.
    """


class FlowToolExits(StrictModel):
    """
    A tool step's exits, done, failed and timeout, each routed to a step's id or a built-in end.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    done: FlowRoute | None = None
    """
    Where the step goes when it does what it asks. Absent: the step's done exit lands the work.
    """
    failed: FlowRoute | None = None
    """
    Where the step goes when it fails. Absent: the performance ends failed.
    """
    timeout: FlowRoute | None = None
    """
    Where the step goes when its deadline passes. Absent: the performance ends timed-out.
    """


class FlowVisits(RootModel[int]):
    root: Annotated[int, Field(ge=1, title="Visits")]
    """
    How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10.
    """


class FlowWithValue(RootModel[str | float | FlowInputReference | FlowStepReference]):
    root: Annotated[str | float | FlowInputReference | FlowStepReference, Field(title="With value")]
    """
    A tool input as written, or a reference to a value.
    """


class FlowNext(RootModel[FlowRoute | FlowExits]):
    root: Annotated[FlowRoute | FlowExits, Field(title="Next")]
    """
    Where this step goes when it ends: one step's id or a built-in end (land, discard or stop), which is its single exit done, or a map from each of its exits to a step's id or a built-in end. failed and timeout always exist and may be keys of the map, to route them; unrouted, they end the performance failed or timed-out with its work held. An exit names exactly one step or end. Absent, or a map that routes only failed and timeout: the step's single exit done lands the work.
    """


class FlowToolNext(RootModel[FlowRoute | FlowToolExits]):
    root: Annotated[FlowRoute | FlowToolExits, Field(title="Next")]
    """
    Where this step goes when it ends: one step's id or a built-in end (land, discard or stop), which is its single exit done, or a map routing its exits, which are only done, failed and timeout. Unrouted, failed and timeout end the performance failed or timed-out with its work held. Absent: its done lands the work.
    """


class FlowActorStep(StrictModel):
    """
    A step an actor performs, in its own worktree, built on the work before it.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    performer: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Performer")]
    """
    Who does this step: an actor, by its name in config, or a role. A role one agent holds and no person does runs that agent. A role no agent holds makes it a person's step, which whoever holds the role does, or anyone when no people are configured. Config refuses a role two agents hold, one an agent and a person both hold, and one nobody holds while people are configured.
    """
    direction: Annotated[str | None, Field(min_length=1, title="Direction")] = None
    """
    What this step is asked to do, added after the performance's own direction. Absent: the step is told the performance's direction and the step before's brief only.
    """
    next: FlowNext | None = None
    """
    Where the step goes when it ends: one step's id or a built-in end, for its done exit, or a map of its exits. Absent: the step ends the flow, its done exit landing the work, and its failed or timeout exit ending the performance failed or timed-out.
    """
    visits: FlowVisits | None = None
    """
    How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long this step's run may go on before it's cancelled and exits timeout: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. It wins over its actor's and the theatre's runs.timeout, and troupe perform --timeout wins over it. Absent: the actor's, else the theatre's, else the environment's, else troupe's built-in default.
    """
    tools: Annotated[list[Tool] | None, Field(title="Tools")] = None
    """
    The tools this step's run is offered to call mid-step, by the same rules as an actor's tools. Present: exactly these, whatever the actor lists, so [] offers none. Absent: the actor's tools.
    """
    runs: Annotated[ActorRunLimits | None, Field(title="Runs")] = None
    """
    The other limits this step's run is held to: these win over its actor's runs and the theatre's. Its run timeout is the step's timeout, so runs.timeout isn't set here. Absent: the actor's, else the theatre's, else the environment's, else troupe's built-in defaults.
    """


class FlowToolStep(StrictModel):
    """
    A step troupe runs itself, other than ask and wait-for, with no runner or worktree: it changes no files, and passes the work before it on unchanged. Its tool's declaration (protocol/schemas/tool/) says what it takes in with.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    tool: Annotated[str, Field(pattern="^(?!(ask|wait-for)$)[a-z][a-z0-9-]{0,63}$", title="Tool")]
    """
    The tool this step runs: wait or wait-until (ask and wait-for have their own steps).
    """
    next: FlowToolNext | None = None
    """
    Where the step goes when it ends: one step's id or a built-in end, for its done exit, or a map of its exits. Absent: the step ends the flow, its done exit landing the work, and its failed or timeout exit ending the performance failed or timed-out.
    """
    visits: FlowVisits | None = None
    """
    How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10.
    """
    with_: Annotated[
        dict[
            Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")],
            FlowWithValue,
        ]
        | None,
        Field(alias="with", title="With"),
    ] = None
    """
    The tool's inputs, by name, each as written (a string such as 10m, or a number) or a reference that takes a whole value: {input: <name>} for one of the flow's inputs, or {step: <id>, output: <name>} for an earlier tool step's output. Checked against the tool's declaration when the flow is set. Absent: the tool is given no inputs.
    """


class FlowAskStep(StrictModel):
    """
    A step that asks a role a question and waits for its answer, which the next step is told. It changes no files, and passes the work before it on unchanged.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    tool: Annotated[Literal["ask"], Field(title="Tool")]
    """
    ask.
    """
    next: FlowNext | None = None
    """
    Where this step goes once answered. A map naming exits other than failed and timeout makes the question's choices its exits: its answer is then a choice of one option, with no other, whose labels are exactly those exits, or yes-no, whose exits are yes and no.
    """
    visits: FlowVisits | None = None
    """
    How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long the question waits for an answer before troupe resume takes the step's timeout exit: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit whatever the theatre sets. An agent's call can't set it. Absent: the theatre's questions.timeout, else no limit.
    """
    with_: Annotated[dict[str, Any] | None, Field(alias="with", title="With")] = None
    """
    The question: its headline and answer type, a synopsis, detail or both, and optionally a recommendation and the role it's for. Checked whole when the flow is set. Absent: refused, as a question needs at least its headline and answer.
    """


class FlowWaitForStep(StrictModel):
    """
    A step that waits for a pull request to reach a transition outside troupe, checked when the step starts and once on each troupe resume, whose output the next step is told. It changes no files, and passes the work before it on unchanged. Its declaration (protocol/schemas/tool/) says what it takes in with.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    tool: Annotated[Literal["wait-for"], Field(title="Tool")]
    """
    wait-for.
    """
    next: FlowToolNext | None = None
    """
    Where the step goes when it ends: one step's id or a built-in end, for its done exit, or a map of its exits. Absent: the step ends the flow, its done exit landing the work, and its failed or timeout exit ending the performance failed or timed-out.
    """
    visits: FlowVisits | None = None
    """
    How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long the step waits for the transition before troupe resume takes its timeout exit: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit. Absent: no limit.
    """
    with_: Annotated[
        dict[
            Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")],
            FlowWithValue,
        ]
        | None,
        Field(alias="with", title="With"),
    ] = None
    """
    The tool's inputs, by name, each as written (a string such as 10m, or a number) or a reference that takes a whole value: {input: <name>} for one of the flow's inputs, or {step: <id>, output: <name>} for an earlier tool step's output. Checked against the tool's declaration when the flow is set. Absent: the tool is given no inputs.
    """


class FlowStep(RootModel[FlowActorStep | FlowAskStep | FlowWaitForStep | FlowToolStep]):
    root: Annotated[
        FlowActorStep | FlowAskStep | FlowWaitForStep | FlowToolStep,
        Field(title="Step"),
    ]
    """
    One step of a flow: an actor's or a tool's, never both.
    """


class Flow(StrictModel):
    """
    One flow's config file, .troupe/flows/<name>.yaml: a map of steps by id, performed as one performance from its start, each step going on to the one its next names: an actor building on the work before it, or a tool troupe runs itself, such as a wait or a question. It may declare typed inputs, given when it's performed, which a tool step's with can name. The file's name is the flow's name. Actors, roles and flows share one set of names, the built-in director included, and troupe, discard and stop are reserved. troupe writes this file from the theatre's config events, and every field is set with troupe config set.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    field_schema: Annotated[
        str | None,
        Field(alias="$schema", pattern="(^|/)config/flow\\.schema\\.json$", title="Schema"),
    ] = None
    """
    Where this file's schema is, so editors can check it. troupe writes it.
    """
    inputs: Annotated[
        dict[
            Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")],
            dict[str, Any],
        ]
        | None,
        Field(title="Inputs"),
    ] = None
    """
    The flow's typed inputs, by name, each a type declaration (value.schema.json). Every input is required: troupe perform <flow> --input <name>=<value> gives each one, parsed by its type, and the performance's start records them. Absent: the flow takes no inputs.
    """
    start: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Start")] = None
    """
    The id of the step the flow starts at. Required when the flow has more than one step. Absent: the flow has one step, and starts at it.
    """
    steps: Annotated[
        dict[
            Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")],
            FlowStep,
        ],
        Field(min_length=1, title="Steps"),
    ]
    """
    The flow's steps, by id: each an actor's step, which names its performer, or a tool's. Every step is reached from start by following its exits. An exit may lead back to an earlier step, making a loop, but every loop needs an exit, other than failed and timeout, that leads out of it. The same actor or tool may appear in more than one step.
    """
