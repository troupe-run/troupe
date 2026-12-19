"""Config's ConfigChanged models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Import the models from troupe.core.config.models, which re-exports every one.
"""

from typing import Annotated, Union

from pydantic import ConfigDict, Field, RootModel

from troupe.core.config.base import StrictModel


class PathItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class RenamedFromItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class ConfigChangedRename(StrictModel):
    """
    A whole actor, runtime, flow, role or person renamed: path is the new name and renamedFrom the old, each [kind, name] of the same kind; before is the hash of the group it moves; there is no after.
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


class ConfigChangedValue(RootModel[str | float | bool | list[ConfigChangedJson]]):
    """
    A config value: a string, number, boolean or list. A list's items may be any JSON value but null.
    """

    root: Annotated[str | float | bool | list[ConfigChangedJson], Field(title="Value")]
    """
    A config value: a string, number, boolean or list. A list's items may be any JSON value but null.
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


class ConfigChangedEntry(RootModel[ConfigChangedValueEntry | ConfigChangedRename]):
    root: Annotated[ConfigChangedValueEntry | ConfigChangedRename, Field(title="Change entry")]
    """
    One entry of a change: a value's change, or a rename.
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
