"""Config's Runtime models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints

from troupe.core.config.base import StrictModel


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
