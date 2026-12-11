"""Environment variable names, as config, settings and policy list them for a run to pass through to
its runner (env-passthrough design D1, D2, D7).

Only names live here, never values. A name takes the portable POSIX form every platform troupe
supports accepts, and two names are the same when they differ only in case, as Windows treats them,
so a list that works on one machine works on every other.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
"""A variable's name: the actor and theatre schemas' ``env`` items take the same pattern."""

NAME_FORM = (
    "a name of letters, digits and underscores, not starting with a digit, at most 128 characters"
)
"""What a well-formed name is, in words, for a refusal's fix."""

RESERVED_PREFIX = "TROUPE_"
"""troupe's own variables, which never pass through (design D6)."""


def is_name(text: str) -> bool:
    """Whether ``text`` is a well-formed variable name."""
    return NAME.fullmatch(text) is not None


def folded(name: str) -> str:
    """``name`` as names compare: ignoring case."""
    return name.upper()


def is_reserved(name: str) -> bool:
    """Whether ``name`` is one of troupe's own variables, ignoring case."""
    return folded(name).startswith(RESERVED_PREFIX)


def first_duplicate(names: Sequence[str]) -> tuple[str, str] | None:
    """The first two names of ``names`` that are the same ignoring case, in their order; None when
    every name differs."""
    seen: dict[str, str] = {}
    for name in names:
        key = folded(name)
        if key in seen:
            return seen[key], name
        seen[key] = name
    return None


def split(raw: str) -> list[str]:
    """``raw``, a comma-separated list, as its items with the spaces around each removed. An empty
    item stays, as the empty string, so the caller can refuse it."""
    return [item.strip() for item in raw.split(",")]


def redacted(items: Sequence[str], ok: Callable[[str], bool]) -> str:
    """``items`` joined by commas as a refusal may show them: each item ``ok`` refuses is replaced
    by its place (``<item 2>``), since a malformed item may be a value pasted by mistake, such as
    ``GITHUB_TOKEN=ghp_...``, which an error must never repeat."""
    return ",".join(item if ok(item) else f"<item {i}>" for i, item in enumerate(items, 1))


@dataclass(frozen=True)
class Listing:
    """A layer's pass-through list: its names in order, and those listed with ``mask: false``,
    which pass unmasked (owner decision on #754, design D8)."""

    names: tuple[str, ...]
    unmasked: tuple[str, ...] = ()

    @classmethod
    def of(cls, items: Sequence[object]) -> Listing:
        """A config ``env`` list, which config has checked against its schema: each item a name, or
        ``{name, mask}``."""
        names: list[str] = []
        unmasked: list[str] = []
        for item in items:
            if isinstance(item, Mapping):
                name = str(item["name"])
                if item.get("mask") is False:
                    unmasked.append(name)
            else:
                name = str(item)
            names.append(name)
        return cls(tuple(names), tuple(unmasked))
