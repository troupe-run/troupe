"""Config's models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Validate with ``parse``, which is strict (config-model design D11).
"""

from typing import Annotated, Any, Literal, Union

from pydantic import ConfigDict, Field, RootModel, StringConstraints

from troupe.core.config.base import StrictModel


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


class Tool(RootModel[str]):
    root: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$")]


class Questions(StrictModel):
    """
    How a question this actor's agent asks mid-step, with ask, is asked: these win over the theatre's questions settings, and a call's own to wins over this to. A flow's ask step doesn't read them. Absent: the theatre's settings, else troupe's built-in defaults.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    to: Annotated[Literal["director"] | None, Field(title="To")] = None
    """
    The role the agent's question goes to when its call doesn't name one: in this troupe only director can be asked. Absent: the theatre's questions.to, else director.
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


class Credential(StrictModel):
    """
    Where the runtime's credential comes from. Never the credential itself: config is committed, so it holds only a reference.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    env: Annotated[
        str,
        Field(
            max_length=256,
            pattern="^(?![Tt][Rr][Oo][Uu][Pp][Ee]_)(?![\\s\\S]*[\\x00-\\x1f\\x7f])[A-Za-z_][A-Za-z0-9_]*$",
            title="Environment variable",
        ),
    ]
    """
    The name of the environment variable that holds the credential, read from the person's environment when a run starts. It can't be one of troupe's own (TROUPE_...).
    """


class Prices(StrictModel):
    """
    What a model costs at a service, in US dollars per million tokens of each kind, named after the result's usage counters. A rate a price doesn't give is unknown, not zero: an estimate needs a rate for every kind of token the run used.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    input: Annotated[float, Field(ge=0.0)]
    """
    US dollars per million input tokens, cache reads and writes excluded.
    """
    output: Annotated[float, Field(ge=0.0)]
    """
    US dollars per million output tokens.
    """
    cacheRead: Annotated[float | None, Field(ge=0.0)] = None
    """
    US dollars per million input tokens read from the service's prompt cache.
    """
    cacheWrite: Annotated[float | None, Field(ge=0.0)] = None
    """
    US dollars per million input tokens written to the service's prompt cache.
    """


class Runtime(StrictModel):
    """
    One runtime's config file, .troupe/runtimes/<name>.yaml: a service a runner talks to. The file's name is the runtime's name. It holds only what the theatre's config sets: a built-in runtime's other fields are troupe's defaults, and the person's environment overrides any of them (TROUPE_RUNTIME_<NAME>_ENDPOINT, _MODEL, _CREDENTIAL_ENV, _ENGINE). troupe writes this file from the theatre's config events, and every field is set with troupe config set.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    field_schema: Annotated[
        str | None,
        Field(
            alias="$schema",
            pattern="(^|/)config/runtime\\.schema\\.json$",
            title="Schema",
        ),
    ] = None
    """
    Where this file's schema is, so editors can check it. troupe writes it.
    """
    endpoint: Annotated[
        str | None,
        Field(
            max_length=2048,
            pattern="^(?![\\s\\S]*[\\x00-\\x20\\x7f])https?://(?:[A-Za-z0-9._~-]+|\\[[0-9A-Fa-f:.]+\\])(?::[0-9]{1,5})?(?:/[^?#\\\\]*)?$",
            title="Endpoint",
        ),
    ] = None
    """
    The base URL the runner's API is served under: http or https, a host and an optional port and path, with no user info, query or fragment. The runner adds its own paths. Required for a runtime that isn't built in, and refused for an in-process built-in (mistralrs), which loads its model in the runner's own process.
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
    The model a run uses when its actor sets none, as the service names it.
    """
    credential: Annotated[Credential | None, Field(title="Credential")] = None
    """
    Where the runtime's credential comes from. Never the credential itself: config is committed, so it holds only a reference.
    """
    engine: Annotated[
        Literal["claude", "lm-studio", "ollama", "llama.cpp"] | None,
        Field(title="Engine"),
    ] = None
    """
    What serves the endpoint: claude, lm-studio, ollama or llama.cpp. A runner that needs the service's quirks reads it, such as the anthropic runner, which counts LM Studio's cached input differently from Claude's API and Ollama; others ignore it. The built-in anthropic runtime's is claude and ollama's is ollama. Leave it unset when none fits: a runner then assumes nothing about the service.
    """
    prices: Annotated[
        dict[
            Annotated[
                str,
                StringConstraints(
                    pattern=r"^(?![\s\S]*[\x00-\x1f\x7f])[\s\S]+$",
                    min_length=1,
                    max_length=256,
                ),
            ],
            Prices,
        ]
        | None,
        Field(title="Prices"),
    ] = None
    """
    What each model costs at this service, by the model's name exactly as a run names it, in US dollars per million tokens. A runner whose service reports no cost estimates one from the run's model's price, marked as an estimate; a model with no price gets none. Set a rate for every kind of token the service's runs use, cacheRead and cacheWrite included (0 for a kind it doesn't charge for), or runs that use it get no estimate. In a config set path, a model's name that holds a dot goes in brackets: runtimes.openai.prices[gpt-4.1].
    """


class FlowActorStep(StrictModel):
    """
    A step an actor performs, in its own worktree, built on the work before it.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    id: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Id")] = None
    """
    This step's id, unique in its flow, by which a later tool step's with names its output: {step: <id>, output: <name>}. Absent: the step can't be named.
    """
    actor: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Actor")]
    """
    The actor this step runs, by its name in config.
    """
    direction: Annotated[str | None, Field(min_length=1, title="Direction")] = None
    """
    What this step is asked to do, added after the performance's own direction. Absent: the step is told the performance's direction and the step before's brief only.
    """
    approvers: Annotated[list[Literal["troupe", "director"]] | None, Field(title="Approvers")] = (
        None
    )
    """
    Who may let this step's work through, by the same rules as an actor's approvers. Absent: the actor's approvers, else troupe, then director.
    """
    tools: Annotated[list[Tool] | None, Field(title="Tools")] = None
    """
    The tools this step's run is offered to call mid-step, by the same rules as an actor's tools. Present: exactly these, whatever the actor lists, so [] offers none. Absent: the actor's tools.
    """
    runs: Annotated[ActorRunLimits | None, Field(title="Runs")] = None
    """
    The limits this step's run is held to: these win over its actor's runs and the theatre's, and troupe perform --timeout wins over this step's timeout. Absent: the actor's, else the theatre's, else the environment's, else troupe's built-in defaults.
    """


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
    The earlier step's id.
    """
    output: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Output")]
    """
    The output's name, as the step's tool or actor declares it.
    """


class FlowAskStep(StrictModel):
    """
    A step that asks a role a question and waits for its answer, which the next step is told. It changes no files, reaches no gate, and passes the work before it on unchanged.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    id: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Id")] = None
    """
    This step's id, unique in its flow, by which a later tool step's with names its output: {step: <id>, output: <name>}. Absent: the step can't be named.
    """
    tool: Annotated[Literal["ask"], Field(title="Tool")]
    """
    ask.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long the question waits for an answer before troupe resume does what onTimeout says: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit whatever the theatre sets. An agent's call can't set it. Absent: the theatre's questions.timeout, else no limit.
    """
    onTimeout: Annotated[Literal["recommendation", "fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once the question's deadline has passed unanswered. recommendation: troupe takes the question's recommendation as the answer, which the question must then have; fail: the step fails, and the performance with it. Absent: the theatre's questions.onTimeout, else fail.
    """
    with_: Annotated[dict[str, Any] | None, Field(alias="with", title="With")] = None
    """
    The question: its headline and answer type, a synopsis, detail or both, and optionally a recommendation and the role it's for. Checked whole when the flow is set. Absent: refused, as a question needs at least its headline and answer.
    """


class Credential1(StrictModel):
    """
    Where the source's credential comes from. Never the credential itself: config is committed, so it holds only references. troupe reads it when it checks the source, and never writes its value anywhere.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    env: Annotated[
        str | None,
        Field(
            max_length=256,
            pattern="^(?![Tt][Rr][Oo][Uu][Pp][Ee]_)(?![\\s\\S]*[\\x00-\\x1f\\x7f])[A-Za-z_][A-Za-z0-9_]*$",
            title="Environment variable",
        ),
    ] = None
    """
    The name of the environment variable that holds the credential, read first. It can't be one of troupe's own (TROUPE_...). Absent: the built-in's, GITHUB_TOKEN for github.
    """
    login: Annotated[Literal["gh"] | None, Field(title="Login")] = None
    """
    A tool whose login gives the credential when the variable isn't set: gh, whose token for the endpoint's host troupe asks for with gh auth token (github.com for api.github.com). Absent: the built-in's, gh for github.
    """


class Source(StrictModel):
    """
    One signal source's config file, .troupe/sources/<name>.yaml: the outside system a source plugin watches, such as GitHub. The file's name is the source's name, which must be one troupe knows (github). It holds only what the theatre's config sets: the built-in source's other fields are troupe's defaults, and the person's environment overrides any of them (TROUPE_SOURCE_<NAME>_ENDPOINT, _CREDENTIAL_ENV, _CREDENTIAL_LOGIN). troupe writes this file from the theatre's config events, and every field is set with troupe config set.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    field_schema: Annotated[
        str | None,
        Field(
            alias="$schema",
            pattern="(^|/)config/source\\.schema\\.json$",
            title="Schema",
        ),
    ] = None
    """
    Where this file's schema is, so editors can check it. troupe writes it.
    """
    endpoint: Annotated[
        str | None,
        Field(
            max_length=2048,
            pattern="^(?![\\s\\S]*[\\x00-\\x20\\x7f])https?://(?:[A-Za-z0-9._~-]+|\\[[0-9A-Fa-f:.]+\\])(?::[0-9]{1,5})?(?:/[^?#\\\\]*)?$",
            title="Endpoint",
        ),
    ] = None
    """
    The base URL of the system's API: http or https, a host and an optional port and path, with no user info, query or fragment. The built-in github source's is https://api.github.com; GitHub Enterprise's is https://<host>/api/v3.
    """
    credential: Annotated[Credential1 | None, Field(title="Credential")] = None
    """
    Where the source's credential comes from. Never the credential itself: config is committed, so it holds only references. troupe reads it when it checks the source, and never writes its value anywhere.
    """


class Questions1(StrictModel):
    """
    How the theatre's questions are asked. Absent: each question's own settings, else troupe's built-in defaults.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    to: Annotated[Literal["director"] | None, Field(title="To")] = None
    """
    The role a question goes to when its step, or an agent's ask call and its actor, don't name one: in this troupe only director can be asked. Absent: director, troupe's built-in default.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long a question waits for an answer when its step, or an agent's actor, doesn't say, before troupe resume does what onTimeout says: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. A step's or an actor's own timeout wins, never included. Absent: no limit.
    """
    onTimeout: Annotated[Literal["recommendation", "fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once a question's deadline has passed unanswered, when its step, or an agent's actor, doesn't say. recommendation: troupe takes the question's recommendation as the answer, so every ask step this leaves with a limit must have one (an agent's question always has one); fail: the step fails. Absent: fail.
    """


class WaitFor1(StrictModel):
    """
    How long a wait-for waits for its pull request transition when its step, or an agent's actor, doesn't say, before troupe resume fails it. Absent: no limit.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long a wait-for waits when its step, or an agent's actor, doesn't say, before troupe resume does what onTimeout says: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. A step's or an actor's own timeout wins, never included. Absent: no limit.
    """
    onTimeout: Annotated[Literal["fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once a wait-for's deadline has passed and its transition hasn't been seen, when its step, or an agent's actor, doesn't say. fail: the step fails, and the performance with it; a wait-for has no recommendation to take. Absent: fail.
    """


class Theatre(StrictModel):
    """
    The theatre's settings file, .troupe/theatre.yaml: settings that apply across the whole theatre. Where a step or an actor can also set one, the theatre's value is the default they override, and troupe's built-in default applies when none of them sets it. troupe writes this file from the theatre's config events when the theatre has any setting, and every field is set with troupe config set theatre.<field>.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    field_schema: Annotated[
        str | None,
        Field(
            alias="$schema",
            pattern="(^|/)config/theatre\\.schema\\.json$",
            title="Schema",
        ),
    ] = None
    """
    Where this file's schema is, so editors can check it. troupe writes it. Absent: editors can't find the schema.
    """
    questions: Annotated[Questions1 | None, Field(title="Questions")] = None
    """
    How the theatre's questions are asked. Absent: each question's own settings, else troupe's built-in defaults.
    """
    env: Annotated[
        list[ActorPassedName | ActorPassedVariable] | None,
        Field(max_length=64, title="Environment passed through"),
    ] = None
    """
    The environment variables every actor's runs pass to their runner and its tools, by name, when the actor's own env doesn't say: for example GITHUB_TOKEN. Names only, never values. An item may be {name, mask: false} to pass a value that isn't secret unmasked. An actor's env wins whole over this list. Absent: TROUPE_SETTING_RUNNER_ENV, else none.
    """
    waitFor: Annotated[WaitFor1 | None, Field(title="Wait for")] = None
    """
    How long a wait-for waits for its pull request transition when its step, or an agent's actor, doesn't say, before troupe resume fails it. Absent: no limit.
    """
    runs: Annotated[ActorRunLimits | None, Field(title="Runs")] = None
    """
    The limits every actor's runs are held to when the actor, or its flow step, doesn't say: an actor's or a step's runs, and troupe perform --timeout, win over these, and these win over the environment's TROUPE_SETTING_RUN_ variables. Absent: the environment's, else troupe's built-in defaults.
    """


class PathItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class RenamedFromItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class ConfigChangedRename(StrictModel):
    """
    A whole actor, runtime or flow renamed: path is the new name and renamedFrom the old, each [kind, name] of the same kind; before is the hash of the group it moves; there is no after.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    path: Annotated[list[PathItem], Field(max_length=2, min_length=2)]
    """
    The new name, as [kind, name].
    """
    renamedFrom: Annotated[list[RenamedFromItem], Field(max_length=2, min_length=2)]
    """
    For a rename: the old name, as [kind, name], whose whole group the entry moves to its path, also [kind, name] of the same kind. A rename has a before and no after.
    """
    before: Annotated[str, Field(pattern="^sha256:[0-9a-f]{64}$", title="Content hash")]
    """
    The SHA-256 of the whole group's canonical JSON, as it was under the old name.
    """


class ConfigChangedJson(
    RootModel[Union[str, float, bool, list["ConfigChangedJson"], dict[str, "ConfigChangedJson"]]]
):
    root: Annotated[
        Union[str, float, bool, list[ConfigChangedJson], dict[str, ConfigChangedJson]],
        Field(title="JSON value"),
    ]
    """
    Any JSON value but null.
    """


class ConfigChangedFile(StrictModel):
    """
    A config file, relative to .troupe/, and the hash of the bytes troupe wrote. A missing hash means the change removed it.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    path: Annotated[
        str,
        Field(
            min_length=1,
            pattern="^(?![/\\\\])(?![A-Za-z]:)(?!.*\\\\)(?!(.*/)?\\.\\.(/|$)).+$",
            title="Theatre-relative path",
        ),
    ]
    """
    The file, relative to the theatre's .troupe/ directory, with / separators.
    """
    hash: Annotated[str | None, Field(pattern="^sha256:[0-9a-f]{64}$", title="Content hash")] = None
    """
    The SHA-256 of the file's bytes as troupe wrote them.
    """


class Actor(StrictModel):
    """
    One actor's config file, .troupe/actors/<name>.yaml. The file's name is the actor's name. Its character, when it has one, is the whole of .troupe/actors/<name>.md. troupe writes this file from the theatre's config events, and every field is set with troupe config set.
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
    Where a run works. worktree, the default when absent: the run's own git worktree at HEAD, under .troupe/local/worktrees/, whose changes reach the theatre only when they're kept at its gate (see approvers) or accepted. theatre: the theatre itself, so what the run writes lands among your files at once.
    """
    approvers: Annotated[list[Literal["troupe", "director"]] | None, Field(title="Approvers")] = (
        None
    )
    """
    Who may let a worktree run's work through, in order: troupe keeps the changes by itself when they apply cleanly and passes otherwise; director, held by whoever runs troupe, gets a cue and answers it with troupe approve or troupe reject. Absent means troupe, then director. The list ends with director, troupe can come only first, and each role is named once. Not for an actor whose workspace is theatre.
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


class FlowWithValue(RootModel[str | float | FlowInputReference | FlowStepReference]):
    root: Annotated[str | float | FlowInputReference | FlowStepReference, Field(title="With value")]
    """
    A tool input as written, or a reference to a value.
    """


class FlowWaitForStep(StrictModel):
    """
    A step that waits for a pull request to reach a transition outside troupe, checked when the step starts and once on each troupe resume, whose output the next step is told. It changes no files, reaches no gate, and passes the work before it on unchanged. Its declaration (protocol/schemas/tool/) says what it takes in with.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    id: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Id")] = None
    """
    This step's id, unique in its flow, by which a later tool step's with names its output: {step: <id>, output: <name>}. Absent: the step can't be named.
    """
    tool: Annotated[Literal["wait-for"], Field(title="Tool")]
    """
    wait-for.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long the step waits for the transition before troupe resume fails it: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit. Absent: no limit.
    """
    onTimeout: Annotated[Literal["fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once the step's deadline has passed without the transition: fail, the step fails, and the performance with it. A wait-for has no recommendation to take. Absent: fail.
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


class ConfigChangedValue(RootModel[str | float | bool | list[ConfigChangedJson]]):
    """
    A config value: a string, number, boolean or list. A list's items may be any JSON value but null.
    """

    root: Annotated[str | float | bool | list[ConfigChangedJson], Field(title="Value")]
    """
    A config value: a string, number, boolean or list. A list's items may be any JSON value but null.
    """


class FlowToolStep(StrictModel):
    """
    A step troupe runs itself, other than ask and wait-for, with no runner or worktree: it changes no files, reaches no gate, and passes the work before it on unchanged. Its tool's declaration (protocol/schemas/tool/) says what it takes in with.
    """

    model_config = ConfigDict(
        extra="forbid",
        regex_engine="python-re",
    )
    id: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="Id")] = None
    """
    This step's id, unique in its flow, by which a later tool step's with names its output: {step: <id>, output: <name>}. Absent: the step can't be named.
    """
    tool: Annotated[str, Field(pattern="^(?!(ask|wait-for)$)[a-z][a-z0-9-]{0,63}$", title="Tool")]
    """
    The tool this step runs: wait or wait-until (ask and wait-for have their own steps).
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


class ConfigChangedValueEntry1(StrictModel):
    """
    One value's change. A missing before means the value didn't exist; a missing after means it was removed. An entry for a group (an object) only ever removes it. A rename is its own shape (see rename).
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    path: Annotated[list[PathItem], Field(min_length=1)]
    """
    The value's logical path, as keys from the top of config, such as ["actors", "tester", "runner"].
    """
    before: Annotated[str, Field(pattern="^sha256:[0-9a-f]{64}$", title="Content hash")]
    """
    The SHA-256 of the old value's canonical JSON (sorted keys, no spaces, UTF-8), the same form event ids hash. For a group, the hash of the whole group.
    """
    after: ConfigChangedValue | None = None
    """
    The new value. Never an object: an object is a group of values, each changed by its own entry.
    """


class ConfigChangedValueEntry2(StrictModel):
    """
    One value's change. A missing before means the value didn't exist; a missing after means it was removed. An entry for a group (an object) only ever removes it. A rename is its own shape (see rename).
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    path: Annotated[list[PathItem], Field(min_length=1)]
    """
    The value's logical path, as keys from the top of config, such as ["actors", "tester", "runner"].
    """
    before: Annotated[str | None, Field(pattern="^sha256:[0-9a-f]{64}$", title="Content hash")] = (
        None
    )
    """
    The SHA-256 of the old value's canonical JSON (sorted keys, no spaces, UTF-8), the same form event ids hash. For a group, the hash of the whole group.
    """
    after: ConfigChangedValue
    """
    The new value. Never an object: an object is a group of values, each changed by its own entry.
    """


class ConfigChangedValueEntry(RootModel[ConfigChangedValueEntry1 | ConfigChangedValueEntry2]):
    root: Annotated[
        ConfigChangedValueEntry1 | ConfigChangedValueEntry2, Field(title="Change entry")
    ]
    """
    One value's change. A missing before means the value didn't exist; a missing after means it was removed. An entry for a group (an object) only ever removes it. A rename is its own shape (see rename).
    """


class FlowStep(RootModel[FlowActorStep | FlowAskStep | FlowWaitForStep | FlowToolStep]):
    root: Annotated[
        FlowActorStep | FlowAskStep | FlowWaitForStep | FlowToolStep,
        Field(title="Step"),
    ]
    """
    One step of a flow: an actor's or a tool's, never both.
    """


class ConfigChangedEntry(RootModel[ConfigChangedValueEntry | ConfigChangedRename]):
    root: Annotated[ConfigChangedValueEntry | ConfigChangedRename, Field(title="Change entry")]
    """
    One entry of a change: a value's change, or a rename.
    """


class Flow(StrictModel):
    """
    One flow's config file, .troupe/flows/<name>.yaml: steps performed one after another as one performance, each an actor building on the work before it or a tool troupe runs itself, such as a wait or a question. It may declare typed inputs, given when it's performed, which a tool step's with can name. The file's name is the flow's name, which no actor may share. troupe writes this file from the theatre's config events, and every field is set with troupe config set.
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
    steps: Annotated[list[FlowStep], Field(min_length=1, title="Steps")]
    """
    The flow's steps, in the order they run. Each names an actor config defines that works in its own worktree, or a tool. The same actor or tool may appear more than once.
    """


class ConfigChanged(StrictModel):
    """
    The payload of one config change (topic troupe.core.config.aggregate:Config.Changed): every value one command changed (or the entity it renamed), and every config file it wrote or removed. A command records exactly one for its own change; the sweep before it records one more for each config file a person edited, by the unknown author, with the file in its lineage's vcs.source. Field names are as recorded.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    changes: Annotated[list[ConfigChangedEntry], Field(min_length=1)]
    """
    Each value the change sets or unsets, at most once each. A change that would change nothing isn't recorded.
    """
    files: list[ConfigChangedFile]
    """
    Each config file the change wrote or removed, so troupe can tell its own files from a person's.
    """


ConfigChangedJson.model_rebuild()
