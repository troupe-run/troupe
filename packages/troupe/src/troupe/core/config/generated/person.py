"""Config's Person models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated

from pydantic import ConfigDict, Field, RootModel

from troupe.core.config.base import StrictModel


class PersonEmail(RootModel[str]):
    root: Annotated[str, Field(min_length=1, title="Email")]
    """
    One email that is this person.
    """


class PersonHeldRole(RootModel[str]):
    root: Annotated[str, Field(min_length=1, title="Held role")]
    """
    The name of a declared role this person holds.
    """


class Person(StrictModel):
    """
    One person's config file, .troupe/people/<handle>.yaml: someone who works in this theatre, the emails that are them, and the roles they hold. The file's name is the person's handle, their name in config: lowercase letters, digits and -, starting with a letter, at most 64. troupe never matches who is acting against the handle, only against the emails. Every email listed is visible to anyone who can read the repository. troupe writes this file from the theatre's config events, and every field is set with troupe config set.
    """

    model_config = ConfigDict(
        extra="forbid",
    )
    field_schema: Annotated[
        str | None,
        Field(
            alias="$schema",
            pattern="(^|/)config/person\\.schema\\.json$",
            title="Schema",
        ),
    ] = None
    """
    Where this file's schema is, so editors can check it. troupe writes it.
    """
    emails: Annotated[list[PersonEmail] | None, Field(title="Emails")] = None
    """
    The emails that are this person, such as their git user.email or a host's no-reply address (123+sam@users.noreply.github.com). Only an email identifies a person, so a bare name such as an OS login is refused. Compared case-insensitively, and each email belongs to one person. A person with no emails can't be matched to anyone acting.
    """
    roles: Annotated[list[PersonHeldRole] | None, Field(title="Roles")] = None
    """
    The roles this person holds, each a declared role: director, or one under roles. Each role is listed once. Roles are advisory: they say whom to ask, not who may answer.
    """
