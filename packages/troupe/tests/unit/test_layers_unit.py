"""#752's layers, shared by a run's limits and its pass-through list (troupe.core.layers;
run-limits design D3; env-passthrough design D3)."""

from collections.abc import Iterator

from hypothesis import given
from hypothesis import strategies as st

from troupe.core.layers import Layer, Picked, nearest

ENV = Layer("from the environment", "env", "TROUPE_SETTING_X")


@given(st.lists(st.one_of(st.none(), st.integers()), max_size=6), st.booleans())
def test_the_nearest_layer_that_sets_a_value_wins_and_records_the_environment_it_overrode(
    values: list[int | None], has_env: bool
) -> None:
    layers = [
        None if v is None else Layer(v, f"layer{i}", f"path{i}") for i, v in enumerate(values)
    ]
    env = Layer(-1, "env", "TROUPE_SETTING_X") if has_env else None
    picked = nearest(layers, env)
    first = next(((i, v) for i, v in enumerate(values) if v is not None), None)
    if first is not None:
        i, value = first
        assert picked == Picked(value, f"layer{i}", f"path{i}", -1 if has_env else None)
    elif has_env:
        assert picked == Picked(-1, "env", "TROUPE_SETTING_X")
    else:
        assert picked is None


def test_no_layer_further_than_the_one_that_wins_is_read() -> None:
    read: list[str] = []

    def layers() -> Iterator[Layer[str, str] | None]:
        read.append("step")
        yield None
        read.append("actor")
        yield Layer("set", "actor", "actors.a.runs.timeout")
        read.append("theatre")
        raise AssertionError("the theatre's layer is read past the actor's")

    assert nearest(layers(), ENV) == Picked(
        "set", "actor", "actors.a.runs.timeout", "from the environment"
    )
    assert read == ["step", "actor"]
