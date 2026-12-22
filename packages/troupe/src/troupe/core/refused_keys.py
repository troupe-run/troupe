"""Config keys troupe refused once they went, whatever their value (remove-gates design D1).

Here, outside ``troupe.core.config``, so a surface reading a value for one of them, such as the
CLI's value reader, can tell it needn't know the value's type: config refuses the key itself, with
its own fix. ``troupe.core.config.kinds`` refuses them, reading this module.
"""

from collections.abc import Sequence

APPROVERS = "approvers"
"""A key an actor once had, refused now: an approval is a flow's step."""


def refused_whatever_its_value(path: Sequence[str]) -> bool:
    """Whether config refuses ``path`` whatever value it's given: an actor's ``approvers``."""
    return len(path) == 3 and path[0] == "actors" and path[2] == APPROVERS
