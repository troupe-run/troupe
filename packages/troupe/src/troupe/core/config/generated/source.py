"""Config's Source models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from troupe.core.config.base import StrictModel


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
