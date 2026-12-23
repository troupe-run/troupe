"""Config's models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `uv run scripts/generate_models.py`.
Validate with ``parse``, which is strict (config-model design D11). Each model is defined in its
schema's module in troupe.core.config.generated, and re-exported here.
"""

from troupe.core.config.generated.actor import (
    Actor,
    ActorHeldRole,
    ActorPassedName,
    ActorPassedVariable,
    ActorRunLimits,
    DeleteItem,
    Effects,
    ExpectItem,
    MoveItem,
    Questions,
    WaitFor,
    WriteItem,
)
from troupe.core.config.generated.config_changed import (
    ConfigChanged,
    ConfigChangedEntry,
    ConfigChangedFile,
    ConfigChangedJson,
    ConfigChangedRename,
    ConfigChangedValue,
    ConfigChangedValueEntry,
    ConfigChangedValueEntry1,
    ConfigChangedValueEntry2,
    PathItem,
    RenamedFromItem,
)
from troupe.core.config.generated.flow import (
    Flow,
    FlowActorStep,
    FlowAskStep,
    FlowExits,
    FlowInputReference,
    FlowNext,
    FlowRoute,
    FlowStep,
    FlowStepReference,
    FlowToolExits,
    FlowToolNext,
    FlowToolStep,
    FlowVisits,
    FlowWaitForStep,
    FlowWithValue,
)
from troupe.core.config.generated.person import Person, PersonEmail, PersonHeldRole
from troupe.core.config.generated.role import Role
from troupe.core.config.generated.runtime import Credential, Prices, Runtime
from troupe.core.config.generated.shared import Tool
from troupe.core.config.generated.source import Credential1, Source
from troupe.core.config.generated.theatre import Questions1, Theatre, WaitFor1

__all__ = [
    "Actor",
    "ActorHeldRole",
    "ActorPassedName",
    "ActorPassedVariable",
    "ActorRunLimits",
    "ConfigChanged",
    "ConfigChangedEntry",
    "ConfigChangedFile",
    "ConfigChangedJson",
    "ConfigChangedRename",
    "ConfigChangedValue",
    "ConfigChangedValueEntry",
    "ConfigChangedValueEntry1",
    "ConfigChangedValueEntry2",
    "Credential",
    "Credential1",
    "DeleteItem",
    "Effects",
    "ExpectItem",
    "Flow",
    "FlowActorStep",
    "FlowAskStep",
    "FlowExits",
    "FlowInputReference",
    "FlowNext",
    "FlowRoute",
    "FlowStep",
    "FlowStepReference",
    "FlowToolExits",
    "FlowToolNext",
    "FlowToolStep",
    "FlowVisits",
    "FlowWaitForStep",
    "FlowWithValue",
    "MoveItem",
    "PathItem",
    "Person",
    "PersonEmail",
    "PersonHeldRole",
    "Prices",
    "Questions",
    "Questions1",
    "RenamedFromItem",
    "Role",
    "Runtime",
    "Source",
    "Theatre",
    "Tool",
    "WaitFor",
    "WaitFor1",
    "WriteItem",
]
