"""Config's Theatre models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from troupe.core.config.base import StrictModel
from troupe.core.config.generated.actor import ActorPassedName, ActorPassedVariable, ActorRunLimits


class Questions1(StrictModel):
    """
    How the theatre's questions are asked. Absent: each question's own settings, else troupe's built-in defaults.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    to: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]{0,63}$", title="To")] = None
    """
    The role a question goes to when its step, or an agent's ask call and its actor, don't name one: a role the theatre declares, whether or not anyone holds it. Absent: director, troupe's built-in default.
    """
    timeout: Annotated[str | None, Field(min_length=1, title="Timeout")] = None
    """
    How long a question waits for an answer when its step, or an agent's actor, doesn't say, before troupe resume takes an ask step's timeout exit, or does what onTimeout says for an agent's question: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. A step's or an actor's own timeout wins, never included. Absent: no limit.
    """
    onTimeout: Annotated[Literal["recommendation", "fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once an agent's mid-step question's deadline has passed unanswered, when its actor doesn't say. recommendation: troupe takes the question's recommendation as the answer, which an agent's question always has; fail: the step fails. An ask step's deadline takes its timeout exit instead. Absent: fail.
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
    How long a wait-for waits when its step, or an agent's actor, doesn't say, before troupe resume takes a wait-for step's timeout exit, or fails an agent's call's step: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. A step's or an actor's own timeout wins, never included. Absent: no limit.
    """
    onTimeout: Annotated[Literal["fail"] | None, Field(title="On timeout")] = None
    """
    What troupe resume does once an agent's wait-for call's deadline has passed and its transition hasn't been seen, when its actor doesn't say; a wait-for step's deadline takes its timeout exit instead. fail: the step fails, and the performance with it; a wait-for has no recommendation to take. Absent: fail.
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
