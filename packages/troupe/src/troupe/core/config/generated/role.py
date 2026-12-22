"""Config's Role models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated

from pydantic import ConfigDict, Field

from troupe.core.config.base import StrictModel


class Role(StrictModel):
    """
    One role's config file, .troupe/roles/<name>.yaml: a job in this theatre's process, such as qa, which questions, and the steps a flow gives a role, can be addressed to. The file's name is the role's name: lowercase letters, digits and -, starting with a letter, at most 64. Actors, roles and flows share one set of names, and troupe (troupe itself, as its landing check's role), discard and stop are reserved. director is built in and always declared; its file holds only an override of its built-in description. A role says what it's for and nothing about who may hold it. troupe writes this file from the theatre's config events, and every field is set with troupe config set.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    field_schema: Annotated[
        str | None,
        Field(alias="$schema", pattern="(^|/)config/role\\.schema\\.json$", title="Schema"),
    ] = None
    """
    Where this file's schema is, so editors can check it. troupe writes it.
    """
    description: Annotated[str, Field(min_length=1, pattern="\\S", title="Description")]
    """
    What the role is for in this theatre, for the people and agents deciding whom to ask, such as "Checks behaviour before release". Required, and not blank. For director, it overrides the built-in description; unset, the built-in applies.
    """
