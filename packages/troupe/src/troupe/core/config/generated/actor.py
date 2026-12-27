"""Config's Actor models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field, RootModel, StringConstraints

from troupe.core.config.base import StrictModel
from troupe.core.config.generated.shared import Tool


class ExpectItem(RootModel[str]):
    model_config = ConfigDict(
        regex_engine="python-re",
    )
    root: Annotated[
        str,
        Field(
            min_length=1,
            pattern="^(?![/\\\\])(?![A-Za-z]:)(?!.*\\\\)(?!(.*/)?\\.\\.(/|$)).+$",
            title="Theatre-relative path",
        ),
    ]
    """
    A path relative to the theatre's root, with / separators. Never a host path, a drive, or a path that leaves the theatre with ..
    """


class WriteItem(RootModel[str]):
    model_config = ConfigDict(
        regex_engine="python-re",
    )
    root: Annotated[
        str,
        Field(
            min_length=1,
            pattern="^(?![\\s\\S]*[\\x00-\\x1f\\x7f])(?!\\.git(?:/|$))(?!\\.troupe(?:/|$))(?!\\.\\.?(?:/|$))(?:\\*\\*(?=/|$)|(?:(?!\\*\\*)[^/\\\\:\\x00-\\x1f\\x7f])+)(?:/(?!\\.\\.?(?:/|$))(?:\\*\\*(?=/|$)|(?:(?!\\*\\*)[^/\\\\:\\x00-\\x1f\\x7f])+))*$",
            title="Effect pattern",
        ),
    ]
    """
    A path pattern relative to the theatre's root, with / between its parts: * matches within one part, ** as a whole part matches any number of parts, ? matches one character, and anything else matches itself. Never absolute, never with .., \\, :, a control character, an empty part or ** inside a part, and never starting with .git or .troupe, which no effect can allow changing.
    """


class DeleteItem(RootModel[str]):
    model_config = ConfigDict(
        regex_engine="python-re",
    )
    root: Annotated[
        str,
        Field(
            min_length=1,
            pattern="^(?![\\s\\S]*[\\x00-\\x1f\\x7f])(?!\\.git(?:/|$))(?!\\.troupe(?:/|$))(?!\\.\\.?(?:/|$))(?:\\*\\*(?=/|$)|(?:(?!\\*\\*)[^/\\\\:\\x00-\\x1f\\x7f])+)(?:/(?!\\.\\.?(?:/|$))(?:\\*\\*(?=/|$)|(?:(?!\\*\\*)[^/\\\\:\\x00-\\x1f\\x7f])+))*$",
            title="Effect pattern",
        ),
    ]
    """
    A path pattern relative to the theatre's root, with / between its parts: * matches within one part, ** as a whole part matches any number of parts, ? matches one character, and anything else matches itself. Never absolute, never with .., \\, :, a control character, an empty part or ** inside a part, and never starting with .git or .troupe, which no effect can allow changing.
    """


class MoveItem(RootModel[str]):
    model_config = ConfigDict(
        regex_engine="python-re",
    )
    root: Annotated[
        str,
        Field(
            min_length=1,
            pattern="^(?![\\s\\S]*[\\x00-\\x1f\\x7f])(?!\\.git(?:/|$))(?!\\.troupe(?:/|$))(?!\\.\\.?(?:/|$))(?:\\*\\*(?=/|$)|(?:(?!\\*\\*)[^/\\\\:\\x00-\\x1f\\x7f])+)(?:/(?!\\.\\.?(?:/|$))(?:\\*\\*(?=/|$)|(?:(?!\\*\\*)[^/\\\\:\\x00-\\x1f\\x7f])+))*$",
            title="Effect pattern",
        ),
    ]
    """
    A path pattern relative to the theatre's root, with / between its parts: * matches within one part, ** as a whole part matches any number of parts, ? matches one character, and anything else matches itself. Never absolute, never with .., \\, :, a control character, an empty part or ** inside a part, and never starting with .git or .troupe, which no effect can allow changing.
    """


class Effects(StrictModel):
    """
    What this actor's runs may change: write, delete and move, each a list of patterns relative to the theatre's root. Absent declares nothing, so the actor is read-only. Every path in expect must match a write or move pattern. After each run, troupe audits every change in the workspace against it. Not enforcement: only a stage that enforces effects contains a run.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    write: Annotated[list[WriteItem] | None, Field(title="Write")] = None
    """
    Where a run may create or change files (Write and Edit).
    """
    delete: Annotated[list[DeleteItem] | None, Field(title="Delete")] = None
    """
    Where a run may remove files. Declared apart from write, because it's more destructive.
    """
    move: Annotated[list[MoveItem] | None, Field(title="Move")] = None
    """
    Where a run may move or rename files: both the source and the destination must match.
    """


class Questions(StrictModel):
    """
    How a question this actor's agent asks mid-step, with ask, is asked: these win over the theatre's questions settings, and a call's own to wins over this to. A flow's ask step doesn't read them. Absent: the theatre's settings, else troupe's built-in defaults.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    to: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="To")] = None
    """
    The role the agent's question goes to when its call doesn't name one: a role the theatre declares, whether or not anyone holds it. Absent: the theatre's questions.to, else director.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long the agent's question waits for an answer before troupe resume does what onTimeout says: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit whatever the theatre sets. Never from the call. Absent: the theatre's questions.timeout, else no limit.
    """
    onTimeout: Annotated[Literal["recommendation", "fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once the agent's question's deadline has passed unanswered. recommendation: troupe takes the question's recommendation, which an agent's question always has, and carries the agent on with it; fail: the step fails, and the performance with it. Never from the call. Absent: the theatre's questions.onTimeout, else fail.
    """


class WaitFor(StrictModel):
    """
    How long a wait-for this actor's agent calls mid-step waits for its pull request transition: these win over the theatre's waitFor settings. A flow's wait-for step doesn't read them. Absent: the theatre's settings, else no limit.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long the agent's wait-for waits before troupe resume does what onTimeout says: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit whatever the theatre sets. Never from the call. Absent: the theatre's waitFor.timeout, else no limit.
    """
    onTimeout: Annotated[Literal["fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once the agent's wait-for's deadline has passed and its transition hasn't been seen. fail: the step fails, and the performance with it; a wait-for has no recommendation to take. Never from the call. Absent: the theatre's waitFor.onTimeout, else fail.
    """


class ActorPassedName(RootModel[str]):
    root: Annotated[str, Field(pattern="^[A-Za-z_][A-Za-z0-9_]{0,127}$", title="Passed name")]
    """
    A variable's name: its value is passed, and masked in everything troupe keeps from the run.
    """


class ActorPassedVariable(StrictModel):
    """
    A variable's name, and whether troupe masks its value: mask: false passes it unmasked, for a value that isn't secret, such as CI=1, which is too short to mask. Policy can forbid it (TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV).
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    name: Annotated[str, Field(pattern="^[A-Za-z_][A-Za-z0-9_]{0,127}$")]
    """
    The variable's name.
    """
    mask: bool
    """
    false: pass the value unmasked. true: the same as listing the name alone.
    """


class ActorRunLimits(StrictModel):
    """
    The limits an actor's run is held to. Each field resolves on its own, nearest first: troupe perform --timeout (the run timeout only), the flow step's runs, the actor's, the theatre's, the environment's TROUPE_SETTING_RUN_ variable, else troupe's built-in default. Policy can cap each one. Every run records each limit's value and where it came from.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long a run may go on before it's cancelled and ends timed-out: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. Set by TROUPE_SETTING_RUN_TIMEOUT in the environment. Built-in default: 1h.
    """
    startTimeout: Annotated[str | None, Field(min_length=1, title="Start timeout")] = None
    """
    How long a runner has to start and answer the handshake before the run ends could-not-start: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. Set by TROUPE_SETTING_RUN_START_TIMEOUT in the environment. Built-in default: 30s.
    """
    silenceAnnounce: Annotated[str | None, Field(min_length=1, title="Silence announcement")] = None
    """
    How long a run may go without an event before troupe says it has been silent: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. Set by TROUPE_SETTING_RUN_SILENCE_ANNOUNCE in the environment. Built-in default: 30s.
    """
    cancelGrace: Annotated[str | None, Field(min_length=1, title="Cancel grace")] = None
    """
    How long a runner has to exit after it's asked to stop before its process tree is killed: a duration such as 10s, 30s or 2m, at least 10s, which every runner's own stop of its engine assumes. Set by TROUPE_SETTING_RUN_CANCEL_GRACE in the environment. Built-in default: 10s.
    """
    transcriptMax: Annotated[str | None, Field(min_length=1, title="Transcript limit")] = None
    """
    The largest transcript a run may produce before it's stopped and fails: a size such as 512KiB, 64MiB or 2GiB: a whole number and B, KiB, MiB or GiB, larger than zero. Set by TROUPE_SETTING_RUN_TRANSCRIPT_MAX in the environment. Built-in default: 1GiB.
    """
    stderrMax: Annotated[str | None, Field(min_length=1, title="Standard error kept")] = None
    """
    How much of a runner's standard error is kept, the first and last halves of it: a size such as 512KiB, 64MiB or 2GiB: a whole number and B, KiB, MiB or GiB, larger than zero. Set by TROUPE_SETTING_RUN_STDERR_MAX in the environment. Built-in default: 1MiB.
    """
    failFastOnAuthRetry: Annotated[
        bool | None, Field(title="Fail fast on an authentication retry")
    ] = None
    """
    Whether a retry because the engine couldn't authenticate cancels the run at once, so it fails rather than retrying with a credential that won't work. Set by TROUPE_SETTING_RUN_FAIL_FAST_ON_AUTH_RETRY (true or false) in the environment. Built-in default: true.
    """


class ActorHeldRole(RootModel[str]):
    root: Annotated[str, Field(min_length=1, title="Held role")]
    """
    The name of a declared role this actor holds.
    """


class Actor(StrictModel):
    """
    One actor's config file, .troupe/actors/<name>.yaml. The file's name is the actor's name: lowercase letters, digits and -, starting with a letter, at most 64. Actors, roles and flows share one set of names, the built-in director included, and troupe, discard and stop are reserved. Its character, when it has one, is the whole of .troupe/actors/<name>.md. troupe writes this file from the theatre's config events, and every field is set with troupe config set.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    field_schema: Annotated[
        str | None,
        Field(
            alias="$schema",
            pattern="(^|/)config/actor\\.schema\\.json$",
            title="Schema",
        ),
    ] = None
    """
    Where this file's schema is, so editors can check it: its URL on troupe.run, by the protocol's major version. troupe writes it.
    """
    runner: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Runner")]
    """
    The runner that runs this actor, by name.
    """
    options: Annotated[dict[str, Any] | None, Field(title="Runner options")] = None
    """
    The runner's own options, passed to it unchanged. Absent means {}. An extension point: the runner's published options schema fills it, and without one only {} validates.
    """
    expect: Annotated[list[ExpectItem], Field(title="Effect check")]
    """
    Files, relative to the theatre's root, that a run must create or change: each must exist after the run, and differ from before it, and each must match a write or move pattern in effects. A file named twice is checked once. An empty list means no file has to change; the run's changes are still audited against its effects. It has to be written.
    """
    effects: Annotated[Effects | None, Field(title="Effects")] = None
    """
    What this actor's runs may change: write, delete and move, each a list of patterns relative to the theatre's root. Absent declares nothing, so the actor is read-only. Every path in expect must match a write or move pattern. After each run, troupe audits every change in the workspace against it. Not enforcement: only a stage that enforces effects contains a run.
    """
    outputs: Annotated[
        dict[
            Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")],
            dict[str, Any],
        ]
        | None,
        Field(min_length=1, title="Outputs"),
    ] = None
    """
    What this actor's runs hand on to later steps, by name: each a type declaration, required unless it says required: false, with an optional description. The agent sets each with troupe's Output tool, checked against its type, and the run fails if a required one isn't set. A later step's with can name one ({step: <id>, output: <name>}). Needs a runner that offers the step tools. Absent: the actor declares none.
    """
    workspace: Annotated[Literal["worktree", "theatre"] | None, Field(title="Workspace")] = None
    """
    Where a run works. worktree, the default when absent: the run's own git worktree at HEAD, under .troupe/local/worktrees/, whose changes reach the theatre only when its flow lands them, through troupe's landing check, or when they're accepted. theatre: the theatre itself, so what the run writes lands among your files at once.
    """
    roles: Annotated[list[ActorHeldRole] | None, Field(title="Roles")] = None
    """
    The roles this actor holds, each a role the theatre declares, named once. A built-in role, such as director, is the theatre's to give people, never an agent's. A step whose performer is a role an agent holds runs that agent, and config refuses any change that gives such a role a second agent or a person, or, while people are configured, leaves it with nobody. A role a step names that no agent holds makes it a person's step. A role no step names may be held by any number of agents and people. Absent, or empty: the actor holds no role.
    """
    onContextFull: Annotated[
        Literal["fail", "compact"] | None, Field(title="When the context fills")
    ] = None
    """
    What this actor's runs do when their engine's context fills. fail, the default when absent: the run ends with reason context-length, and nothing it was told is lost. compact: the run compacts its conversation and carries on, which changes what the model sees; each compaction is recorded with the run's events. Policy can turn compaction on for every actor that doesn't say fail (TROUPE_POLICY_COMPACTION=all), or forbid it (none).
    """
    env: Annotated[
        list[ActorPassedName | ActorPassedVariable] | None,
        Field(max_length=64, title="Environment passed through"),
    ] = None
    """
    The environment variables this actor's runs pass from troupe perform's environment to the runner, and so to the tools it runs, by name: for example VIRTUAL_ENV or GITHUB_TOKEN. Names only, never values: each run takes the value from the environment of whoever performs it. A name that isn't set there, or is empty, isn't passed, and the run's start records it as unset. Each passed value is masked as [credential] in everything troupe keeps from the run, as the runtime's key is, unless the item is {name, mask: false}, for a value that isn't secret, such as CI=1. This actor's list wins whole over the theatre's env and TROUPE_SETTING_RUNNER_ENV; [] passes none. Absent: the theatre's env, else TROUPE_SETTING_RUNNER_ENV, else none. Policy can forbid names (TROUPE_POLICY_RUNNER_ENV_ALLOWED, TROUPE_POLICY_RUNNER_ENV_FORBIDDEN) and mask: false (TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV).
    """
    tools: Annotated[list[Tool] | None, Field(title="Tools")] = None
    """
    The tools this actor's runs are offered to call mid-step, each a tool's name, listed once: calling one pauses the run until the tool's time, or until someone answers an ask's question, and troupe resume or troupe answer carries the same run on with the tool's result. In this release wait, wait-until, ask and wait-for can be listed. Absent: none. Only for a runner that can resume a run; perform refuses the actor otherwise. A flow's tool steps don't need it.
    """
    questions: Annotated[Questions | None, Field(title="Questions")] = None
    """
    How a question this actor's agent asks mid-step, with ask, is asked: these win over the theatre's questions settings, and a call's own to wins over this to. A flow's ask step doesn't read them. Absent: the theatre's settings, else troupe's built-in defaults.
    """
    waitFor: Annotated[WaitFor | None, Field(title="Wait for")] = None
    """
    How long a wait-for this actor's agent calls mid-step waits for its pull request transition: these win over the theatre's waitFor settings. A flow's wait-for step doesn't read them. Absent: the theatre's settings, else no limit.
    """
    runs: Annotated[ActorRunLimits | None, Field(title="Runs")] = None
    """
    The limits this actor's runs are held to: these win over the theatre's runs, and a flow step's runs and troupe perform --timeout win over these. Absent: the theatre's, else the environment's, else troupe's built-in defaults.
    """
    runtime: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Runtime")] = None
    """
    The runtime this actor's runs talk to, by name: one of troupe's built-in runtimes or one in config. Only for a runner that takes a runtime; required by one that needs it.
    """
    model: Annotated[
        str | None,
        Field(
            max_length=256,
            min_length=1,
            pattern="^(?![\\s\\S]*[\\x00-\\x1f\\x7f])[\\s\\S]+$",
            title="Model",
        ),
    ] = None
    """
    The model this actor's runs use. It overrides the person's TROUPE_RUNTIME_<NAME>_MODEL, which overrides the runtime's model in config. Only with a runtime.
    """
