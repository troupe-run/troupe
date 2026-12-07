"""Zones, by their IANA names: whether a name has a zone name's shape, and loading the zone a name
names, refused when it isn't one the machine's zone database lists. Split from ``values``, which
reads and parses zones through it, to keep each file small enough to review in one read."""

import zoneinfo
from functools import cache
from typing import TYPE_CHECKING, TypeGuard

from troupe_plugin_sdk.value_forms import _UNKNOWN_ZONE, _ZONE, _ZONE_FORM, _ZONE_MAX

if TYPE_CHECKING:
    from troupe_plugin_sdk.values import Refused


def is_zone_name(name: object) -> TypeGuard[str]:
    """Whether ``name`` has a zone name's shape, whether or not the zone exists."""
    return isinstance(name, str) and len(name) <= _ZONE_MAX and _ZONE.match(name) is not None


def load_zone(name: object, field: str, refusal: type[Refused]) -> zoneinfo.ZoneInfo:
    """The zone by its IANA name. A machine with no zone database can't tell a name is unknown,
    and says so (design D9)."""
    if not is_zone_name(name):
        raise refusal(field, name, "isn't a zone name", _ZONE_FORM)
    try:
        zone = zoneinfo.ZoneInfo(name)
    except zoneinfo.ZoneInfoNotFoundError, ValueError:
        if not zoneinfo.available_timezones():
            raise refusal(
                field,
                name,
                "can't be checked: this machine has no zone database",
                "any zone, once the tzdata package is installed",
            ) from None
        raise refusal(field, name, _UNKNOWN_ZONE, _ZONE_FORM) from None
    if name not in known_zones():
        # A case-insensitive filesystem (macOS, Windows) loads europe/london, which Linux
        # wouldn't: the name must be one the database lists, exactly.
        raise refusal(field, name, _UNKNOWN_ZONE, _ZONE_FORM)
    return zone


@cache
def known_zones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())
