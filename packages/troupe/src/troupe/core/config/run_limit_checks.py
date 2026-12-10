"""A ``runs`` group's run limits, checked when config is set or swept (spec: config, "The theatre,
an actor and a flow's actor step take run limits"; run-limits, "A malformed run limit is refused,
never a fall-through"; run-limits design D1, D2).

Each field is checked by ``limit_settings``, the one place its form is checked, and named with
what's valid; the value is never repeated (spec: config-commands, "A refused config value is
repeated nowhere"). A field ``runs`` doesn't take is named with the fields it does.
"""

from collections.abc import Mapping
from typing import Any

from troupe.core.config.kinds import Problem
from troupe.core.config_paths import shown
from troupe.core.runners import limit_settings
from troupe.core.runners.limit_layers import known_fields


def runs_problems(
    path: tuple[str, ...], runs: Mapping[str, Any], *, step: int | None = None
) -> tuple[list[Problem], dict[str, Any]]:
    """The problems in the ``runs`` group at ``path`` (an actor's or the theatre's), or in step
    ``step``'s, whose problems are at its flow's ``steps``; and the group without the fields
    checked here, for the schema to check what's left."""
    found: list[Problem] = []
    rest = dict(runs)
    takes = ", ".join(known_fields())
    for name in list(rest):
        where = f"step {step}'s runs.{name}" if step is not None else shown((*path, name))
        at = path if step is not None else (*path, name)
        it = where if step is not None else "it"
        setting = limit_settings.BY_NAME.get(name)
        if setting is None:
            found.append(
                Problem(
                    at,
                    f"{it} isn't a run limit: runs takes {takes}",
                    f"Unset {where}, and set one of {takes}.",
                )
            )
            del rest[name]
            continue
        given = rest[name]
        if setting.form == "boolean" and not isinstance(given, bool):
            malformed = limit_settings.Malformed("isn't true or false", setting.valid)
        else:
            try:
                limit_settings.parse(setting, given)
            except limit_settings.Malformed as refused:
                malformed = refused
            else:
                del rest[name]
                continue
        found.append(
            Problem(
                at,
                f"{it} {malformed.problem}: it takes {malformed.valid}",
                f"Set {where} to {malformed.valid}, or unset it for the next layer's.",
            )
        )
        del rest[name]
    return found, rest
