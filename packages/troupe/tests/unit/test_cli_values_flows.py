"""How `troupe config set` types a value at a flow's path, from the flow schema (spec: flows, "A
flow is a config kind of its own"; actor-sequences design D1; flow-steps-map design D10)."""

import pytest

from troupe.cli import values
from troupe.core.errors import TroupeError


@pytest.mark.parametrize("path", [("flows",), ("flows", "review")])
def test_the_flows_and_a_flow_are_groups(path: tuple[str, ...]) -> None:
    assert values.kinds_at(path, None) == {"object"}


@pytest.mark.parametrize(
    "path", [("flows", "review", "steps"), ("flows", "review", "steps", "write")]
)
def test_a_flows_steps_and_each_step_are_groups(path: tuple[str, ...]) -> None:
    # The steps are a map by id (flow-steps-map design D10), so a step has a path of its own.
    assert values.kinds_at(path, None) == {"object"}


def test_a_step_given_on_the_command_line_reads_as_a_json_group() -> None:
    read = values.value_of(
        ("flows", "review", "steps", "write"),
        '{"performer": "writer", "next": "review"}',
        runner=None,
        as_json=False,
    )
    assert read == {"performer": "writer", "next": "review"}


def test_steps_given_as_a_list_are_refused_as_a_group_naming_the_path() -> None:
    with pytest.raises(TroupeError) as refused:
        values.value_of(
            ("flows", "review", "steps"),
            '[{"actor": "writer"}, {"actor": "reviewer", "direction": "Review it."}]',
            runner=None,
            as_json=False,
        )
    assert refused.value.code == "config.invalid"
    assert list(refused.value.details["path"]) == ["flows", "review", "steps"]


def test_a_step_that_isnt_json_is_refused_naming_the_path() -> None:
    with pytest.raises(TroupeError) as refused:
        values.value_of(("flows", "review", "steps", "write"), "writer", runner=None, as_json=False)
    assert refused.value.code == "config.invalid"
    assert list(refused.value.details["path"]) == ["flows", "review", "steps", "write"]


@pytest.mark.parametrize(
    "path",
    [
        ("flows", "review", "start"),
        ("flows", "review", "steps", "write", "performer"),
        ("flows", "review", "steps", "write", "next"),
        ("flows", "review", "steps", "write", "timeout"),
    ],
)
def test_a_path_inside_a_flow_or_a_step_types_its_value_as_text(path: tuple[str, ...]) -> None:
    # A step is reached by its id, so a field under it has its own type (flow-steps-map D10).
    assert values.kinds_at(path, None) == {"string"}
    assert values.value_of(path, "writer", runner=None, as_json=False) == "writer"


def test_a_steps_actor_field_has_no_type() -> None:
    # performer replaced it (flow-steps-map design D10).
    assert values.kinds_at(("flows", "review", "steps", "write", "actor"), None) == set()


def test_a_field_a_flow_doesnt_have_has_no_type() -> None:
    assert values.kinds_at(("flows", "review", "approvers"), None) == set()
