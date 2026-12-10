"""#752's layers, for every value that resolves through them: the nearest layer that sets the value
wins whole, then the environment's setting. Each result says where it came from, and what the
environment set when a nearer layer won, so an override of the environment is never silent
(``openspec/config.yaml``). When no layer and no setting gives one, the caller's built-in default
applies, and ``nearest`` gives None.

A run's limits (run-limits design D3) and an actor run's pass-through list (env-passthrough design
D2, D3) resolve through ``nearest``. What makes a value malformed, and what policy allows, stay
with the value: a layer is read only when every nearer one is absent, so a value is parsed, and a
malformed one refused, as the caller yields it.
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Layer[T, S: str]:
    """A value one layer sets: the value, the layer's source, and what set it there (a config
    path, a flag or a variable)."""

    value: T
    source: S
    set_by: str


@dataclass(frozen=True)
class Picked[T, S: str]:
    """The value the layers give, with where it came from."""

    value: T
    source: S
    set_by: str
    env: T | None = None
    """The environment's value, when it set one and a nearer layer won."""


def nearest[T, S: str](
    layers: Iterable[Layer[T, S] | None], env: Layer[T, S] | None
) -> Picked[T, S] | None:
    """The first of ``layers`` that sets a value (None for one that doesn't), else ``env``, the
    environment's setting; None when neither does. ``layers`` is read lazily, nearest first, and
    no further than the layer that wins."""
    for layer in layers:
        if layer is not None:
            return Picked(layer.value, layer.source, layer.set_by, env.value if env else None)
    if env is not None:
        return Picked(env.value, env.source, env.set_by)
    return None
