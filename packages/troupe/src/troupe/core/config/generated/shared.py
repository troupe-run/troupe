"""Config's shared models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated

from pydantic import Field, RootModel


class Approver(RootModel[str]):
    root: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$")]


class Tool(RootModel[str]):
    root: Annotated[str, Field(pattern="^[a-z][a-z0-9-]{0,63}$")]
