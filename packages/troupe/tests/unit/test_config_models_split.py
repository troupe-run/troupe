"""Config's generated models are split into a module per schema, each model in one module, and
every model main's ``troupe.core.config.models`` exported is still importable from it, as the same
class its own module defines (spec: config; split-config-models design D2, D5).

The tests that run the generator are in integration/test_config_schemas_integration.py."""

import ast
import pkgutil
from importlib import import_module

import pytest

from config_schemas_shared import generator
from protocol_schemas import ROOT
from troupe.core.config import generated, models

PACKAGE = generated.__name__

MAIN_MODELS = [
    "Actor",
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
    "FlowInputReference",
    "FlowStep",
    "FlowStepReference",
    "FlowToolStep",
    "FlowWaitForStep",
    "FlowWithValue",
    "MoveItem",
    "PathItem",
    "Prices",
    "Questions",
    "Questions1",
    "RenamedFromItem",
    "Runtime",
    "Source",
    "Theatre",
    "Tool",
    "WaitFor",
    "WaitFor1",
    "WriteItem",
]
"""The model classes main's ``models.py`` defined (3eee4aaa), copied from ``ast.parse`` of it."""

# Requirement: Config's generated types may span files, each type in one


@pytest.mark.parametrize("name", MAIN_MODELS)
def test_a_model_main_exported_is_the_class_its_own_module_defines(name: str) -> None:
    model = getattr(models, name)
    assert isinstance(model, type)
    assert model.__name__ == name
    assert getattr(import_module(model.__module__), name) is model
    assert model.__module__.startswith(f"{PACKAGE}.")


def _defined() -> dict[str, list[str]]:
    """Each generated module's name, by every class it defines, read from its source."""
    found: dict[str, list[str]] = {}
    for info in pkgutil.iter_modules(generated.__path__):
        path = ROOT / generator.PACKAGE / f"{info.name}.py"
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.ClassDef):
                found.setdefault(node.name, []).append(info.name)
    return found


def test_every_generated_model_is_defined_once_and_exported_by_models() -> None:
    defined = _defined()
    assert {name: where for name, where in defined.items() if len(where) > 1} == {}
    assert sorted(defined) == sorted(models.__all__)
    assert set(MAIN_MODELS) <= set(models.__all__)


@pytest.mark.parametrize("name", ["ActorRunLimits", "ActorPassedName", "ActorPassedVariable"])
def test_a_definition_of_the_actor_schema_others_use_is_generated_once_in_actor(name: str) -> None:
    assert _defined()[name] == ["actor"]
    assert getattr(models, name).__module__ == f"{PACKAGE}.actor"


def _imported(module: str) -> dict[str, str]:
    """Each name a generated module imports from another generated module, by that module."""
    source = (ROOT / generator.PACKAGE / f"{module}.py").read_text(encoding="utf-8")
    return {
        alias.name: (node.module or "").removeprefix(f"{PACKAGE}.")
        for node in ast.parse(source).body
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(f"{PACKAGE}.")
        for alias in node.names
    }


def test_a_copy_more_than_one_schema_uses_is_generated_once_in_shared() -> None:
    assert _defined()["Tool"] == ["shared"]
    assert _imported("actor")["Tool"] == "shared"
    assert _imported("flow")["Tool"] == "shared"


def test_a_copy_one_schema_uses_is_generated_in_that_schemas_module() -> None:
    assert _defined()["Credential"] == ["runtime"]
    assert _defined()["Credential1"] == ["source"]


# The placement rule, on modules made up for it (design D2).

OWNED = {"Actor": "Actor", "ActorA": "Actor", "Flow": "Flow", "FlowB": "Flow"}
IMPORTS = "from troupe.core.config.base import StrictModel\n\n\n"


def _split(text: str) -> dict[str, str]:
    """``text`` split, owning those of ``OWNED`` it defines."""
    modules: dict[str, str] = generator.split(
        text, {k: v for k, v in OWNED.items() if f"class {k}(" in text}
    )
    return modules


def test_a_copy_one_module_uses_goes_in_that_module_and_one_two_use_in_shared() -> None:
    placed = generator.place(
        {"Mine": set(), "Ours": set(), "Actor": {"Mine", "Ours"}, "Flow": {"Ours", "Actor"}},
        OWNED,
    )
    assert placed == {"Actor": "actor", "Flow": "flow", "Mine": "actor", "Ours": "shared"}


def test_a_copy_used_only_through_another_copy_goes_where_that_copy_goes() -> None:
    placed = generator.place({"Inner": set(), "Outer": {"Inner"}, "Flow": {"Outer"}}, OWNED)
    assert placed == {"Flow": "flow", "Inner": "flow", "Outer": "flow"}


def test_modules_that_would_import_each_other_are_refused_naming_them() -> None:
    text = IMPORTS + "class FlowB(StrictModel):\n    a: 'ActorA'\n\n\n"
    text += "class ActorA(StrictModel):\n    b: FlowB\n"
    with pytest.raises(generator.SplitError, match="import each other: actor -> flow -> actor"):
        _split(text)


@pytest.mark.parametrize(
    "flow", [pytest.param(set(), id="unused"), pytest.param({"One"}, id="used by a source")]
)
def test_copies_that_use_each_other_are_refused_naming_them(flow: set[str]) -> None:
    with pytest.raises(generator.SplitError, match="can't place One, Two"):
        generator.place({"One": {"Two"}, "Two": {"One"}, "Flow": flow}, OWNED)


def test_a_source_definition_the_generator_made_no_class_for_is_refused_naming_it() -> None:
    text = IMPORTS + "class Flow(StrictModel):\n    pass\n"
    with pytest.raises(generator.SplitError, match="no class named ActorA, FlowB"):
        generator.split(text, {"Flow": "Flow", "ActorA": "Actor", "FlowB": "Flow"})


def test_a_rebuild_of_no_class_of_the_module_is_refused_with_its_line() -> None:
    text = IMPORTS + "class Flow(StrictModel):\n    pass\n\n\nOther.model_rebuild()\n"
    with pytest.raises(generator.SplitError, match="line 8 of the generated module rebuilds no"):
        generator.split(text, {"Flow": "Flow"})


@pytest.mark.parametrize("source", ["Models", "Shared"])
def test_a_source_whose_module_name_the_split_uses_is_refused(source: str) -> None:
    with pytest.raises(generator.SplitError, match=f"the source {source}'s module"):
        generator.module_name(source)


ACTOR_A = IMPORTS + "class ActorA(StrictModel):\n    pass\n\n\n"


@pytest.mark.parametrize(
    "field",
    [
        pytest.param("a: Annotated[int, Field(title='ActorA')]", id="a title"),
        pytest.param("a: Literal['ActorA'] = 'ActorA'", id="a literal's value"),
        pytest.param("ActorA: int", id="a field's name"),
    ],
)
def test_a_class_named_where_it_isnt_a_type_isnt_a_use_of_it(field: str) -> None:
    modules = _split(ACTOR_A + f"class Flow(StrictModel):\n    {field}\n")
    assert "ActorA" not in modules["flow"].split("class ", 1)[0]


def test_a_forward_reference_to_another_modules_class_is_imported() -> None:
    modules = _split(ACTOR_A + "class Flow(StrictModel):\n    b: list['ActorA']\n")
    assert "from troupe.core.config.generated.actor import ActorA\n" in modules["flow"]


def test_a_statement_that_isnt_a_class_import_or_rebuild_is_refused_with_its_line() -> None:
    text = IMPORTS + "class Flow(StrictModel):\n    pass\n\n\nLIMIT = 3\n"
    with pytest.raises(generator.SplitError, match="line 8 of the generated module"):
        _split(text)


def test_a_rebuild_follows_its_class_and_a_module_imports_what_it_uses() -> None:
    text = IMPORTS + "class ActorA(StrictModel):\n    pass\n\n\n"
    text += "class Flow(StrictModel):\n    a: ActorA\n\n\nFlow.model_rebuild()\n"
    modules = _split(text)
    assert set(modules) == {"actor", "flow", "models"}
    flow = "class Flow(StrictModel):\n    a: ActorA\n\n\nFlow.model_rebuild()\n"
    assert modules["flow"].endswith(flow)
    assert "from troupe.core.config.generated.actor import ActorA\n" in modules["flow"]
    assert "Flow.model_rebuild()" not in modules["actor"]
    assert '__all__ = ["ActorA", "Flow"]' in modules["models"]
